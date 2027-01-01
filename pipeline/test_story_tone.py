#!/usr/bin/env python3
"""小米的情绪词写法（分人写）、按每条新闻定语气（2027-01-02 加）的测试。不调模型、不花钱。
    $PY -m unittest pipeline/test_story_tone.py"""
import hashlib
import json
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

PIPE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE))
import lexicon_check as L                 # noqa: E402
import test_sentence_patch as SP          # noqa: E402  （借它拼 WAV 的小函数）
import tts                                # noqa: E402
import tts_qc as Q                        # noqa: E402

UP, LIGHT = "gently upbeat", "light, with a hint of a smile"


class OwnWording(unittest.TestCase):
    """两条新写法只给 Shirley：MiMo指导 是两个人共用的键，Dylan 没测过新写法，他还得念旧的。"""

    def say(self, host, word, ctx):
        return tts.compose_style(host, word, "快讯", mimo=ctx)

    def test_shirley_new(self):
        for w, has, coef in ((UP, "像刚知道一个好消息", 0.986), (LIGHT, "笑意在气息里", 1.064)):
            for ctx in ("单人", "对谈", "视频"):
                s, rec = self.say("Shirley", w, ctx)
                self.assertIn(has, s)
                self.assertEqual((rec["情绪词"], rec["语速系数"]), (w, coef))
                self.assertNotIn("MiMo说明", rec)

    def test_dylan_old(self):
        s, rec = self.say("Dylan", LIGHT, "对谈")
        self.assertIn("轻松一点，带一点笑意", s)
        self.assertEqual(rec["语速系数"], 1.0)
        for w in (UP, LIGHT):
            s, _ = self.say("Dylan", w, "对谈")
            self.assertNotIn("笑意在气息里", s)
            self.assertNotIn("好消息", s)

    def test_gemini_untouched(self):
        for w in (UP, LIGHT):
            s, _ = tts.compose_style("Shirley", w, "快讯")
            self.assertFalse(any("一" <= c <= "鿿" for c in s), s)

    def test_overview_matches_palette(self):
        """"声音一览"里写的"MiMo能用的情绪词"和色板对得上。"""
        prof = tts.load_profile()
        ok = {w for w, e in prof["情绪色板"]["词"].items() if ((e.get("Shirley") or {}).get("MiMo") or {}).get("可用")}
        self.assertEqual(ok, set(prof["声音一览"]["Shirley"]["备用"]["MiMo能用的情绪词"]))


A = "第一条说的是一部新法，管的是能生成图片和声音的工具，网站要是明知道一款工具不留标记，还照样提供下载，每次都要罚款，免费的也一样。"
B = "微软的游戏下个月就要发售了，可是有三种语言都不会有配音，报道说这是因为配音演员和公司在训练的条款上，一直没有谈拢，双方都不让步。"
C = "还有一款新手机今天开卖，屏幕比上一代大了一圈，价钱没有变，公司说电池也更耐用，第一批货已经卖完了，下一批要等到月底才会有。"
WARM, CALM, TECH = "warm", "calm and steady", "clear and measured for technical detail"


def script(tone, paras=(A, B, C)):
    return ("## 要闻\n\n" + "\n\n".join(paras) + "\n\n## 结尾\n\n" + A + "\n\n<!-- 语气\n"
            + json.dumps(tone, ensure_ascii=False) + "\n-->\n")


def plan(tone, paras=(A, B, C), **k):
    t = script(tone, paras)
    return tts.plan_script(tts.parse_script(t), tts.style_map_from_text(t), **k)


def got(tone, paras=(A, B, C), **k):
    """要闻一章切成了几块：[(念的字的开头, 用的词, 来自哪个键)]，和提醒。"""
    secs, chunks, notes = plan(tone, paras, **k)
    return [(c["text"][:2], secs[c["section"]]["词"], secs[c["section"]]["键"]) for c in chunks if c["chapter"] == 0], notes


