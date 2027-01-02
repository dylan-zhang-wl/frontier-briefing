#!/usr/bin/env python3
"""只管"小米录的单人播客"（工作日、周六）的几样规矩（2027-01-02 加）的测试。假引擎、假转写，不调模型、不花钱；要 ffmpeg。
谷歌、周日对谈、视频旁白都不许变，所以每一样都要测"不是小米单人播客时和以前一样"。
    $PY -m unittest pipeline/test_tts_mimo_solo.py"""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_sentence_patch as T  # noqa: E402
import tts  # noqa: E402
import tts_qc as Q  # noqa: E402

BASE = T.Base
NO_AHEAD = lambda self, jobs: None  # noqa: E731
MD = "## 开场\n\n" + "今天先看三件事，都和芯片有关系。" * 3 + "\n"


def qc(latin=0, zh=0, unsure=0, units=0, lost=0, misheard=0):
    """一条的对稿结果，只有挑条用得到的几项。latin：英文名没认出来几处；zh：复核判念错的中文几处；unsure：没复核的中文可疑处；
    lost：一处漏念几个字；misheard：复核判 Whisper 听错（不算错）。"""
    why = ([f"漏念：一处少了 {lost} 个字/词"] if lost >= Q.RUN_LIMIT else []) + ["数字单位少字"] * units + ["复核念错：甲"] * zh \
        + (["英文读音：foo（听写成 bar）"] if latin else [])
    rows = [{"类": "字词", "原稿": "甲", "转写": "乙", "判": w} for w, n in (("念错", zh), ("没复核", unsure), ("转写听错", misheard)) for _ in range(n)]
    return {"需重录": bool(why), "原因": why, "最长多出": 0, "最长少掉": lost, "字错率": 0.05,
            **({"英文读音": [{"原稿": "foo", "转写": "bar", "常见": True, "起": 0, "止": 1}] * latin} if latin else {}),
            **({"数字单位": [{"原稿": "1亿元", "转写": "1元", "说明": "少字：亿"}] * units} if units else {}),
            **({"复核": rows} if rows else {}), **({"复核念错": rows[:zh]} if zh else {})}


def take(n, dev=0.0, over=False, rate=None, timbre="通过", **kw):
    return {"take": n, "qc": qc(**kw), "音高": {"偏差半音": dev, "超出": over}, "音色": {"判定": timbre, "相似度": 0.8},
            "语速判": {"处理": rate or "不动"}}


def solo_taker(solo=True):
    tk = tts._Taker(tts.Ledger(0), False, True, 1, lambda *_: None, T.GATE, patching=True)
    tk.solo = solo
    return tk


class WhoIsSolo(unittest.TestCase):
    """哪条路算"小米单人播客"：只有命令行录播客（patching=True）而且用小米。视频旁白也走 make_episode，但不传 patching。"""

    def solo(self, engine, **kw):
        seen = []

        class Stop(Exception):
            pass

        def grab(tk, *a, **k):
            seen.append(tk.solo)
            raise Stop
        cfg = tts.VoiceConfig("mimo") if engine == "mimo" else tts.VoiceConfig("gemini", voice="v", style="s")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tts, "CACHE", Path(d)), mock.patch.object(tts._Taker, "series", grab), \
                mock.patch.object(tts._Taker, "prefetch", NO_AHEAD), mock.patch.object(tts, "prune_cache", lambda: None):
            with self.assertRaises(Stop):
                tts.make_episode(MD, cfg, Path(d) / "out", qc=False, timbre=False, log=lambda *_: None, **kw)
        return seen[0]

    def test_only_command_line_mimo(self):
        self.assertTrue(self.solo("mimo", patching=True))
        self.assertFalse(self.solo("mimo"))                       # 视频旁白用小米
        self.assertFalse(self.solo("gemini", patching=True))      # 谷歌录播客
        self.assertFalse(tts._Taker.solo)                         # 周日对谈自己建的录制器、整段一次合成


