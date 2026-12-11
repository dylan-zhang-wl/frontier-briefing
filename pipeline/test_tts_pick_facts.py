#!/usr/bin/env python3
"""挑条先比事实错（2026-12-12 加，tts.pick_take、tts.fact_issues；环境变量 FD_QC_PICK_FACTS，没写按开）的测试。

为什么：12-09 播客块 8、12-10 播客块 7 各录了 3 条，程序都选了第 1 条——它音高离参考近一点，可它有数字错
（12-09"三月十六日"转写成"3 月 36 日"；12-10"一点四一亿元"丢了"亿"），第 2 条没有这个错、音高也在线内。
原来的挑法过了"需不需要重录"（三条都需要）就比音高离参考多远，数字单位、数字不符、复核念错几处根本不比。

测试数据是从这两期 qc.json 那一块各条里摘的最小字段（对稿结果几项、音高、音色、语速判），没有音频、没有路径。

用法（在项目根运行）：
    ~/.venvs/frontier-daily/bin/python -m unittest pipeline/test_tts_pick_facts.py
"""
import copy
import os
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
PIPE = Path(__file__).resolve().parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import tts  # noqa: E402

# 12-09 播客块 8（选用第 1 条，共 3 条；第 3 条音高 +2.55 超线）
B1209_8 = [
    {"take": 1, "qc": {"需重录": True, "最长多出": 1, "最长少掉": 1, "字错率": 0.0685,
                       "数字不符": [{"原稿": "16", "转写": "36"}],
                       "复核念错": [{"类": "数字", "原稿": "16", "转写": "36"}, {"类": "字词", "原稿": "字", "转写": "智"},
                                {"类": "字词", "原稿": "打", "转写": "导"}, {"类": "字词", "原稿": "音频", "转写": "晕音"},
                                {"类": "字词", "原稿": "音", "转写": ""}]},
     "音高": {"偏差半音": -0.52, "超出": False}, "音色": {"判定": "通过", "相似度": 0.816}, "语速判": {"处理": "不动"}},
    {"take": 2, "qc": {"需重录": True, "最长多出": 1, "最长少掉": 0, "字错率": 0.0548,
                       "复核念错": [{"类": "字词", "原稿": "字", "转写": "智"}, {"类": "字词", "原稿": "问", "转写": "万"},
                                {"类": "字词", "原稿": "款", "转写": "块"}, {"类": "字词", "原稿": "打", "转写": "到"}]},
     "音高": {"偏差半音": 1.3, "超出": False}, "音色": {"判定": "通过", "相似度": 0.844}, "语速判": {"处理": "不动"}},
    {"take": 3, "qc": {"需重录": True, "最长多出": 2, "最长少掉": 0, "字错率": 0.0731,
                       "复核念错": [{"类": "字词", "原稿": "字", "转写": "智"}, {"类": "字词", "原稿": "日", "转写": "号"},
                                {"类": "字词", "原稿": "打", "转写": "导"}]},
     "音高": {"偏差半音": 2.55, "超出": True}, "音色": {"判定": "通过", "相似度": 0.82}, "语速判": {"处理": "不动"}},
]

# 12-10 播客块 7（选用第 1 条，共 3 条；第 3 条音高 +1.7 超线）
B1210_7 = [
    {"take": 1, "qc": {"需重录": True, "最长多出": 0, "最长少掉": 1, "字错率": 0.0475,
                       "数字单位": [{"原稿": "1.41亿元", "转写": "1.41元", "说明": "少字：亿"}],
                       "数字不符": [{"原稿": "2026", "转写": "2020"}],
                       "复核念错": [{"类": "数字", "原稿": "2026", "转写": "2020"}, {"类": "字词", "原稿": "滴", "转写": "粒"}]},
     "音高": {"偏差半音": -0.15, "超出": False}, "音色": {"判定": "通过", "相似度": 0.848}, "语速判": {"处理": "不动"}},
    {"take": 2, "qc": {"需重录": True, "最长多出": 0, "最长少掉": 0, "字错率": 0.0447,
                       "数字不符": [{"原稿": "2026", "转写": "2020"}],
                       "复核念错": [{"类": "数字", "原稿": "2026", "转写": "2020"}]},
     "音高": {"偏差半音": -0.48, "超出": False}, "音色": {"判定": "通过", "相似度": 0.84}, "语速判": {"处理": "不动"}},
    {"take": 3, "qc": {"需重录": True, "最长多出": 0, "最长少掉": 0, "字错率": 0.0419,
                       "数字单位": [{"原稿": "1.41亿元", "转写": "1.41元元", "说明": "少字：亿"}],
                       "数字不符": [{"原稿": "2026", "转写": "2024"}],
                       "复核念错": [{"类": "数字", "原稿": "2026", "转写": "2024"}]},
     "音高": {"偏差半音": 1.7, "超出": True}, "音色": {"判定": "通过", "相似度": 0.832}, "语速判": {"处理": "不动"}},
]


