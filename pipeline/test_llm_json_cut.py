#!/usr/bin/env python3
"""事件卡的 JSON 断在半截时怎么再要一次（2026-12-27 加）的测试。

为什么：12-27（周日）专题卡给了 16 篇材料，MiMo 的回答两次都断在半截，日志里只有 JSONDecodeError；第二次照原样要、照样断；
而且普通事件卡已经做好却没存，重跑这一步得从头来。
用法（在项目根运行）：
    ~/.venvs/frontier-daily/bin/python -m unittest pipeline/test_llm_json_cut.py
假的 MiMo 回答；不联网。
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
PIPE = Path(__file__).resolve().parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import llm  # noqa: E402

GOOD = '{"facts": [1, 2]}'
HALF = '{"facts": [1, 2, {"text": "一句稿子内容'


def reply(content, finish="stop", out=100):
    return {"content": content, "finish": finish, "usage": {"completion_tokens": out}, "seconds": 1, "model": llm.PRO}


def run(replies, env="", **kw):
    got, it = [], iter(replies)

    def chat(model, system, user, **k):
        got.append((user, k))
        return next(it)
    buf = io.StringIO()
    with mock.patch.dict(os.environ, {"FD_CARD_CUT_RETRY": env}), mock.patch.object(llm, "chat", chat), contextlib.redirect_stdout(buf):
        try:
            res = llm.chat_json(llm.PRO, "s", "u", **(kw or {"max_tokens": 24000, "temperature": 0.2}))
        except RuntimeError as e:
            res = e
    return res, got, buf.getvalue()


class Cut(unittest.TestCase):
    def test_good_first_time(self):
        res, got, log = run([reply(GOOD)])
        self.assertEqual((res[0], len(got), log), ({"facts": [1, 2]}, 1, ""))

    def test_cut_retries_without_thinking_and_more_room(self):
        res, got, log = run([reply(HALF, "length", 24000), reply(GOOD)])
        self.assertEqual(res[0], {"facts": [1, 2]})
        self.assertEqual(got[1][1]["max_tokens"], llm.CUT_MAX)
        self.assertEqual(got[1][1]["extra"], {"thinking": {"type": "disabled"}})
        self.assertEqual(got[1][1]["temperature"], 0.2)
        self.assertIn("length", log)
        self.assertNotIn("稿子内容", log)

    def test_not_cut_retries_as_before(self):
        res, got, _ = run([reply("说明文字"), reply(GOOD)])
        self.assertEqual(res[0], {"facts": [1, 2]})
        self.assertEqual(got[1][1], got[0][1])
        self.assertIn("再次提醒", got[1][0])

    def test_switch_off(self):
        _, got, _ = run([reply(HALF, "length"), reply(GOOD)], env="off")
        self.assertEqual(got[1][1], got[0][1])

    def test_both_bad_says_why_without_content(self):
        res, _, log = run([reply(HALF, "length", 24000), reply(HALF, "length", 48000)])
        self.assertIsInstance(res, RuntimeError)
        self.assertIn("length", str(res))
        self.assertIn("48000", str(res))
        self.assertNotIn("稿子内容", str(res) + log)

    def test_keeps_other_extra(self):
        _, got, _ = run([reply(HALF, "length"), reply(GOOD)], max_tokens=60000, extra={"a": 1})
        self.assertEqual(got[1][1], {"max_tokens": 60000, "extra": {"a": 1, "thinking": {"type": "disabled"}}})


class KeepCards(unittest.TestCase):
    def test_normal_cards_saved_when_deep_fails(self):
        import run_mimo as R
        with tempfile.TemporaryDirectory() as t, contextlib.redirect_stdout(io.StringIO()):
            t = Path(t)
            (t / "02_选题").mkdir()
            (t / "02_选题" / "x.json").write_text(json.dumps({"deep": {"card_id": "D1"}}), encoding="utf-8")
            made = []

            def card(e, *_):
                made.append(e["event_id"])
                return {"event_id": e["event_id"]}, [], {"usage": {}, "seconds": 1}
            boom = mock.Mock(side_effect=RuntimeError("断了"))
            with mock.patch.object(R, "RUN", t), mock.patch.object(R, "all_events", lambda: {"E1": {"event_id": "E1"}, "E2": {"event_id": "E2"}}), \
                    mock.patch.object(R, "lineup_ids", lambda lu: ["E1", "E2"]), mock.patch.object(R, "card_for", card), \
                    mock.patch.object(R, "eid", lambda e: e["event_id"]), mock.patch.object(R, "recheck", lambda: None), \
                    mock.patch.object(R, "deep_card", boom):
                with self.assertRaises(RuntimeError):
                    R.cards("x.json")
                self.assertEqual([c["event_id"] for c in R.load_json(t / "03_事件卡" / "cards.json")], ["E1", "E2"])
                boom.side_effect = None
                boom.return_value = ("D1", {"event_id": "D1"}, {"usage": {}, "seconds": 1})
                R.cards("x.json")
                self.assertEqual(sorted(made), ["E1", "E2"])               # 第二次只补专题卡
                self.assertEqual([c["event_id"] for c in R.load_json(t / "03_事件卡" / "cards.json")], ["E1", "E2", "D1"])


if __name__ == "__main__":
    unittest.main()
