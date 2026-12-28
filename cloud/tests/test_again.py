#!/usr/bin/env python3
"""制作那一段没做成时要不要当场再来一次。  $PY -m unittest cloud/tests/test_again.py"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import again  # noqa: E402

FLOW = (Path(__file__).resolve().parents[2] / ".github/workflows/frontier-daily.yml").read_text(encoding="utf-8")


def state(bad=None, how="失败", podcast="MiMo 备用", main=True):
    st = {k: {"状态": "做完", "附加": {}} for k in again.KEYS}
    st["voice"]["附加"] = {"播客": podcast, "决定": {"小米主声音": True} if main else {}}
    for k in [bad] if isinstance(bad, str) else bad or []:
        st[k]["状态"] = how
    return {"步骤": st}


class Again(unittest.TestCase):
    def go(self, st, minutes=120, google=True):
        d = again.decide(st, 1000.0, google, now=1000.0 + minutes * 60)
        return d["need"], d["step"], d["google"]

    def test_all_fine_or_only_acceptance(self):
        self.assertEqual(self.go(state())[0], False)
        self.assertEqual(self.go(state("accept"))[0], False)
        self.assertEqual(self.go(state("images", "跳过"))[0], False)

    def test_no_podcast(self):
        self.assertEqual(self.go(state("voice", podcast="没配成")), (True, "voice", True))
        self.assertEqual(self.go(state("voice", podcast="没配成", main=False)), (True, "voice", False))     # 12 月：谷歌、小米都试过了，原样再试
        self.assertEqual(self.go(state("voice", podcast="没配成"), google=False), (True, "voice", False))
        st = state("voice")
        st["步骤"]["voice"]["附加"]["视频旁白"] = "没配成"
        self.assertEqual(self.go(st), (True, "voice", False))

    def test_other_steps(self):
        self.assertEqual(self.go(state("video")), (True, "video", False))
        self.assertEqual(self.go(state(["web", "video"], "没做")), (True, "web", False))

    def test_no_script_or_no_time(self):
        self.assertFalse(self.go(state("cards", "等人"))[0])
        self.assertFalse(again.decide(None, 0.0)["need"])
        self.assertFalse(self.go(state("voice", podcast="没配成"), minutes=210, google=False)[0])
        self.assertTrue(self.go(state("voice", podcast="没配成"), minutes=210)[0])                # 谷歌录得快，来得及
        self.assertTrue(self.go(state("video"), minutes=210)[0])
        self.assertFalse(self.go(state("video"), minutes=270)[0])

    def test_written(self):
        self.assertTrue(again.written(state()))
        self.assertTrue(again.written(state("video")))
        self.assertFalse(again.written(state("cards", "等人")))
        self.assertFalse(again.written(None))

    def test_workflow_uses_it_once(self):
        self.assertEqual(len(re.findall(r"python cloud/again\.py", FLOW)), 2)               # 写稿一次、制作一次
        self.assertIn("steps.produce.outcome == 'failure' && steps.produce2.outcome != 'success'", FLOW)     # 都没成才标红
        self.assertIn("steps.again.outputs.need == 'true'", FLOW)
        self.assertIn("steps.gcp2.outputs.access_token", FLOW)
        self.assertEqual(FLOW.count("FD_VOICE_STOP"), 1)          # 只有第一次没配成就停；再来那次照旧往下做


if __name__ == "__main__":
    unittest.main()
