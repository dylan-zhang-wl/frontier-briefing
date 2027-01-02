#!/usr/bin/env python3
"""视频旁白等导演写好再录（2026-12-20 加，开关"视频旁白等导演再录"，默认关）。

查：第 11 步不花钱、只做检查；第 14 步先出无声样片；导演写成了就不补录；没写成当场补录；补不成这一期不放视频；
    无声样片在第 14、15 步和放行判定各挡一次；关着时、备用声音那天、离线时和以前一模一样。
不调模型、不花钱：跑子程序的地方都是假的。  $PY -m unittest pipeline/test_fd_narration_wait.py"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "site/tools"), str(HERE.parent / "cloud/release/tests")]
import fixtures as FX  # noqa: E402
import test_fd_video_off_10to17 as B  # noqa: E402
from orchestrator import common, steps  # noqa: E402

_s = importlib.util.spec_from_file_location("fd_gate", HERE.parent / "cloud/release/gate.py")
gate = importlib.util.module_from_spec(_s)
sys.modules["fd_gate"] = gate
_s.loader.exec_module(gate)

VJ = "05_配音/视频旁白_v3/voice.json"
SILENT = {"duration": 120.0, "chapters": [], "sync": {"note": "无声样片：时间按字数估，没有对齐", "median_abs_err": None}}
REAL = {"duration": 121.0, "chapters": [], "sync": {"median_abs_err": 0.1}}


def wj(p, o):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(o, ensure_ascii=False), encoding="utf-8")


class Ctx(B.FakeCtx):
    """director：导演这一趟怎么样——写成（旁白导演写）／退回／只导画面（导演里补录过现行旁白）。"""
    director = "写成"
    notes = []                  # 导演 结果.json 的"提醒"

    def run(self, step, cmd, label="", timeout=None, env=None):
        rc, out = super().run(step, cmd, label, timeout, env)
        if rc:
            return rc, out
        v3 = self.issue / "11_视频v3"
        if label == "无声样片":
            wj(v3 / "video3_media.json", SILENT)
            (v3 / "index.html").write_text("x", encoding="utf-8")
        elif label in ("组装视频", "补录后组装视频"):
            assert (self.issue / VJ).exists(), "没有配音就去组装"
            wj(v3 / "video3_media.json", REAL)
            (v3 / "index.html").write_text("x", encoding="utf-8")
        elif label.startswith(("视频旁白·主", "视频旁白·M", "视频旁白·小", "视频旁白·谷", "补录视频旁白")):
            wj(self.issue / VJ, {"engine": "mimo" if "--engine" in cmd else "gemini"})
        elif label == "视频导演":
            res = {"状态": "用导演版", "旁白": "导演写", "配音": [{}], "配音花费美元": 0.04, "配音引擎": "gemini", "提醒": list(self.notes)}
            if self.director == "退回":
                res = {"状态": "退回", "原因": "时间到了", "旁白": "退回现行旁白：x", "配音": [], "配音花费美元": 0.0}
            elif self.director == "只导画面":
                wj(self.issue / VJ, {"engine": "gemini"})
                res["旁白"] = "退回现行旁白：x"
            if self.director != "退回":
                new = self.issue.parent / "导演成片"
                wj(new / "video3_media.json", REAL)
                (new / "index.html").write_text("x", encoding="utf-8")
                wj(self.issue / "11_视频v3_导演/终版_配音/voice.json", {"engine": "gemini"})
                res["成片目录"] = str(new)
            wj(self.issue / steps.DIRECTOR_DIR / "结果.json", res)
            return (3 if self.director == "退回" else 0), out
        return rc, out


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        ps = [mock.patch.object(common, "SWITCH_FILE", Path(self.t.name) / "没有.json"),
              mock.patch.dict("os.environ", {"FD_NARRATION_WAIT": "on"}),
              mock.patch.object(steps, "running_scripts", return_value=[]),
              mock.patch.object(steps, "usage_new_spend", return_value=(0.03, "usage.json"))]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        self.issue = B.make_issue(self.t.name)

    def ctx(self, director="写成", **k):
        c = Ctx(self.issue, **k)
        c.director = director
        return c

    def voice(self, c):
        r = steps.BY_KEY["voice"].run(c, "run")
        c.state.rec["voice"] = {"状态": r.status, "附加": r.extra}
        return r

    def video(self, c):
        r = steps.BY_KEY["video"].run(c, "run")
        c.state.rec["video"] = {"状态": r.status, "附加": r.extra, "说明": r.msg}
        return r

    labels = staticmethod(lambda c: [x for x, _ in c.cmds])
    media = property(lambda self: json.loads((self.issue / "11_视频v3/video3_media.json").read_text(encoding="utf-8")))


class Voice(Base):
    def test_step11_only_checks(self):
        c = self.ctx()
        r = self.voice(c)
        self.assertEqual(self.labels(c), ["播客·主声音", "视频旁白·配音前检查"])
        self.assertIn("check", c.cmds[-1][1])
        self.assertEqual((r.status, r.extra["旁白等导演"], r.extra["视频引擎"]), (steps.DONE, True, "gemini"))
        self.assertEqual(len(c.ledger.added), 1)                                   # 只记了播客的钱
        self.assertNotIn(VJ, steps.BY_KEY["voice"].outputs(c))
        self.assertTrue(steps.BY_KEY["voice"].outputs_exist(c))                     # 接着跑不会把播客又重配一遍

    def test_check_fails_like_before(self):
        r = self.voice(self.ctx(fail=("视频旁白·配音前检查",)))
        self.assertEqual(r.extra["视频旁白"], "没配成")
        self.assertNotIn("旁白等导演", r.extra)

    def test_when_not_to_wait(self):
        for k, env in ((dict(), {"FD_NARRATION_WAIT": "off"}), (dict(), {"FD_DIRECTOR": "off"}), (dict(), {"FD_DIRECTOR_NARRATION": "off"}),
                       (dict(), {"FD_MOTION": "off"}), (dict(offline=True), {})):
            with mock.patch.dict("os.environ", env):
                c = self.ctx(**k)
                r = self.voice(c)
            self.assertIn("视频旁白·主声音", self.labels(c), env)
            self.assertNotIn("旁白等导演", r.extra)
            (self.issue / VJ).unlink()
        c = self.ctx()
        c.force_backup = True                                                      # 备用声音那天：照旧先录一遍
        self.voice(c)
        self.assertIn("视频旁白·MiMo 备用", self.labels(c))
        c = self.ctx()                                                             # 已经录过的：沿用，不等
        self.assertNotIn("旁白等导演", self.voice(c).extra)

    def test_default_is_off(self):
        import os
        with mock.patch.dict("os.environ"):
            os.environ.pop("FD_NARRATION_WAIT")
            self.assertFalse(common.narration_wait_switch()[0])


class Video(Base):
    def go(self, director, **k):
        c = self.ctx(director, **k)
        self.voice(c)
        c.cmds.clear()
        return c, self.video(c)

    def test_director_writes(self):
        c, r = self.go("写成")
        self.assertEqual([x for x in self.labels(c)], ["无声样片", "视频导演"])
        self.assertEqual((r.status, self.media), (steps.DONE, REAL))
        self.assertIn("gemini", c.cmds[-1][1])                                     # 导演那边照旧用主声音

    def test_dropped_logo_reaches_report(self):
        """2027-01-02：导演第二轮以后还有标志没挂上（看不出是谁），第 14 步的提醒里要看得到；别的提醒照旧不抄。"""
        c = self.ctx("写成")
        c.notes = ["成片里有标志没挂上：「switch」dates“为两起隐私事件道歉”看不出是谁（少了 Anthropic）", "导演第二轮以后成片里还有空档：x", "不相干的一句"]
        self.voice(c)
        r = self.video(c)
        self.assertTrue(any("少了 Anthropic" in w for w in r.warns), r.warns)
        self.assertTrue(any("空档" in w for w in r.warns))
        self.assertFalse(any("不相干" in w for w in r.warns))

    def test_director_fails_then_record(self):
        c, r = self.go("退回")
        self.assertEqual(self.labels(c), ["无声样片", "视频导演", "补录视频旁白·主声音", "补录后组装视频"])
        self.assertEqual((r.status, self.media), (steps.DONE, REAL))
        self.assertEqual(r.extra["视频引擎"]["引擎"], "gemini")
        self.assertTrue(any("补录" in str(a) for a in c.ledger.added))
        self.assertTrue(any("当场补录" in w for w in r.warns))                        # 报告里看得见
        self.assertTrue((self.issue / steps.DIRECTOR_DIR / "无声样片_11_视频v3").exists())

    def test_waiting_is_not_missing_voice(self):
        """第 14 步"人声不在就改走备用"（经验库第 100 件）不算有意没录的这种：照旧主声音、有预算，也不提醒改走备用。"""
        c = self.ctx()
        self.voice(c)
        self.assertEqual(steps.BY_KEY["video"].engine_why(c), ("gemini", ""))
        self.assertGreater(steps.BY_KEY["video"].narration_budget(c)[0], 0)
        r = self.video(c)
        self.assertNotIn("视频引擎", r.extra)
        self.assertFalse(any("MiMo" in w for w in r.warns))

    def test_waiting_then_use_backup(self):
        """第 11 步等着导演，第 14 步带 --use-backup 接着跑：导演用备用；导演没写成，补录直接用备用，不先试主声音。"""
        for director, want in (("写成", ["无声样片", "视频导演"]),
                               ("退回", ["无声样片", "视频导演", "补录视频旁白·MiMo 备用", "补录后组装视频"])):
            c = self.ctx(director)
            self.voice(c)
            c.cmds.clear()
            c.force_backup = True
            r = self.video(c)
            self.assertEqual((self.labels(c), r.status), (want, steps.DONE))
            cmd = [str(x) for x in dict(c.cmds)["视频导演"]]
            self.assertEqual((cmd[cmd.index("--engine") + 1], cmd[cmd.index("--voice-budget") + 1]), ("mimo", "0.000"))
            self.assertEqual(r.extra["视频引擎"]["引擎"], "mimo")

    def test_only_pictures(self):
        c, r = self.go("只导画面")
        self.assertEqual((self.labels(c), r.status, self.media), (["无声样片", "视频导演"], steps.DONE, REAL))

    def test_main_voice_fails_uses_backup_and_gate_stops_it(self):
        c, r = self.go("退回", fail=("补录视频旁白·主声音",))
        self.assertEqual((r.status, r.extra["视频引擎"]["引擎"]), (steps.DONE, "mimo"))
        self.assertIn("mimo", c.cmds[-1][1])
        self.assertEqual(json.loads((self.issue / VJ).read_text(encoding="utf-8"))["engine"], "mimo")      # 放行判定第 4 条认这个

    def test_nothing_works_no_video(self):
        for fail in (("补录视频旁白·主声音", "补录视频旁白·MiMo 备用"), ("补录后组装视频",)):
            c, r = self.go("退回", fail=fail)
            self.assertEqual((r.status, r.go_on), (steps.FAILED, True))
            self.assertFalse((self.issue / "11_视频v3").exists(), "无声样片不能留在成片的位置")
            if (self.issue / VJ).exists():
                (self.issue / VJ).unlink()

    def test_director_off_at_step14(self):
        """第 11 步等着导演，到第 14 步导演开关却关了：照样当场补录。"""
        c = self.ctx()
        self.voice(c)
        c.cmds.clear()
        with mock.patch.dict("os.environ", {"FD_DIRECTOR": "off"}):
            r = self.video(c)
        self.assertEqual((self.labels(c), r.status, self.media), (["无声样片", "补录视频旁白·主声音", "补录后组装视频"], steps.DONE, REAL))


class MimoMain(Base):
    """2027-01-02 加：小米当主声音的平常日子也等导演（01-01 每天白录一遍第 6 步的旁白，10 分半）；只有真的临时换备用那天才先录。"""

    def setUp(self):
        super().setUp()
        p = mock.patch.dict("os.environ", {"FD_MIMO_MAIN": "on"})
        p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def arg(cmd, name):
        return cmd[cmd.index(name) + 1]

    def go(self, director="写成", **k):
        c = self.ctx(director, **k)
        r = self.voice(c)
        first = self.labels(c)
        c.cmds.clear()
        return c, r, first, self.video(c)

    def test_waits_and_director_uses_mimo(self):
        c, r11, first, r = self.go()
        self.assertEqual([x.split("·")[0] for x in first], ["播客", "视频旁白"])
        self.assertEqual(first[1], "视频旁白·配音前检查")
        self.assertEqual((r11.extra["旁白等导演"], r11.extra["视频引擎"]), (True, "mimo"))
        self.assertEqual((self.labels(c), r.status), (["无声样片", "视频导演"], steps.DONE))
        cmd = dict(c.cmds)["视频导演"]
        self.assertEqual((self.arg(cmd, "--engine"), self.arg(cmd, "--voice-budget")), ("mimo", "0.000"))
        self.assertEqual(self.arg(cmd, "--budget"), str(steps.DIRECTOR_BUDGET + steps.DIRECTOR_MIMO_EXTRA))      # 小米录得慢，时间照给
        self.assertFalse(any("备用" in w for w in r.warns))                          # 平常的日子，不该写成换了备用

    def test_director_fails_records_with_mimo_first(self):
        c, _, _, r = self.go("退回")
        got = self.labels(c)
        self.assertEqual((len(got), got[2].split("·")[0], got[3]), (4, "补录视频旁白", "补录后组装视频"))
        self.assertEqual((self.arg(c.cmds[2][1], "--engine"), self.arg(c.cmds[2][1], "--budget-usd")), ("mimo", "0.000"))
        self.assertIn("mimo", c.cmds[3][1])
        self.assertEqual((r.status, self.media, r.extra["视频引擎"]["引擎"]), (steps.DONE, REAL, "mimo"))

    def rescue(self, **k):
        """小米补录也没成：谷歌接应。"""
        c = self.ctx("退回", **k)
        self.voice(c)
        c.cmds.clear()
        real = Ctx.run

        def run(c_, step, cmd, label="", timeout=None, env=None):
            if label.startswith("补录视频旁白") and "--engine" in [str(x) for x in cmd]:
                c_.cmds.append((label, [str(x) for x in cmd]))
                return 1, "Error: HTTP 503"
            return real(c_, step, cmd, label, timeout, env)
        with mock.patch.object(Ctx, "run", run):
            return c, self.video(c)

    def test_mimo_fails_google_rescues(self):
        c, r = self.rescue()
        got = [x for x in c.cmds if x[0].startswith("补录视频旁白")]
        self.assertEqual(["--engine" in x[1] for x in got], [True, False])
        self.assertGreater(float(self.arg(got[1][1], "--budget-usd")), 0)
        self.assertLessEqual(float(self.arg(got[1][1], "--budget-usd")), 0.10)
        self.assertEqual((r.status, self.media, r.extra["视频引擎"]["引擎"]), (steps.DONE, REAL, "gemini"))

    def test_no_google_when_it_cannot(self):
        """接应不能用（这一期没钱了）、命令行 --use-backup（云端测试）：只用小米，绝不花谷歌的钱。"""
        real = steps.Voice.decide

        def broke(s_, c_):
            d = real(s_, c_)
            if "接应" in d:
                d["接应"].update({"能用": False, "视频预算": 0.0})
            return d
        with mock.patch.object(steps.Voice, "decide", broke):
            c, r = self.rescue()
        self.assertEqual(["--engine" in x[1] for x in c.cmds if x[0].startswith("补录")], [True])
        self.assertEqual(r.status, steps.FAILED)
        c = self.ctx("退回")
        self.voice(c)
        c.cmds.clear()
        c.force_backup = True
        self.video(c)
        self.assertEqual(["--engine" in x[1] for x in c.cmds if x[0].startswith("补录视频旁白")], [True])

    def test_google_rescued_podcast(self):
        """小米播客没配成、谷歌接应的那天：导演写的旁白也用谷歌（和播客同一个声音）；导演没写成，先谷歌、不成再小米。"""
        real = Ctx.run

        def run(c_, step, cmd, label="", timeout=None, env=None):
            if label.startswith("播客") and "--use-backup" in [str(x) for x in cmd]:
                c_.cmds.append((label, [str(x) for x in cmd]))
                return 1, "Error: HTTP 503"
            return real(c_, step, cmd, label, timeout, env)
        for director in ("写成", "退回"):
            with mock.patch.object(Ctx, "run", run):
                c, r11, _, r = self.go(director)
            self.assertEqual((r11.extra["旁白等导演"], r11.extra["视频引擎"]), (True, "gemini"))
            cmd = dict(c.cmds)["视频导演"]
            self.assertEqual(self.arg(cmd, "--engine"), "gemini")
            if director == "退回":
                self.assertNotIn("--engine", c.cmds[2][1])

    def test_real_backup_still_records_first(self):
        """真的临时换备用（命令行 --use-backup；谷歌当主声音的月份钱不够）：照旧第 11 步先录。"""
        c = self.ctx()
        c.force_backup = True
        r = self.voice(c)
        self.assertNotIn("旁白等导演", r.extra)
        self.assertIn("视频旁白·MiMo 备用", self.labels(c))
        (self.issue / VJ).unlink()
        with mock.patch.dict("os.environ", {"FD_MIMO_MAIN": "off"}), mock.patch.object(steps.Voice, "decide", lambda s_, c_: {
                "用备用": True, "原因": "本月剩的钱不够录一整期", "播客预算": 0.0, "视频预算": 0.0}):
            c = self.ctx()
            r = self.voice(c)
        self.assertNotIn("旁白等导演", r.extra)
        self.assertIn("视频旁白·MiMo 备用", self.labels(c))

    def test_plan_says_wait(self):
        text = "\n".join(steps.BY_KEY["voice"].plan(self.ctx()))
        self.assertIn("视频旁白：" + common.NARR_WAIT, text)


class NeverPublishSilent(Base):
    def test_web2(self):
        wj(self.issue / "11_视频v3/video3_media.json", SILENT)
        (self.issue / "10_网页配置.py").write_text("#", encoding="utf-8")
        c = self.ctx(state=B.FakeState({"video": {"状态": steps.DONE}}))
        r = steps.BY_KEY["web2"].run(c, "run")
        self.assertEqual(r.status, steps.FAILED)
        self.assertIn("无声样片", r.msg)

    def verdict(self, change):
        """改坏一处以后，放行判定第 3 条过没过、怎么说。"""
        with tempfile.TemporaryDirectory() as t:
            issue = FX.make_issue(t)
            change(issue)
            g, got = gate.Gate(issue), []
            with mock.patch.object(g, "add", side_effect=lambda no, ok, why, *a: got.append((no, ok, why))):
                g.c3()
            return got[0]

    def test_gate(self):
        no, ok, why = self.verdict(lambda i: wj(i / "11_视频v3/video3_media.json", SILENT))
        self.assertEqual((no, ok), (3, False))
        self.assertIn("无声样片", why)
        self.assertEqual(self.verdict(lambda i: None)[:2], (3, True))


class DirectorSide(unittest.TestCase):
    def test_header_and_marker(self):
        import video3_director as D
        self.assertTrue(D.is_silent(SILENT) and common.silent_media(SILENT))
        for m in (REAL, {}, None, {"sync": None}):
            self.assertFalse(D.is_silent(m) or common.silent_media(m))
        self.assertIn("还没有配音", D.narration_md(dict(SILENT, chapters=[]), {"chapters": []}).splitlines()[0])
        self.assertIn("已配音", D.narration_md(dict(REAL, chapters=[]), {"chapters": []}).splitlines()[0])

    def test_voice_old(self):
        import video3_director as D
        with tempfile.TemporaryDirectory() as t:
            issue, d = Path(t) / "期", Path(t) / "导演"
            d.mkdir()
            wj(issue / D.MEDIA, SILENT)

            def built(cmd, **k):
                wj(issue / D.MEDIA, REAL)
                return mock.Mock(returncode=0, stdout="", stderr="")
            with mock.patch.object(D, "voice_narration") as v, mock.patch.object(D.subprocess, "run", side_effect=built):
                self.assertEqual(D.voice_old(issue, d, {}, 0.05, "gemini", 9e12), REAL)
                self.assertEqual(v.call_args[0][0], issue)
            wj(issue / D.MEDIA, SILENT)
            with mock.patch.object(D, "voice_narration", side_effect=D.NarrFallback("没钱")), self.assertRaises(D.Fallback):
                D.voice_old(issue, d, {}, 0.0, "gemini", 9e12)


if __name__ == "__main__":
    unittest.main()
