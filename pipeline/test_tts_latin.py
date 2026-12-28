#!/usr/bin/env python3
"""MiMo 备用声音的"英文读音"检查和多重录几次（2026-12-28 加）的测试。假引擎、假转写，不调模型、不花钱。
    $PY -m unittest pipeline/test_tts_latin.py"""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

sys.dont_write_bytecode = True
PIPE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE))
import dialog_tts as D  # noqa: E402
import sentence_patch as SP  # noqa: E402
import test_sentence_patch as T  # noqa: E402
import tts  # noqa: E402
import tts_qc as Q  # noqa: E402

LINE = "英伟达和 Anthropic 签了新的合作。The Verge 说，Claude 的新模型下个月上线，Meta 也在跟进。"


def said(a="Anthropic", v="The Verge", c="Cloud", m="Meta"):
    return f"英伟达和{a}签了新的合作。{v}说,{c}的新模型下个月上线,{m}也在跟进。"


class Rule(unittest.TestCase):
    def bad(self, hyp, ref=LINE):
        return [x["原稿"] for x in Q.latin_misreads(ref, hyp)]

    def test_right_and_near_spellings_pass(self):
        for a in ("Anthropic", "Antropic", "Enthropic", "Anthrobic", "anthropic"):
            self.assertEqual(self.bad(said(a)), [], a)
        self.assertEqual(self.bad("Socradar星期三发布研究。", "SOCRadar 星期三发布研究。"), [])

    def test_two_levels(self):
        """常见名字从严（转写本来就认得准），生僻名字从宽（转写自己也常拼错）。"""
        self.assertEqual(self.bad(said(m="Mata")), ["meta"])
        self.assertEqual(self.bad("Sockradar星期三发布研究。", "SOCRadar 星期三发布研究。"), [])
        self.assertEqual(self.bad("Higgs Field和Mistro发布了新模型。", "Higgsfield 和 Mistral 发布了新模型。"), [])

    def test_real_misreads_are_caught(self):
        """12-28 试配里真出现过的几种。"""
        for a in ("Enterapixel", "And Tropical", "Answerby", "On Topic", "安卓"):
            self.assertEqual(self.bad(said(a)), ["anthropic"], a)
        self.assertEqual(self.bad(said(m="Nata")), ["meta"])
        self.assertEqual(self.bad(said(a="Enterapixel", m="Nata")), ["anthropic", "meta"])

    def test_claude_follows_the_name_list(self):
        self.assertEqual(self.bad(said(c="Claude")), [])
        self.assertEqual(self.bad(said(c="Cloud")), [])            # 清单里"只提醒"的已知误读
        self.assertEqual(self.bad(said(c="Caught")), ["claude"])
        self.assertEqual(self.bad("Cloud Code的用户又多了。", "Claude Code 的用户又多了。"), [])

    def test_acronyms_and_short_words_skipped(self):
        self.assertEqual(self.bad("他是西一欧，用爱爱写稿，买了阿斯麦尔。", "他是 CEO，用 AI 写稿，买了 ASML。"), [])

    def test_only_when_asked(self):
        h = said("Enterapixel")
        a, b = Q.check(LINE, h), Q.check(LINE, h, latin=True)
        self.assertNotIn("英文读音", a)
        self.assertFalse(any(r.startswith("英文读音") for r in a["原因"]))
        self.assertTrue(b["需重录"])
        self.assertEqual(b["英文读音"][0]["转写"], "enterapixel")
        self.assertEqual(list(Q.listen_fields(b)["英文读音（请你耳听）"][0]), ["原稿", "转写", "像"])
        self.assertEqual({k: v for k, v in b.items() if k not in ("英文读音", "原因", "需重录")},
                         {k: v for k, v in a.items() if k not in ("原因", "需重录")})

    def test_dialog_asks_only_for_mimo(self):
        for engine, want in (("mimo", True), ("gemini", False)):
            u = {"text": LINE, "est": 9.0, "cfg": SimpleNamespace(engine=engine)}
            self.assertEqual("英文读音" in D.judge(u, said("Enterapixel"), 9.0), want)

    def test_left_over_names_do_not_hold_the_issue(self):
        """只剩英文名没念准：记下来，不标"需人工复听"；还有别的错就照旧标。"""
        a = Q.check(LINE, said("Enterapixel"), latin=True)
        self.assertTrue(a["需重录"])
        self.assertFalse(Q.needs_listen(a))
        b = Q.check(LINE, "英伟达和Enterapixel签了新的合作。", latin=True)       # 后半段漏念
        self.assertTrue(Q.needs_listen(b))
        self.assertFalse(Q.needs_listen(Q.check(LINE, said(), latin=True)))
        self.assertEqual(Q.latin_left([Q.listen_fields(a), {}]), {"英文读音没念准处数": 1})
        self.assertEqual(Q.latin_left([{}]), {})

    def test_which_sentence(self):
        units = SP.split_units(LINE)
        qc = Q.check(LINE, said("Enterapixel"), latin=True)
        self.assertEqual(SP.error_units(units, qc, tts.spoken), {0})
        qc = Q.check(LINE, said(m="Nata"), latin=True)
        self.assertEqual(SP.error_units(units, qc, tts.spoken), {1})


