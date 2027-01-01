#!/usr/bin/env python3
"""小米的语速微调只许放慢、不许加快（2027-01-02 加）的测试。假引擎，不调模型、不花钱；要 ffmpeg。
    $PY -m unittest pipeline/test_tts_slow_only.py"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tts  # noqa: E402
import tts_qc as Q  # noqa: E402

ST = tts.TEMPO_DEFAULTS


class Rule(unittest.TestCase):
    def test_never_faster(self):
        """01-01 三段 4.13–4.19 字／秒（目标 4.48，慢 6.6–7.9%）：以前加快 4–5%，现在不动。"""
        for rate, old in ((4.126, 1.0533), (4.185, 1.0384), (4.165, 1.0433)):
            self.assertAlmostEqual(tts.tempo_decision(rate, 4.48, ST)["变速倍数"], old, places=3)          # 谷歌、对谈：照旧
            d = tts.tempo_decision(rate, 4.48, ST, slow_only=True)
            self.assertEqual((d["处理"], d["变速倍数"]), ("不动", 1.0))
            self.assertLess(d["相差"], -0.06)                                                            # 差多少照样记

    def test_still_slows_down(self):
        for rate in (4.80, 4.9, 5.0, 5.3, 6.0):
            self.assertEqual(tts.tempo_decision(rate, 4.48, ST, slow_only=True), tts.tempo_decision(rate, 4.48, ST))
        self.assertLess(tts.tempo_decision(4.9, 4.48, ST, slow_only=True)["变速倍数"], 1)

    def test_far_too_slow_is_retaken(self):
        """慢过 12% 照旧重录；录到头还是慢，也不加快（以前按上限加快 8%）。"""
        d = tts.tempo_decision(3.8, 4.48, ST, slow_only=True)
        self.assertEqual((d["处理"], d["变速倍数"]), ("重录", 1.0))
        self.assertTrue(tts.rate_failed({"语速判": d}))
        self.assertEqual(tts.tempo_decision(3.8, 4.48, ST)["变速倍数"], 1.08)

    def test_same_inside_six_percent(self):
        for rate in (4.25, 4.48, 4.7):
            self.assertEqual(tts.tempo_decision(rate, 4.48, ST, slow_only=True), tts.tempo_decision(rate, 4.48, ST))


class Episode(unittest.TestCase):
    """整条路：make_episode 里谁加快、谁不加快。"""
    TEXT = "## 开场\n\n" + "今天先看三件事，都和芯片有关系。" * 3 + "\n"

    def go(self, engine, rate, env="on"):
        n = Q.speech_rate(tts.spoken(tts.plan_chunks(tts.parse_script(self.TEXT), tts.CHUNK_MAX)[0]["text"]), 1.0)       # 一共几个字
        secs = n / rate
        calls = []

        class Engine:
            def synthesize(self_, text, *a, **k):
                import test_sentence_patch as T
                x = 0.1 * T.np.sin(T.np.arange(int(secs * T.SR)) * 0.05)
                return T.wav_bytes(x), {"engine": engine, "seconds_audio": round(secs, 2), "seconds_wall": 0.0, "cost_usd": 0.0, "finish_reason": "STOP"}
        cfg = tts.VoiceConfig("mimo") if engine == "mimo" else tts.VoiceConfig("gemini", voice="v", style="s")
        real = tts._post

        def post(*a, **k):
            calls.append(k.get("tempo"))
            return real(*a, **k)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tts, "CACHE", Path(d)), mock.patch.object(tts, "_engine", lambda c: Engine()), \
                mock.patch.object(Q, "reference_for", lambda *a, **k: {"语速": 4.48}), mock.patch.object(tts, "_post", post), \
                mock.patch.object(tts, "prune_cache", lambda: None), mock.patch.dict(os.environ, {"FD_MIMO_SLOW_ONLY": env}):
            tts.make_episode(self.TEXT, cfg, Path(d) / "out", qc=False, timbre=False, tempo=True, ledger=tts.Ledger(9), log=lambda *_: None)
        return calls

    def test_only_mimo(self):
        self.assertEqual(self.go("mimo", 4.15), [None])
        self.assertGreater(self.go("gemini", 4.15)[0], 1.03)
        self.assertGreater(self.go("mimo", 4.15, env="off")[0], 1.03)
        self.assertLess(self.go("mimo", 4.9)[0], 1)

    def test_retakes_used_up_not_sped_up(self):
        self.assertEqual(self.go("mimo", 3.7)[-1], None)
        self.assertEqual(self.go("gemini", 3.7)[-1], 1.08)


if __name__ == "__main__":
    unittest.main()
