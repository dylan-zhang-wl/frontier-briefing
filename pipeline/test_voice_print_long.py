#!/usr/bin/env python3
"""长段重录线（2026-12-27 加）的测试：说话≥20 秒的段用更高的线，只对写了线的声音、只对原声生效。

为什么：12-25 播客第 2 块说话 57 秒、和 庚A 档案的相似度 0.648，旧线（0.60 重录、0.65 提醒）只提醒，用户听出不对劲。
用法（在项目根运行）：
    ~/.venvs/frontier-daily/bin/python -m unittest pipeline/test_voice_print_long.py
假的指纹和相似度；不加载模型、不联网、不花钱。
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.dont_write_bytecode = True
PIPE = Path(__file__).resolve().parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import voice_print as VP  # noqa: E402


def judge(sim, secs, voice="庚A", clone=False, profile=None, env=""):
    with mock.patch.dict(os.environ, {"FD_TIMBRE_LONG": env}), \
            mock.patch.object(VP, "load_print", lambda v: (np.ones((1, 4)), {})), \
            mock.patch.object(VP.Checker, "_unready", lambda self: None), \
            mock.patch.object(VP, "_speech", lambda src, sr=None: np.zeros(int(secs * VP.SR))), \
            mock.patch.object(VP, "_embed_speech", lambda x: np.ones(4)), \
            mock.patch.object(VP, "similarity", lambda v, B: sim):
        c = VP.Checker(voice, profile)
        c.clone = clone
        return c.segment("x")


class LongLine(unittest.TestCase):
    def test_1225_block2(self):
        r = judge(0.648, 56.94)
        self.assertEqual((r["判定"], r["门槛"]), ("重录", [0.72, 0.72]))
        self.assertIn("重录", r["说明"])

    def test_normal_long_blocks_pass(self):
        for s in (0.754, 0.758, 0.787, 0.72):          # 12-21 到 12-25 正常块里最低的几个
            self.assertEqual(judge(s, 60)["判定"], "通过", s)

    def test_short_keeps_old_lines(self):
        self.assertEqual(judge(0.648, 19.9)["判定"], "提醒")
        self.assertEqual(judge(0.66, 12)["判定"], "通过")
        self.assertEqual(judge(0.59, 12)["判定"], "重录")
        self.assertEqual(judge(0.66, 12)["门槛"], [0.60, 0.65])

    def test_other_voice_and_clone_keep_old_lines(self):
        self.assertEqual(judge(0.66, 60, voice="男声03")["判定"], "通过")
        self.assertEqual(judge(0.648, 60, clone=True)["判定"], "提醒")

    def test_switch_off(self):
        self.assertEqual(judge(0.648, 60, env="off")["判定"], "提醒")

    def test_profile_overrides(self):
        self.assertEqual(judge(0.70, 60, profile={"音色把关": {"长段重录线": {"庚A": 0.69}}})["判定"], "通过")
        self.assertEqual(judge(0.648, 60, profile={"音色把关": {"长段重录线": {}}})["判定"], "提醒")
        self.assertEqual(judge(0.648, 60, profile={"音色把关": {"长段重录线": "坏的"}})["判定"], "重录")

    def test_real_profile(self):
        g = VP.settings()
        self.assertEqual((g["长段重录线"], g["长段说话至少秒"]), ({"庚A": 0.72}, 20.0))

    def test_for_cfg_marks_clone(self):
        with mock.patch.object(VP, "load_print", lambda v: (np.ones((1, 4)), {})):
            a = VP.Checker.for_cfg({"voice": None, "clone_ref": "x/Shirley_MiMo参考音.wav"})
            self.assertEqual((a.voice, a.clone), ("庚A", True))
            import json
            meta = json.loads((VP.PRINT_DIR / "庚A.json").read_text(encoding="utf-8"))
            b = VP.Checker.for_cfg({"voice": meta["声音ID"], "clone_ref": None})
            self.assertEqual((b.voice, b.clone), ("庚A", False))


if __name__ == "__main__":
    unittest.main()
