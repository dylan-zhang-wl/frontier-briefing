#!/usr/bin/env python3
"""小米配音的补录时间按段分、同一个英文名连着补 4 次不行就停（2027-01-02 加）的测试。假引擎、假转写、假时钟，不调模型、不花钱。
    $PY -m unittest pipeline/test_tts_share.py"""
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import sentence_patch as SP  # noqa: E402
import test_sentence_patch as T  # noqa: E402
import tts  # noqa: E402

BASE = T.Base           # test_tts_latin 用完会把它删掉，先拿住
from test_tts_latin import NAMED, NO_AHEAD, WRONG  # noqa: E402

ON, OFF = {"FD_MIMO_SHARE": "on"}, {"FD_MIMO_SHARE": "off"}


def taker(total=4, weights=None):
    tk = tts._Taker(tts.Ledger(0), False, True, 1, lambda *_: None, T.GATE)
    tk.mimo, tk.total, tk.weights = True, total, weights
    return tk


class Clock:
    def __init__(self, t=0.0):
        self.t = t

    def monotonic(self):
        return self.t


class Share(unittest.TestCase):
    def at(self, tk, clock, block, t):
        clock.t = t
        tk._begin(block)

    def setUp(self):
        self.clock = Clock()
        for p in (mock.patch.object(tts, "time", self.clock), mock.patch.object(tts, "STARTED", 0.0), mock.patch.dict(os.environ, ON)):
            p.start()
            self.addCleanup(p.stop)

    def test_by_length_and_handed_on(self):
        """按各段估计长短分；前面没用完的，轮到下一段时重新分，自动归后面。"""
        tk = taker(4, [60, 60, 120, 60])
        self.at(tk, self.clock, 1, 0)
        self.assertAlmostEqual(tk.until, 4500 * 60 / 300)
        self.at(tk, self.clock, 2, 100)                                     # 第 1 段只用了 100 秒
        self.assertAlmostEqual(tk.until - 100, 4400 * 60 / 240)
        self.at(tk, self.clock, 4, 2500)                                    # 最后一段：剩多少都归它
        self.assertAlmostEqual(tk.until, 4500)
        self.at(tk, self.clock, 4, 4600)
        self.assertFalse(tk._early())

    def test_every_block_has_a_floor(self):
        """前面每段都用满自己那份，最后一段仍有按长短该得的那份。"""
        w = [60, 62, 69, 73, 71, 72, 82, 96, 68, 94, 73, 75, 37, 28]
        tk, t = taker(len(w), w), 0.0
        for k, x in enumerate(w, 1):
            self.at(tk, self.clock, k, t)
            self.assertAlmostEqual(tk.until - t, 4500 * x / sum(w))
            t = tk.until

    def test_never_looser_than_before(self):
        """新规矩允许补的时候，老规矩一定也允许：总时间上限不会变松。"""
        rnd, tight, same = random.Random(1), 0, 0
        for _ in range(3000):
            n = rnd.randint(1, 16)
            tk = taker(n, [rnd.uniform(20, 100) for _ in range(n)])
            tk.walls = [rnd.uniform(5, 200)] * rnd.randint(0, 5)
            self.at(tk, self.clock, rnd.randint(1, n), rnd.uniform(0, 5000))
            self.clock.t += rnd.uniform(0, 1500)
            new = tk._early()
            tk.until = None
            old = tk._early()
            self.assertTrue(old or not new)
            tight += old and not new
            same += old and new
        self.assertTrue(tight and same)

    def test_off_and_others(self):
        tk = taker(4, [1, 1, 1, 1])
        with mock.patch.dict(os.environ, OFF):
            self.at(tk, self.clock, 1, 0)
            self.assertEqual((tk.until, tk.cap), (None, 0))
        tk = taker(None)                                                     # 没说一共几块（周日对谈、整段一次合成）：不分、不限
        self.at(tk, self.clock, 1, 0)
        self.assertEqual((tk.until, tk.cap), (None, 0))

    def test_episode_hands_over_lengths(self):
        """make_episode 把各块的估计秒数交给录制器。"""
        seen = {}

        class Stop(Exception):
            pass

        def grab(tk, *a, **k):
            seen.update(weights=tk.weights, total=tk.total)
            raise Stop
        md = "## 开场\n\n" + "今天先看三件事，都和芯片有关系。" * 3 + "\n\n## 热点一\n\n" + "这家公司花钱买了芯片，数量比去年多。" * 9 + "\n"
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tts, "CACHE", Path(d)), mock.patch.object(tts._Taker, "series", grab), \
                mock.patch.object(tts._Taker, "prefetch", NO_AHEAD), mock.patch.object(tts, "prune_cache", lambda: None):
            with self.assertRaises(Stop):
                tts.make_episode(md, tts.VoiceConfig("mimo"), Path(d) / "out", qc=False, timbre=False, log=lambda *_: None)
        self.assertEqual(seen["total"], 2)
        self.assertEqual(len(seen["weights"]), 2)
        self.assertGreater(seen["weights"][1], 2 * seen["weights"][0])