class Plan(unittest.TestCase):
    """章里再细分：从写了的那一段起换语气，换的地方断开。"""

    def test_cut_where_tone_changes(self):
        rows, notes = got({"要闻": CALM, "要闻｜微软的游戏": WARM})
        self.assertEqual(rows, [("第一", CALM, "要闻"), ("微软", WARM, "要闻｜微软的游戏")])
        self.assertEqual(notes, [])

    def test_runs_until_next_key(self):
        rows, _ = got({"要闻": CALM, "要闻｜微软的游戏": WARM, "要闻｜还有一款": TECH})
        self.assertEqual([r[:2] for r in rows], [("第一", CALM), ("微软", WARM), ("还有", TECH)])

    def test_bar_and_marks_loose(self):
        """竖线全角半角都认；段首几个字不计较标点、空格、大小写。"""
        paras = (A, "OpenAI 的《神鬼》" + B, C)
        for k in ("要闻|openai的神鬼", "要闻 ｜ OpenAI 的“神鬼”"):
            self.assertEqual(got({"要闻": CALM, k: WARM}, paras)[0][1][:2], ("Op", WARM))

    def test_first_paragraph_only_changes_word(self):
        rows, _ = got({"要闻": CALM, "要闻｜第一条": WARM})
        self.assertEqual(rows, [("第一", WARM, "要闻｜第一条")])

    def test_no_chapter_word(self):
        rows, _ = got({"要闻｜微软": WARM})
        self.assertEqual(rows, [("第一", None, None), ("微软", WARM, "要闻｜微软")])

    def test_key_not_found(self):
        """对不上：提醒，用本章的词，照旧切。"""
        for k in ("要闻｜苹果的手表", "快讯｜微软的游戏", "要闻｜", "要闻｜《》"):
            rows, notes = got({"要闻": CALM, k: WARM})
            self.assertEqual(rows, got({"要闻": CALM})[0])
            self.assertEqual(len(notes), 1)
            self.assertIn(k, notes[0])

    def test_two_paragraphs_match(self):
        rows, notes = got({"要闻": CALM, "要闻｜微软": WARM}, (A, B, B, C))
        self.assertEqual(rows[1][1:], (WARM, "要闻｜微软"))
        self.assertEqual(len(rows), 2)
        self.assertIn("不止一段", notes[0])

    def test_short_one_joins_the_one_before(self):
        short = "微软的游戏下个月发售。"
        rows, notes = got({"要闻": CALM, "要闻｜微软": WARM, "要闻｜还有": TECH}, (A, short, C))
        self.assertEqual([r[:2] for r in rows], [("第一", CALM), ("还有", TECH)])
        self.assertIn("要闻｜微软", notes[0])
        rows, notes = got({"要闻": CALM, "要闻｜还有": TECH}, (short, C))       # 本章第一条太短：并进后一条
        self.assertEqual([r[:2] for r in rows], [("微软", TECH)])
        self.assertIn("要闻", notes[0])

    def test_same_word_not_cut(self):
        self.assertEqual(len(got({"要闻": CALM, "要闻｜微软": CALM})[0]), 1)

    def test_old_tables_same_as_plan_chunks(self):
        for tone in ({}, {"要闻": CALM}, {"要闻": CALM, "没有这一章": WARM}):
            for paras in ((A, B, C), (A, B, C) * 5, (A * 9, B)):
                ch = tts.parse_script(script(tone, paras))
                secs, chunks, notes = plan(tone, paras)
                self.assertEqual([{k: v for k, v in c.items() if k != "section"} for c in chunks], tts.plan_chunks(ch))
                self.assertEqual([s["chapter"] for s in secs], list(range(len(ch))))
                self.assertEqual(notes, [])

    def test_long_section_still_split(self):
        secs, chunks, _ = plan({"要闻": CALM, "要闻｜微软": WARM}, (A, B) + (C,) * 9)
        for c in chunks:
            self.assertLessEqual(c["est_seconds"], tts.CHUNK_MAX * 1.15)
        words = [secs[c["section"]]["词"] for c in chunks if c["chapter"] == 0]
        self.assertEqual(words[:3], [CALM, WARM, WARM])
        self.assertEqual([c.get("多停", 0) for c in chunks], [0, tts.STORY_GAP] + [0] * (len(chunks) - 2))

    def test_gemini_and_switch_off_ignore_keys(self):
        tone = {"要闻": CALM, "要闻｜微软": WARM}
        rows, notes = got(tone, engine="gemini")
        self.assertEqual(rows, got({"要闻": CALM})[0])
        self.assertEqual(len(notes), 1)
        with mock.patch.dict(os.environ, {"FD_STORY_TONE": "off"}):
            self.assertEqual(got(tone)[0], got({"要闻": CALM})[0])

    def test_switch_file(self):
        d = json.loads((PIPE.parent / "fd_开关.json").read_text(encoding="utf-8"))
        self.assertEqual(d["按每条新闻定语气"], "开")
        self.assertTrue(d["按每条新闻定语气_是什么"].startswith("开"))