class Quotes(unittest.TestCase):
    def test_names_get_quotes(self):
        self.assertEqual(tts.quote_names("法院叫停了 Meta 的眼镜，The Verge 说 Claude Opus 5.6 会用 AI。"),
                         "法院叫停了 “Meta” 的眼镜，“The Verge” 说 “Claude Opus” 5.6 会用 AI。")
        for s in ("CEO 和 GPT-5.5", "“Meta”", "《The Verge》", "用 K2 写", "D-RAM 涨价", "没有英文"):
            self.assertEqual(tts.quote_names(s), s)

    def test_only_mimo(self):
        m, g = tts.VoiceConfig("mimo"), tts.VoiceConfig("gemini", voice="v", style="s")
        self.assertIn("“Anthropic”", tts.sent_text(m, LINE)[0])
        self.assertEqual(tts.sent_text(g, LINE), tts.voice_text(LINE))


NAMED = "早上好，今天先看三件事。这家公司 Anthropic 花钱买了芯片。第三件事和电影有关系。最后说说天气怎么样。"
QUOTED = NAMED.replace("Anthropic", "“Anthropic”")
WRONG = ("“Anthropic”", "Enterapixel")


NO_AHEAD = lambda self, jobs: None      # noqa: E731  假引擎按第几次调用给结果，不能几条一起录


