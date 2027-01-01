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
        for a in ("Anthropic", "anthropic", "Anthropic's"):
            self.assertEqual(self.bad(said(a)), [], a)
        for o in ("OpenAI", "Open AI"):
            self.assertEqual(self.bad(o + "发布了新模型。", "OpenAI 发布了新模型。"), [])
        self.assertEqual(self.bad("Hugging Fase发布了新模型。", "Hugging Face 发布了新模型。"), [])
        self.assertEqual(self.bad("Socradar星期三发布研究。", "SOCRadar 星期三发布研究。"), [])

    def test_two_levels(self):
        """常见名字从严（转写本来就认得准），生僻名字从宽（转写自己也常拼错）。"""
        self.assertEqual(self.bad(said(m="Mata")), ["meta"])
        self.assertEqual(self.bad("Sockradar星期三发布研究。", "SOCRadar 星期三发布研究。"), [])
        self.assertEqual(self.bad("Higgs Field和Mistro发布了新模型。", "Higgsfield 和 Mistral 发布了新模型。"), [])

    def test_anthropic_must_be_exact(self):
        """带口音的 Anthropic（听写成 Antropic、Enthropic）也算没念准：Shirley 本人念这个词，转写几乎每次一字不差。"""
        for a in ("Antropic", "Enthropic", "Anthrobic"):
            self.assertEqual(self.bad(said(a)), ["anthropic"], a)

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

    def heard(self, ref, hyp):
        return [(x["原稿"], x["转写"]) for x in Q.latin_misreads(ref, hyp)]

    def test_written_in_chinese_is_not_missing(self):
        """名字听写成了汉字：记那几个字；那里真的什么都没有，才记"没有"。判不判错和以前一样。"""
        h = said("安聪普")
        self.assertEqual(self.heard(LINE, h), [("anthropic", "写成了汉字：安聪普")])
        self.assertEqual(self.heard(LINE, said("")), [("anthropic", "没有")])
        self.assertEqual(self.heard("律师 Patil 在信里说，要改。", "律师帕丘在信里说,要改。"), [("patil", "写成了汉字：帕丘")])
        a, b = Q.check(LINE, h, latin=True), Q.check(LINE, said(""), latin=True)
        self.assertIn("英文读音：anthropic（写成了汉字：安聪普）", a["原因"])
        self.assertIn("英文读音：anthropic（听写成 没有）", b["原因"])
        self.assertEqual(Q.listen_fields(a)["英文读音（请你耳听）"], [{"原稿": "anthropic", "转写": "写成了汉字：安聪普", "像": 0.0}])
        self.assertFalse(Q.needs_listen(a))
        self.assertEqual(Q.heard_alone(a, lambda x: True)["英文读音_单句听写对"], [{"原稿": "anthropic", "转写": "写成了汉字：安聪普"}])

    def test_neighbour_word_is_not_what_was_heard(self):
        """旁边另一个英文词（已经对上它自己的原稿）不算这个名字听成的样子；这个名字那里只有汉字，就记汉字。"""
        self.assertEqual(self.heard("模型 River 1 Base，四个人用。", "模型River1倍,四个人用。"), [("base", "写成了汉字：倍")])

    def test_letters_still_shown_as_letters(self):
        self.assertEqual(self.heard(LINE, said("Enterapixel")), [("anthropic", "enterapixel")])
        self.assertEqual(self.heard("按 Mooth 的分析，应用会变少。", "按moos分析,应用会变少。"), [("mooth", "moos")])

    def test_long_mismatch_shows_only_nearby_words(self):
        """整句都没对上时，只记名字前后几个字，不把整句抄进来。"""
        got = self.heard("今天先说一件小事，Patil 在信里说要改条款。", "春眠不觉晓处处闻啼鸟夜来风雨声花落知多少啊呀")
        self.assertEqual(got[0][0], "patil")
        self.assertTrue(got[0][1].startswith("写成了汉字："))
        self.assertLessEqual(len(got[0][1]), len("写成了汉字：") + 14)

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

    def test_model_numbers_stay_outside(self):
        """型号里连着数字的那截不进引号，也不能把"K2"从中间拆开。"""
        for s, want in (("Kimi K2 发布", "“Kimi” K2 发布"), ("DeepSeek V4", "“DeepSeek” V4"), ("Qwen3 模型", "“Qwen”3 模型"),
                        ("Llama-4", "“Llama”-4"), ("Vidu Q3 Pro 版", "“Vidu” Q3 Pro 版"), ("GPT-5.5-Codex", "GPT-5.5-Codex"),
                        ("o3-mini", "o3-mini"), ("GR00T N1", "GR00T N1"), ("S&P Global 说", "“S&P Global” 说"), ("Q&A", "Q&A"),
                        ("iPhone 17", "“iPhone” 17"), ("openai.com 网站", "“openai.com” 网站")):
            self.assertEqual(tts.quote_names(s), want)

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

    def test_heard_right_alone(self):
        """工作日播客：补的那句单独听写是对的，接回整块又被拼错，同一段录音，算念准，不再重录；没补过的地方拼错照旧算错。"""
        self.after = NAMED.replace("Anthropic", "amphropik")
        _, best, _ = self.go(lambda n, t: {"say": t.replace(*WRONG)} if n == 0 else {})
        self.assertEqual(len(self.e.texts), 2)
        self.assertEqual([best["qc"]["需重录"], best["qc"]["英文读音"], best["qc"]["原因"]], [False, [], []])
        self.assertEqual(best["qc"]["英文读音_单句听写对"], [{"原稿": "anthropic", "转写": "amphropik"}])
        r = Q.check(NAMED, self.after, latin=True)
        self.assertTrue(Q.heard_alone(r, lambda x: False)["需重录"])

    def test_dialogue_wants_it_right_in_place(self):
        """周日对谈（in_context）：单独听对、放回整段听错，不算念准；接着试到上限，再不行整块重录。"""
        self.after = NAMED.replace("Anthropic", "amphropik")
        init = tts._Taker.__init__

        def strict(self_, *a, **k):
            init(self_, *a, **k)
            self_.in_context = True
        with mock.patch.object(tts._Taker, "__init__", strict):
            _, best, _ = self.go(lambda n, t: {"say": t.replace(*WRONG)} if n == 0 else {})
        self.assertGreaterEqual(sum(len(t) < 30 for t in self.e.texts), SP.FREE_TRIES)
        self.assertNotIn("英文读音_单句听写对", best["qc"])
        self.assertFalse(best.get("句子补录") or best["qc"]["需重录"])

    def test_pitch_before_names(self):
        """挑条：音高超线、字全对的，排在音高合适、只差一个英文名的后面；真漏了数字的仍排最后。"""
        ok, name = Q.check(NAMED, NAMED, latin=True), Q.check(NAMED, NAMED.replace("Anthropic", "Enterapixel"), latin=True)
        bad = Q.check("一共花了 30 亿美元。" + NAMED, "一共花了 30 美元。" + NAMED, latin=True)
        hi, lo = {"超出": True, "偏差半音": 2.5}, {"超出": False, "偏差半音": 0.6}
        a, b, c = {"take": 1, "qc": ok, "音高": hi}, {"take": 2, "qc": name, "音高": lo}, {"take": 3, "qc": bad, "音高": lo}
        self.assertTrue(name["需重录"] and bad["需重录"])
        self.assertEqual(tts.pick_take([a, b, c])["take"], 2)
        self.assertEqual(tts.pick_take([a, c])["take"], 1)
        self.assertEqual(tts.pick_take([b, dict(a, 音高=lo)])["take"], 1)

    def test_keep_going_for_names(self):
        """第 1 条音高偏，后面的音高合适却都念错名字、又补不成：接着录，直到念准的那条；总共不超过 1＋MIMO_RETAKES 条。"""
        _, best, _ = self.go(lambda n, t: {"hz": 200.0} if n == 0 else {"say": t.replace(*WRONG)} if n < 3 else {}, patching=False)
        self.assertEqual((len(self.e.texts), best["take"]), (4, 4))

    def test_names_have_a_limit(self):
        _, best, _ = self.go(lambda n, t: {"hz": 200.0} if n == 0 else {"say": t.replace(*WRONG)}, patching=False)
        self.assertEqual(len(self.e.texts), 1 + Q.MIMO_RETAKES)
        self.assertFalse(best["音高"]["超出"])

    def test_second_round_uses_new_clips(self):
        """同一句换了底条再补：上一轮念错的那几条不重试，接着往后录。（2027-01-02 起连着 4 次没念准就停，见 test_tts_share；这里关掉那条。）"""
        n0 = 1 + SP.FREE_TRIES + 1                    # 第 1 条整块＋补 8 次都错＋第 2 条整块
        with mock.patch.dict(os.environ, {"FD_MIMO_SHARE": "off"}):
            _, best, _ = self.go(lambda n, t: {"say": t.replace(*WRONG)} if n < n0 else {})
        self.assertEqual([len(t) > 30 for t in self.e.texts], [True] + [False] * SP.FREE_TRIES + [True, False])
        self.assertEqual(best["句子补录"]["底条"], 2)
        self.assertFalse(best["qc"]["需重录"])

    def test_free_seam(self):
        """句尾弱、句首强本来就差几分贝：MiMo 补的多差 2 分贝也行，Gemini 照旧不行。"""
        with mock.patch.object(SP, "seam", side_effect=[(5.3, None), (7.3, None)] * 2):
            self.assertTrue(SP.seams_ok(1, 2, 3, None, free=True)[0])
            self.assertFalse(SP.seams_ok(1, 2, 3, None)[0])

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

    def test_must_be_right_in_context_too(self):
        """单独听对了、放回整段又听错：不算补好，接着试下一条；两边都对的才用。"""
        n = []

        def still(self_, *a):
            n.append(1)
            return len(n) < 3
        with mock.patch.object(tts._Taker, "_still_wrong", still):
            _, best, _ = self.go(lambda i, t: {"say": t.replace(*WRONG)} if i == 0 else {})
        self.assertEqual((len(n), best["句子补录"]["换了"][0]["录了几次"], best["qc"]["需重录"]), (3, 3, False))

    def test_old_limit_when_late(self):
        self.go(lambda n, t: {"say": t.replace(*WRONG)}, patching=False, after=1)
        self.assertEqual(self.e.texts, [QUOTED] * 2)

    def test_pitch_retake_then_patch(self):
        """第 1 条音高偏、第 2 条音高对却念错名字：拿第 2 条补一句，而不是整块接着碰。"""
        _, best, _ = self.go(lambda n, t: {"hz": 200.0} if n == 0 else {"say": t.replace(*WRONG)} if n == 1 else {})
        self.assertEqual(self.e.texts, [QUOTED, QUOTED, "这家公司 “Anthropic” 花钱买了芯片。"])
        self.assertEqual(best["句子补录"]["底条"], 2)
        self.assertFalse(best["音高"]["超出"] or best["qc"]["需重录"])


