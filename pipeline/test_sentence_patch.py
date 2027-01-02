#!/usr/bin/env python3
"""只重录念错的句子（pipeline/sentence_patch.py、tts._Taker.patch，2026-12-20 加）的测试。
假引擎：每句是一段 165 赫兹的谐波音，句间静音；"念了什么"另外记着，假转写照它回。不调 Gemini、不跑 Whisper、不花钱。
    $PY -m unittest pipeline/test_sentence_patch.py"""
import io
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

sys.dont_write_bytecode = True
PIPE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE))
import sentence_patch as SP  # noqa: E402
import tts  # noqa: E402
import tts_qc as Q  # noqa: E402

SR = SP.SR
TEXT = "早上好，今天先看三件事。这家公司花了五千五百元买芯片。第三件事和电影有关系。最后说说天气怎么样。"
WRONG = ("五千五百", "五千")
GATE = {"允许偏差半音": 1.5, "最多再录": 2, "有声不足秒不判": 1.2, "语速允许偏差": 0.10}


def tone(secs, hz=165.0, amp=0.12):
    t = np.arange(int(secs * SR)) / SR
    y = sum(np.sin(2 * np.pi * hz * k * t) / k for k in range(1, 6)) * amp
    n = int(0.02 * SR)
    y[:n] *= np.linspace(0, 1, n)
    y[-n:] *= np.linspace(1, 0, n)
    return y


def voice(text, hz=165.0, amp=0.12, gap=0.4, rate=5.0):
    """返回 (音频, [(句子, 起秒, 止秒)])。"""
    out, marks, at = [np.zeros(int(0.2 * SR))], [], 0.2
    for u in SP.split_units(text):
        d = max(0.6, len(Q.tokens(tts.spoken(u))) / rate)
        out += [tone(d, hz, amp), np.zeros(int(gap * SR))]
        marks.append((u, at, at + d))
        at += d + gap
    return np.concatenate(out), marks


