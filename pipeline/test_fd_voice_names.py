#!/usr/bin/env python3
"""声音的叫法（2027-01-02 加）：小米当主声音的日子写"小米（主声音）"，谷歌顶上写"谷歌（接应）"，真的临时换备用才写"MiMo 备用"。
报告、自检、放行判定新旧两种写法都要认得（旧的 fd_state.json 接着跑、补发时还会读）。不调模型、不花钱。
    $PY -m unittest pipeline/test_fd_voice_names.py"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE)]
import test_fd_narration_wait as W  # noqa: E402
import test_fd_report_over90 as O  # noqa: E402
from orchestrator import common, report, steps  # noqa: E402


class Names(W.Base):
    def go(self, main="on", director="写成", force=False, env=None, fail=()):
        with mock.patch.dict("os.environ", dict({"FD_MIMO_MAIN": main}, **(env or {}))):
            c = self.ctx(director, fail=fail)
            c.force_backup = force
            r11 = self.voice(c)
            plan = "\n".join(steps.BY_KEY["voice"].plan(c) + steps.BY_KEY["video"].plan(c))
            r14 = self.video(c)
        return c, r11, r14, plan

    def words(self, c, *rs):
        return "\n".join([x for x, _ in c.cmds] + [str(y) for r in rs for y in (r.msg, r.warns, r.extra)])

    def test_main_day(self):
        for director in ("写成", "退回"):
            c, r11, r14, plan = self.go(director=director)
            self.assertEqual(r11.extra["播客"], "小米（主声音）")
            self.assertIn("播客：小米（主声音）", r11.msg)
            self.assertIn("播客·小米（主声音）", self.labels(c))
            self.assertNotIn("备用", self.words(c, r11, r14).replace("用备用", ""))      # "用备用"是决定里的键名，别的程序要读
            self.assertNotIn("备用", plan)
            self.assertEqual("补录视频旁白·小米（主声音）" in self.labels(c), director == "退回")

    def test_narration_recorded_on_main_day(self):
        """旁白不等导演时（开关关着），第 11 步照样写小米（主声音），第 14 步照样用小米。"""
        c, r11, _, _ = self.go(env={"FD_NARRATION_WAIT": "off"})
        self.assertTrue(r11.extra["视频旁白"].startswith("小米（主声音）"))
        self.assertEqual(r11.extra["视频引擎"], "mimo")

    def test_google_rescue(self):
        c, r11, _, _ = self.go(fail=("播客·小米（主声音）",))
        self.assertEqual(r11.extra["播客"], "谷歌（接应）")
        self.assertIn("播客·谷歌（接应）", self.labels(c))

    def test_real_backup(self):
        c, r11, _, _ = self.go(force=True)
        self.assertEqual((r11.extra["播客"], r11.extra["视频旁白"].split("（")[0]), ("MiMo 备用", "MiMo 备用"))
        c, r11, _, _ = self.go(main="off", fail=("播客·主声音",))                          # 谷歌当主声音，出错换了备用
        self.assertEqual(r11.extra["播客"], "MiMo 备用")
        c, r11, _, _ = self.go(main="off")
        self.assertEqual(r11.extra["播客"], "主声音")

    def test_who_column(self):
        v = steps.BY_KEY["voice"]
        with mock.patch.dict("os.environ", {"FD_MIMO_MAIN": "on"}):
            self.assertIn("小米（主声音", v.whom(self.ctx()))
            self.assertNotIn("备用", v.whom(self.ctx()))
        with mock.patch.dict("os.environ", {"FD_MIMO_MAIN": "off"}):
            self.assertEqual(v.whom(self.ctx()), v.who)
        self.assertEqual(steps.BY_KEY["mix"].whom(self.ctx()), steps.BY_KEY["mix"].who)

    def test_both_spellings(self):
        for x in ("MiMo 备用", "MiMo（男声谷歌）", "小米（主声音）", "小米（主声音，男声谷歌）", "MiMo 备用（旁白没改，沿用已有配音）"):
            self.assertTrue(common.is_mimo(x) and not common.is_google(x), x)
        for x in ("主声音", "谷歌（接应）", "主声音（旁白没改，沿用已有配音）"):
            self.assertTrue(common.is_google(x) and not common.is_mimo(x), x)
        for x in ("没配成", "沿用已有", common.NARR_WAIT, None, ""):
            self.assertFalse(common.is_google(x) or common.is_mimo(x), x)


class Report(unittest.TestCase):
    """报告：新写法和旧写法得到同一句话。"""
    ctx = O.Over90.ctx

    def test_new_names_same_lines(self):
        for old, new, him in (("MiMo 备用", "小米（主声音）", None), ("主声音", "谷歌（接应）", None), ("没配成", "没配成", None),
                              ("MiMo（男声谷歌）", "小米（主声音，男声谷歌）", "谷歌"), ("MiMo 备用", "小米（主声音）", "小米")):
            got = []
            for pod in (old, new):
                v = O.backup_voice()
                v["附加"].update({"播客": pod, "视频旁白": common.NARR_WAIT, "视频引擎": "mimo",
                                  "决定": {"用备用": True, "小米主声音": True, "原因": "小米当主声音"}})
                if him:
                    v["附加"]["男声实际"] = him
                with tempfile.TemporaryDirectory() as d:
                    c = self.ctx(d, {"voice": v})
                    st = {s.key: (c.state.step(s.key) or {}) for s in steps.STEPS}
                    text = report.write(c, {"停在": None, "原因": ""}, 1, 17).read_text(encoding="utf-8")
                    got.append((report.backup_used(c, st), [x for x in text.splitlines() if x.startswith("- 声音：")]))
            self.assertEqual(got[0], got[1], new)
            self.assertEqual(len(got[1][1]), 1)


if __name__ == "__main__":
    unittest.main()
