#!/usr/bin/env python3
"""量级存疑（pipeline/tts_qc.py 的 magnitude_diffs，2026-12-12 加；环境变量 FD_QC_MAGNITUDE，没写按开）的测试。

为什么：原稿"亿元"前面没有数字时，量级字多出、少掉，"数字单位""数字整数比对"都查不到——
12-11 播客 8:28"近亿元"转写成"近千亿元"（差一千倍，三次转写都是），12-10 播客 9:43"超亿元"转写成"超一元"。
现在只标记成"量级存疑"、交给第二个听写模型复核（按字比），不进"原因"、不重录、不多花钱；两个新模型都听成原稿的不写
"请你耳听"，其余写"量级存疑（请你耳听）"。这里查：
  · 上面两处查得出；"约 2 万 4 千篇"转写成"24000"（12-07，值一样）不报；"1.41亿元"丢"亿"归数字单位，不重复报；
  · 开着时"需重录""原因"和关着一样；关着时结果和以前逐项一样；
  · 复核：两个新模型听成原稿 → 不写请你耳听；听成"近千亿元" → 写请你耳听，但仍不重录、不进复核念错（假的听写进程）。

用法（在项目根运行）：
    ~/.venvs/frontier-daily/bin/python -m unittest pipeline/test_tts_qc_magnitude.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
PIPE = Path(__file__).resolve().parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))
import tts_qc as Q  # noqa: E402
from test_tts_qc_numbers import Env  # noqa: E402
from test_tts_qc_asr2 import FAKE, even_times  # noqa: E402

# 12-11 播客 8:28（原稿、转写只取这一句；12-11 成品没取回本机，转写按审片记的"近千亿元"写）
REF_1211 = "这家公司去年营收近亿元，今年还在亏损。"
HYP_1211 = "这家公司去年营收近千亿元今年还在亏损"
# 12-10 播客块 8 第 1 条（qc.json 原样摘一句）
REF_1210 = "自己出任 CEO，已经完成超亿元的天使轮，禾赛科技领投，地平线等跟投。"
HYP_1210 = "自己出任CEO已经完成超一元的天使轮核赛科技领头地平线等跟头"
# 12-07 视频、播客多处（值一样，不该报）
REF_1207 = "一年发了约 2 万 4 千篇论文。"
HYP_1207 = "一年发了约24000篇论文"


def mags(ref, hyp):
    return [(x["原稿"], x["转写"]) for x in Q.magnitude_diffs(ref, hyp)]


class Find(unittest.TestCase):
    def test_known_cases(self):
        self.assertEqual(mags(REF_1211, HYP_1211), [("近亿元", "近千亿元")])
        self.assertEqual(mags(REF_1210, HYP_1210), [("超亿元", "超1元")])
        self.assertEqual(mags("近亿元", "近亿亿元"), [("近亿元", "近亿亿元")])          # 12-11 第 1 条
        self.assertEqual(mags("价格降到一美元", "价格降到1亿美元"), [("到1美", "到1亿美")])  # 原稿没有量级、转写多出来

    def test_not_reported(self):
        self.assertEqual(mags(REF_1207, HYP_1207), [])                                  # 2万4千＝24000
        self.assertEqual(mags("约两万四千篇", "约24000篇"), [])
        self.assertEqual(mags("斥资约一点四一亿元", "斥资约1.41元"), [])                  # 归数字单位
        self.assertEqual(mags("六千亿元", "6000亿元"), [])
        self.assertEqual(mags("规模达千亿", "规模达1000亿"), [])                         # 值一样
        self.assertEqual(mags("年收入近亿元", "年收入近一亿元"), [])
        self.assertEqual(mags("千问四", "千万四"), [])                                  # 字词差别归第二个听写模型的"字词"
        self.assertEqual(mags("百度和万科", "白度和万科"), [])
        self.assertEqual(mags("三亿美元", "五亿美元"), [])                               # 数字本身不同归数字不符

    def test_value(self):
        self.assertEqual(Q._mag_value(list("2万4千")), 24000)
        self.assertEqual(Q._mag_value(list("千亿")), 1e11)
        self.assertEqual(Q._mag_value(["亿"]), 1e8)
        self.assertEqual(Q._mag_value(["1", ".", "4", "1", "亿"]), 1.41e8)
        self.assertEqual(Q._mag_value(list("1万亿")), 1e12)
        self.assertEqual(Q._mag_value(list("3亿5000万")), 3.5e8)
        self.assertIsNone(Q._mag_value(["元"]))


class Check(unittest.TestCase):
    def test_flag_only_no_retake(self):
        for nums in ("on", "off"):
            with Env(FD_QC_MAGNITUDE="off", FD_QC_NUMBERS=nums, FD_QC_ASR2="off"):
                old = Q.check(REF_1211, HYP_1211)
            with Env(FD_QC_MAGNITUDE=None, FD_QC_NUMBERS=nums, FD_QC_ASR2="off"):
                new = Q.check(REF_1211, HYP_1211)
            self.assertNotIn("量级存疑", old)
            self.assertEqual(new.pop("量级存疑"), [{"原稿": "近亿元", "转写": "近千亿元", "起": 9, "止": 10,
                                                "转写起": 9, "转写止": 11}])
            self.assertEqual(new, old)                                     # 别的（需重录、原因）一样
            self.assertFalse(Q.misread(new))
        self.assertEqual(Q.listen_fields({"量级存疑": [{"原稿": "近亿元", "转写": "近千亿元", "起": 9, "止": 10,
                                                      "转写起": 9, "转写止": 11}]}),
                         {"量级存疑（请你耳听）": [{"原稿": "近亿元", "转写": "近千亿元"}]})

    def test_off_and_nothing_identical(self):
        with Env(FD_QC_MAGNITUDE="off", FD_QC_NUMBERS="on", FD_QC_ASR2="on"):
            a = Q.check(REF_1207, HYP_1207)
        with Env(FD_QC_MAGNITUDE=None, FD_QC_NUMBERS="on", FD_QC_ASR2="on"):
            b = Q.check(REF_1207, HYP_1207)
        self.assertEqual(a, b)

    def test_todo_only_with_asr2(self):
        with Env(FD_QC_MAGNITUDE=None, FD_QC_NUMBERS="on", FD_QC_ASR2="off"):
            self.assertNotIn("待复核", Q.check(REF_1210, HYP_1210))
        with Env(FD_QC_MAGNITUDE=None, FD_QC_NUMBERS="on", FD_QC_ASR2="on"):
            r = Q.check(REF_1210, HYP_1210)
        self.assertIn(("量级", "超亿元"), [(x["类"], x["原稿"]) for x in r["待复核"]])

    def test_switch(self):
        with Env(FD_QC_MAGNITUDE=None):
            self.assertTrue(Q.magnitude_switch()[0])
        with Env(FD_QC_MAGNITUDE="off"):
            self.assertFalse(Q.magnitude_switch()[0])


class Confirm(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        for sub in ("SenseVoiceSmall", "paraformer-zh"):
            (d / "models" / sub).mkdir(parents=True)
            (d / "models" / sub / "model.pt").write_text("假的")
        (d / "fake.py").write_text(FAKE, encoding="utf-8")
        (d / "audio.wav").write_bytes(b"RIFF")
        self.audio, self.table, self.log = d / "audio.wav", d / "table.json", d / "heard.log"
        self.worker0 = Q.ASR2_WORKER
        Q.ASR2_WORKER = d / "fake.py"
        Q._ASR2_ONE.close()
        Q._ASR2_ONE = Q._ASR2()
        self.env = Env(FD_QC_MAGNITUDE=None, FD_QC_NUMBERS="on", FD_QC_ASR2="on", FD_ASR2_PYTHON=sys.executable,
                       FD_ASR2_MODELS=str(d / "models"), FD_ASR2_CACHE=str(d / "cache"),
                       FAKE_ASR2=str(self.table), FAKE_ASR2_LOG=str(self.log))
        self.env.__enter__()

    def tearDown(self):
        Q._ASR2_ONE.close()
        Q._ASR2_ONE = Q._ASR2()
        Q.ASR2_WORKER = self.worker0
        self.env.__exit__()
        self.tmp.cleanup()

    def run_one(self, heard):
        r = Q.check(REF_1211, HYP_1211)
        self.assertEqual([x["类"] for x in r["待复核"]], ["量级"])
        times = even_times(HYP_1211, 10.0)
        start = str(int(Q._clip_window(r["待复核"][0], times, len(times))[0]))
        self.table.write_text(json.dumps({start: {"SenseVoice": heard, "Paraformer": heard}}, ensure_ascii=False),
                              encoding="utf-8")
        Q.confirm([(r, REF_1211, self.audio, times)], log=lambda *_: None)
        return r

    def test_models_heard_original(self):
        r = self.run_one("这家公司去年营收近亿元今年还在亏损")
        self.assertEqual(r["量级存疑"][0]["判"], "转写听错")
        self.assertEqual(Q.listen_fields(r), {})
        self.assertFalse(r["需重录"])
        self.assertNotIn("复核", r)
        self.assertNotIn("复核念错", r)

    def test_models_also_heard_thousand(self):
        r = self.run_one("这家公司去年营收近千亿元今年还在亏损")
        self.assertEqual(r["量级存疑"][0]["判"], "念错")
        self.assertFalse(r["需重录"])                    # 只标记，不重录
        self.assertEqual(r["原因"], [])
        self.assertNotIn("复核念错", r)
        self.assertFalse(Q.misread(r))
        got = Q.listen_fields(r)
        self.assertEqual(list(got), ["量级存疑（请你耳听）"])
        self.assertEqual((got["量级存疑（请你耳听）"][0]["原稿"], got["量级存疑（请你耳听）"][0]["SenseVoice"]),
                         ("近亿元", "千亿"))

    def test_pick_counts_confirmed_only(self):
        """挑条（tts.fact_issues、pick_take，12-26 接上）：复核判念错的量级算一处事实错，哪怕那条音高近一点也不选它；
        判转写听错、没复核的不算；FD_QC_PICK_FACTS=off 或 FD_QC_MAGNITUDE=off 时和接上以前一样按音高挑。"""
        import tts
        bad = self.run_one("这家公司去年营收近千亿元今年还在亏损")
        misheard = self.run_one_again("这家公司去年营收近亿元今年还在亏损")
        with Env(FD_QC_ASR2="off"):
            unchecked = Q.check(REF_1211, HYP_1211)
        good = Q.check(REF_1211, REF_1211)
        self.assertEqual([tts.fact_issues(x) for x in (bad, misheard, unchecked, good)], [1, 0, 0, 0])

        def pick(first):
            return tts.pick_take([{"take": n, "qc": q, "音高": {"偏差半音": d, "超出": False}} for n, q, d in
                                  ((1, first, 0.1), (2, good, 1.2))])["take"]
        with Env(FD_QC_PICK_FACTS=None):
            self.assertEqual([pick(x) for x in (bad, misheard, unchecked)], [2, 1, 1])
        with Env(FD_QC_PICK_FACTS="off"):
            self.assertEqual(pick(bad), 1)
        with Env(FD_QC_PICK_FACTS=None, FD_QC_MAGNITUDE="off"):
            self.assertEqual(pick(Q.check(REF_1211, HYP_1211)), 1)

    def run_one_again(self, heard):
        """换一份音频再听一遍（同一份音频、同一段时间会读缓存、假进程也只读一次对照表）。"""
        Q._ASR2_ONE.close()
        Q._ASR2_ONE = Q._ASR2()
        self.audio = self.audio.with_name("audio2.wav")
        self.audio.write_bytes(b"RIFF2")
        return self.run_one(heard)

    def test_yi_vs_one_by_character(self):
        """12-10"超亿元"：亿和一拼音一样，按字比才分得出。"""
        r = Q.check(REF_1210, HYP_1210)
        x = next(t for t in r["待复核"] if t["类"] == "量级")
        times = even_times(HYP_1210, 12.0)
        start = str(int(Q._clip_window(x, times, len(times))[0]))
        self.table.write_text(json.dumps({start: {"SenseVoice": "已经完成超一元的天使轮", "Paraformer": "已经完成超亿元的天使轮"}},
                                         ensure_ascii=False), encoding="utf-8")
        Q.confirm([(r, REF_1210, self.audio, times)], log=lambda *_: None)
        row = r["量级存疑"][0]
        self.assertEqual(row["判"], "念错")             # 至少一个新模型也听成"一"
        self.assertNotIn("超亿元", [x["原稿"] for x in r.get("复核") or []])


if __name__ == "__main__":
    unittest.main()
