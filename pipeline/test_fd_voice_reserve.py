#!/usr/bin/env python3
"""本月剩的钱够录一整期就继续用 Gemini 主声音，不够才整期换 MiMo 备用（2026-12-20 用户定；原来是花到月上限九成就换）。
不联网、不花钱：账本是临时文件夹里的假账本。  $PY -m unittest pipeline/test_fd_voice_reserve.py"""
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from orchestrator import common, ledger as L, steps  # noqa: E402

_s = importlib.util.spec_from_file_location("fd_gate", HERE.parent / "cloud/release/gate.py")
gate = importlib.util.module_from_spec(_s)
sys.modules["fd_gate"] = gate
_s.loader.exec_module(gate)


class Reserve(unittest.TestCase):
    def ctx(self, month, issue=0.0, budget=0.6):
        d = Path(self.t.name)
        lg = L.Ledger(d, d / "期", "2026-12-22")
        e = [{"服务": "Gemini", "美元": month}]
        lg.month_file.write_text(json.dumps({"条目": e}), encoding="utf-8")
        lg.issue.mkdir(exist_ok=True)
        lg.issue_file.write_text(json.dumps({"条目": [{"服务": "Gemini", "美元": issue}]}), encoding="utf-8")
        return types.SimpleNamespace(ledger=lg, budget=budget, offline=False, force_backup=False)

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.voice = next(s for s in steps.STEPS if s.key == "voice")

    def decide(self, *a, **k):
        return self.voice.decide(self.ctx(*a, **k))

    def test_config(self):
        self.assertEqual((common.monthly_cap(), common.issue_reserve()), (10.0, 0.55))        # 上限 12-20 用户从 8 调到 10

    def test_enough_keeps_main_voice(self):
        for m in (0.0, 9.0, 9.36, 9.45):                     # 过了九成也不换；正好剩 0.55 也够
            d = self.decide(m)
            self.assertFalse(d["用备用"], m)
            self.assertAlmostEqual(d["播客预算"] + d["视频预算"], min(0.6, 10 - m), places=2)

    def test_not_enough_switches_whole_issue(self):
        for m in (9.46, 9.8, 10.0, 10.3):
            d = self.decide(m)
            self.assertTrue(d["用备用"], m)
            self.assertEqual((d["播客预算"], d["视频预算"]), (0.0, 0.0))
            self.assertRegex(d["原因"], "不够录一整期")
            self.assertTrue(gate.CAP_REASON.search(d["原因"]), "放行判定要认得出是花费上限换的，照常放行")

    def test_rerun_same_issue_does_not_switch(self):
        """这一期已经录好、花了 0.45，再回头重做这一步：月里只剩 0.2，不该整期换声音。"""
        self.assertFalse(self.decide(9.8, issue=0.45)["用备用"])
        self.assertTrue(self.decide(9.8, issue=0.0)["用备用"])

    def test_status_is_about_next_issue(self):
        st = self.ctx(9.8, issue=0.45).ledger.status()
        self.assertTrue(st["不够一期"])
        self.assertEqual(st["剩下美元"], 0.2)
        self.assertFalse(self.ctx(9.36).ledger.status()["不够一期"])


if __name__ == "__main__":
    unittest.main()
