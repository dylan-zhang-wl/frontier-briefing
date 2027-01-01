#!/usr/bin/env python3
"""本月剩的钱够录一整期就继续用 Gemini 主声音，不够才整期换 MiMo 备用（2026-12-20 用户定；原来是花到月上限九成就换）。
不联网、不花钱：账本是临时文件夹里的假账本。  $PY -m unittest pipeline/test_fd_voice_reserve.py"""
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from orchestrator import common, ledger as L, steps  # noqa: E402

_s = importlib.util.spec_from_file_location("fd_gate", HERE.parent / "cloud/release/gate.py")
gate = importlib.util.module_from_spec(_s)
sys.modules["fd_gate"] = gate
_s.loader.exec_module(gate)


class Reserve(unittest.TestCase):
    month = "2027-01"                                        # 账本按真实时钟的月份记；这里定死一个没有单月例外的月份：上限 10

    def ctx(self, month, issue=0.0, budget=0.6):
        d = Path(self.t.name)
        with mock.patch.object(L, "month_key", lambda dt=None: self.month):
            lg = L.Ledger(d, d / "期", self.month + "-22")
        e = [{"服务": "Gemini", "美元": month}]
        lg.month_file.write_text(json.dumps({"条目": e}), encoding="utf-8")
        lg.issue.mkdir(exist_ok=True)
        lg.issue_file.write_text(json.dumps({"条目": [{"服务": "Gemini", "美元": issue}]}), encoding="utf-8")
        return types.SimpleNamespace(ledger=lg, budget=budget, offline=False, force_backup=False, day="2026-12-22")

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.voice = next(s for s in steps.STEPS if s.key == "voice")

    def decide(self, *a, **k):
        return self.voice.decide(self.ctx(*a, **k))

    def test_config(self):
        self.assertEqual((common.monthly_cap(), common.issue_reserve()), (10.0, 0.55))        # 上限 12-20 用户从 8 调到 10

    def test_december_only(self):
        """12-27 用户定 12 月提到 $12；前后的月份都还是 10。"""
        self.assertEqual([common.monthly_cap(m) for m in ("2026-11", "2026-12", "2027-01")], [10.0, 12.0, 10.0])
        self.assertTrue(self.decide(9.8)["用备用"])
        self.month = "2026-12"
        self.assertFalse(self.decide(9.8)["用备用"])
        self.assertFalse(self.decide(11.45)["用备用"])
        self.assertTrue(self.decide(11.46)["用备用"])
        self.assertEqual(self.ctx(9.8).ledger.status()["上限美元"], 12.0)

    def main(self, value, month=0.0, day="2027-01-04", budget=0.6, need=0.5, offline=False):
        """小米当主声音时怎么定、先后用谁。need：谷歌录一整期播客约要多少。"""
        c = self.ctx(month, budget=budget)
        c.day, c.offline = day, offline
        with mock.patch.dict("os.environ", {"FD_MIMO_MAIN": value}), \
                mock.patch.object(type(self.voice), "estimate", lambda s_, c_: {"播客": need * 1.3, "视频": 0.05}):
            d = self.voice.decide(c)
        return d, [(m, round(p, 2)) for _, m, p, _ in self.voice.order(d)]

    def test_mimo_main_from_date(self):
        """12-28 用户定：1 月起小米是主声音；12 月照旧谷歌先、小米后。"""
        d, seq = self.main("2027-01-01", day="2026-12-31")
        self.assertEqual((d["用备用"], [m for m, _ in seq], "接应" in d), (False, [False, True], False))
        for v in ("2027-01-01", "开"):
            d, seq = self.main(v)
            self.assertEqual((d["用备用"], d["小米主声音"], [m for m, _ in seq]), (True, True, [True, False]))
            self.assertEqual((seq[0][1], seq[1][1] > 0.4), (0.0, True))
        for v in ("关", "2027-13", "什么"):
            self.assertFalse(self.main(v)[0]["用备用"], v)

    def test_google_rescue_only_if_affordable(self):
        """谷歌接应：这个月、这一期的钱够录一整期才接，不够就不接，免得录到一半停、钱白花。"""
        self.assertFalse(self.main("开", month=9.8)[0]["接应"]["能用"])
        self.assertFalse(self.main("开", need=0.8)[0]["接应"]["能用"])
        self.assertTrue(self.main("开", need=0.8, budget=1.2)[0]["接应"]["能用"])
        self.assertFalse(self.main("开", offline=True)[0]["接应"]["能用"])
        self.assertEqual([m for m, _ in self.main("开", month=9.8)[1]], [True])

    def run_voice(self, ok, main="开", stop="", first="", ed="weekday", switched=None, wait=False):
        """真走一遍第 11 步（配音程序换成假的）。ok：哪种声音配得成。返回 (结果, 依次试了谁)。"""
        c = self.ctx(0.0)
        root, tried = Path(self.t.name) / "期", []
        c.day, c.edition, c.ed, c.issue, c.lenient = "2027-01-04", ed, common.EDITIONS[ed], root, False
        (root / c.ed["人声"]).mkdir(parents=True, exist_ok=True)
        (root / c.ed["人声"] / "qc.json").write_text(json.dumps({"整集": {"改用备用声音": switched or {}}}), encoding="utf-8")
        c.p, c.py = (lambda r: root / r), (lambda *a: "查稿")
        c.again, c.state = (lambda: "fd"), types.SimpleNamespace(step=lambda k: {})
        c.run = lambda s_, cmd, label: (tried.append(label), (0, "") if cmd in ok or cmd == "查稿" else (1, "Error: 不行"))[1]
        v = type(self.voice)
        with mock.patch.dict("os.environ", {"FD_MIMO_MAIN": main, "FD_VOICE_STOP": stop, "FD_VOICE_FIRST": first}), \
                mock.patch.object(v, "estimate", lambda s_, c_: {"播客": 0.5, "男声": 0.2, "视频": 0.05}), \
                mock.patch.object(v, "pod_cmd", lambda s_, c_, b, usd, l: "各半" if b == "甲" else ("小米" if b else "谷歌")), \
                mock.patch.object(v, "vid_cmd", lambda s_, c_, b, usd: ("小米" if b else "谷歌")), \
                mock.patch.object(v, "spend", lambda *a: 0.0), mock.patch.object(steps, "running_scripts", lambda *a: []), \
                mock.patch.object(v, "wait_for_director", lambda *a: (wait, "等导演")):
            r = self.voice.run(c, "run")
        return r, [t.split("·")[1] for t in tried if t.startswith("播客")]

    def test_rescue_order_and_stop(self):
        r, tried = self.run_voice({"谷歌"})
        self.assertEqual((tried, r.extra["播客"], r.status), (["小米（主声音）", "谷歌（接应）"], "谷歌（接应）", common.DONE))      # 叫法 2027-01-02 改
        self.assertIn("播客小米没配成", r.warns[0])
        self.assertEqual(self.run_voice({"小米"})[1], ["小米（主声音）"])
        self.assertEqual(self.run_voice({"小米"}, main="关")[1], ["主声音", "MiMo 备用"])                  # 12 月照旧
        # 云端再来一次：谷歌先来，还不成再用小米；都算"小米当主声音"的日子，放行第 4 条不会当成出错换备用
        for ok, want in (({"谷歌"}, ["谷歌（接应）"]), ({"小米"}, ["谷歌（接应）", "小米（主声音）"])):
            r, tried = self.run_voice(ok, first="google")
            self.assertEqual((tried, r.extra["决定"]["小米主声音"]), (want, True))
        r, _ = self.run_voice(set(), stop="1")
        self.assertEqual((r.status, r.extra["播客"], bool(r.go_on)), (common.FAILED, "没配成", False))       # 云端第一次：先停
        self.assertTrue(self.run_voice(set())[0].go_on)                                                  # 再来那次：照旧出数据版

    def test_december_first_try_in_cloud(self):
        """12 月（谷歌主声音）云端第一次：录好了、旁白等导演，接着往下；谷歌不成当场换小米；都不成才停，交给"再来一次"。"""
        r, tried = self.run_voice({"谷歌"}, main="关", stop="1", wait=True)
        self.assertEqual((r.status, tried, r.extra["播客"], r.extra["旁白等导演"]), (common.DONE, ["主声音"], "主声音", True))
        r, tried = self.run_voice({"小米"}, main="关", stop="1")
        self.assertEqual((r.status, tried, r.extra["播客"]), (common.DONE, ["主声音", "MiMo 备用"], "MiMo 备用"))
        r, tried = self.run_voice(set(), main="关", stop="1", wait=True)
        self.assertEqual((r.status, tried, r.extra["播客"], bool(r.go_on)), (common.FAILED, ["主声音", "MiMo 备用"], "没配成", False))
        sys.path.insert(0, str(HERE.parent / "cloud"))
        import again
        steps_ = {k: {"状态": common.DONE} for k in again.KEYS[:10]}
        steps_["voice"] = {"状态": r.status, "附加": r.extra}
        out = again.decide({"步骤": steps_, "运行记录": [{"结果": "停在第 11 步"}]}, 1000.0, google=True, now=1000.0 + 3600)
        self.assertEqual((out["need"], out["step"]), (True, "voice"))

    def test_sunday_records_who_dylan_was(self):
        r, tried = self.run_voice({"各半"}, ed="sunday_deep")
        self.assertEqual((tried, r.extra["播客"], r.extra["男声实际"]), (["女声小米、男声谷歌"], "小米（主声音，男声谷歌）", "谷歌"))
        r, _ = self.run_voice({"各半"}, ed="sunday_deep", switched={"甲": {}, "乙": {"原因": "HTTP 503"}})      # 谷歌半路出错，他自动换了小米
        self.assertEqual((r.extra["播客"], r.extra["男声实际"]), ("小米（主声音）", "小米"))
        self.assertIn("503", " ".join(r.warns))
        r, tried = self.run_voice({"谷歌"}, ed="sunday_deep")
        self.assertEqual((tried, r.extra["播客"], r.extra["男声实际"]), (["女声小米、男声谷歌", "谷歌（接应）"], "谷歌（接应）", "谷歌"))

    def sunday(self, month=0.0, budget=1.2, him=0.4, whole=0.9, switch=True, env="开", first=""):
        c = self.ctx(month, budget=budget)
        c.day, c.ed = "2027-01-03", common.EDITIONS["sunday_deep"]
        with mock.patch.dict("os.environ", {"FD_MIMO_MAIN": env, "FD_VOICE_FIRST": first}), \
                mock.patch.object(steps, "dylan_google_switch", lambda: switch), \
                mock.patch.object(type(self.voice), "estimate", lambda s_, c_: {"播客": whole, "男声": him, "视频": 0.05}):
            d = self.voice.decide(c)
            return d, [m for _, m, _, _ in self.voice.order(d)]

    def test_sunday_dylan_stays_on_google(self):
        """12-28 用户定：1 月起女声用小米，周日的男声还是谷歌；钱不够录他那一半就整期小米。"""
        d, seq = self.sunday()
        self.assertEqual((d["男声"]["用谷歌"], seq), (True, ["甲", False]))
        self.assertGreater(self.voice.order(d)[0][2], 0.4)                                   # 第一遍就要给男声留钱
        self.assertEqual(self.sunday(whole=2.0)[1], ["甲", True])                             # 谷歌接不住整期：退到全用小米
        self.assertEqual(self.sunday(month=9.8)[1], [True])                                  # 本月钱不够
        self.assertEqual(self.sunday(him=1.3)[1][0], True)
        self.assertEqual(self.sunday(switch=False)[1], [True, False])
        self.assertEqual(self.sunday(env="关")[1], [False, True])                             # 12 月照旧
        self.assertEqual(self.sunday(first="google")[1], [False, "甲"])
        self.assertEqual(self.sunday(whole=2.0, first="google")[1], ["甲", True])

    def test_sunday_command_and_labels(self):
        c = types.SimpleNamespace(ed=common.EDITIONS["sunday_deep"], day="2027-01-03", edition="sunday_deep", p=lambda r: r, py=lambda *a: [str(x) for x in a])
        for who, want in (("甲", ["--use-backup", "甲"]), (True, ["--use-backup"]), (False, [])):
            a = self.voice.pod_cmd(c, who, 0.5, False)
            self.assertEqual(a[a.index("周日") + 1:], want)

    def test_january_cap(self):
        """每期上限写在流程里：2026 年 0.6，2027-01-01 那一期起 1.2（12-28 用户定）；每月上限不变。"""
        flow = (HERE.parent / ".github/workflows/frontier-daily.yml").read_text(encoding="utf-8")
        self.assertIn('CAP=1.2; [[ "$DAY" < "2027-01-01" ]] && CAP=0.6', flow)
        self.assertIn('VOICE_FLAGS="--budget-usd $CAP"', flow)

    def test_switch_file(self):
        with mock.patch.dict("os.environ", {"FD_MIMO_MAIN": ""}):
            self.assertEqual([common.mimo_main(x)[0] for x in ("2026-12-31", "2027-01-01", "2027-02-10")], [False, True, True])

    def test_bad_exception_falls_back(self):
        for bad in ({"2026-12": "十二"}, {"2026-12": None}, {"2026-12": True}, [12], "12"):
            with mock.patch.object(common, "read_json", lambda *a, **k: {"每月 Gemini 配音上限美元（建议）": 10, "每月 Gemini 配音上限美元（单月例外）": bad}):
                self.assertEqual(common.monthly_cap("2026-12"), 10.0, bad)

    def test_enough_keeps_main_voice(self):
        for m in (0.0, 9.0, 9.36, 9.45):                     # 过了九成也不换；正好剩 0.55 也够
            d = self.decide(m)
            self.assertFalse(d["用备用"], m)
            self.assertAlmostEqual(d["播客预算"] + d["视频预算"], min(0.6, 10 - m), places=2)

    def test_not_enough_switches_whole_issue(self):
        for m in (9.46, 9.8, 10.0, 10.3):
            d = self.decide(m)
            self.assertTrue(d["用备用"], m)
            self.assertEqual((d["播客预算"], d["视频预算"]), (0.0, 0.0))
            self.assertRegex(d["原因"], "不够录一整期")
            self.assertTrue(gate.CAP_REASON.search(d["原因"]), "放行判定要认得出是花费上限换的，照常放行")

    def test_rerun_same_issue_does_not_switch(self):
        """这一期已经录好、花了 0.45，再回头重做这一步：月里只剩 0.2，不该整期换声音。"""
        self.assertFalse(self.decide(9.8, issue=0.45)["用备用"])
        self.assertTrue(self.decide(9.8, issue=0.0)["用备用"])

    def test_status_is_about_next_issue(self):
        st = self.ctx(9.8, issue=0.45).ledger.status()
        self.assertTrue(st["不够一期"])
        self.assertEqual(st["剩下美元"], 0.2)
        self.assertFalse(self.ctx(9.36).ledger.status()["不够一期"])


if __name__ == "__main__":
    unittest.main()