class _Env:
    def __init__(self, value):
        self.value, self.old = value, None

    def __enter__(self):
        self.old = os.environ.get(tts.PICK_FACTS_ENV)
        if self.value is None:
            os.environ.pop(tts.PICK_FACTS_ENV, None)
        else:
            os.environ[tts.PICK_FACTS_ENV] = self.value

    def __exit__(self, *a):
        if self.old is None:
            os.environ.pop(tts.PICK_FACTS_ENV, None)
        else:
            os.environ[tts.PICK_FACTS_ENV] = self.old


def _pick(takes, env, **kw):
    with _Env(env):
        return tts.pick_take(copy.deepcopy(takes), **kw)["take"]


class FactIssues(unittest.TestCase):
    def test_counts_dedupe_number_rows(self):
        """复核念错里"类"是数字的那处同时在数字不符里，只算一次。"""
        self.assertEqual([tts.fact_issues(t["qc"]) for t in B1209_8], [5, 4, 3])
        self.assertEqual([tts.fact_issues(t["qc"]) for t in B1210_7], [3, 1, 2])

    def test_empty(self):
        self.assertEqual(tts.fact_issues({}), 0)
        self.assertEqual(tts.fact_issues(None), 0)
        self.assertEqual(tts.fact_issues({"需重录": False, "最长多出": 0, "最长少掉": 0, "字错率": 0.01}), 0)


class RealBlocks(unittest.TestCase):
    def test_1209_block8(self):
        """开着选第 2 条（没有"16→36"）；不选事实错更少、但音高超线的第 3 条（选了会触发为音高再录）。关着和原来一样选第 1 条。"""
        self.assertEqual(_pick(B1209_8, None), 2)
        self.assertEqual(_pick(B1209_8, "on"), 2)
        self.assertEqual(_pick(B1209_8, "off"), 1)

    def test_1210_block7(self):
        """开着选第 2 条（没丢"亿"、没有"滴→粒"）；关着和原来一样选第 1 条（qc.json 里记的就是第 1 条）。"""
        self.assertEqual(_pick(B1210_7, None), 2)
        self.assertEqual(_pick(B1210_7, "off"), 1)
        self.assertEqual(_pick(B1210_7, "关"), 1)


class Order(unittest.TestCase):
    @staticmethod
    def take(n, facts=0, dev=0.0, over=False, rate=None, timbre="通过", need=True, units=0):
        q = {"需重录": need, "最长多出": 0, "最长少掉": 0, "字错率": 0.05}
        if facts:
            q["数字不符"] = [{"原稿": "16", "转写": "36"}] * facts
        if units:
            q["数字单位"] = [{"原稿": "1亿元", "转写": "1元", "说明": "少字：亿"}] * units
        t = {"take": n, "qc": q, "音高": {"偏差半音": dev, "超出": over}, "音色": {"判定": timbre, "相似度": 0.8}}
        if rate:
            t["语速判"] = {"处理": rate}
        return t

    def test_need_retake_still_first(self):
        """不需要重录的那条照旧排第一，哪怕它事实错多。"""
        ts = [self.take(1, facts=0, need=True), self.take(2, facts=2, need=False)]
        self.assertEqual(_pick(ts, None), 2)

    def test_timbre_still_before_facts(self):
        ts = [self.take(1, facts=0, timbre="重录"), self.take(2, facts=2)]
        self.assertEqual(_pick(ts, None), 2)

    def test_rate_retake_still_before_facts(self):
        ts = [self.take(1, facts=0, rate="重录"), self.take(2, facts=1, rate="不动")]
        self.assertEqual(_pick(ts, None), 2)

    def test_over_pitch_before_facts_without_rate(self):
        """没量语速时也先看音高超没超线，再比事实错：不会挑出一条超线的，引出为音高再录。"""
        ts = [self.take(1, facts=0, dev=2.0, over=True), self.take(2, facts=1, dev=0.3)]
        self.assertEqual(_pick(ts, None), 2)

    def test_facts_before_pitch_distance(self):
        ts = [self.take(1, units=1, dev=0.1), self.take(2, dev=1.2)]
        self.assertEqual(_pick(ts, None), 2)
        self.assertEqual(_pick(ts, "off"), 1)

    def test_tie_falls_back_to_pitch(self):
        ts = [self.take(1, facts=1, dev=1.0), self.take(2, facts=1, dev=0.2)]
        self.assertEqual(_pick(ts, None), 2)

    def test_no_qc_unchanged(self):
        """不对稿（qc=False）时这一位不起作用。"""
        ts = [self.take(1, facts=3, dev=0.1), self.take(2, dev=1.0)]
        self.assertEqual(_pick(ts, None, qc=False), 1)

    def test_extra_still_before_facts(self):
        """dialog_tts 的 MiMo 跑偏（extra）照旧排在事实错前面。"""
        ts = [self.take(1, facts=0), self.take(2, facts=2)]
        with _Env(None):
            got = tts.pick_take(copy.deepcopy(ts), extra=lambda x: x["take"] == 1)["take"]
        self.assertEqual(got, 2)


if __name__ == "__main__":
    unittest.main()
