#!/usr/bin/env python3
"""对稿"同音数字、分数写法"（pipeline/tts_qc.py 的 _align_same、_fraction_as_written，2026-12-26 加；环境变量 FD_QC_SAMESOUND）的测试。

为什么有它：12-22 播客、视频"平头哥真武"，Whisper 和两个新模型都写"真五"，武、五不带声调一样，却判了复核念错；
12-20"四分之一"，Whisper 写"1⁴"或"1分4分"，两个新模型都听成"4分之1"，照旧判念错。都白录。
这里也查真错照旧拦：数字错、丢单位、人名声调、旁边还少字的、"一千零九→109"。

用法（在项目根运行）：
    ~/.venvs/frontier-daily/bin/python -m unittest pipeline/test_tts_qc_samesound.py
"""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
PIPE = Path(__file__).resolve().parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))
import test_tts_qc_asr2 as A  # noqa: E402
import tts_qc as Q  # noqa: E402
from test_tts_qc_numbers import Env  # noqa: E402

QUIET = dict(log=lambda *_: None)
WU = ("它在华为昇腾、平头哥真武等国产芯片上做了优化。", "它在华为升腾平头哥真五等国产芯片上做了优化")
QUARTER = "第三方评测里它只低 1 分，单任务成本约为四分之一；系统卡也写着。"


def sus(ref, hyp, **kw):
    return [(x["原稿"], x["转写"]) for x in Q.suspects(Q.qc_tokens(ref), Q.qc_tokens(hyp), **kw)]


class SameSound(unittest.TestCase):
    def test_hanzi_as_digit(self):
        self.assertEqual(sus(*WU), [])
        self.assertEqual(sus("平头哥真武等芯片", "平头哥真5等芯片"), [])
        self.assertEqual(sus("产量还在上升", "产2还在上升"), [])
        self.assertEqual(sus("平头哥真武等芯片", "平头哥真6等芯片"), [("武", "6")])     # 不同音照挑
        self.assertEqual(sus("这是新芯片", "这4新芯片"), [("是", "4")])                 # 是、四不同音

    def test_five_shi_is_fifty(self):
        ref = "今年 6 月推出 Claude Fable 5 时，用户问前沿研究的问题。"
        bad = lambda r, h: [x["原稿"] for x in Q.number_mismatches(r, h)]      # noqa: E731
        self.assertEqual(bad(ref, "今年6月推出Cloud Fable 50,用户问前沿研究的问题。"), [])
        self.assertEqual(bad(ref, "今年6月推出Cloud Fable 50时,用户问前沿研究的问题。"), ["5"])
        self.assertEqual(bad(ref, "今年6月推出Cloud Fable 60,用户问前沿研究的问题。"), ["5"])
        self.assertEqual(bad("融资 5 亿美元。", "融资50亿美元。"), ["5亿美元"])

    def test_off_is_old(self):
        with Env(FD_QC_SAMESOUND="off"):
            self.assertEqual(sus(*WU), [("武", "5")])
            self.assertFalse(Q.number_mismatches(QUARTER, QUARTER.replace("四分之一", "1⁴"))[0]["同音写法"])

    def test_neighbour_also_wrong(self):
        """12-23 播客块 5：三个模型都写"五种细胞"，"数"没了，照旧整处挑出来。"""
        self.assertEqual(sus("可能变成无数种细胞", "可能变成五种细胞"), [("无数", "5")])
        self.assertEqual(sus("平头哥真武等芯片", "平头哥真500等芯片"), [("武", "500")])
        self.assertEqual(sus("平头哥真武等芯片", "平头哥真5.3等芯片"), [("武", "5.3")])
        self.assertEqual(sus("平头哥真武等芯片", "平头哥真5亿等芯片"), [("武", "5亿")])

    def test_names_keep_tone_rule(self):
        ref, hyp = "陈立武也签了名。", "陈立五也签了名"
        self.assertIn("陈立武", Q.load_tone_names())
        new = sus(ref, hyp)
        with Env(FD_QC_SAMESOUND="off"):
            self.assertEqual(new, sus(ref, hyp))
        self.assertEqual(new, [("武", "5")])

    def test_real_number_errors(self):
        with Env(FD_QC_NUMBERS="on", FD_QC_ASR2="off"):
            for ref, hyp in (("今天是十二月二十四日", "今天是2月24日"), ("得分是三点一分", "得分是31分"),
                             ("版本是 K3.1 Pro", "版本是K2.1 Pro"), ("有五家公司", "有六家公司"),
                             ("投了 1 亿美元", "投了1亿元"), ("约 1.2 万亿元", "约1.2万元"),
                             ("成本约为四分之一", "成本约为四分之三"), ("成本约为四分之一", "成本约为五分之一")):
                new = Q.check(ref, hyp)
                with Env(FD_QC_SAMESOUND="off"):
                    self.assertEqual(new, Q.check(ref, hyp))
        self.assertTrue(Q.number_mismatches("今天是十二月二十四日", "今天是2月24日"))
        self.assertTrue(Q.number_mismatches("得分是三点一分", "得分是31分"))
        self.assertTrue(Q.unit_losses("投了 1 亿美元", "投了1亿元"))
        self.assertTrue(sus("成本约为四分之一", "成本约为四分之三", numbers=False))

    def flag(self, ref, hyp):
        return [x["同音写法"] for x in Q.number_mismatches(ref, hyp)]

    def test_fraction_shapes(self):
        for w in ("1⁴", "1/4", "¼", "1分4分", "1分4"):
            self.assertEqual(self.flag(QUARTER, QUARTER.replace("四分之一", w)), [True], w)
        for w in ("14", "十四", "4/1", "3⁴", "1⁵", "1分40分", "11/4", "1/4.5"):      # "14"可能真是念成十四
            hyp = QUARTER.replace("四分之一", w)
            new = self.flag(QUARTER, hyp)
            with Env(FD_QC_SAMESOUND="off"):
                self.assertEqual(new, self.flag(QUARTER, hyp), w)                       # 和以前一样判
        self.assertEqual(set(self.flag("约为二十分之三左右", "约为3/20左右")), {True})
        # 别处有 1/4、这里写成 14：不算
        self.assertNotIn(True, self.flag("前者是四分之一，后来的单任务成本约为四分之一", "前者是1/4后来的单任务成本约为14")[1:])


