#!/usr/bin/env python3
"""导演旁白查事实（2027-01-02 加；fd_开关.json"导演旁白查事实"，默认开）接进导演环节、第 14 步、自检的测试。不调 claude、不组装、不联网。
用法：cd site/tools && PYTHONDONTWRITEBYTECODE=1 ~/.venvs/frontier-daily/bin/python -m unittest test_video3_director_facts
材料是编的短句。四项检查本身准不准，见 test_video3_narrfacts.py。
"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "pipeline")]
from orchestrator import common, runner, selfcheck, steps  # noqa: E402
import video3_director as DR  # noqa: E402
import video3_storyboard as SB  # noqa: E402
from test_video3_narrfacts import REVIEW, card  # noqa: E402


def switch_env(v):
    env = {k: x for k, x in os.environ.items() if k != "FD_NARR_FACTS"}
    if v is not None:
        env["FD_NARR_FACTS"] = v
    return mock.patch.dict(os.environ, env, clear=True)


STORY = {"schema": "video3", "edition": "weekday", "date": "2026-12-09", "accent": "amber", "chapters": [
    {"id": "open", "kind": "open", "title": "开场", "narration": "12 月 9 日，一句警告来自华盛顿。"},
    {"id": "a", "kind": "story", "title": {"zh": "甲"}, "narration": "这家公司计划在巴西建数据中心。"}]}
CARDS = [card("E002", "负责人在华盛顿发出警告", [("他周二在华盛顿警告说，窗口期不长。", "in Washington, DC, on Tuesday")], date="2026-12-08"),
         card("E175", "数据中心贷款推迟", [("该项目计划 2027 年落址巴西的新园区。", "Largest Data Center Faces Loan Delay until 2027")], date="2026-12-08",
              said=[("某高管", "贷款会晚三个月。", "the loan will be three months late")])]
NOTES = "# 名字核实\n\n- E175：原文摘录里没有巴西，稿子不写地点。\n"


class Wired(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.issue = Path(t.name) / "2026-12-09"
        for d in ("03_事件卡", "04_文稿", "06_配图"):
            (self.issue / d).mkdir(parents=True)
        self.w("03_事件卡/cards_写稿用.json", json.dumps(CARDS, ensure_ascii=False))
        self.w("03_事件卡/名字核实.md", NOTES)
        self.w("04_文稿/视频v3_分镜.json", json.dumps(STORY, ensure_ascii=False))
        self.w("审读意见.md", REVIEW)
        self.media = {"duration": 10, "chapters": [{"id": "open", "kind": "open", "start": 0, "end": 5, "vs": 1, "ve": 4},
                                                  {"id": "a", "kind": "story", "start": 5, "end": 10, "vs": 6, "ve": 9}], "transcript": []}
        self.D = self.issue / DR.DIR_NAME

    def w(self, rel, txt):
        (self.issue / rel).write_text(txt, encoding="utf-8")

    def inputs(self, v, narration=True):
        with switch_env(v):
            self.D.mkdir()
            DR.write_guide(self.D, narration)
            DR.make_inputs(self.issue, self.D, STORY, self.media, True, narration=narration)
        out = {str(p.relative_to(self.D)): p.read_bytes() for p in self.D.rglob("*") if p.is_file()}
        shutil.rmtree(self.D)
        return out

    def test_inputs_on(self):
        x = self.inputs(None)
        self.assertEqual(x["输入/名字核实.md"].decode(), NOTES)
        md = x["输入/能画出来的事实.md"].decode()
        self.assertIn("摘录里没有，别写进旁白：巴西", md)
        self.assertNotIn("地点（可画地点）：巴西", md)
        self.assertIn("Largest Data Center Faces Loan Delay until 2027", md)          # 每条后面跟着原文
        self.assertIn("地点（可画地点）：华盛顿", md)
        self.assertIn("实质性破坏", x["输入/审读补的判断.md"].decode())
        guide = x["导演说明.md"].decode()
        for k in ("输入/名字核实.md", "输入/审读补的判断.md", "别写进旁白"):
            self.assertIn(k, guide)

    def test_inputs_off_same_as_before(self):
        x = self.inputs("off")
        self.assertEqual(x["导演说明.md"], DR.PROMPT_FILE.read_bytes())
        self.assertNotIn("输入/名字核实.md", x)
        self.assertNotIn("输入/审读补的判断.md", x)
        md = x["输入/能画出来的事实.md"].decode()
        self.assertIn("巴西", md.split("地点（可画地点）：")[-1].splitlines()[0])        # 关着：还是原来按中文概括列的
        self.assertNotIn("别写进旁白", md)
        self.assertNotIn("原文：", md)

    def test_new_parts_never_break_inputs(self):
        """多出来的材料写不成：给原来那一份，导演环节照常。"""
        with mock.patch.object(DR.NF, "find_names", side_effect=RuntimeError("坏了")), \
                mock.patch.object(DR.NF, "judgements", side_effect=RuntimeError("坏了")):
            x = self.inputs(None)
        self.assertEqual(x["输入/能画出来的事实.md"], self.inputs("off")["输入/能画出来的事实.md"])
        self.assertNotIn("输入/审读补的判断.md", x)

    def test_no_narration_untouched_by_switch(self):
        self.assertEqual(self.inputs("on", narration=False), self.inputs("off", narration=False))

    def test_missing_files_are_fine(self):
        (self.issue / "03_事件卡/名字核实.md").unlink()
        (self.issue / "审读意见.md").unlink()
        x = self.inputs(None)
        self.assertNotIn("输入/名字核实.md", x)
        self.assertNotIn("输入/审读补的判断.md", x)

    # ---- 检查
    def run_check(self, v, sb=STORY, must=()):
        R = self.issue
        self.D.mkdir(exist_ok=True)
        (self.D / "输入").mkdir(exist_ok=True)
        (self.D / "视频v3_分镜.json").write_text(json.dumps(sb, ensure_ascii=False), encoding="utf-8")
        log = {}
        ok_proc = mock.Mock(returncode=0, stdout="分镜检查过了", stderr="")
        with switch_env(v), mock.patch.object(DR.subprocess, "run", return_value=ok_proc), \
                mock.patch.object(DR, "narration_checks", return_value=(list(must), [], [])):
            ok, _sb = DR.check(self.D, R, STORY, "第一轮", log, narr=True)
        return ok, log, (self.D / "检查结果.txt").read_text(encoding="utf-8")

    def test_check_never_fails_on_facts(self):
        ok, log, txt = self.run_check(None)
        self.assertTrue(ok)                                     # 查事实不影响"过没过"：绝不因为它退回旧旁白
        self.assertEqual(len(log["查事实"]["请改"]), 2, log)      # 开场日期＋名字核实写明的"巴西"
        self.assertIn("请改：开场", txt)
        self.assertFalse(self.run_check(None, must=["数字不对"])[0])

    def test_check_off_same_as_before(self):
        ok, log, txt = self.run_check("off")
        self.assertTrue(ok)
        self.assertNotIn("查事实", log)
        self.assertNotIn("查事实", txt)
        self.assertEqual(txt.count("## "), 2)

    def test_check_program_error_is_only_a_reminder(self):
        with mock.patch.object(DR.NF, "facts_report", side_effect=RuntimeError("炸了")):
            ok, log, _ = self.run_check(None)
        self.assertTrue(ok)
        self.assertEqual(log["查事实"]["请改"], [])
        self.assertIn("没查成", log["查事实"]["提醒"][0])

    # ---- 交回导演改一次
    def fix(self, after, left=2500, boom=None, passes=True, engine="gemini"):
        """after：导演改完写出来的分镜；passes：改完过不过检查。返回 (用的分镜, log, 请了几次导演)。"""
        R, calls = self.issue, []
        ok, log, _ = self.run_check(None)
        before = (self.D / "检查结果.txt").read_text(encoding="utf-8")

        def claude(D, prompt, timeout, tag):
            calls.append((tag, prompt))
            if boom:
                raise boom
            (D / "视频v3_分镜.json").write_text(json.dumps(after, ensure_ascii=False), encoding="utf-8")
            return {"秒": 1}
        proc = mock.Mock(returncode=0 if passes else 1, stdout="", stderr="")
        with switch_env(None), mock.patch.object(DR, "run_claude", claude), mock.patch.object(DR.subprocess, "run", return_value=proc), \
                mock.patch.object(DR, "narration_checks", return_value=([], [], [])):
            sb = DR.fix_facts(self.D, R, STORY, json.loads(json.dumps(STORY)), log, time.time() + left, engine)
        self.before = before
        return sb, log, calls

    def good(self):
        x = json.loads(json.dumps(STORY))
        x["chapters"][0]["narration"] = "12 月 9 日。一句警告来自华盛顿。"
        x["chapters"][1]["narration"] = "这家公司的数据中心，贷款推迟了。"
        return x

    def test_fix_once_and_used(self):
        sb, log, calls = self.fix(self.good())
        self.assertEqual(len(calls), 1)
        self.assertIn("巴西", calls[0][1])                        # 要改哪几处直接写在话里
        self.assertEqual(sb["chapters"][0]["narration"], "12 月 9 日。一句警告来自华盛顿。")
        self.assertEqual(log["查事实"]["请改"], [])
        self.assertEqual(log["查事实改过"]["结果"], "改了")

    def same_as_before(self, sb, log):
        self.assertEqual(sb, STORY)
        self.assertEqual(json.loads((self.D / "视频v3_分镜.json").read_text(encoding="utf-8")), STORY)
        self.assertEqual(json.loads((self.issue / DR.STORYBOARD).read_text(encoding="utf-8")), STORY)
        self.assertEqual((self.D / "检查结果.txt").read_text(encoding="utf-8"), self.before)
        self.assertEqual(len(log["查事实"]["请改"]), 2)

    def test_fix_broken_goes_back_one_version(self):
        sb, log, _ = self.fix(self.good(), passes=False)
        self.same_as_before(sb, log)
        self.assertIn("改之前", log["查事实改过"]["结果"])

    def test_fix_claude_error_goes_back_one_version(self):
        for e in (DR.Fallback("claude 超时"), RuntimeError("别的错")):
            sb, log, _ = self.fix(self.good(), boom=e)
            self.same_as_before(sb, log)

    def test_fix_skipped_without_time(self):
        for engine, budget in (("gemini", 2700), ("mimo", 3900)):          # 小米配音慢，要多留；总预算第 14 步也给得多
            need = DR.fix_facts_need(engine)
            sb, log, calls = self.fix(self.good(), left=need - 5, engine=engine)
            self.assertEqual(calls, [])
            self.same_as_before(sb, log)
            self.assertEqual(len(self.fix(self.good(), left=need + 5, engine=engine)[2]), 1)
            # 改满、查满，配音也用满上限，第二轮开始前那道线还过得去；平常第一轮 5–6 分钟写完，用得上这一改
            voice = DR.VOICE_MAX_MIMO if engine == "mimo" else DR.VOICE_MAX
            self.assertGreaterEqual(need - DR.FACT_FIX_MAX - 60 - voice, DR.MIN_LEFT_FOR_ROUND2)
            self.assertLess(need, budget - 400)

    def test_fix_not_called_when_clean_or_off(self):
        for log in ({"查事实": {"请改": [], "提醒": ["x"]}}, {}):
            with mock.patch.object(DR, "run_claude", side_effect=AssertionError("不该请导演")):
                self.assertIs(DR.fix_facts(self.D, self.issue, STORY, STORY, log, 9e12), STORY)
        self.assertNotIn("查事实改过", log)

    def test_direct_order_and_prompt(self):
        """第一轮：写 → 检查 → 查事实改一次 → 配音。开关关着时给导演的那句话和以前一字不差。"""
        (self.issue / "11_视频v3").mkdir()
        (self.issue / DR.MEDIA).write_text(json.dumps(self.media), encoding="utf-8")
        for v, want in ((None, DR.P1 + DR.NARR_NOTE + DR.FACT_NOTE), ("off", DR.P1 + DR.NARR_NOTE)):
            seen = []
            with switch_env(v), mock.patch.object(DR, "run_claude", side_effect=lambda D, p, t, tag: seen.append(p) or {}), \
                    mock.patch.object(DR, "check_or_fix", side_effect=lambda *a, **k: seen.append("检查") or STORY), \
                    mock.patch.object(DR, "fix_facts", side_effect=lambda *a, **k: seen.append("查事实") or STORY), \
                    mock.patch.object(DR, "stash", side_effect=lambda p, w: shutil.rmtree(p)), \
                    mock.patch.object(DR, "voice_narration", side_effect=KeyboardInterrupt):        # 到配音就停；旧文件夹不往废纸篓放
                with self.assertRaises(KeyboardInterrupt):
                    DR.direct(self.issue, work_root=self.issue.parent / "组装", narration=True, voice_budget=0.1)
            self.assertEqual(seen, [want, "检查", "查事实"])

    def test_narration_back_drops_report(self):
        log = {"查事实": {"请改": ["a"], "提醒": []}, "查事实改过": {"结果": "改了"}}
        (self.D / "输入").mkdir(parents=True)
        with mock.patch.object(DR, "copy_issue"):
            DR.narration_back(self.issue, self.D, self.issue, self.issue, log, "没过")
        self.assertNotIn("查事实", log)                          # 旁白都退回旧稿了，这几条说的是没用上的旁白


class Switch(unittest.TestCase):
    def read(self, env, file):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "fd_开关.json"
            f.write_text(json.dumps({} if file is None else {"导演旁白查事实": file}, ensure_ascii=False), encoding="utf-8")
            with switch_env(env), mock.patch.object(common, "SWITCH_FILE", f), mock.patch.object(SB, "MOTION_SWITCH_FILE", f):
                a, b = common.narr_facts_switch()[0], SB.narr_facts_switch()[0]
        self.assertEqual(a, b)                                   # fd 和组装程序读到同一个值
        return a

    def test_default_on_and_order(self):
        self.assertTrue(self.read(None, None))
        self.assertTrue(self.read(None, "开"))
        self.assertFalse(self.read(None, "关"))
        self.assertFalse(self.read("off", "开"))
        self.assertTrue(self.read("on", "关"))

    def test_file_has_pair(self):
        sw = json.loads((ROOT / "fd_开关.json").read_text(encoding="utf-8"))
        self.assertEqual(sw.get("导演旁白查事实"), "开")
        self.assertIn("FD_NARR_FACTS", sw["导演旁白查事实_是什么"])

    def test_step14_fingerprint(self):
        c = SimpleNamespace(p=lambda x: Path("/nonexistent") / x, ed=None, day="2026-12-09", issue=Path("/nonexistent/2026-12-09"))
        with switch_env("on"):
            on = steps.Video().inputs(c)
        with switch_env("off"):
            off = steps.Video().inputs(c)
        self.assertIn("=导演旁白查事实=", on)
        self.assertIn("=导演旁白查事实=关", off)
        self.assertEqual(runner.diff_inputs({}, {"导演旁白查事实": ""}), [])        # 往期没有这一项：不重做


class Report(unittest.TestCase):
    """第 14 步的提醒、附加，和自检.md。"""
    RES = {"状态": "用导演版", "旁白": "导演写", "查事实": {"请改": ["开场日期"], "提醒": ["地名“巴西”", "限定词"]},
           "查事实改过": {"要改的": ["开场日期"], "结果": "改坏了，用改之前那一版"}}

    def rec(self, **k):
        return steps.Video().narration_record(SimpleNamespace(), dict(self.RES, **k), 0)

    def test_step14_reminder(self):
        r = self.rec()
        rows = [x for x in r["提醒"] if "查事实" in x]
        self.assertEqual(len(rows), 4, r)                        # 改过没改过一条，剩下的三条逐条写
        self.assertIn("用改之前那一版", rows[0])
        self.assertIn("巴西", "".join(rows))
        self.assertEqual(r["附加"]["旁白查事实"]["没改掉的"], 1)
        self.assertEqual(r["附加"]["旁白查事实"]["提醒"], 2)

    def test_not_used_narration_says_nothing(self):
        for k in ({"旁白": "退回现行旁白：x"}, {"状态": "退回"}):
            r = self.rec(**k)
            self.assertNotIn("旁白查事实", r["附加"])
            self.assertFalse([x for x in r["提醒"] if "查事实" in x])

    def test_switch_off_same_record(self):
        res = {k: v for k, v in self.RES.items() if not k.startswith("查事实")}
        self.assertEqual(steps.Video().narration_record(SimpleNamespace(), res, 0), {"附加": {"旁白": "导演写"}, "提醒": []})

    def test_selfcheck_line(self):
        self.assertEqual(selfcheck.facts_line({"视频导演": {"结果": "用导演版"}}), "")
        self.assertEqual(selfcheck.facts_line({"视频导演": "不做（关）"}), "")
        line = selfcheck.facts_line({"视频导演": self.rec()["附加"]})
        self.assertIn("3 处", line)
        self.assertIn("巴西", line)
        self.assertIn("0 处", selfcheck.facts_line({"视频导演": {"旁白查事实": {"没改掉的": 0, "提醒": 0, "条": []}}}))

    def test_review_guide_mentions_it(self):
        self.assertIn("旁白查事实", (ROOT / "文档/方案/每日审片.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
