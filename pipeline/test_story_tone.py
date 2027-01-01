#!/usr/bin/env python3
"""小米的情绪词写法（分人写）、按每条新闻定语气（2027-01-02 加）的测试。不调模型、不花钱。
    $PY -m unittest pipeline/test_story_tone.py"""
import sys
import unittest
from pathlib import Path

PIPE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE))
import tts          # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