def wav_bytes(x):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(np.round(np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return b.getvalue()


class Engine:
    """script(第几次调用, 文字) → dict(say=实际念的, hz=, amp=, gap=)；没给的照原稿念。"""

    def __init__(self, script=None):
        self.script, self.texts, self.said = script or (lambda n, t: {}), [], {}

    def synthesize(self, text, *a, **k):
        o = dict(self.script(len(self.texts), text))
        self.texts.append(text)
        say = o.pop("say", text)
        o["amp"] = o.get("amp", 0.12) * (1 + 0.003 * len(self.texts))       # 每次略有不同，免得拼出来和底条一模一样
        x, marks = voice(text, **o)
        b = wav_bytes(x)
        self.said[b] = (say, SP.split_units(say), marks)
        return b, {"engine": "gemini", "seconds_audio": round(len(x) / SR, 2), "seconds_wall": 0.0, "cost_usd": 0.001, "finish_reason": "STOP"}


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        for s in ("chunks", "whisper"):
            (Path(self.t.name) / s).mkdir()
        self.after = None                       # 接好的整块，转写时多出来的毛病
        ps = [mock.patch.object(tts, "CACHE", Path(self.t.name)), mock.patch.object(Q, "transcribe", self.transcribe),
              mock.patch.object(Q, "transcribe_words", self.words),
              mock.patch.object(Q, "transcribe_many", lambda items: {str(w): Q.transcribe(w, d) for w, d in items}),
              mock.patch.object(SP, "MIN_GROUP_S", 2.0),                  # 测试稿每句只有三秒左右；带邻句的规矩在 Parts.test_groups 里测
              mock.patch.dict(os.environ, {"FD_QC_NUMBERS": "on", "FD_QC_ASR2": "off", "FD_SENTENCE_PATCH": "on"})]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)

    def transcribe(self, raw, wdir=None):
        got = self.e.said.get(Path(raw).read_bytes())
        if got:
            return got[0]
        return self.after if self.after is not None else TEXT          # 拼出来的那一条

    def words(self, raw, wdir, prompt=""):
        _, says, marks = self.e.said[Path(raw).read_bytes()]
        out = []
        for u, (_, s, e) in zip(says, marks):
            tk = Q.tokens(tts.spoken(u))
            out += [{"w": c, "s": s + (e - s) * k / len(tk), "e": s + (e - s) * (k + 1) / len(tk)} for k, c in enumerate(tk)]
        return out

    def run_series(self, script=None, engine="gemini", budget=1.0, env=None, patching=True):
        self.e, self.log = Engine(script), []
        cfg = tts.VoiceConfig("gemini", voice="v", style="s") if engine == "gemini" else tts.VoiceConfig("mimo")
        tk = tts._Taker(tts.Ledger(budget), False, True, 1, self.log.append, GATE, patching=patching)
        tk.engine = self.e
        ref = {"音高Hz": 165.0}
        with mock.patch.dict(os.environ, env or {}):
            takes, best, info = tk.series(cfg, TEXT, 12.0, "块1", 1, tts._pitch_measure(ref, GATE))
        return takes, best, info


def bad_first(n, text):
    return {"say": text.replace(*WRONG)} if n == 0 else {}


class Series(Base):
    def test_only_the_wrong_sentence(self):
        takes, best, _ = self.run_series(bad_first)
        self.assertEqual(self.e.texts, [TEXT, "这家公司花了五千五百元买芯片。"])
        self.assertEqual((len(takes), best["take"]), (2, 2))
        self.assertFalse(best["qc"]["需重录"])
        rec = best["句子补录"]
        self.assertEqual((rec["底条"], rec["换了"][0]["句"], rec["换了"][0]["录了几次"]), (1, [2, 2], 1))
        self.assertIn("句子补录", tts._take_row(best))
        a, b = SP.read_wav(takes[0]["raw"]), SP.read_wav(best["raw"])
        s, e = (int(v * SR) for v in rec["换了"][0]["在第几秒"])
        n = int(0.05 * SR)
        np.testing.assert_array_equal(a[:s - n], b[:s - n])                     # 前面的句子一个样本没动
        tail = len(b) - e - n
        np.testing.assert_array_equal(a[-tail:], b[-tail:])                      # 后面的也没动

    def noisy(self, raw, wdir=None):
        return self.transcribe(raw, wdir) + "优优独播剧场——YoYo Television Series Exclusive"

    def test_noise_does_not_hide_the_wrong_sentence(self):
        """和"去掉转写幻觉句"（FD_QC_NOISE）合在一起：片尾冒出来的幻觉句不挡补句子，也不会被当成念错的句子。"""
        with mock.patch.object(Q, "transcribe", self.noisy):
            _, best, _ = self.run_series(bad_first)
            self.assertEqual(self.e.texts, [TEXT, "这家公司花了五千五百元买芯片。"])
            self.assertEqual(best["句子补录"]["换了"][0]["句"], [2, 2])
            self.assertTrue(best["qc"]["去掉幻觉句"])

    def test_noise_alone_no_retake(self):
        with mock.patch.object(Q, "transcribe", self.noisy):
            self.run_series()
        self.assertEqual(self.e.texts, [TEXT])

    def test_patched_take_wins_with_pick_facts(self):
        """和"挑条先比事实错"（FD_QC_PICK_FACTS）合在一起：开着关着都选补好的那一条。"""
        takes, best, _ = self.run_series(bad_first)
        for v in ("on", "off"):
            with mock.patch.dict(os.environ, {"FD_QC_PICK_FACTS": v}):
                self.assertIs(tts.pick_take(takes), best)
        self.assertEqual([tts.fact_issues(x["qc"]) for x in takes], [1, 0])

    def test_off_is_whole_retake(self):
        for env in ({"FD_SENTENCE_PATCH": "off"},):
            takes, best, _ = self.run_series(bad_first, env=env)
            self.assertEqual(self.e.texts, [TEXT, TEXT])
            self.assertNotIn("句子补录", best)
        with mock.patch.dict(os.environ), tempfile.TemporaryDirectory() as t:     # 开关没写按关
            os.environ.pop("FD_SENTENCE_PATCH")
            (Path(t) / "s.json").write_text("{}", encoding="utf-8")
            with mock.patch.object(Q, "SWITCH_FILE", Path(t) / "s.json"):
                self.assertFalse(SP.switch()[0])

    def test_only_podcast_asks_for_it(self):
        """视频旁白、整段合成不传 patching：开关开着也照旧整块重录。命令行（单人播客）才传。"""
        self.run_series(bad_first, patching=False)
        self.assertEqual(self.e.texts, [TEXT, TEXT])
        src = (PIPE / "tts.py").read_text(encoding="utf-8")
        self.assertEqual(src.count("patching=True)"), 1)
        self.assertNotIn("patching", (PIPE.parent / "site/tools/video3_build.py").read_text(encoding="utf-8"))

    def test_one_round_per_block(self):
        """怎么录都念错的那一句：补一轮（3 次）就算了，后面照旧整块重录，不每录一条又补一轮。"""
        self.run_series(lambda n, t: {"say": t.replace(*WRONG)})
        self.assertEqual(sum(len(t) < 30 for t in self.e.texts), SP.TRIES)

    def test_mimo_too(self):
        """12-28 起 MiMo 备用也只补念错的句子（原来整块重录）。"""
        with mock.patch.object(tts._Taker, "total", 1), mock.patch.object(tts, "MIMO_STEP_S", 1e9), \
                mock.patch.object(tts._Taker, "prefetch", lambda self, jobs: None):
            self.run_series(bad_first, engine="mimo")
        self.assertEqual(self.e.texts, [TEXT, "这家公司花了五千五百元买芯片。"])

    def test_gain_follows_base(self):
        _, best, _ = self.run_series(lambda n, t: dict(bad_first(n, t), amp=0.12 if n == 0 else 0.095))
        self.assertAlmostEqual(best["句子补录"]["换了"][0]["增益dB"], 2.0, delta=0.3)
        x, (s, e) = SP.read_wav(best["raw"]), best["句子补录"]["换了"][0]["在第几秒"]
        self.assertAlmostEqual(SP.speech_db(x[int(s * SR):int(e * SR)]), SP.speech_db(x[:int((s - 0.3) * SR)]), delta=0.3)

    def test_retry_until_pitch_fits(self):
        hz = {1: 200.0, 2: 198.0}                      # 前两次补录音高差 3 个半音以上，第三次合适
        _, best, _ = self.run_series(lambda n, t: dict(bad_first(n, t), hz=hz.get(n, 165.0)))
        self.assertEqual(best["句子补录"]["换了"][0]["录了几次"], 3)
        self.assertEqual(len(self.e.texts), 4)

    def test_fallback_when_never_fits(self):
        takes, best, _ = self.run_series(lambda n, t: dict(bad_first(n, t), hz=165.0 if len(t) > 30 else 200.0))
        self.assertEqual(self.e.texts[-1], TEXT)        # 退回整块重录
        self.assertNotIn("句子补录", best)
        self.assertFalse(best["qc"]["需重录"])

    def test_fallback_when_still_misread(self):
        _, best, _ = self.run_series(lambda n, t: {"say": t.replace(*WRONG)} if n <= SP.TRIES else {})
        self.assertEqual((len(self.e.texts), self.e.texts[-1]), (SP.TRIES + 2, TEXT))
        self.assertNotIn("句子补录", best)

    def test_fallback_when_whole_check_finds_more(self):
        self.after = TEXT.replace("三件事", "九件事")
        _, best, _ = self.run_series(bad_first)
        self.assertEqual(self.e.texts[-1], TEXT)
        self.assertNotIn("句子补录", best)

    def test_base_must_be_in_tune(self):
        self.run_series(lambda n, t: dict(bad_first(n, t), hz=190.0 if n == 0 else 165.0))
        self.assertEqual(self.e.texts, [TEXT, TEXT])

    def test_short_pause_takes_neighbours(self):
        _, best, _ = self.run_series(lambda n, t: dict(bad_first(n, t), gap=0.05 if n == 0 else 0.4))
        self.assertTrue(all(len(t) == len(TEXT) for t in self.e.texts) or best.get("句子补录", {}).get("换了", [{}])[0].get("句") != [2, 2])

    def test_any_error_falls_back(self):
        def boom(n, t):
            if n == 1 and len(t) < 30:          # 补录那一小句时接口出错
                raise RuntimeError("接口 503")
            return bad_first(n, t)
        _, best, _ = self.run_series(boom)
        self.assertNotIn("句子补录", best)
        self.assertFalse(best["qc"]["需重录"])
        with mock.patch.object(SP, "splice", side_effect=ValueError("x")):
            _, best, _ = self.run_series(bad_first)
        self.assertNotIn("句子补录", best)

    def test_no_money_no_crash(self):
        cfg = tts.VoiceConfig("gemini", voice="v", style="s")      # 够录一条、不够录两条；按单价算，2027-01-01 翻倍后写死的 0.0045 连一条都不够
        takes, best, _ = self.run_series(bad_first, budget=1.1 * tts._est_cost(cfg, {"text": TEXT, "est_seconds": 12.0}))
        self.assertEqual(self.e.texts[0], TEXT)
        self.assertTrue(len(self.e.texts) <= 2)


class Parts(unittest.TestCase):
    def test_split_is_lossless(self):
        for t in (TEXT, "一。\n二“好吗？”三！\n\n四", "没有句号", "……好。3.5 万亿美元！？对。"):
            self.assertEqual("".join(SP.split_units(t)), t)

    def test_locates_old_kinds(self):
        u = SP.split_units("今天先看三件事。他们一共募集了十亿元。Codex 今天更新了版本。天气不错。")
        for say, want in (("今天先看三件事。他们一共募集了十元。Codex 今天更新了版本。天气不错。", {1}),
                          ("今天先看三件事。他们一共募集了十亿元。今天更新了版本。天气不错。", {2})):
            with mock.patch.dict(os.environ, {"FD_QC_NUMBERS": "off", "FD_QC_ASR2": "off"}):
                q = Q.check("".join(u), say)
                if q["需重录"]:
                    self.assertEqual(SP.error_units(u, q, tts.spoken), want, say)

    @staticmethod
    def plan(bad, at, gaps, total):
        return SP.plan_groups(["a"] * (len(at) + 1), bad, [{"对上": True, "静音秒": g, "秒": s} for s, g in zip(at, gaps)], int(total * SR))

    def test_groups(self):
        at = [8.0, 11.0, 15.0, 24.0, 33.0]                                  # 六句：8、3、4、9、9、7 秒
        self.assertEqual(self.plan({3}, at, [.4] * 5, 40), ([(3, 3)], [(15.0, 24.0)]))               # 够长：只换这一句
        self.assertEqual(self.plan({1}, at, [.4] * 5, 40), ([(1, 2)], [(8.0, 15.0)]))                # 3 秒的短句：带上较短的邻句
        self.assertEqual(self.plan({3}, at, [.4, .4, .4, .02, .4], 40), ([(3, 4)], [(15.0, 33.0)]))  # 停顿太短切不开：连下一句
        self.assertEqual(self.plan({1, 2}, at, [.4] * 5, 40)[0], [(1, 2)])                           # 两组挨着就并成一组
        for bad in ({0, 1, 3}, {0, 3, 4}):                                                           # 超过一半：不如整块重录
            with self.assertRaises(SP.CannotPatch):
                self.plan(bad, at, [.4] * 5, 40)

    def test_fit(self):
        def why(new, old=tone(3), near=(tone(3), tone(3))):
            good, rec = SP.fit(old, new, *near)
            self.assertEqual(good, "不合适" not in rec)
            return rec.get("不合适", "")
        self.assertEqual(why(tone(3)), "")
        self.assertEqual(why(tone(3, 187)), "")                             # 和原来差 2.2 个半音，但和前后句落差在平时范围里
        self.assertEqual(why(tone(3, 150), old=tone(3, 150), near=(tone(3, 200), tone(3, 200))), "")        # 本来落差就大，和原来一样就行
        self.assertIn("音高", why(tone(3, 200)))
        self.assertIn("音高", why(tone(3, 187), near=(tone(3), tone(3, 230))))
        self.assertIn("量不出音高", why(tone(0.8), old=tone(0.8)))             # 量不出就不算接得上
        self.assertIn("快慢", why(tone(3.8)))
        self.assertIn("响度", why(tone(3, amp=0.08)))

    def test_seam(self):
        """整句平均都在线内，只有句尾压下去：要认得出来、不接。底条原来同一处落差就大的，不算变差。"""
        near = (tone(3), tone(3))
        low_end = np.concatenate([tone(4), tone(1.6, 110)])
        good, rec = SP.fit(tone(5.6), low_end, *near)
        self.assertFalse(good)
        self.assertEqual([r.get("变差") for r in rec["接缝"]], [None, ["音高半音"]])
        self.assertTrue(SP.fit(low_end, low_end.copy(), *near)[0])
        quiet_end = np.concatenate([tone(5.6), tone(1.5, amp=0.06)])
        self.assertEqual(SP.fit(tone(7.1), quiet_end, *near)[1]["接缝"][1]["变差"], ["响度dB"])
        self.assertEqual(len(SP.fit(tone(3), tone(3), None, tone(3))[1]["接缝"]), 1)                # 开头那一句只有后面有接缝

    def test_timbre_blocks_the_clip(self):
        class C(Base):
            def runTest(self):
                pass
        c = C()
        c.setUp()
        try:
            seen = []

            def m(tk):
                seen.append(str(tk["raw"]))
                return {"音高": {"超出": False, "偏差半音": 0.0}, "音色": {"判定": "重录" if len(seen) > 1 else "通过", "相似度": 0.3}}
            with mock.patch.object(tts, "_pitch_measure", lambda *a, **k: m):
                _, best, _ = c.run_series(bad_first)
            self.assertNotIn("句子补录", best)
        finally:
            c.doCleanups()


if __name__ == "__main__":
    unittest.main()
