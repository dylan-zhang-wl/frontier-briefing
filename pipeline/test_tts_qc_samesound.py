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


GROK = ("模型 Grok 5 用的是 22 万块芯片，参数反而更少。", "模型Grok 无用的是22万块芯片参数反而更少")
YI = ("参数一共是 15.42 万亿，比上一代多。", "参数一共是15.42万1比上一代多")


class NumberHomophone(Confirm):
    """2027-01-02 维护（经验 10.4）：数字被写成同音字（5→无、万亿→万1），第二个听写模型也这么写，不算念错、不重录，只记一笔。
    三个模型里只要有一个听成别的数、听成不同音的字，照旧念错。"""

    def judge(self, pair, sv, pf):
        r = self.go(pair[0], pair[1], sv, pf)
        return r["需重录"], [x["判"] for x in r["复核"] if x["类"] == "数字"], r

    def test_five_as_wu(self):
        """01-01 视频"Grok 5"：Whisper、SenseVoice 写"无"，Paraformer 写 5，录到上限还报给用户听。"""
        good, wu = "模型grok 5用的是22万块芯片参数反而更少", "模型grok无用的是22万块芯片参数反而更少"
        for sv, pf in ((wu, good), (good, wu), (wu, wu)):
            again, how, r = self.judge(GROK, sv, pf)
            self.assertFalse(again, r["原因"])
            self.assertEqual(how, ["同音字"])
            self.assertNotIn("数字不符", r)
            self.assertNotIn("复核念错", r)
            f = Q.listen_fields(r)
            self.assertFalse([k for k in f if "请你耳听" in k])
            self.assertEqual(f["数字同音字（只提醒）"][0]["原稿"], "5")
        self.assertEqual(self.judge(GROK, good, good)[1], ["转写听错"])            # 两个都听成原稿：和以前一样

    def test_wan_yi(self):
        """01-01 热点二"15.42 万亿"写成"15.42万1"：连同"数字单位少字：亿"一起放过，不然照旧重录。"""
        good, yi = "参数一共是15.42万亿比上一代多", "参数一共是15.42万1比上一代多"
        self.assertTrue(Q.check(*YI)["数字单位"])
        for sv, pf in ((good, yi), (yi, yi), (good, good)):
            again, how, r = self.judge(YI, sv, pf)
            self.assertFalse(again, r["原因"])
            self.assertNotIn("数字单位", r)
        two = (YI[0] + "成本是 100 万亿。", YI[1] + "成本是100万")                  # 另一处真丢了"亿"：那一处照旧
        r = self.go(two[0], two[1], good + "成本是100万亿", good + "成本是100万亿")
        self.assertTrue(r["需重录"])
        self.assertEqual([x["原稿"] for x in r["数字单位"]], ["100万亿"])

    def test_other_number_still_wrong(self):
        good, wu = "模型grok 5用的是22万块芯片参数反而更少", "模型grok无用的是22万块芯片参数反而更少"
        for bad in ("6", "15", "50", "35", "5.3", "五十", "普", "谷", "苦"):         # 有一个听成别的数、不同音的字
            x = good.replace("5", bad)
            for sv, pf in ((wu, x), (x, good), (x, wu), (x, x)):
                again, how, r = self.judge(GROK, sv, pf)
                self.assertTrue(again, (bad, sv, pf))
                self.assertEqual(how, ["念错"], (bad, sv, pf))

    def test_whisper_other_number_still_wrong(self):
        """Whisper 自己写的不同音（groku、普、没写、别的数）：不管新模型怎么听，照旧（这一类这次只列出来，不放过）。"""
        good, wu = "模型grok 5用的是22万块芯片参数反而更少", "模型grok无用的是22万块芯片参数反而更少"
        for w in ("Groku用的", "Grok 普用的", "Grok 谷用的", "Grok 用的", "Grok 15用的", "Grok 50用的", "Grok 3用的"):
            pair = (GROK[0], GROK[1].replace("Grok 无用的", w))
            for sv, pf in ((wu, good), (wu, wu)):
                self.assertTrue(self.judge(pair, sv, pf)[0], (w, sv, pf))

    def test_known_real_errors(self):
        """01-01 真念错的几处、经验库里的老例子：一处都不能少抓。"""
        for ref, hyp in (("输入每百万词元 5.45 美元，输出更贵一些。", "输入每百万词元5.35美元输出更贵一些"),
                         ("这台机器大约 5000 美元，是去年的两倍。", "这台机器大约无3万元是去年的两倍"),
                         ("一共抽查了 1 亿元的订单，没有问题。", "一共抽查了11元的订单没有问题"),
                         ("今天一共有十四家公司报名参加。", "今天一共有四分之一家公司报名参加"),
                         ("公告一共有一千零九页，写得很细。", "公告一共有109页写得很细")):
            r = self.go(ref, hyp, hyp, hyp)
            self.assertTrue(r["需重录"], ref)
            self.assertTrue(r.get("数字不符"), ref)
        r = self.go("签下 34 亿美元的协议，为期三年。", "签下34亿元的协议为期三年", *["签下34亿美元的协议为期三年"] * 2)
        self.assertTrue(r["需重录"])
        self.assertTrue(r["数字单位"])

    def test_off_is_old_number(self):
        good, wu = "模型grok 5用的是22万块芯片参数反而更少", "模型grok无用的是22万块芯片参数反而更少"
        with Env(FD_QC_SAMESOUND="off"):
            self.assertEqual(self.judge(GROK, wu, good)[:2], (True, ["念错"]))
            again, how, r = self.judge(YI, *["参数一共是15.42万亿比上一代多"] * 2)
            self.assertEqual((again, how), (True, ["转写听错"]))                     # 以前：数字放过了，"少字：亿"还在，照旧重录
            self.assertTrue(r["数字单位"])


if __name__ == "__main__":
    unittest.main()