class Readers(unittest.TestCase):
    """别处也切块的：写稿检查估时长、查块开头是不是英文名，都要和配音切得一样。"""

    def test_estimate(self):
        new, old = (tts.estimate_script(script(t), package=None) for t in ({"要闻": CALM, "要闻｜微软": "thoughtful, a touch slower"}, {"要闻": CALM}))
        self.assertGreater(new["各章秒数"]["要闻"], old["各章秒数"]["要闻"] + tts.GAP_SECONDS)      # 慢一点的词＋多一处停顿
        self.assertEqual(new["各章秒数"]["结尾"], old["各章秒数"]["结尾"])

    def test_voice_units(self):
        t = script({"要闻": CALM, "要闻｜Ricursive": WARM}, (A, "Ricursive Intelligence，" + B, C))
        units = L.voice_units(t)
        self.assertEqual([(w, b[:2]) for _, w, b in units], [("要闻", "第一"), ("要闻", "Ri"), ("结尾", "第一")])
        self.assertEqual(t.split("\n")[units[1][0] - 1][:9], "Ricursive")

    def test_writing_check_reminds(self):
        """写稿检查先说一声键对不上，只提醒、不算要改。"""
        for key, n in (("要闻｜微软", 0), ("要闻｜苹果", 1)):
            got = L.tone_key_notes(script({"要闻": CALM, key: WARM}))
            self.assertEqual(len(got), n)
        self.assertIn("要闻｜苹果", got[0]["说明"])
        self.assertEqual(L.tone_key_notes("## 开场\n\n甲：你好。\n乙：你好。\n\n<!-- 语气 {\"快讯｜你\": \"warm\"} -->\n"), [])


