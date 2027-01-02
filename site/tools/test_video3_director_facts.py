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
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "pipeline")]
from orchestrator import common, runner, steps  # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
