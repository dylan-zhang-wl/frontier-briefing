#!/usr/bin/env python3
"""MiMo 的内容审查不肯做某一张事件卡时怎么办（2026-12-28 加）的测试。

为什么：12-01、12-14、12-28 都因为一条新闻被 MiMo 拒绝，整期停在第 5 步；做好的卡也没存下。现在：被拒的多问几次；
还不肯就存下别的卡、写明缺哪张、停下等会话补；补的卡和别的卡一样逐字核对。
用法（在项目根运行）：
    ~/.venvs/frontier-daily/bin/python -m unittest pipeline/test_cards_refused.py
假的 MiMo 回答；不联网。
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
PIPE = Path(__file__).resolve().parent
for p in (PIPE, PIPE.parent):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import llm  # noqa: E402
import run_mimo as R  # noqa: E402
from pipeline.orchestrator import steps as S  # noqa: E402
from pipeline.orchestrator.common import WAITING, FAILED, DONE  # noqa: E402

TEXT = "The bill will become law without his signature. It passed 402 to 12."


def card(cid, quote="It passed 402 to 12."):
    return {"event_id": cid, "title_zh": cid, "facts": [{"text_zh": "过了", "source_id": "s1", "quote": quote}], "numbers": [], "who_said": []}


class Cards(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.run = Path(self.t.name)
        self.asked = []
        self.refuse = {"E2": 99}                          # 编号 → 前几次拒绝
        self.fail = set()
        (self.run / "02_选题").mkdir()
        self.lineup({"hot": [{"event_id": "E1"}, {"event_id": "E2"}, {"event_id": "E3"}]})

        def chat_json(model, system, user, **kw):
            cid = user.split("事件 ID：")[1].split("\n")[0]
            self.asked.append(cid)
            if cid in self.fail:
                raise RuntimeError("HTTP 500")
            if self.asked.count(cid) <= self.refuse.get(cid, 0):
                raise llm.ContentFiltered("MiMo 内容过滤，拒绝生成")
            return card(cid), {"usage": {"total_tokens": 1}, "seconds": 1}
        mats = [{"id": "s1", "title": "t", "summary": "", "text": TEXT}]
        for k, v in {"RUN": self.run, "all_events": lambda: {i: {"event_id": i} for i in ("E1", "E2", "E3")}, "eid": lambda e: e["event_id"],
                     "build_materials": lambda e: mats, "deep_materials": lambda d: mats, "DATE_LINE": "今天", "system_prompt": lambda n: ""}.items():
            p = mock.patch.object(R, k, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(llm, "chat_json", chat_json)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.t.cleanup)

    def lineup(self, d):
        (self.run / "02_选题" / "x.json").write_text(json.dumps(d), encoding="utf-8")

    def go(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            try:
                R.cards("x.json")
                return 0, out.getvalue()
            except SystemExit as e:
                return e.code, out.getvalue()

    def ids(self, name="cards.json"):
        return [c["event_id"] for c in R.load_json(self.run / "03_事件卡" / name)]

    def hand(self, cid, text):
        d = self.run / "03_事件卡" / R.HAND
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{cid}.json").write_text(text, encoding="utf-8")

    def test_refused_twice_then_ok(self):
        self.refuse = {"E2": 2}
        self.assertEqual(self.go()[0], 0)
        self.assertEqual((self.ids(), self.asked.count("E2")), (["E1", "E2", "E3"], 3))
        self.assertEqual(R.load_json(self.run / "03_事件卡" / R.REFUSED), [])

    def test_others_kept_and_named(self):
        rc, out = self.go()
        self.assertEqual((rc, self.ids(), self.asked.count("E2")), (R.NEED_HAND, ["E1", "E3"], R.FILTER_TRIES))
        self.assertEqual(R.load_json(self.run / "03_事件卡" / R.REFUSED), ["E2"])
        self.assertIn("E2", out)
        self.assertTrue((self.run / "03_事件卡" / "材料" / "E2.json").exists())
        self.assertFalse((self.run / "03_事件卡" / "cards_写稿用.json").exists())   # 缺卡时不给写稿

    def test_hand_card_checked_like_others(self):
        self.go()
        self.asked.clear()
        c = card("写错的编号")
        c["facts"].append({"text_zh": "编的", "source_id": "s1", "quote": "He promised to repeal it."})
        self.hand("E2", json.dumps(c))
        self.assertEqual(self.go()[0], 0)
        self.assertEqual((self.asked, self.ids()), ([], ["E1", "E2", "E3"]))            # 一张都不重做，顺序照选题
        clean = {x["event_id"]: x for x in R.load_json(self.run / "03_事件卡" / "cards_写稿用.json")}
        self.assertEqual([f["quote"] for f in clean["E2"]["facts"]], ["It passed 402 to 12."])   # 原文里没有的删掉
        self.assertEqual(R.load_json(self.run / "03_事件卡" / R.REFUSED), [])

    def test_bad_hand_card_still_missing(self):
        for text in ("{坏的", "[]", '{"title_zh": "没有事实栏"}'):
            self.hand("E2", text)
            self.assertEqual((self.go()[0], self.ids()), (R.NEED_HAND, ["E1", "E3"]), text)

    def test_other_error_keeps_cards(self):
        self.refuse, self.fail = {}, {"E1"}
        with self.assertRaises(RuntimeError):
            self.go()
        self.assertEqual(self.ids(), ["E2", "E3"])
        self.fail = set()
        self.asked.clear()
        self.assertEqual((self.go()[0], self.asked, self.ids()), (0, ["E1"], ["E1", "E2", "E3"]))

    def test_mimo_down_can_be_done_by_hand(self):
        """MiMo 整个连不上（12-28 加）：材料照样存好，记下缺哪几张；会话全补上以后，不用再问 MiMo 也能往下。"""
        ids = ["E%d" % i for i in range(1, 9)]
        self.lineup({"hot": [{"event_id": i} for i in ids]})
        self.fail = set(ids)
        with mock.patch.object(R, "all_events", lambda: {i: {"event_id": i} for i in ids}):
            with self.assertRaises(RuntimeError):
                self.go()
            self.assertEqual(R.load_json(self.run / "03_事件卡" / R.BROKEN), ids)
            self.assertLess(len(self.asked), 8)                                      # 三张都不通以后不再一张张等
            for i in ids:
                self.hand(i, json.dumps(card(i)))
            self.asked.clear()
            self.assertEqual((self.go()[0], self.asked, self.ids()), (0, [], ids))
            self.assertEqual(R.load_json(self.run / "03_事件卡" / R.BROKEN), [])

    def test_weekend_card_broken(self):
        self.lineup({"hot": [{"event_id": "E1"}], "deep": {"card_id": "D1", "kind": "sunday_deep", "materials": []}})
        self.fail = {"D1"}
        with self.assertRaises(RuntimeError):
            self.go()
        self.assertEqual((R.load_json(self.run / "03_事件卡" / R.BROKEN), self.ids()), (["D1"], ["E1"]))

    def test_weekend_card_refused(self):
        self.lineup({"hot": [{"event_id": "E1"}], "deep": {"card_id": "D1", "kind": "sunday_deep", "materials": []}})
        self.refuse = {"D1": 99}
        self.assertEqual((self.go()[0], self.ids()), (R.NEED_HAND, ["E1"]))
        self.assertEqual(R.load_json(self.run / "03_事件卡" / R.REFUSED), ["D1"])
        self.hand("D1", json.dumps(card("D1")))
        self.assertEqual((self.go()[0], self.ids()), (0, ["E1", "D1"]))


class Step(unittest.TestCase):
    """fd 第 5 步：缺卡是"等人"，不是"失败"；上次缺卡时旧产出不直接采纳。"""

    def step(self, rcs, refused, how="run", broken=()):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            (t / "03_事件卡").mkdir()
            for f, v in (("被拒.json", refused), ("没做成.json", list(broken)), ("cards_写稿用.json", [card("E1")]), ("cards.json", [dict(card("E1"), _made_by=R.HAND)])):
                (t / "03_事件卡" / f).write_text(json.dumps(v), encoding="utf-8")
            c, it = mock.Mock(offline=False), iter(rcs)
            c.p = lambda x: t / x
            c.run = lambda *a: (next(it), "日志")
            c.again = lambda: "./fd run"
            return S.Cards().run(c, how)

    def test_waiting_with_todo(self):
        r = self.step([3], ["E2"])
        self.assertEqual(r.status, WAITING)
        self.assertIn("会话补卡/E2.json", str(vars(r)))

    def test_adopt_reruns_when_missing(self):
        r = self.step([3], ["E2"], how="adopt")
        self.assertEqual(r.status, WAITING)

    def test_other_failure_unchanged(self):
        r = self.step([1, 1], [])
        self.assertEqual(r.status, FAILED)

    def test_mimo_down_waits_for_hand(self):
        r = self.step([1, 1], ["E2"], broken=["E1"])
        self.assertEqual(r.status, WAITING)
        for i in ("会话补卡/E1.json", "会话补卡/E2.json"):
            self.assertIn(i, str(vars(r)))

    def test_done_names_hand_cards(self):
        r = self.step([0, 0], [])
        self.assertEqual(r.status, DONE)
        self.assertIn("由会话补的卡", str(vars(r)))


if __name__ == "__main__":
    unittest.main()