class RangeDash(unittest.TestCase):
    """12-28：Dylan 那轮念对了"8 至 10 分钟"，转写写成 8-10，被当成 810 判了数字错。"""
    REF = "生成一段 30 秒视频，通常只要 8 至 10 分钟，另一家要等半个小时左右。"

    def bad(self, hyp, ref=REF):
        return [x["转写"] for x in Q.check(ref, hyp).get("数字不符") or []]

    def test_dash_is_range(self):
        for d in ("-", "–", "~", "～", " - "):
            self.assertEqual(self.bad(self.REF.replace(" 至 ", d)), [], d)
        self.assertEqual(self.bad("占了15%-20%的份额。", "占了 15% 到 20% 的份额。"), [])

    def test_wrong_numbers_still_caught(self):
        for w in ("8-16", "80-10", "810", "18-10"):
            self.assertTrue(self.bad(self.REF.replace("8 至 10", w)), w)

    def test_dash_elsewhere_untouched(self):
        self.assertEqual(Q.range_dash("型号 GPT-6 和 8 至 10 分钟", "GPT-6，2026-12-28，8-10"), "GPT-6，2026-12-28，8至10")


class PatchTurns(unittest.TestCase):
    """12-28：周日对谈里 MiMo 念错英文名的轮，最后只补念错的那一句（12-27 整期 12 处 Anthropic 只对 4 处）。"""

    def go(self, first, patch, fit=99, on=True, engine="mimo"):
        import dialog_tts as D
        ok = {"需重录": False, "原因": []}
        rec = lambda t, q: {"take": t, "raw": "x%d.wav" % t, "key": "k%d" % t, "qc": q, "usage": {"seconds_audio": 9.0}, "音高": {"超出": False, "偏差半音": 0.1}}
        takes, asked = {3: [rec(i, q) for i, q in enumerate(first)]}, []

        def fake(self_, cfg, text, est, base, tag, block, measure):
            asked.append([b["take"] for b in base])
            q = patch.pop(0)
            return (None, "没成") if q is None else ({"take": 9, "raw": "y", "key": "p", "seconds": 9.5, "qc": q, "finish": "句子补录",
                                                     "句子补录": {"底条": 1, "换了": [{"录了几次": 2}]}, "音高": {"旧": 1}}, "第 1 条换了 1 处")
        run = mock.Mock(fresh=False, log=lambda *_: None)
        tg = mock.Mock(fit=lambda n: min(n, fit))
        u = {"index": 3, "cfg": mock.Mock(engine=engine), "text": NAMED, "est": 9.0, "speaker": "乙"}
        with mock.patch.object(tts._Taker, "patch", fake), mock.patch.object(D.SP, "switch", lambda: (on, "")):
            out = D.patch_turns(run, tg, [u], takes, lambda t: tts.pick_take(t, True), lambda r, u: r.update(音高={"超出": False, "偏差半音": 0.0}),
                                {}, GATE_, {})
        return takes[3], asked, out, ok

    BAD = {"需重录": True, "原因": ["英文读音"], "字错率": 0.02, "最长多出": 0, "最长少掉": 0, "英文读音": [{"原稿": "anthropic", "转写": "antropic", "像": 0.9, "常见": True}]}
    OK = {"需重录": False, "原因": [], "字错率": 0.01, "最长多出": 0, "最长少掉": 0}

    def test_patched_take_is_added_and_measured(self):
        t, asked, out, _ = self.go([self.BAD, self.BAD], [self.OK])
        self.assertEqual((len(t), t[-1]["take"], asked), (3, 2, [[1, 2]]))
        self.assertEqual((t[-1]["音高"], t[-1]["usage"]["seconds_audio"]), ({"超出": False, "偏差半音": 0.0}, 9.5))      # 重新量过
        self.assertIs(tts.pick_take(t, True), t[-1])
        self.assertEqual(out[3]["还念错"], [])

    def test_second_round_then_stop(self):
        t, asked, out, _ = self.go([self.BAD], [self.BAD, None])
        self.assertEqual((len(t), len(asked), out[3]["还念错"]), (2, 2, ["英文读音"]))

    def test_left_alone(self):
        for kw in ({"on": False}, {"engine": "gemini"}):
            self.assertEqual(self.go([self.BAD], [], **kw)[1:3], ([], {}), kw)
        self.assertEqual(self.go([self.OK], [])[1:3], ([], {}))
        self.assertEqual(self.go([self.BAD], [], fit=3)[2][3]["说明"], ["时间不够，没补"])


GATE_ = {"允许偏差半音": 1.5, "有声不足秒不判": 1.0}
del T.Base      # 只借它的假引擎，别在这里把那边的测试再跑一遍

if __name__ == "__main__":
    unittest.main()