class Flow(BASE):
    """整段流程：假时钟每录一条走 CLIP 秒。"""
    CLIP = 40.0

    def go(self, script, env, blocks=1, total=3, text=NAMED, after=None, cap=4500, engine="mimo"):
        clock = Clock()
        script_ = lambda n, t: (setattr(clock, "t", clock.t + self.CLIP), script(n, t))[1]      # noqa: E731
        self.e, self.log = T.Engine(script_), []
        self.after, self.runs = after, getattr(self, "runs", 0) + 1
        cache = Path(self.t.name) / f"run{self.runs}"                          # 每跑一遍用自己的缓存，不然第二遍全是复用
        for d in ("chunks", "whisper"):
            (cache / d).mkdir(parents=True)
        real = tts._Taker._clip

        def clip(tk, *a, **k):                                                 # 真跑时几条一起录、一起听写（_hear）；这里逐条录，录完就记下转写
            got = real(tk, *a, **k)
            if got:
                tk.hyps[got[0]] = self.transcribe(got[1])
            return got
        cfg = tts.VoiceConfig("mimo") if engine == "mimo" else tts.VoiceConfig("gemini", voice="v", style="s")
        self.tk = tk = tts._Taker(tts.Ledger(1.0), False, True, 1, self.log.append, T.GATE, patching=True)
        tk.engine, tk.total, tk.weights, out = self.e, total, [1.0] * total, []
        with mock.patch.object(tts, "CACHE", cache), mock.patch.object(tts._Taker, "_clip", clip), mock.patch.object(T, "TEXT", text), mock.patch.object(tts._Taker, "prefetch", NO_AHEAD), mock.patch.object(tts, "MIMO_STEP_S", cap), \
                mock.patch.object(tts, "time", SimpleNamespace(monotonic=clock.monotonic)), mock.patch.object(tts, "STARTED", 0.0), \
                mock.patch.dict(os.environ, env):
            for b in range(1, blocks + 1):
                n0, t0 = len(self.e.texts), clock.t
                takes, best, _ = tk.series(cfg, text.replace("早上好", "早上好" + "啊" * (b - 1)), 12.0, f"块{b}", b, tts._pitch_measure({"音高Hz": 165.0}, T.GATE))
                out.append({"录了": self.e.texts[n0:], "用时": clock.t - t0, "best": best, "takes": takes, "到": clock.t})
        return out

    def test_roomy_is_unchanged(self):
        """段数少、时间宽：补 1 次、3 次就成的，开关两边录的、挑的都一样。"""
        for bad in (1, 2, 4):
            f = lambda n, t: {"say": t.replace(*WRONG)} if n < bad else {}      # noqa: E731
            a, b = self.go(f, ON), self.go(f, OFF)
            self.assertEqual([x["录了"] for x in a], [x["录了"] for x in b])
            self.assertEqual([x["best"]["take"] for x in a], [x["best"]["take"] for x in b])
            self.assertFalse(a[0]["best"]["qc"]["需重录"])

    def test_stop_after_four(self):
        """同一句的同一个名字连着 4 次没念准：不再补这句，整块也只按老规矩重录 1 次（原来补 8 次、整块重录 4 次、每条底条再各补 8 次）。"""
        never = lambda n, t: {"say": t.replace(*WRONG)}      # noqa: E731
        new, old = self.go(never, ON, cap=1e9), self.go(never, OFF, cap=1e9)
        self.assertEqual([len(t) > 30 for t in new[0]["录了"]], [True] + [False] * 4 + [True])
        self.assertGreater(len(old[0]["录了"]), 30)
        self.assertTrue(any("连着 4 次" in x for x in self.log_of(never)))

    def log_of(self, f):
        self.go(f, ON, cap=1e9)
        return self.log

    def test_right_once_starts_over(self):
        """中间念准过一次（只是接不上）：不算连着，重新数。"""
        slow = {"rate": 2.0}                                                     # 念对了，但慢得接不上
        f = lambda n, t: {"say": t.replace(*WRONG)} if n in (0, 1, 2, 3, 5, 6) else slow if n == 4 else {}      # noqa: E731
        out = self.go(f, ON, cap=1e9)
        self.assertEqual(len(out[0]["录了"]), 8)
        self.assertFalse(out[0]["best"]["qc"]["需重录"])

    def test_other_reasons_do_not_count(self):
        """念对了、老是接不上：不算"名字没念准"，照旧最多试 8 次。"""
        f = lambda n, t: {"say": t.replace(*WRONG)} if n == 0 else {"rate": 2.0} if len(t) < 30 else {}      # noqa: E731
        out = self.go(f, ON, cap=1e9)
        self.assertEqual(sum(len(t) < 30 for t in out[0]["录了"]), SP.FREE_TRIES)

    def test_good_clip_still_used(self):
        """停了以后，以前念对过、留着的那条照样拿来接。"""
        self.go(lambda n, t: {}, ON, cap=1e9)
        tk, piece = self.tk, "这家公司 Anthropic 花钱买了芯片。"
        tk.worn[(1, piece, "anthropic")] = 4
        self.assertTrue(tk._worn_out(1, SP.split_units(NAMED), 1, 1))
        self.assertFalse(tk._worn_out(2, SP.split_units(NAMED), 1, 1))           # 别的段另算
        self.assertFalse(tk._worn_out(1, SP.split_units(NAMED), 2, 2))

    def test_gemini_is_unchanged(self):
        """谷歌：不查英文读音、不看时间，开关两边录的一样。"""
        bad = lambda n, t: {"say": t.replace("三件事", "几件事")} if n < 9 else {}      # noqa: E731
        a, b = self.go(bad, ON, engine="gemini"), self.go(bad, OFF, engine="gemini")
        self.assertEqual([x["录了"] for x in a], [x["录了"] for x in b])
        self.assertEqual(self.tk.worn, {})

    def test_later_blocks_get_their_turn(self):
        """01-01 那样：每一段都有一句老念不准，两个名字轮着错（连着 4 次那条管不着）。以前前几段把时间用光、后面一句也补不成；现在每一段都
        补得上，收工不比以前晚多少、也没超过 cap 加上照老规矩还要录的那几条。"""
        two = NAMED.replace("花钱买了芯片", "和 Hugging Face 花钱买了芯片")
        f = lambda n, t: {"say": t.replace("“Anthropic”", "Enterapixel") if n % 2 else t.replace("“Hugging Face”", "哈根")}      # noqa: E731
        many = lambda out: [len(x["录了"]) for x in out]      # noqa: E731
        kw = dict(blocks=8, total=8, text=two, after=two.replace("Hugging Face", "哈根"), cap=2400)
        old, new = self.go(f, OFF, **kw), self.go(f, ON, **kw)
        self.assertEqual((max(many(old)) > 30, many(old)[-4:]), (True, [2] * 4))        # 以前：前两段录了几十条，后四段各录 2 条、没补
        self.assertGreaterEqual(min(many(new)), 5)
        self.assertLessEqual(max(many(new)), 10)
        self.assertLessEqual(new[-1]["到"], 2400 + 3 * self.CLIP)


del BASE                # 只借假引擎，别把那边的测试再跑一遍

if __name__ == "__main__":
    unittest.main()