class Episode(unittest.TestCase):
    """整条路跑一遍（假的配音）：每次请求只有一种语气，记录写清来自哪个键。"""

    def run_it(self, tone, engine="mimo", env="", paras=(A, B, C)):
        key = json.dumps([tone, engine, env, paras], ensure_ascii=False)
        if key not in self.DONE:
            with tempfile.TemporaryDirectory() as d:
                self.DONE[key] = self.go(Path(d), tone, engine, env, paras)
        return self.DONE[key]
    DONE = {}

    def go(self, d, tone, engine, env, paras):
        import numpy as np
        asked, logs = [], []
        x = 0.3 * np.sin(np.arange(24000 * 2) * 0.05)

        class Engine:
            def synthesize(self_, text, *a, **k):
                asked.append((text, k.get("style")))
                return SP.wav_bytes(x), {"engine": engine, "seconds_audio": 2.0, "seconds_wall": 0.0, "cost_usd": 0.0, "finish_reason": "STOP"}
        ref = str(PIPE.parent / tts.load_profile()["备用声音"]["参考音"])
        cfg = (tts.VoiceConfig("mimo", model=tts.load_profile()["备用声音"]["模型"], clone_ref=ref) if engine == "mimo"
               else tts.VoiceConfig("gemini", voice=tts.load_profile()["主声音"]["声音ID"]))
        t = script(tone, paras)
        (d / "稿.md").write_text(t, encoding="utf-8")
        with mock.patch.object(tts, "CACHE", d / "cache"), mock.patch.object(tts, "_engine", lambda c: Engine()), \
                mock.patch.object(tts, "prune_cache", lambda: None), mock.patch.dict(os.environ, {"FD_STORY_TONE": env}):
            tts.make_episode(d / "稿.md", cfg, d / "out", qc=False, timbre=False, tempo=False, level=False, pitch_ref=None, palette=True,
                             style_map=tts.load_style_map(d / "稿.md"), chapter_wavs=d / "章", ledger=tts.Ledger(9), log=logs.append)
        q = json.loads((d / "out" / "qc.json").read_text(encoding="utf-8"))
        with wave.open(str(next((d / "章").glob("01_*.wav")))) as w:
            secs = w.getnframes() / w.getframerate()
        return hashlib.sha1((d / "out" / "episode.mp3").read_bytes()).hexdigest(), q, asked, "\n".join(map(str, logs)), secs

    FINE = {"要闻": CALM, "要闻｜微软": WARM, "结尾": CALM}

    def test_one_tone_per_request(self):
        _, q, asked, _, _ = self.run_it(self.FINE)
        want = {w: tts.compose_style("Shirley", w, "要闻", mimo="单人")[0] for w in (CALM, WARM)}
        say = {s for t, s in asked if "的游戏下个月" in t}          # 送去配音的写法和原稿不全一样（微软 → 威软）
        self.assertEqual(say, {want[WARM]})
        self.assertFalse(any("的游戏下个月" in t and "第一条" in t for t, _ in asked))
        rows = [(b["块"], b["章"], b["语气"]["情绪词"], b["语气"]["键"]) for b in q["各块"]]
        self.assertEqual(rows, [(1, "要闻", CALM, "要闻"), (2, "要闻", WARM, "要闻｜微软"), (3, "结尾", CALM, "结尾")])
        self.assertEqual(list(q["整集"]["情绪色板"]["各章"]), ["要闻", "要闻｜微软", "结尾"])

    def test_chapter_still_one(self):
        """块多了，章还是那几章；换语气的地方多停一点，整集、每章人声、开始秒对得上。"""
        _, q, _, _, secs = self.run_it(self.FINE)
        a, b, c = q["各块"]
        self.assertAlmostEqual(b["开始秒"] - a["秒数"], tts.GAP_SECONDS + tts.STORY_GAP, delta=0.02)
        self.assertAlmostEqual(c["开始秒"] - b["开始秒"] - b["秒数"], tts.GAP_SECONDS, delta=0.02)
        self.assertEqual([x["章"] for x in q["章节人声"]], ["要闻", "结尾"])
        self.assertAlmostEqual(secs, a["秒数"] + b["秒数"] + tts.GAP_SECONDS + tts.STORY_GAP, delta=0.02)

    def test_reminder_kept(self):
        _, q, _, log, _ = self.run_it({"要闻": CALM, "要闻｜苹果": WARM})
        self.assertIn("要闻｜苹果", log)
        self.assertIn("要闻｜苹果", json.dumps(q["整集"]["情绪色板"]["提醒"], ensure_ascii=False))

    def test_old_table_no_new_fields(self):
        _, q, _, _, _ = self.run_it({"要闻": CALM})
        self.assertTrue(all("键" not in b["语气"] for b in q["各块"]))
        self.assertNotIn("提醒", q["整集"]["情绪色板"])

    def test_gemini_same_as_without_keys(self):
        a, b = self.run_it(self.FINE, "gemini"), self.run_it({"要闻": CALM, "结尾": CALM}, "gemini")
        self.assertEqual(a[2], b[2])
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[1]["各块"][0]["语气"], b[1]["各块"][0]["语气"])

    def test_off_same_sound_as_without_keys(self):
        self.assertEqual(self.run_it(self.FINE, env="off")[0], self.run_it({"要闻": CALM, "结尾": CALM})[0])


if __name__ == "__main__":
    unittest.main()