class Retakes(T.Base):
    """MiMo：只补念错英文的那一句；补不成就多录几次；时间过了回到老规矩。Gemini 一律照旧。"""

    def go(self, script, engine="mimo", after=0.0, patching=True):      # after：当作已经录了很久
        with mock.patch.object(T, "TEXT", NAMED), mock.patch.object(tts, "MIMO_STEP_S", -1 if after else 1e9), \
                mock.patch.object(tts._Taker, "total", 3), mock.patch.object(tts._Taker, "prefetch", NO_AHEAD):
            return self.run_series(script, engine=engine, patching=patching)

    def test_patch_the_sentence(self):
        _, best, _ = self.go(lambda n, t: {"say": t.replace(*WRONG)} if n == 0 else {})
        self.assertEqual(self.e.texts, [QUOTED, "这家公司 “Anthropic” 花钱买了芯片。"])
        self.assertFalse(best["qc"]["需重录"])
        self.assertEqual(best["句子补录"]["换了"][0]["句"], [2, 2])

    def test_slow_patch_is_sped_up(self):
        """补录的那句慢了两成多：变速后接上，不用再碰运气。"""
        slow = lambda n, t: {"say": t.replace(*WRONG)} if n == 0 else {"rate": 4.0} if len(t) < 30 else {}      # noqa: E731
        _, best, _ = self.go(slow)
        self.assertGreater(best["句子补录"]["换了"][0]["变速倍数"], 1.1)
        self.assertEqual(best["句子补录"]["换了"][0]["录了几次"], 1)

    def test_two_names_in_one_sentence(self):
        """一句里两个名字都念错，补录时怎么都只念准一个：用念准一个的那条，不整个作废。"""
        two = NAMED.replace("花钱买了芯片", "和 Hugging Face 花钱买了芯片")
        def say(n, t):      # noqa: E306
            t = t.replace("“Hugging Face”", "哈根")
            return {"say": t.replace(*WRONG) if n == 0 else t}
        with mock.patch.object(T, "TEXT", two), mock.patch.object(tts, "MIMO_STEP_S", 1e9), mock.patch.object(tts._Taker, "total", 3), \
                mock.patch.object(tts._Taker, "prefetch", NO_AHEAD):
            self.after = two.replace("Hugging Face", "哈根")
            _, best, _ = self.run_series(say, engine="mimo")
        self.assertEqual([x["原稿"] for x in best["qc"]["英文读音"]], ["hugging face"])

    def test_prefetch(self):
        """几条一起先录好，轮到时直接拿、仍算新录的；有一条出错不连累别的，轮到它再单独录。"""
        e = T.Engine()
        real = e.synthesize
        def flaky(text, *a, **k):      # noqa: E306
            if "乙" in text and not flaky.done:
                flaky.done = True
                raise tts.E.TTSError("忙")
            return real(text, *a, **k)
        flaky.done, e.synthesize, self.e = False, flaky, e
        cfg = tts.VoiceConfig("mimo")
        tk = tts._Taker(tts.Ledger(0), False, False, 1, lambda *_: None, T.GATE)
        tk.engine = e
        tk.prefetch([(cfg, x, 0) for x in ("甲句。", "乙句。", "丙句。")])
        self.assertEqual(sorted(e.texts), ["丙句。", "甲句。"])
        for x in ("甲句。", "乙句。", "丙句。"):
            self.assertTrue(tk._clip(cfg, x, 2.0, 0, "", 1)[2]["本次新调用"])
        self.assertEqual(sorted(e.texts), ["丙句。", "乙句。", "甲句。"])
        g = tts.VoiceConfig("gemini", voice="v", style="s")
        tk.prefetch([(g, x, 0) for x in ("一。", "二。")])            # Gemini 要花钱，不先录
        self.assertEqual(len(e.texts), 3)

    def test_time_left(self):
        """后面还剩很多块、每条又慢，就不多录；只剩几块了还可以。没说一共几块（视频旁白）不多录。"""
        tk = tts._Taker(tts.Ledger(0), False, True, 1, lambda *_: None, T.GATE)
        tk.mimo, tk.walls = True, [150.0] * 3
        with mock.patch.object(tts, "STARTED", tts.time.monotonic() - 2000):
            self.assertEqual(tk._more(1), 1)
            tk.total, tk.at = 12, 2            # 2000＋10×2×150＝5000 秒，装不下
            self.assertEqual(tk._more(1), 1)
            tk.at = 6                          # 2000＋6×2×150＝3800 秒
            self.assertEqual(tk._more(1), Q.MIMO_RETAKES)
            tk.mimo = False
            self.assertEqual(tk._more(1), 1)

    def test_match_pace(self):
        y = 0.1 * np.sin(np.arange(SP.SR * 3) * 0.05)
        self.assertIs(SP.match_pace(y, int(SP.SR * 2.9))[0], y)
        z, f = SP.match_pace(y, int(SP.SR * 2.4))
        self.assertEqual(f, 1.15)
        self.assertAlmostEqual(len(z) / SP.SR, 3 / 1.15, delta=0.05)

    def test_gemini_ignores_it(self):
        self.go(lambda n, t: {"say": t.replace("Anthropic", "Enterapixel")}, engine="gemini")
        self.assertEqual(self.e.texts, [NAMED])

    def test_more_whole_retakes_while_early(self):
        bad = lambda n, t: {"say": t.replace(*WRONG)}      # noqa: E731
        self.go(bad, patching=False)
        self.assertEqual(self.e.texts, [QUOTED] * (1 + Q.MIMO_RETAKES))

    def test_partial_patch_is_kept(self):
        """一块里两个名字念错，常见的那个补好了、生僻的没补好：补好的留下，不整个作废。"""
        two = NAMED.replace("最后说说天气怎么样", "最后说说 SOCRadar 怎么样")
        def say(n, t):      # noqa: E306
            t = t.replace("“SOCRadar”", "echo")
            return {"say": t.replace(*WRONG)} if n == 0 else {"say": t}
        with mock.patch.object(T, "TEXT", two), mock.patch.object(tts, "MIMO_STEP_S", 1e9), mock.patch.object(tts._Taker, "total", 3), \
                mock.patch.object(tts._Taker, "prefetch", NO_AHEAD), mock.patch.object(SP, "MIN_GROUP_S", 1.0):
            self.after = two.replace("“", "").replace("”", "").replace("SOCRadar", "echo")
            _, best, _ = self.run_series(say, engine="mimo")
        self.assertIn("句子补录", best)
        self.assertEqual([x["原稿"] for x in best["qc"]["英文读音"]], ["socradar"])
        self.assertFalse(Q.needs_listen(best["qc"]))

    def test_rare_names_stop_early(self):
        """生僻名字听写本来就常拼不出来：补录两次、整块重录一次就算了。"""
        rare = NAMED.replace("Anthropic", "SOCRadar")
        with mock.patch.object(T, "TEXT", rare), mock.patch.object(tts, "MIMO_STEP_S", 1e9), mock.patch.object(tts._Taker, "total", 3), \
                mock.patch.object(tts._Taker, "prefetch", NO_AHEAD):
            _, best, _ = self.run_series(lambda n, t: {"say": t.replace("“SOCRadar”", "echo")}, engine="mimo")
        self.assertTrue(Q.rare_only(best["qc"]))
        self.assertEqual([len(t) > 30 for t in self.e.texts].count(True), 2)
        self.assertLessEqual(len(self.e.texts), 2 + 2 * SP.RARE_TRIES)

    def test_old_limit_when_late(self):
        self.go(lambda n, t: {"say": t.replace(*WRONG)}, patching=False, after=1)
        self.assertEqual(self.e.texts, [QUOTED] * 2)

    def test_pitch_retake_then_patch(self):
        """第 1 条音高偏、第 2 条音高对却念错名字：拿第 2 条补一句，而不是整块接着碰。"""
        _, best, _ = self.go(lambda n, t: {"hz": 200.0} if n == 0 else {"say": t.replace(*WRONG)} if n == 1 else {})
        self.assertEqual(self.e.texts, [QUOTED, QUOTED, "这家公司 “Anthropic” 花钱买了芯片。"])
        self.assertEqual(best["句子补录"]["底条"], 2)
        self.assertFalse(best["音高"]["超出"] or best["qc"]["需重录"])


del T.Base      # 只借它的假引擎，别在这里把那边的测试再跑一遍

if __name__ == "__main__":
    unittest.main()
