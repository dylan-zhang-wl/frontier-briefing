#!/usr/bin/env python3
"""制作那一段没做成时要不要当场再来一次。  $PY -m unittest cloud/tests/test_again.py"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import again  # noqa: E402

FLOW = (Path(__file__).resolve().parents[2] / ".github/workflows/frontier-daily.yml").read_text(encoding="utf-8")


def state(bad=None, how="失败", podcast="MiMo 备用", rescue=True, video=False):
    st = {k: {"状态": "做完", "附加": {}} for k in again.KEYS}
    st["voice"]["附加"] = {"播客": podcast, "决定": {"小米主声音": True, "接应": {"能用": rescue}}}
    st["web"]["附加"], st["web2"]["附加"] = {"播客": "05_配音/播客_v3" if podcast != "没配成" else "无"}, {"带视频": video}
    for k in [bad] if isinstance(bad, str) else bad or []:
        st[k]["状态"] = how
    return {"步骤": st, "运行记录": [{"结果": "跑完"}]}


def twice(text):
    """同一层里写了两遍的设置：[(行号, 名字)]。只认这个文件用到的写法。"""
    stack, skip, bad = [], None, []
    for n, line in enumerate(text.split("\n"), 1):
        ind = len(line) - len(line.lstrip(" "))
        if not line.strip() or line.lstrip().startswith("#") or (skip is not None and ind > skip):
            continue
        skip, item = None, line[ind:].startswith("- ")
        body = line[ind + 2:] if item else line[ind:]
        col = ind + 2 if item else ind
        m = re.match(r"([\w-]+):(\s|$)", body)
        while stack and (stack[-1][0] > col or (item and stack[-1][0] == col)):
            stack.pop()
        if not m:
            continue
        if not stack or stack[-1][0] < col:
            stack.append((col, set()))
        if m.group(1) in stack[-1][1]:
            bad.append((n, m.group(1)))
        stack[-1][1].add(m.group(1))
        if re.search(r":\s*[|>][-+]?\s*(#.*)?$", body):
            skip = col
    return bad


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
        self.assertEqual(self.go(state("voice", podcast="没配成", rescue=False)), (True, "voice", False))     # 谷歌接不住（钱不够录一整期）：不白花钱，再试小米
        self.assertEqual(self.go(state("voice", podcast="没配成"), google=False), (True, "voice", False))
        st = state("voice")
        st["步骤"]["voice"]["附加"]["视频旁白"] = "没配成"
        self.assertEqual(self.go(st), (True, "voice", False))
        st["步骤"]["voice"]["状态"] = "做完"                      # steps.Voice.run：旁白没过检查时照常往下，不算这一步失败
        st["步骤"]["voice"]["附加"]["旁白没过检查"] = True
        self.assertEqual(self.go(st)[1], "")                      # 不是声音的问题：不为它重录

    def test_other_steps(self):
        self.assertEqual(self.go(state("video")), (True, "video", False))
        self.assertEqual(self.go(state(["web", "video"], "没做")), (True, "web", False))

    def test_no_script_or_no_time(self):
        self.assertFalse(self.go(state("cards", "等人"))[0])
        self.assertFalse(again.decide(None, 0.0)["need"])
        self.assertFalse(self.go(state("voice", podcast="没配成"), minutes=230, google=False)[0])
        self.assertTrue(self.go(state("voice", podcast="没配成"), minutes=230)[0])                # 谷歌录得快，来得及
        self.assertTrue(self.go(state("video"), minutes=210)[0])
        self.assertFalse(self.go(state("video"), minutes=270)[0])

    def test_finished_issue_is_left_alone(self):
        """混音退回人声版这类：这一期已经完整，不去动它；缺视频的才再来。"""
        self.assertFalse(self.go(state("mix", video=True))[0])
        self.assertTrue(self.go(state("mix"))[0])
        st = state("mix", video=True)
        st["运行记录"][-1]["结果"] = "停在第 12 步"
        self.assertTrue(self.go(st)[0])

    def test_written(self):
        self.assertTrue(again.written(state()))
        self.assertTrue(again.written(state("video")))
        self.assertFalse(again.written(state("cards", "等人")))
        self.assertFalse(again.written(None))

    def test_no_duplicate_keys(self):
        """同一项设置写两遍，GitHub 整个流程都不认，那天就不出刊；一般的 YAML 读法看不出来（12-28 演练时碰到）。"""
        self.assertEqual(twice(FLOW), [])
        self.assertEqual(twice("a:\n  b: 1\n  c: |\n    b: 2\n    b: 3\n  b: 4\nd:\n  - b: 1\n    e: 1\n  - b: 2\n    b: 3"), [(6, "b"), (11, "b")])

    def test_workflow_uses_it_once(self):
        self.assertEqual(len(re.findall(r"python cloud/again\.py", FLOW)), 2)               # 写稿一次、制作一次
        self.assertIn("steps.again.outputs.need == 'true'", FLOW)
        self.assertIn("steps.gcp2.outputs.access_token", FLOW)
        self.assertEqual(FLOW.count("FD_VOICE_STOP"), 1)          # 只有第一次没配成就停；再来那次照旧往下做


if __name__ == "__main__":
    unittest.main()
