#!/usr/bin/env python3
"""小米停顿分层（2027-01-02 加，同日重做；用户 2027-01-01 定"开，逗号略收"）的测试。合成的假声音，不调模型、不花钱；整集那几个要 ffmpeg。
    $PY -m unittest pipeline/test_pause_tiers.py"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pause_tiers as P  # noqa: E402
import podcast_mix as M  # noqa: E402
import tts  # noqa: E402
import tts_qc as Q  # noqa: E402

SR = 24000
# 01-01 成品里量到的停顿（秒，减掉底乐以后量的；只有长短，没有文字）
END = [0.33, 0.45, 0.57, 0.76, 0.82, 0.21, 0.38, 0.49, 0.52, 0.55, 0.58, 0.6, 0.63, 0.7, 0.78, 0.8, 0.95, 0.3, 0.41, 0.66]
PARA = [0.47, 0.61, 0.69, 0.84, 0.94, 0.28, 0.55, 0.63, 0.66, 0.72, 0.79, 1.3]
COMMA = [0.1, 0.12, 0.14, 0.17, 0.2, 0.21, 0.22, 0.24, 0.26, 0.27, 0.28, 0.29, 0.3, 0.31, 0.33, 0.35, 0.37, 0.38, 0.42, 0.45, 0.5, 0.55, 0.62, 0.73]


def voice(parts, seed=0):
    """parts＝[(一小句, 后面停多少秒)]：每个字 0.2 秒的"人声"，停顿里是很轻的底噪。返回 (音频, 逐词时间, 各停顿起止秒)。"""
    rng = np.random.default_rng(seed)
    out, words, gaps, t = [], [], [], 0.0
    for s, gap in parts:
        for c in s:
            if c not in "，。、！？；：\n”“":
                n = int(0.2 * SR)
                out.append(0.3 * np.sin(2 * np.pi * 180 * np.arange(n) / SR) + 0.02 * rng.standard_normal(n))
                words.append({"w": c, "s": round(t, 3), "e": round(t + 0.2, 3)})
                t += 0.2
        n = int(round(gap * SR))
        out.append(1e-4 * rng.standard_normal(n))
        gaps.append((t, t + n / SR))
        t += n / SR
    return np.concatenate(out), words, gaps


def text_of(parts):
    return "".join(s for s, _ in parts)


PARTS = [("今天先看三件事，", 0.55), ("芯片、", 0.5), ("模型、", 0.15), ("机器人，", 0.25), ("都和价钱有关系。", 0.40),
         ("第一件说的是芯片，", 0.62), ("它比去年便宜了不少。\n", 0.70), ("第二件说的是模型，", 0.30), ("它比去年快了不少。", 0.65),
         ("它还更省电。", 0.35), ("这就是今天的新闻。", 0.3)]


def adjust(x, text, words, paras=None, scale=1.0, commas=False):
    """一条录音从头做到尾。"""
    found = P.find(x, text, words, paras)
    pairs = [(k, p) for k, p, _, _ in found["停顿"]]
    add = P.lift(pairs, scale)
    if commas:
        add = [a + c for a, c in zip(add, P.trim(pairs, [P.room(a, b) for _, _, a, b in found["停顿"]])[1])]
    return P.stretch(x, [(a, b, d) for (_, _, a, b), d in zip(found["停顿"], add)]), found, add


class Lift(unittest.TestCase):
    """放多少：只看长短，不看音频。"""

    def spread_kept(self, pairs, scale=1.0):
        add = P.lift(pairs, scale)
        for kind in ("句末", "段落"):
            p = np.array([v for k, v in pairs if k == kind])
            q = np.array([v + d for (k, v), d in zip(pairs, add) if k == kind])
            if len(p):
                self.assertGreaterEqual(q.std(), p.std() - 1e-9)
                i = np.argsort(p, kind="stable")
                self.assertTrue((np.diff(q[i]) >= -P.LEAST - 1e-9).all(), "长短次序变了")
        return add

    def test_real_issue(self):
        """01-01 的长短：句末、段落都放长一些，差别没缩小，次序没变，平均加得不多。"""
        pairs = [("句末", v) for v in END] + [("段落", v) for v in PARA]
        add = self.spread_kept(pairs)
        self.assertTrue(all(d >= 0 for d in add))
        self.assertTrue(0.05 < np.mean(add[:len(END)]) < 0.12)
        self.assertTrue(0.10 < np.mean(add[len(END):]) < 0.22)
        after = sorted(round(v + d, 2) for (_, v), d in zip(pairs, add))
        self.assertGreater(len(set(after)), len(after) * 0.7)        # 没挤成一堆

    def test_any_mix_of_lengths(self):
        """随便什么分布都守得住：差别不缩小、次序不变；时长不够、只放几成时也一样。"""
        rng = np.random.default_rng(1)
        for _ in range(200):
            n = int(rng.integers(1, 30))
            pairs = [(str(rng.choice(["句末", "段落", "逗号", "顿号"])), float(v)) for v in np.round(rng.gamma(4, 0.17, n) + 0.1, 2)]
            self.spread_kept(pairs, float(rng.choice([1.0, 0.6, 0.25])))

    def test_long_enough_untouched(self):
        for kind, (_, _, line) in P.LIFT.items():
            self.assertEqual(P.lift([(kind, line), (kind, line + 0.4)]), [0.0, 0.0])

    def test_order_cannot_flip(self):
        """改参数的人容易踩的坑：最多放长的秒数超过后面那段斜坡的宽度，短的会反超长的。"""
        for most, peak, line in P.LIFT.values():
            self.assertLess(most, line - peak)

    def test_commas_never_touched(self):
        self.assertEqual(P.lift([(k, v) for k in ("逗号", "顿号") for v in (0.12, 0.3, 0.6, 0.9)]), [0.0] * 8)

    def test_same_input_same_output(self):
        pairs = [("句末", v) for v in END]
        self.assertEqual(P.lift(pairs), P.lift(pairs))

    def test_shortest_get_least(self):
        """最短的几处是顺着往下说，谷歌也这样：只加一点点。"""
        add = P.lift([("句末", v) for v in END])
        self.assertLess(add[END.index(0.21)], 0.03)
        self.assertGreater(add[END.index(0.63)], 0.08)


class Trim(unittest.TestCase):
    """逗号略收（开关写"开，逗号略收"才做）：往谷歌那边靠一点，不往一条线上拉。"""
    PAIRS = [("逗号", v) for v in COMMA]

    def kept(self, pairs, rooms):
        """哪种分布都要守住的几条。"""
        share, cut = P.trim(pairs, rooms)
        self.assertEqual(share > 0, any(cut))
        self.assertAlmostEqual(share * 20, round(share * 20))
        most, start = P.TRIM["逗号"][:2]
        for (k, v), r, c in zip(pairs, rooms, cut):
            self.assertLessEqual(c, 0)
            self.assertLessEqual(-c, max(0.0, min(most, r)) + 1e-9)
            if c:
                self.assertEqual(k, "逗号")
                self.assertGreater(v, start)
                self.assertGreaterEqual(v + c, start - 1e-9)        # 收完还有 0.2 秒以上，听得出是停顿
        p = np.array([v for k, v in pairs if k == "逗号"])
        q = np.array([v + c for (k, v), c in zip(pairs, cut) if k == "逗号"])
        if any(cut):
            self.assertGreaterEqual(q.std(), P.SPREAD - 1e-9)
        i = np.argsort(p, kind="stable")
        self.assertTrue((np.diff(q[i]) >= -P.LEAST - 1e-9).all(), "长短次序变了")
        return cut

    def test_real_issue(self):
        cut = self.kept(self.PAIRS, [1.0] * len(COMMA))
        after = np.array([v + c for v, c in zip(COMMA, cut)])
        self.assertLess(np.median(after), np.median(COMMA) - 0.03)
        self.assertTrue(all(c == 0 for v, c in zip(COMMA, cut) if v <= 0.2 or v >= 0.7))
        self.assertTrue(0.05 <= max(-c for c in cut) <= 0.08)
        self.assertGreater(len(set(np.round(after, 2))), len(after) * 0.6)      # 没挤成一堆

    def test_any_mix_of_lengths(self):
        rng = np.random.default_rng(2)
        did = 0
        for _ in range(200):
            n = int(rng.integers(1, 60))
            pairs = [(str(rng.choice(["句末", "段落", "逗号", "逗号", "顿号"])), float(v)) for v in np.round(rng.gamma(5, 0.065, n) + 0.05, 2)]
            did += any(self.kept(pairs, [float(v) for v in rng.uniform(-0.01, 0.4, n)]))
        self.assertGreater(did, 50)

    def test_already_even(self):
        """本来就比谷歌齐：再收就更齐了，一处不收。"""
        self.assertEqual(P.trim([("逗号", v) for v in (0.25, 0.3, 0.35, 0.4)] * 5, [1.0] * 20), (0.0, [0.0] * 20))

    def test_share_is_told(self):
        """收了几成要报出来：标准差够就是 1.0，压着线就是几成，静音都不够、一处没收是 0。"""
        rooms = [1.0] * len(COMMA)
        self.assertEqual(P.trim(self.PAIRS, rooms)[0], 1.0)
        tight = np.std([v for _, v in self.PAIRS]) - 0.002
        with mock.patch.object(P, "SPREAD", tight):
            share, cut = P.trim(self.PAIRS, rooms)
        self.assertTrue(0 < share < 1)
        self.assertLess(-sum(cut), -sum(P.trim(self.PAIRS, rooms)[1]))
        self.assertEqual(P.trim(self.PAIRS, [0.0] * len(COMMA)), (0.0, [0.0] * len(COMMA)))

    def test_others_never(self):
        self.assertEqual(P.trim([(k, v) for k in ("顿号", "句末", "段落") for v in (0.12, 0.3, 0.6, 1.2)], [1.0] * 12), (0.0, [0.0] * 12))

    def test_order_cannot_flip(self):
        """改参数的人容易踩的坑：收得比那段坡还多，长的会反而短过短的。"""
        most, start, full, less, none = P.TRIM["逗号"]
        self.assertTrue(most < full - start and start < full <= less < none)

    def test_little_silence(self):
        """静音太短收不动的那一处不动，比它长的也不会被收得比它还短。"""
        rooms = [0.0 if v == 0.33 else 1.0 for v in COMMA]
        cut = self.kept(self.PAIRS, rooms)
        self.assertEqual(cut[COMMA.index(0.33)], 0.0)
        self.assertGreaterEqual(0.35 + cut[COMMA.index(0.35)], 0.33 - 1e-9)


class Switch(unittest.TestCase):
    """开关三档：关、开、开，逗号略收。环境变量优先。"""

    def read(self, env, file):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "s.json"
            f.write_text(json.dumps({} if file is None else {P.KEY: file}, ensure_ascii=False), encoding="utf-8")
            with mock.patch.object(Q, "SWITCH_FILE", f), mock.patch.dict(os.environ, {P.ENV: env}):
                return P.switch()[0]

    def test_values(self):
        for env, file, want in (("", "关", ""), ("", None, ""), ("", "不知道", ""), ("", "开", "开"), ("", "开，逗号略收", "开，逗号略收"),
                                ("", "开,逗号略收", "开，逗号略收"), ("off", "开，逗号略收", ""), ("on", "开，逗号略收", "开"), ("comma", "关", "开，逗号略收"),
                                ("开，逗号略收", "开", "开，逗号略收"), ("认不出", "开，逗号略收", "开，逗号略收"), ("认不出", "关", "")):
            self.assertEqual(self.read(env, file), want, (env, file))


class Fit(unittest.TestCase):
    """整期不能因为停顿超线。"""
    PAIRS = [("句末", v) for v in END] + [("段落", v) for v in PARA]

    def test_plenty_of_room(self):
        scale, add = P.fit(self.PAIRS, lambda add: 700 + sum(add), 880, 600)
        self.assertEqual(scale, 1.0)
        self.assertEqual(add, P.lift(self.PAIRS))

    def test_little_room(self):
        full = sum(P.lift(self.PAIRS))
        scale, add = P.fit(self.PAIRS, lambda add: 879 + sum(add), 880, 700)
        self.assertTrue(0 < scale < 1)
        self.assertLessEqual(879 + sum(add), 880)
        self.assertGreater(sum(add), 0.3)
        self.assertLess(sum(add), full)

    def test_no_room(self):
        self.assertEqual(P.fit(self.PAIRS, lambda add: 881 + sum(add), 880, 700), (0.0, [0.0] * len(self.PAIRS)))

    def test_music_snaps_to_beat(self):
        """转场要对拍子，人声多 0.1 秒，成片可能多出大半拍：按真排法算，不按加了几秒算。"""
        total = lambda add: 879.5 + (0.6 if sum(add) > 0.5 else 0)          # noqa: E731
        scale, add = P.fit(self.PAIRS, total, 880, 700)
        self.assertLessEqual(total(add), 880)
        self.assertGreater(scale, 0)

    def test_share_of_voice(self):
        """停顿再多，整期人声也最多长 TOTAL。"""
        many = [("段落", 0.8)] * 100
        _, add = P.fit(many, lambda add: 100.0, 880, 300)
        self.assertLessEqual(sum(add), 300 * P.TOTAL + 1e-6)
        self.assertGreater(sum(add), 300 * P.TOTAL * 0.8)

    def test_commas_make_room(self):
        """逗号省下的秒数算进去，句末、段落就能多放几成；成片还是不过线。"""
        pairs = self.PAIRS + [("逗号", v) for v in COMMA]
        _, cut = P.trim(pairs, [1.0] * len(pairs))
        self.assertLess(sum(cut), -0.5)
        total = lambda add: 879.5 + sum(add)          # noqa: E731
        plain, _ = P.fit(pairs, total, 880, 700)
        scale, add = P.fit(pairs, total, 880, 700, cut)
        self.assertGreater(scale, plain)
        self.assertLessEqual(total(add), 880)
        self.assertEqual(add[len(self.PAIRS):], cut[len(self.PAIRS):])

    def test_commas_cut_even_when_nothing_else_fits(self):
        pairs = [("句末", 0.6), ("逗号", 0.4)]
        self.assertEqual(P.fit(pairs, lambda add: 890 + sum(add), 880, 700, [0.0, -0.05]), (0.0, [0.0, -0.05]))


class Audio(unittest.TestCase):
    def setUp(self):
        self.x, self.words, self.gaps = voice(PARTS)
        self.y, self.found, self.add = adjust(self.x, text_of(PARTS), self.words)

    def test_places(self):
        p = [round(b - a, 3) for a, b in P.quiet_runs(self.y)]
        was = [g for _, g in PARTS[:-1]]
        self.assertEqual(len(p), len(was))
        for i, mark in enumerate("逗顿顿逗句逗段逗句句"):
            if mark in "逗顿":
                self.assertAlmostEqual(p[i], was[i], delta=0.011)
            else:
                self.assertGreater(p[i], was[i] + 0.02)
        self.assertGreater(p[6] - was[6], p[4] - was[4])

    def test_speech_untouched(self):
        """人声一个样本都不动：每段说话连同两头各 50 毫秒，原样出现在新音频里，次序也不变。"""
        keep, pos = int(0.05 * SR), 0
        starts = [0.0] + [b for _, b in self.gaps[:-1]]
        for a, (b, _) in zip(starts, self.gaps):
            i, j = max(0, int(round(a * SR)) - keep), int(round(b * SR)) + keep
            seg = self.x[i:j]
            k = next((k for k in np.where(self.y[pos:] == seg[0])[0] if np.array_equal(self.y[pos + k:pos + k + len(seg)], seg)), None)
            self.assertIsNotNone(k, (a, b))
            pos += k + 1

    def test_seams_smooth(self):
        """接缝没有跳变：停顿里相邻两个样本的差不比原来的底噪大。"""
        was = max(np.abs(np.diff(self.x[int((a + .05) * SR):int((b - .05) * SR)])).max() for a, b in self.gaps if b - a > .12)
        now = max(np.abs(np.diff(self.y[int((a + .05) * SR):int((b - .05) * SR)])).max() for a, b in P.quiet_runs(self.y))
        self.assertLessEqual(now, was * 1.2)

    def test_commas_trimmed(self):
        """逗号略收：逗号短一点，顿号不动，别处和只写"开"时一样；人声一个样本都不少。"""
        with mock.patch.object(P, "SPREAD", 0.0):                # 这段假声音只有几个逗号，标准差的下限另有测试
            y, _, add = adjust(self.x, text_of(PARTS), self.words, commas=True)
        was, one, two = ([round(b - a, 3) for a, b in P.quiet_runs(v)] for v in (self.x, self.y, y))
        got = ""
        for i, mark in enumerate("逗顿顿逗句逗段逗句句"):
            if mark == "逗":
                self.assertTrue(was[i] - P.TRIM["逗号"][0] - 0.011 <= two[i] <= was[i] + 1e-9, i)
                got += "收" if two[i] < was[i] - 0.02 else "没"
            else:
                self.assertAlmostEqual(two[i], one[i], delta=0.011)
        self.assertEqual(got, "收收收收")
        self.assertAlmostEqual((len(y) - len(self.x)) / SR, sum(add), delta=0.001 * len(add))
        keep, pos = int(0.05 * SR), 0
        for a, (b, _) in zip([0.0] + [b for _, b in self.gaps[:-1]], self.gaps):
            seg = self.x[max(0, int(round(a * SR)) - keep):int(round(b * SR)) + keep]
            k = next((k for k in np.where(y[pos:] == seg[0])[0] if np.array_equal(y[pos + k:pos + k + len(seg)], seg)), None)
            self.assertIsNotNone(k, (a, b))
            pos += k + 1
        jump = max(np.abs(np.diff(y[int((a + .05) * SR):int((b - .05) * SR)])).max() for a, b in P.quiet_runs(y))
        old = max(np.abs(np.diff(self.x[int((a + .05) * SR):int((b - .05) * SR)])).max() for a, b in self.gaps if b - a > .12)
        self.assertLessEqual(jump, old * 1.2)

    def test_never_cut_into_speech(self):
        """要收的比静音还长：只收到两头各留 50 毫秒为止。"""
        a, b = self.gaps[3]
        y = P.stretch(self.x, [(a, b, -0.5)])
        self.assertAlmostEqual((len(self.x) - len(y)) / SR, P.room(a, b), delta=0.001)
        self.assertGreater(b - a - (len(self.x) - len(y)) / SR, 0.1)
        self.assertIs(P.stretch(self.x, [(a, a + 0.11, -0.05)]), self.x)

    def test_length_is_what_was_planned(self):
        self.assertAlmostEqual((len(self.y) - len(self.x)) / SR, sum(self.add), delta=0.001 * len(self.add))

    def test_click_inside_a_pause(self):
        """停顿中间有一下很短的轻响：还算一个停顿，轻响那一点不动。"""
        x, w, g = voice(PARTS)
        a = int((g[4][0] + 0.15) * SR)
        x[a:a + 200] += 0.02 * np.sin(np.arange(200) * 0.9)
        y, found, _ = adjust(x, text_of(PARTS), w)
        self.assertEqual([round(p, 2) for k, p, _, _ in found["停顿"] if k == "句末"][0], 0.40)
        self.assertTrue(any(np.array_equal(y[k:k + 200], x[a:a + 200]) for k in np.where(y == x[a])[0]))


class NotSure(unittest.TestCase):
    """对不准的地方不动。"""

    def find(self, parts, change=None, paras=None):
        x, w, _ = voice(parts)
        if change:
            change(w)
        return P.find(x, text_of(parts), w, paras)

    def test_words_not_matched(self):
        def change(w):
            for k in w:
                k["w"] = "嗯"
        found = self.find(PARTS, change)
        self.assertEqual(found["停顿"], [])
        self.assertEqual(found["没把握"], len(PARTS) - 1)

    def test_one_boundary_not_matched(self):
        def change(w):
            w[5]["w"] = w[6]["w"] = "是"
        got = [round(p, 2) for _, p, _, _ in self.find(PARTS, change)["停顿"]]
        self.assertNotIn(0.55, got)
        self.assertEqual(len(got), len(PARTS) - 2)

    def test_name_before_mark_misheard(self):
        """紧挨标点的英文名常被听错：往外退一个字，那里只有一个停顿就认，有两个就不动。"""
        self.assertIn(0.55, [round(p, 2) for _, p, _, _ in self.find(PARTS, lambda w: w[6].update(w="是"))["停顿"]])
        parts = [("今天先看", 0.2), ("它，", 0.55), ("都和价钱有关系。", 0.3)]
        self.assertEqual(self.find(parts, lambda w: w[4].update(w="是"))["停顿"], [])

    def test_two_pauses_in_reach(self):
        """标点附近有两段差不多长的静音：分不清哪段是它的，不动。"""
        def change(w):
            w[7]["s"], w[7]["e"], w[8]["s"] = 1.5, 1.7, 1.95
        self.assertEqual(self.find([("今天先看三件事", 0.45), ("哦，", 0.5), ("都和价钱有关系。", 0.3)], change)["停顿"], [])

    def test_no_pause_there(self):
        found = self.find([("今天先看三件事，", 0.0), ("都和价钱有关系。", 0.05), ("这就是新闻。", 0.3)])
        self.assertEqual((found["停顿"], found["本来没停"]), ([], 2))

    def test_long_paragraph_split_by_program(self):
        """一段太长时 plan_chunks 会一句一行：那个换行不是段落，按句末算。"""
        parts = [("今天先看三件事。\n", 0.5), ("都和价钱有关系。", 0.3)]
        self.assertEqual(self.find(parts)["停顿"][0][0], "段落")
        self.assertEqual(self.find(parts, paras=[text_of(parts).replace("\n", "")])["停顿"][0][0], "句末")

    def test_numbers_and_times_are_not_boundaries(self):
        self.assertEqual([k for _, k in P.pieces("一共1,000个，每个3.5元，12:30发布。就这样")], ["逗号", "逗号", "句末", None])


class Episode(unittest.TestCase):
    """整条路：关着时逐字节一样；开着时只管小米的播客，成片不超线。"""
    TEXT = "## 开场\n\n" + text_of(PARTS).replace("\n", "\n\n") + "\n\n## 结尾\n\n" + text_of(PARTS).replace("\n", "\n\n") + "\n"

    def go(self, d, env, engine="mimo", words=None, other=600.0, duration=True, rate=None):
        """other＝假的声音包：成片＝人声＋这么多秒。"""
        x, w, _ = voice(PARTS)
        import test_sentence_patch as T
        secs = round(len(x) / SR, 2)

        class Engine:
            def synthesize(self_, text, *a, **k):
                return T.wav_bytes(x), {"engine": engine, "seconds_audio": secs, "seconds_wall": 0.0, "cost_usd": 0.0, "finish_reason": "STOP"}
        cfg = tts.VoiceConfig("mimo") if engine == "mimo" else tts.VoiceConfig("gemini", voice="v", style="s")
        asked = []

        def tw(items, timeout=None):
            asked.append([str(p) for p, _ in items])
            if words == "坏":
                raise RuntimeError("听写坏了")
            return {str(p): [dict(v) for v in w] for p, _ in items}
        with mock.patch.object(tts, "CACHE", Path(d) / "cache"), mock.patch.object(tts, "_engine", lambda c: Engine()), \
                mock.patch.object(tts, "prune_cache", lambda: None), mock.patch.object(Q, "transcribe_words_many", tw, create=True), \
                mock.patch.object(Q, "transcribe", lambda *a, **k: text_of(PARTS)), \
                mock.patch.object(Q, "reference_for", lambda *a, **k: {"语速": rate or 4.48}), \
                mock.patch.object(M, "package_seconds", lambda chap, *a, **k: sum(s for _, s in chap) + other), \
                mock.patch.dict(os.environ, {"FD_PAUSE_TIERS": env}):
            tts.make_episode(self.TEXT, cfg, Path(d) / "out", qc=True, timbre=False, tempo=bool(rate), level=False, pitch_ref=None,
                             duration={"区间分钟": [5, 15], "声音包": "v3"} if duration else None,
                             ledger=tts.Ledger(9), log=lambda *_: None)
        q = json.loads((Path(d) / "out" / "qc.json").read_text(encoding="utf-8"))
        return hashlib.sha1((Path(d) / "out" / "episode.mp3").read_bytes()).hexdigest(), q, asked

    DONE = {}

    def run_it(self, *a, **k):
        """同样的参数只真跑一次。"""
        key = json.dumps([a, k], sort_keys=True) + f"{tts.TIERS_UNTIL} {P.SPREAD}"
        if key not in self.DONE:
            with tempfile.TemporaryDirectory() as d:
                self.DONE[key] = self.go(d, *a, **k)
        return self.DONE[key]

    def test_off_same_as_before(self):
        off, q, asked = self.run_it("off")
        self.assertEqual(asked, [])
        self.assertNotIn("停顿分层", json.dumps(q, ensure_ascii=False))
        self.assertEqual(self.run_it("comma")[0], self.run_it("")[0])      # 没写环境变量：看 fd_开关.json，用户定的是"开，逗号略收"
        on, q, asked = self.run_it("on")
        self.assertNotEqual(off, on)
        self.assertEqual([len(a) for a in asked], [2])       # 各块一次听完，不是一块一个进程
        t = q["整集"]["停顿分层"]
        self.assertEqual(t["放几成"], 1.0)
        self.assertTrue(0 < t["人声变长"] <= P.TOTAL)
        self.assertGreaterEqual(t["改后"]["句末"]["标准差"], t["改前"]["句末"]["标准差"])
        self.assertEqual(t["改后"]["逗号"], t["改前"]["逗号"])
        self.assertTrue(all("停顿分层" in r for r in q["各块"]))
        self.assertNotIn("收", json.dumps(t, ensure_ascii=False) + json.dumps([r["停顿分层"] for r in q["各块"]], ensure_ascii=False))

    def test_commas(self):
        """"开，逗号略收"：逗号也收，省下的时间算进成片；和只写"开"的输出不同、不共用工作目录。"""
        with mock.patch.object(P, "SPREAD", 0.0):
            mp3, q, _ = self.run_it("comma")
        self.assertNotIn(mp3, (self.run_it("off")[0], self.run_it("on")[0]))
        t, was = q["整集"]["停顿分层"], self.run_it("on")[1]["整集"]["停顿分层"]
        self.assertEqual((t["逗号收了几成"], t["逗号收短几处"]), (1.0, 8))
        self.assertLess(t["改后"]["逗号"]["中位"], t["改前"]["逗号"]["中位"])
        self.assertEqual(t["改后"]["句末"], was["改后"]["句末"])
        self.assertEqual((t["改后"].get("顿号"), t["一共放长秒"]), (t["改前"].get("顿号"), was["一共放长秒"]))
        self.assertAlmostEqual(was["成片预计秒"][1] - t["成片预计秒"][1], t["逗号一共收短秒"], delta=0.11)
        rows = [z for r in q["各块"] for z in r["停顿分层"]["收短"]]
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(z["标点"] == "逗号" and z["改后"] < z["改前"] for z in rows))
        secs = [sum(r["秒数"] for r in v["各块"]) for v in (self.run_it("on")[1], q)]
        self.assertAlmostEqual(secs[0] - secs[1], t["逗号一共收短秒"], delta=0.15)

    def test_commas_near_the_line(self):
        """离线只剩一点：逗号省下的拿去放长句末、段落，比只写"开"放得多，仍不过线。"""
        voice_s = sum(r["秒数"] for r in self.run_it("off")[1]["各块"])
        with mock.patch.object(P, "SPREAD", 0.0):
            q = self.run_it("comma", other=880 - voice_s - 0.25)[1]
        plain = self.run_it("on", other=880 - voice_s - 0.25)[1]
        self.assertGreater(q["整集"]["停顿分层"]["放几成"], plain["整集"]["停顿分层"]["放几成"])
        self.assertLessEqual(q["整集"]["时长把关"]["配完按实际"]["时长分钟"] * 60, 880.35)

    def test_never_over_the_line(self):
        """离 15 分钟越近放得越少，到 14 分 40 秒就不放；绝不因为停顿超过这条线。"""
        voice_s = sum(r["秒数"] for r in self.run_it("off")[1]["各块"])
        off = self.run_it("off")[0]
        for room, same in ((0.25, False), (-1.0, True), (-15.0, True)):
            mp3, q, _ = self.run_it("on", other=880 - voice_s - room)
            self.assertEqual(mp3 == off, same, room)
            total = q["整集"]["时长把关"]["配完按实际"]["时长分钟"] * 60
            self.assertLessEqual(total, max(880, 880 - room) + 0.35)          # 记录只写到 0.01 分钟
            self.assertTrue(q["整集"]["停顿分层"]["放几成"] < 1)

    def test_speed_change_counted(self):
        """这一块后面还要放慢：停顿也会跟着拉长，按放慢以后的长短算。"""
        q = self.run_it("on", rate=3.0)[1]
        tempo = q["各块"][0]["语速微调"]["用了变速"]
        self.assertLess(tempo, 0.95)
        t = q["整集"]["停顿分层"]["改前"]["句末"]
        self.assertAlmostEqual(t["中位"], 0.40 / tempo, delta=0.02)

    def test_google_never(self):
        self.assertEqual(self.run_it("off", "gemini")[0], self.run_it("on", "gemini")[0])

    def test_narration_never(self):
        """视频旁白没有播客那种成片时长可估，视频过 180 秒会整个停下：不做。"""
        off = self.run_it("off", duration=False)[0]
        on, q, asked = self.run_it("on", duration=False)
        self.assertEqual((off, asked), (on, []))
        self.assertNotIn("停顿分层", json.dumps(q, ensure_ascii=False))

    def test_failure_keeps_original(self):
        off = self.run_it("off")[0]
        on, q, _ = self.run_it("on", words="坏")
        self.assertEqual(off, on)
        self.assertIn("听写坏了", q["整集"]["停顿分层"]["没做"])

    def test_no_time_left(self):
        off = self.run_it("off")[0]
        with mock.patch.object(tts, "TIERS_UNTIL", -1):
            on, q, asked = self.run_it("on")
        self.assertEqual((off, asked), (on, []))
        self.assertIn("时间", q["整集"]["停顿分层"]["没做"])

    def test_switch_file_says_comma(self):
        d = json.loads((Path(tts.__file__).resolve().parents[1] / "fd_开关.json").read_text(encoding="utf-8"))
        self.assertEqual(d["小米停顿分层"], P.COMMAS)
        self.assertNotIn("等用户", d["小米停顿分层_是什么"])
        self.assertIn("开，逗号略收", d["小米停顿分层_是什么"])


class WordsMany(unittest.TestCase):
    def test_old_times_not_reused(self):
        """录音比上次的逐词时间新：那是旧录音的，重听；没变过的直接读。"""
        with tempfile.TemporaryDirectory() as d:
            seg = {"segments": [{"words": [{"word": "好", "start": 0, "end": 1}]}]}
            a, b = Path(d) / "a.wav", Path(d) / "b.wav"
            for p, t in ((a, 2000), (b, 500)):
                p.write_bytes(b"x")
                (Path(d) / f"{p.stem}_words.json").write_text(json.dumps(seg))
                os.utime(p, (t, t))
                os.utime(Path(d) / f"{p.stem}_words.json", (1000, 1000))
            heard = []

            def run(cmd, input=None, **k):
                heard.extend(json.loads(input))
                self.assertEqual(k.get("timeout"), 60)
                (Path(d) / "a_words.json").write_text(json.dumps(dict(seg, text="新")))
                return mock.Mock(stderr="", stdout="")
            with mock.patch.object(Q.subprocess, "run", run):
                got = Q.transcribe_words_many([(a, d), (b, d)], timeout=60)
            self.assertEqual([h[0] for h in heard], [str(a)])
            self.assertEqual(got[str(b)], [{"w": "好", "s": 0.0, "e": 1.0}])


class SaveTimes(unittest.TestCase):
    """2027-01-02：选用那几条的逐句时间随整期存一份，接着跑换了机器也能定位"听这一段"。"""

    def test_save(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tts, "CACHE", Path(d) / "缓存"):
            raw, out = Path(d) / "abc.wav", Path(d) / "期"
            out.mkdir()
            x = np.concatenate([np.zeros(12000), 0.3 * np.sin(np.arange(24000) / 10)])
            with wave.open(str(raw), "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
                w.writeframes((x * 32767).astype("<i2").tobytes())
            t = tts.CACHE / "whisper" / "abc" / "abc_whisper.json"
            t.parent.mkdir(parents=True)
            t.write_text(json.dumps({"segments": [{"start": 0.5, "end": 1.5, "text": "早上好。", "words": []}]}), encoding="utf-8")
            rows = [{"选用第几条": 2, "各条": [{"原始音频": "/没有/x.wav"}, {"原始音频": str(raw)}]},
                    {"选用第几条": 1, "各条": [{"原始音频": "/没有/x.wav"}]}, {"各条": []}]
            self.assertEqual(tts.save_times(out, rows), 1)
            got = json.loads((out / tts.TIMES).read_text(encoding="utf-8"))
            self.assertEqual(got, {"abc": {"开口秒": 0.5, "句": [[0.5, 1.5, "早上好。"]]}})
            said = []
            self.assertEqual(tts.save_times(Path(d) / "没有这个目录", rows, said.append), 0)      # 存不成只说一声
            self.assertEqual(len(said), 1)


if __name__ == "__main__":
    unittest.main()
