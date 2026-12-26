#!/usr/bin/env python3
"""调度报告按最后的成片写（2026-12-26 改）。

  · 第 14 步的"对齐中位误差"：先出无声样片时组装输出写的是 None，要取成片 video3_media.json 里的数；
  · 只缺配图不叫"数据版"；播客、视频没成的照旧叫；
  · 缺的视频图按导演环节以后算；放行判定读的步骤记录一个字不改；
  · FD_REPORT_ACTUAL=off 和原来一样。
用法（在项目根运行）：~/.venvs/frontier-daily/bin/python -m unittest pipeline/test_fd_report_actual.py
不调用任何模型、不花钱；只在临时目录读写。
"""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
PIPE = Path(__file__).resolve().parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

from orchestrator import report, steps  # noqa: E402

OLD = "- **这一期是保底的'数据版'，少了**："
OFF = {"FD_REPORT_ACTUAL": "off"}


class Median(unittest.TestCase):
    SILENT = "视频 120.0 秒，5 章；人声 100.0 秒；对齐中位误差 None 秒\n"
    TWO = "对齐中位误差 0.14 秒\n…\n对齐中位误差 0.116 秒\n对齐中位误差 None 秒\n"

    def test_from_final_film(self):
        self.assertEqual(steps.align_median({"sync": {"median_abs_err": 0.096}}, self.SILENT), "0.096")
        self.assertEqual(steps.align_median({"sync": {"median_abs_err": 0}}, ""), "0")

    def test_falls_back_to_last_number_in_output(self):
        for media in ({}, {"sync": None}, {"sync": {"median_abs_err": None}}):
            self.assertEqual(steps.align_median(media, self.TWO), "0.116")
            self.assertEqual(steps.align_median(media, self.SILENT), "")

    def test_switch_off_is_old_way(self):
        with mock.patch.dict(os.environ, OFF):
            self.assertEqual(steps.align_median({"sync": {"median_abs_err": 0.096}}, self.SILENT), "")
            self.assertEqual(steps.align_median({"sync": {"median_abs_err": 0.096}}, self.TWO), "0.14")


class State:
    def __init__(self, rec):
        self.rec = rec

    def step(self, key):
        return self.rec.get(key)


def records(web=("card", "e001"), vid=("v_a", "v_b", "v_c"), director="用导演版", drawn=("v_a", "v_new")):
    dr = {"结果": director, "新画的图": list(drawn)} if director else "不做（开关关着）"
    return {"images": {"状态": steps.SKIPPED, "附加": {"缺网页配图": list(web), "缺视频配图": list(vid)}},
            "voice": {"状态": steps.DONE, "附加": {"播客": "主声音", "视频旁白": "主声音"}},
            "video": {"状态": steps.DONE, "附加": {"视频导演": dr}},
            "web2": {"状态": steps.DONE, "附加": {"带视频": True}}, "accept": {"状态": steps.DONE}}


class Missing(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.issue = Path(t.name) / "2026-12-01"
        self.issue.mkdir()

    def put(self, rel, text=""):
        p = self.issue / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def final_sb(self, *ids):
        self.put("11_视频v3_导演/终版_视频v3_分镜.json",
                 json.dumps({"image_requests": [{"id": i} for i in ids] + [{"id": "v_wiki", "commons": "File:x"}]}))

    def text(self, rec, outcome=None, last=17):
        c = mock.Mock(day=self.issue.name, issue=self.issue, default_issue=True, ed={"名字": "工作日版"}, offline=False)
        c.state = State(rec)
        c.p = lambda x: self.issue / x
        c.again.return_value = "./fd run"
        c.ledger.status.return_value = {"Gemini已记美元": 1.0, "上限美元": 8.0, "比例": 0.125, "不够一期": False}
        c.ledger.issue_total.return_value = c.ledger.month_total.return_value = 0.4
        c.ledger.issue_data.return_value = {}
        c.ledger.month_file = self.issue / "账本.json"
        before = copy.deepcopy(rec)
        out = report.write(c, outcome or {"停在": None, "原因": ""}, 1, last).read_text(encoding="utf-8")
        self.assertEqual(rec, before)                    # 放行判定读的步骤记录不动
        self.assertTrue(out.startswith("# 2026-12-01 · 工作日版 · 调度报告\n"))
        return out.split("## 二、")[0]

    def test_only_images_missing_after_director(self):
        self.final_sb("v_a", "v_new")                    # 导演终版不要 v_b、v_c，要的都画好了
        s = self.text(records())
        self.assertIn("- **这一期只缺配图，网页、播客、视频都有**，缺的是：\n  - 网页配图 card、e001（", s)
        self.assertNotIn("数据版", s)
        self.assertNotIn("视频配图", s)

    def test_final_storyboard_still_missing_one(self):
        self.final_sb("v_a", "v_new", "v_lost")
        self.assertIn("  - 视频配图 v_lost（那几块不带图）", self.text(records()))

    def test_drawn_later_on_disk_and_all_there(self):
        self.final_sb("v_a")
        self.put("06_配图/card.png")
        self.assertIn("网页配图 e001（", self.text(records()))
        self.put("06_配图/E001.JPG")
        self.assertIn("**这一期齐了**", self.text(records()))

    def test_director_not_used_keeps_step10_list(self):
        self.final_sb("v_a")
        for d in ("退回", None):
            self.put("06_配图/视频/v_b.png")
            self.assertIn("视频配图 v_a、v_c（", self.text(records(director=d)))

    def test_final_storyboard_unreadable(self):
        self.assertIn("视频配图 v_b、v_c（", self.text(records()))

    def test_no_podcast_is_still_data_edition(self):
        rec = records()
        rec["voice"]["附加"]["播客"] = "没配成"
        self.assertIn(OLD, self.text(rec))

    def test_unfinished_run_does_not_claim_all_there(self):
        s = self.text(records(), {"停在": 16, "原因": "示例"})
        self.assertIn("- **这一期只缺配图**，缺的是：", s)
        self.assertNotIn("都有", s)

    def test_switch_off_is_old_text(self):
        self.final_sb("v_a", "v_new")
        with mock.patch.dict(os.environ, OFF):
            s = self.text(records())
        self.assertIn(OLD + "\n  - 网页配图 card、e001（用程序画的主题色封面代替）\n  - 视频配图 v_a、v_b、v_c（那几块不带图）\n", s)


if __name__ == "__main__":
    unittest.main()
