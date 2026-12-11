#!/usr/bin/env python3
"""对稿前去掉转写幻觉句（pipeline/tts_qc.py 的 strip_noise，2026-12-12 加；环境变量 FD_QC_NOISE，没写按开）的测试。

为什么：Whisper 在段尾、片尾常凭空冒出几句固定的话——"请不吝点赞 订阅 转发 打赏支持明镜与点点栏目""优优独播剧场——
YoYo Television Series Exclusive""明镜需要您的支持"，12-06、12-09、12-10、12-11 四期都有。12-09 播客块 7 第 2 条
落进了正文，判成"多念：一处多出 20 个字"、要重录。这里查：
  · 12-09 块 7 第 2 条的真实转写：去掉以后不再判多念；关掉开关和以前一样；
  · 只去整句（标点、空格、大小写、繁简不算），半句不去，原稿里有这句话的不去；
  · 开着、转写里没有这几句时，结果和关着逐项一样；
  · 复核截音频按 Whisper 分段对时间：去掉的那段不算字数，截的还是原来那几秒（假的听写进程，不载模型）。

用法（在项目根运行）：
    ~/.venvs/frontier-daily/bin/python -m unittest pipeline/test_tts_qc_noise.py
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
from test_tts_qc_asr2 import FAKE  # noqa: E402

# 12-09 播客块 7：原稿、第 2 条 Whisper 转写（qc.json 原样）
REF_1209_7 = ("追赶也有自己的规矩。蒸馏，就是用更强模型的输出去训练较弱的模型，能比较快地做出不错的模型。创始人张一鸣此前表示，"
              "字节不会把蒸馏当成捷径，即便这意味着眼下落后于国内对手。\n据媒体报道，张一鸣十一月在面向 AI 团队的全员会上还说，"
              "字节有能力和 OpenAI、Anthropic 竞争，但真正追平前沿技术，最早也要到二〇二九年或二〇三〇年。\n凤凰网科技的判断是，"
              "最值得关注的不是 CEO 亲自挂帅，而是字节在弱化各事业部自建技术团队的做法，把研发资源集中到公司层面；不过字节仍保留了"
              "各业务线相对独立运营的机制，并没有简单地取消所有事业部。\n集中以后，不同业务的需求谁来定先后、研发成本怎么分摊，"
              "凤凰网科技自己也提了这些问题，眼下还没有答案。")
HYP_1209_7_TAKE2 = ("追赶也有自己的规矩蒸馏就是用更强模型的输出去训练较弱的模型能比较快地做出不错的模型创始人张一鸣此前表示字节不会把"
                    "蒸馏当成捷径即便这意味着眼下落后于国内对手据媒体报道张一鸣11月在面向AI团队的全员会上还说字节有能力和OpenAI "
                    "Anthropic竞争但珍重追凭前沿技术最早也要到2029年或2030年凤凰网科技的判断是最值得关注的不是CEO亲自挂帅而是自解"
                    "在弱化各事业部自建技术团队的做法把研发资源集中到公司层面不过自解仍保留了各业务线相对独立运营的机制并没有简单的"
                    "取消所有事业部集中以后不同业务的需求谁来定先后研发成本怎么分摊凤凰网科技自己也提了这些问题眼下还没有答案"
                    "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目")
OFF = dict(FD_QC_NOISE="off", FD_QC_NUMBERS="off", FD_QC_ASR2="off")
ON = dict(FD_QC_NOISE=None, FD_QC_NUMBERS="off", FD_QC_ASR2="off")


class Real1209(unittest.TestCase):
    def test_off_same_as_before(self):
        with Env(**OFF):
            r = Q.check(REF_1209_7, HYP_1209_7_TAKE2)
        self.assertTrue(r["需重录"])
        self.assertEqual(r["原因"], ["多念：一处多出 20 个字/词"])
        self.assertEqual(r["最长多出"], 20)
        self.assertNotIn("去掉幻觉句", r)
        self.assertEqual(r["转写"], HYP_1209_7_TAKE2)

    def test_on_strips_and_passes(self):
        with Env(**ON):
            r = Q.check(REF_1209_7, HYP_1209_7_TAKE2)
        self.assertEqual(r["去掉幻觉句"], ["请不吝点赞 订阅 转发 打赏支持明镜与点点栏目"])
        self.assertNotIn("多念：一处多出 20 个字/词", r["原因"])
        self.assertFalse(r["需重录"])
        self.assertLess(r["最长多出"], Q.RUN_LIMIT)
        self.assertTrue(r["转写"].endswith("眼下还没有答案"))

    def test_also_with_numbers_and_asr2_on(self):
        with Env(FD_QC_NOISE=None, FD_QC_NUMBERS="on", FD_QC_ASR2="on"):
            r = Q.check(REF_1209_7, HYP_1209_7_TAKE2)
        self.assertFalse(r["需重录"])
        self.assertIn("去掉幻觉句", r)


class Strip(unittest.TestCase):
    def s(self, hyp, ref=""):
        return Q.strip_noise(hyp, ref)

    def test_whole_sentences(self):
        self.assertEqual(self.s("眼下还没有答案。优优独播剧场——YoYo Television Series Exclusive"),
                         ("眼下还没有答案。", ["优优独播剧场——YoYo Television Series Exclusive"]))
        self.assertEqual(self.s("答案 yoyo television series exclusive"), ("答案 ", ["yoyo television series exclusive"]))
        self.assertEqual(self.s("答案明镜需要您的支持 欢迎订阅明镜"), ("答案", ["明镜需要您的支持 欢迎订阅明镜"]))
        self.assertEqual(self.s("答案。明镜需要您的支持。"), ("答案。。", ["明镜需要您的支持"]))
        self.assertEqual(self.s("答案请不吝点赞订阅转发打赏支持明镜与点点栏目"), ("答案", ["请不吝点赞订阅转发打赏支持明镜与点点栏目"]))

    def test_traditional_and_punct(self):
        txt = "答案請不吝點贊、訂閱、轉發、打賞支持明鏡與點點欄目"
        self.assertEqual(self.s(txt), ("答案", ["請不吝點贊、訂閱、轉發、打賞支持明鏡與點點欄目"]))

    def test_twice(self):
        out, rm = self.s("明镜需要您的支持一段话明镜需要您的支持")
        self.assertEqual((out, len(rm)), ("一段话", 2))

    def test_partial_not_removed(self):
        for t in ("请不吝点赞", "明镜与点点栏目", "明镜需要支持", "优优独播", "YoYo Television", "镜需要您的支持"):
            self.assertEqual(self.s("前面" + t + "后面"), ("前面" + t + "后面", []), t)

    def test_in_script_not_removed(self):
        ref = "有观众留言说：明镜需要您的支持。"
        self.assertEqual(self.s("有观众留言说明镜需要您的支持", ref), ("有观众留言说明镜需要您的支持", []))

    def test_on_without_noise_identical(self):
        """开着、转写里没有幻觉句：结果和关着逐项一样。"""
        ref, hyp = "今天是十一月十五日，营收三十亿美元。", "今天是11月15日营收30亿元"
        for nums in ("on", "off"):
            with Env(FD_QC_NOISE="off", FD_QC_NUMBERS=nums, FD_QC_ASR2="off"):
                a = Q.check(ref, hyp)
            with Env(FD_QC_NOISE=None, FD_QC_NUMBERS=nums, FD_QC_ASR2="off"):
                b = Q.check(ref, hyp)
            self.assertEqual(a, b)

    def test_switch(self):
        with Env(FD_QC_NOISE=None):
            self.assertTrue(Q.noise_switch()[0])
        with Env(FD_QC_NOISE="off"):
            self.assertFalse(Q.noise_switch()[0])
        with Env(FD_QC_NOISE="关"):
            self.assertFalse(Q.noise_switch()[0])


REF = "据路透社报道，公司说没有理由相信客户的数据受到损害，正在调查。"
BODY = "据路透社报道公司说没有理由相信客户的数据受到损失正在调查"
NOISE = "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目"


class Times(unittest.TestCase):
    def test_segments_strip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a_whisper.json"
            p.write_text(json.dumps({"text": BODY + NOISE, "segments": [
                {"start": 0.0, "end": 14.0, "text": BODY}, {"start": 14.0, "end": 20.0, "text": NOISE}]},
                ensure_ascii=False), encoding="utf-8")
            n = len(Q.qc_tokens(BODY))
            t = Q.whisper_times(p, n, strip=True)
            self.assertEqual(len(t), n)
            self.assertLessEqual(t[-1][1], 14.0)                       # 最后一个字落在正文那段里
            self.assertEqual(Q.whisper_times(p, n), Q.whisper_times(p, n, strip=False))   # 不给 strip 和以前一样
            self.assertGreater(Q.whisper_times(p, n)[-1][1], 14.0)     # 不去掉时按比例对过去，会落进幻觉句那段


class ConfirmAfterStrip(unittest.TestCase):
    """去掉幻觉句以后走复核：截的是"损失"附近那几秒，不因为字数对不上而截歪。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        for sub in ("SenseVoiceSmall", "paraformer-zh"):
            (d / "models" / sub).mkdir(parents=True)
            (d / "models" / sub / "model.pt").write_text("假的")
        (d / "fake.py").write_text(FAKE, encoding="utf-8")
        (d / "audio.wav").write_bytes(b"RIFF")
        self.audio, self.table, self.log = d / "audio.wav", d / "table.json", d / "heard.log"
        self.wjson = d / "audio_whisper.json"
        self.wjson.write_text(json.dumps({"text": BODY + NOISE, "segments": [
            {"start": 0.0, "end": 14.0, "text": BODY}, {"start": 14.0, "end": 20.0, "text": NOISE}]},
            ensure_ascii=False), encoding="utf-8")
        self.worker0 = Q.ASR2_WORKER
        Q.ASR2_WORKER = d / "fake.py"
        Q._ASR2_ONE.close()
        Q._ASR2_ONE = Q._ASR2()
        self.env = Env(FD_QC_NOISE=None, FD_QC_NUMBERS="on", FD_QC_ASR2="on", FD_ASR2_PYTHON=sys.executable,
                       FD_ASR2_MODELS=str(d / "models"), FD_ASR2_CACHE=str(d / "cache"),
                       FAKE_ASR2=str(self.table), FAKE_ASR2_LOG=str(self.log))
        self.env.__enter__()

    def tearDown(self):
        Q._ASR2_ONE.close()
        Q._ASR2_ONE = Q._ASR2()
        Q.ASR2_WORKER = self.worker0
        self.env.__exit__()
        self.tmp.cleanup()

    def test_clip_aims_at_body(self):
        r = Q.check(REF, BODY + NOISE)
        self.assertEqual(r["去掉幻觉句"], [NOISE])
        self.assertEqual([(x["类"], x["原稿"]) for x in r["待复核"]], [("字词", "害")])
        n = len(Q.qc_tokens(r["转写"]))
        body_times = [(14.0 * i / n, 14.0 * (i + 1) / n) for i in range(n)]
        start = str(int(Q._clip_window(r["待复核"][0], body_times, n)[0]))
        self.table.write_text(json.dumps({start: {"SenseVoice": "相信客户的数据受到损害正在调查",
                                                  "Paraformer": "相信客户的数据受到损害正在调查"}}, ensure_ascii=False),
                              encoding="utf-8")
        Q.confirm([(r, REF, self.audio, self.wjson)], log=lambda *_: None)
        self.assertEqual(self.log.read_text().split(), [start])
        self.assertEqual(r["复核"][0]["判"], "转写听错")
        self.assertFalse(r["需重录"])


if __name__ == "__main__":
    unittest.main()