class ZhFirst(unittest.TestCase):
    """几条里挑一条：中文念错、漏念、数字不符的轻重排在英文名没认出来前面。"""

    def pick(self, takes, env="on", solo=True):
        with mock.patch.dict(os.environ, {"FD_QC_PICK_FACTS": env}):
            return solo_taker(solo).pick(copy.deepcopy(takes))["take"]

    def both(self, takes, new, old):
        self.assertEqual(self.pick(takes), new)
        self.assertEqual(self.pick(takes, "sum"), old)            # 退回改之前：两样合着数
        self.assertEqual(self.pick(takes, solo=False), old)       # 谷歌、对谈、视频：照旧
        self.assertEqual(tts.pick_take(copy.deepcopy(takes))["take"], old)

    def test_confirmed_chinese_before_names(self):
        """一条中文念错 1 处、另一条中文没错、英文名 3 处没认出来、还有一个名字整个没听到（也算要重录）：以前合着数，1 比 3，选中文错的。"""
        b = take(2, latin=3)
        b["qc"]["原因"].append("英文名漏念：foo")
        self.both([take(1, zh=1), b], 2, 1)

    def test_numbers_before_names(self):
        self.both([take(1, units=1), take(2, latin=2, zh=1), take(3, units=2)], 1, 1)
        b = take(2, latin=2)
        b["qc"]["原因"].append("英文名漏念：foo")
        self.both([take(1, units=1), b], 2, 1)

    def test_long_gap_is_the_worst(self):
        """一处漏念几十个字：以前不算"事实错"，比不过错一个数的。"""
        self.both([take(1, lost=60), take(2, units=1)], 2, 1)
        self.both([take(1, lost=60), take(2, lost=12, latin=1)], 2, 1)

    def test_unconfirmed_chinese_before_names(self):
        """01-01 晚试录热点二后半段：九条都只差英文名，可第 2 条有两处中文听着不对、第二个听写模型没装没法复核；以前那两处完全不算，
        选了英文名标得少、音高最正的第 2 条，两处中文是糊的，人工换成第 7 条。没复核的中文也排在英文名前面。"""
        ts = [take(1, -0.06, unsure=2, latin=6), take(2, 0.0, unsure=2, latin=5), take(3, 0.47, unsure=1, latin=6), take(7, 0.39, latin=6),
              take(8, 0.19, unsure=2, latin=6)]
        self.both(ts, 7, 2)

    def test_clean_take_never_loses_to_a_retake(self):
        """对稿过了的那条只有一处没复核的中文，别的条英文名没念准、算要重录：还是用过了的那条，也不因此多录。"""
        self.both([take(1, unsure=1), take(2, latin=3)], 1, 1)
        n = {}
        for env in ("on", "sum"):
            tk = solo_taker()
            tk.mimo, tk.total, tk.patching = True, 1, False
            tk.one = lambda cfg, text, est, t, *a, **k: take(t + 1, **(dict(unsure=1) if t == 1 else dict(latin=3)))
            with mock.patch.dict(os.environ, {"FD_QC_PICK_FACTS": env}), mock.patch.object(tts, "STARTED", tts.time.monotonic()):
                takes, best, info = tk.series(tts.VoiceConfig("mimo"), "甲。", 10.0, "块1", 1, measure=lambda x: {})
            n[env] = (len(takes), best["take"], info)
        self.assertEqual(n["on"], n["sum"])
        self.assertEqual(n["on"][:2], (2, 2))

    def test_misheard_does_not_count(self):
        """第二个听写模型说是 Whisper 听错的，不算中文错。"""
        self.both([take(1, misheard=3, latin=1), take(2, latin=2)], 1, 1)

    def test_names_still_count_when_chinese_ties(self):
        self.both([take(1, 0.1, latin=3), take(2, 1.2, latin=1)], 2, 2)

    def test_gates_still_first(self):
        """音色、音高超线、语速那几道线照旧排在前面：要不要再录的判断不变。"""
        for bad in (dict(dev=2.1, over=True), dict(rate="重录"), dict(timbre="重录")):
            self.both([take(1, latin=1, **bad), take(2, unsure=2, latin=1)], 2, 2)

    def test_old_switch_still_goes_all_the_way_back(self):
        """FD_QC_PICK_FACTS=off 还是退回 12-12 以前：只比音高。"""
        ts = [take(1, 0.1, zh=2), take(2, 1.0, zh=1)]
        self.assertEqual((self.pick(ts), self.pick(ts, "off"), self.pick(ts, "off", solo=False)), (2, 1, 1))


del BASE                # 只借假引擎，别把那边的测试再跑一遍

if __name__ == "__main__":
    unittest.main()
