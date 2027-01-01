#!/usr/bin/env python3
"""小米停顿分层（2027-01-02 加，开关默认关）的测试。合成的假声音，不调模型、不花钱；整集那几个要 ffmpeg。
    $PY -m unittest pipeline/test_pause_tiers.py"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tts  # noqa: E402
import tts_qc as Q  # noqa: E402

try:
    import pause_tiers as P
except ImportError:
    P = None
SR = 24000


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
         ("第一件说的是芯片，", 0.62), ("它比去年便宜了不少。\n", 0.50), ("第二件说的是模型，", 0.30), ("它比去年快了不少。", 0.80),
         ("这就是今天的新闻。", 0.3)]


class Plan(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(P, "还没有 pause_tiers.py")
        self.x, self.words, self.gaps = voice(PARTS)
        self.y, self.rec = P.adjust(self.x, text_of(PARTS), self.words)

    def after(self):
        return [round(b - a, 3) for a, b in P.quiet_runs(self.y)]

    def test_tiers(self):
        """逗号顿号收短，句末放长一点，段落更长；本来就合适的不动。"""
        p = self.after()
        self.assertEqual(len(p), len(PARTS) - 1)
        self.assertLess(p[0], 0.40)                      # 逗号 0.55
        self.assertLess(p[1], 0.35)                      # 顿号 0.50
        self.assertAlmostEqual(p[2], 0.15, delta=0.011)  # 已经短的顿号、逗号不动
        self.assertAlmostEqual(p[3], 0.25, delta=0.011)
        self.assertGreater(p[4], 0.50)                   # 句末 0.40
        self.assertLess(p[5], 0.45)                      # 逗号 0.62
        self.assertGreater(p[6], 0.70)                   # 段落 0.50
        self.assertGreater(p[6], p[4])
        self.assertAlmostEqual(p[8], 0.80, delta=0.011)  # 句末已经够长

    def test_every_change_is_capped(self):
        for z in self.rec["各处"]:
            self.assertLessEqual(z["改前"] - z["改后"], P.MOST["收短"] + 1e-6)
            self.assertLessEqual(z["改后"] - z["改前"], P.MOST["放长"] + 1e-6)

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

    def test_total_within_limit(self):
        for gap, mark in ((0.7, "，"), (0.3, "。")):
            parts = [("今天说的是甲乙丙丁" + c + mark, gap) for c in "子丑寅卯辰巳午未"]
            x, w, _ = voice(parts)
            y, rec = P.adjust(x, text_of(parts), w)
            self.assertGreater(rec["改了几处"], 3)
            self.assertLessEqual(abs(len(y) / len(x) - 1), P.TOTAL + 1e-6)


class NotSure(unittest.TestCase):
    """切不准的地方不动。"""

    def setUp(self):
        self.assertIsNotNone(P, "还没有 pause_tiers.py")

    def test_words_not_matched(self):
        x, w, _ = voice(PARTS)
        for k in w:
            k["w"] = "嗯"
        y, rec = P.adjust(x, text_of(PARTS), w)
        self.assertTrue(np.array_equal(x, y))
        self.assertEqual(rec["改了几处"], 0)

    def test_one_boundary_not_matched(self):
        x, w, _ = voice(PARTS)
        w[5]["w"] = w[6]["w"] = "是"         # 第一个逗号前两个字都听成别的：这一处不动，别处照改
        _, rec = P.adjust(x, text_of(PARTS), w)
        self.assertNotIn(0.55, [z["改前"] for z in rec["各处"]])
        self.assertGreater(rec["改了几处"], 2)

    def test_name_before_mark_misheard(self):
        """紧挨标点的英文名常被听错：往外退一个字，那里只有一个停顿就认，有两个就不动。"""
        x, w, _ = voice(PARTS)
        w[6]["w"] = "是"
        self.assertIn(0.55, [z["改前"] for z in P.adjust(x, text_of(PARTS), w)[1]["各处"]])
        parts = [("今天先看", 0.2), ("它，", 0.55), ("都和价钱有关系。", 0.3)]
        x, w, _ = voice(parts)
        w[4]["w"] = "是"
        self.assertEqual(P.adjust(x, text_of(parts), w)[1]["改了几处"], 0)

    def test_click_inside_a_pause(self):
        """停顿中间有一下很短的轻响：还算一个停顿，轻响那一点不剪。"""
        x, w, g = voice(PARTS)
        a = int((g[0][0] + 0.15) * SR)
        x[a:a + 200] += 0.02 * np.sin(np.arange(200) * 0.9)
        y, rec = P.adjust(x, text_of(PARTS), w)
        self.assertEqual(rec["各处"][0]["改前"], 0.55)
        self.assertLess(rec["各处"][0]["改后"], 0.45)
        self.assertTrue(any(np.array_equal(y[k:k + 200], x[a:a + 200]) for k in np.where(y == x[a])[0]))

    def test_two_pauses_in_reach(self):
        """标点附近有两段差不多长的静音：分不清哪段是它的，不动。"""
        parts = [("今天先看三件事", 0.45), ("哦，", 0.5), ("都和价钱有关系。", 0.3)]
        x, w, _ = voice(parts)
        w[7]["s"], w[7]["e"], w[8]["s"] = 1.5, 1.7, 1.95              # 听写把"哦"的时间给偏了，后一个字起得太早
        y, rec = P.adjust(x, text_of(parts), w)
        self.assertEqual(rec["改了几处"], 0)
        self.assertTrue(np.array_equal(x, y))

    def test_no_pause_there(self):
        parts = [("今天先看三件事，", 0.0), ("都和价钱有关系。", 0.05), ("这就是新闻。", 0.3)]
        x, w, _ = voice(parts)
        y, rec = P.adjust(x, text_of(parts), w)
        self.assertEqual(rec["改了几处"], 0)

    def test_long_paragraph_split_by_program(self):
        """一段太长时 plan_chunks 会一句一行：那个换行不是段落，按句末算。"""
        parts = [("今天先看三件事。\n", 0.5), ("都和价钱有关系。", 0.3)]
        x, w, _ = voice(parts)
        t = text_of(parts)
        para = P.adjust(x, t, w)[1]["各处"][0]
        same = P.adjust(x, t, w, paras=[t.replace("\n", "")])[1]["各处"][0]
        self.assertEqual((para["标点"], same["标点"]), ("段落", "句末"))

    def test_numbers_and_times_are_not_boundaries(self):
        self.assertEqual([k for _, k in P.pieces("一共1,000个，每个3.5元，12:30发布。就这样")], ["逗号", "逗号", "句末", None])


class Episode(unittest.TestCase):
    """整条路：关着时逐字节一样；开着时只管小米。"""
    TEXT = "## 开场\n\n" + text_of(PARTS).replace("\n", "\n\n") + "\n"

    def go(self, d, env, engine="mimo", words=None):
        x, w, _ = voice(PARTS)
        import test_sentence_patch as T

        class Engine:
            def synthesize(self_, text, *a, **k):
                return T.wav_bytes(x), {"engine": engine, "seconds_audio": round(len(x) / SR, 2), "seconds_wall": 0.0, "cost_usd": 0.0, "finish_reason": "STOP"}
        cfg = tts.VoiceConfig("mimo") if engine == "mimo" else tts.VoiceConfig("gemini", voice="v", style="s")
        ok = {"通过": True, "字错率": 0.0, "念错": [], "数字不符": []}
        asked = []

        def tw(path, *a, **k):
            asked.append(str(path))
            if words == "坏":
                raise RuntimeError("听写坏了")
            return [dict(v) for v in w]
        with mock.patch.object(tts, "CACHE", Path(d) / "cache"), mock.patch.object(tts, "_engine", lambda c: Engine()), \
                mock.patch.object(tts, "prune_cache", lambda: None), mock.patch.object(Q, "transcribe_words", tw), \
                mock.patch.object(Q, "transcribe", lambda *a, **k: text_of(PARTS)), \
                mock.patch.object(Q, "transcribe_many", lambda ps, *a, **k: [text_of(PARTS)] * len(ps), create=True), \
                mock.patch.dict(os.environ, {"FD_PAUSE_TIERS": env}):
            tts.make_episode(self.TEXT, cfg, Path(d) / "out", qc=True, timbre=False, tempo=False, level=False, pitch_ref=None,
                             ledger=tts.Ledger(9), log=lambda *_: None)
        q = json.loads((Path(d) / "out" / "qc.json").read_text(encoding="utf-8"))
        return hashlib.sha1((Path(d) / "out" / "episode.mp3").read_bytes()).hexdigest(), q, asked

    def test_off_same_as_before(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b, tempfile.TemporaryDirectory() as c:
            off, q, asked = self.go(a, "off")
            self.assertEqual(asked, [])
            self.assertNotIn("停顿分层", json.dumps(q, ensure_ascii=False))
            unset, _, _ = self.go(b, "")                         # 没写环境变量：看 fd_开关.json，默认关
            self.assertEqual(off, unset)
            on, q, asked = self.go(c, "on")
            self.assertNotEqual(off, on)
            self.assertEqual(len(asked), 1)
            self.assertGreater(q["各块"][0]["停顿分层"]["改了几处"], 3)
            self.assertIn("停顿分层", q["整集"])

    def test_google_never(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            self.assertEqual(self.go(a, "off", "gemini")[0], self.go(b, "on", "gemini")[0])

    def test_failure_keeps_original(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            off = self.go(a, "off")[0]
            on, q, _ = self.go(b, "on", words="坏")
            self.assertEqual(off, on)
            self.assertIn("听写坏了", q["各块"][0]["停顿分层"]["没做"])

    def test_old_word_times_not_reused(self):
        """同一个键的录音重录过、上次的逐词时间还留着：那是旧录音的，不能拿来用。"""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tts, "CACHE", Path(d)):
            raw, old, asked = Path(d) / "k.wav", Path(d) / "whisper" / "k" / "k_words.json", []
            old.parent.mkdir(parents=True)
            old.write_text("{}")
            raw.write_bytes(b"x")
            os.utime(old, (1000, 1000))

            def tw(p, work, *a, **k):
                asked.append(Path(work))
                return []
            with mock.patch.object(Q, "transcribe_words", tw), mock.patch.object(tts.PT, "adjust_file", lambda src, *a: (src, {"标点处": 0, "改了几处": 0, "没把握不动": 0, "长度变化": 0.0})):
                tts._pause_tiers({"raw": raw, "key": "k"}, "字", ["字"], Path(d) / "o.wav", lambda *_: None)
                os.utime(raw, (900, 900))
                tts._pause_tiers({"raw": raw, "key": "k"}, "字", ["字"], Path(d) / "o.wav", lambda *_: None)
            self.assertNotEqual(asked[0], old.parent)
            self.assertEqual(asked[1], old.parent)

    def test_no_time_left(self):
        with tempfile.TemporaryDirectory() as a, mock.patch.object(tts, "MIMO_STEP_S", -1):
            _, q, asked = self.go(a, "on")
            self.assertEqual(asked, [])
            self.assertIn("时间", q["各块"][0]["停顿分层"]["没做"])

    def test_switch_file_says_off(self):
        d = json.loads((Path(tts.__file__).resolve().parents[1] / "fd_开关.json").read_text(encoding="utf-8"))
        self.assertEqual(d["小米停顿分层"], "关")
        self.assertIn("小米停顿分层_是什么", d)


if __name__ == "__main__":
    unittest.main()