class Confirm(A.Confirm):
    """借 test_tts_qc_asr2 的假听写进程；它自己的用例在新规矩开着时也照跑一遍。"""

    def go(self, ref, hyp, sv, pf):
        r, _, times = self.run_one(ref, hyp)
        for p in Path(self.tmp.name).glob("cache/*.json"):
            p.unlink()                         # 同一段换一套答案，不读上一次的缓存
        Q._ASR2_ONE.close()                    # 假进程只在起来时读一次答案表，换答案要重起
        Q._ASR2_ONE = Q._ASR2()
        self.answers({str(k): {"SenseVoice": sv, "Paraformer": pf} for k in range(30)})
        Q.confirm([(r, ref, self.audio, times)], **QUIET)
        return r

    def test_fraction_needs_both_models(self):
        hyp = QUARTER.replace("四分之一", "1⁴")
        good, bad = "里它只低1分单任务成本约为四分之一系统卡也写着", "里它只低1分单任务成本约为四分之三系统卡也写着"
        r = self.go(QUARTER, hyp, good, good)
        self.assertFalse(r["需重录"], r["原因"])
        self.assertNotIn("数字不符", r)
        self.assertTrue(self.go(QUARTER, hyp, good, bad)["需重录"])
        self.assertTrue(self.go(QUARTER, hyp, good, good.replace("四分之一", "十四"))["需重录"])

    def test_plain_14_still_retaken(self):
        good = "里它只低1分单任务成本约为四分之一系统卡也写着"
        self.assertTrue(self.go(QUARTER, QUARTER.replace("四分之一", "14"), good, good)["需重录"])

    def test_model_writes_digit(self):
        """Whisper 写了别的字（"真鹿"），新模型写同音数字"真五"：算听成原稿。"""
        ref, hyp = WU[0], WU[1].replace("五", "鹿")
        text = "平头哥真五等国产芯片上做了优化"
        self.assertEqual(self.go(ref, hyp, text, text)["复核"][0]["判"], "转写听错")
        with Env(FD_QC_SAMESOUND="off"):
            self.assertEqual(self.go(ref, hyp, text, text)["复核"][0]["判"], "念错")
        bad = text.replace("五", "六")
        self.assertEqual(self.go(ref, hyp, text, bad)["复核"][0]["判"], "念错")

    def test_name_digit_from_models_still_misread(self):
        """名字里的字：Whisper 写"陈立鹿"，新模型写"陈立五"，和以前一样判念错（人名不用同音数字这一条）。"""
        ref, text = "公司说陈立武也签了名。", "公司说陈立五也签了名"
        for v in ("on", "off"):
            with Env(FD_QC_SAMESOUND=v):
                self.assertEqual(self.go(ref, "公司说陈立鹿也签了名", text, text)["复核"][0]["判"], "念错", v)


if __name__ == "__main__":
    unittest.main()
