#!/usr/bin/env python3
"""只管"小米录的单人播客"（工作日、周六）的几样规矩（2027-01-02 加）的测试。假引擎、假转写，不调模型、不花钱；要 ffmpeg。
谷歌、周日对谈、视频旁白都不许变，所以每一样都要测"不是小米单人播客时和以前一样"。
    $PY -m unittest pipeline/test_tts_mimo_solo.py"""
import copy
import json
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
            "语速判": {"处理": rate or "不动", "相差": 0.18 if rate else 0.0}}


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


SERIOUS, CALM, UPBEAT = "serious and concerned", "calm and steady", "gently upbeat"
ST = tts.TEMPO_DEFAULTS


class ToneRateRule(unittest.TestCase):
    """serious and concerned：色板写它比平常慢 8%（目标 4.48 × 0.92 ＝ 4.122），整段录出来并不慢。"""

    def test_slowed_down_as_before_but_not_retaken(self):
        """01-01 晚试录热点二两段的中位 4.89、4.90 字／秒，比目标快 19%：以前判重录；现在只在后期放慢，倍数和以前一样。"""
        for rate in (4.702, 4.893, 4.996):
            old, new = tts.tempo_decision(rate, 4.122, ST, slow_only=True), tts.tempo_decision(rate, 4.122, ST, slow_only=True, plain=4.48)
            self.assertEqual((old["处理"], new["处理"]), ("重录", "后期调"))
            self.assertEqual({k: v for k, v in old.items() if k != "处理"}, {k: v for k, v in new.items() if k not in ("处理", "说明")})
            self.assertIn("不重录", new["说明"])

    def test_really_off_is_still_retaken(self):
        """比平常的语速也快过（慢过）12%：照旧重录。"""
        for rate in (5.1, 6.1, 3.5):
            self.assertEqual(tts.tempo_decision(rate, 4.122, ST, slow_only=True, plain=4.48), tts.tempo_decision(rate, 4.122, ST, slow_only=True))
            self.assertTrue(tts.rate_failed({"语速判": tts.tempo_decision(rate, 4.122, ST, slow_only=True, plain=4.48)}))

    def test_never_stricter(self):
        """只会少重录，不会多：原来在目标 12% 以内的，一个不变。"""
        for k in range(363, 462, 3):
            self.assertEqual(tts.tempo_decision(k / 100, 4.122, ST, slow_only=True, plain=4.48), tts.tempo_decision(k / 100, 4.122, ST, slow_only=True))


class ToneRateEpisode(unittest.TestCase):
    """整条路：谁少录、谁不变。假引擎每条都一样快。"""

    def go(self, word, rate, env="on", engine="mimo", **kw):
        n = len(Q.tokens(tts.spoken(tts.plan_chunks(tts.parse_script(MD), tts.CHUNK_MAX)[0]["text"])))
        secs = n / rate

        class Engine:
            def synthesize(self_, text, *a, **k):
                x = 0.1 * T.np.sin(T.np.arange(int((secs - 0.23) * T.SR)) * 0.05)          # 去首尾静音时两头共留 0.23 秒
                x = T.np.concatenate([T.np.zeros(int(0.3 * T.SR)), x, T.np.zeros(int(0.3 * T.SR))])
                return T.wav_bytes(x), {"engine": engine, "seconds_audio": round(secs, 2), "seconds_wall": 0.0, "cost_usd": 0.0, "finish_reason": "STOP"}
        p = tts.load_profile()
        cfg = (tts.VoiceConfig("mimo", model=p["备用声音"]["模型"], clone_ref=str(tts.PIPE.parent / p["备用声音"]["参考音"])) if engine == "mimo"
               else tts.VoiceConfig("gemini", voice=p["主声音"]["声音ID"]))
        kw = {"patching": True, **kw}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tts, "CACHE", Path(d)), mock.patch.object(tts, "_engine", lambda c: Engine()), \
                mock.patch.object(tts, "prune_cache", lambda: None), mock.patch.object(tts, "STARTED", tts.time.monotonic()), \
                mock.patch.dict(os.environ, {"FD_MIMO_TONE_RATE": env, "FD_SENTENCE_PATCH": "off"}):
            r = tts.make_episode(MD, cfg, Path(d) / "out", qc=False, timbre=False, tempo=True, palette=True, style_map={"开场": word},
                                 ledger=tts.Ledger(9), log=lambda *_: None, **kw)["qc"][0]
        return r["共录几条"], r["语速微调"]["用了变速"], r["语速微调"]["处理"]

    def test_no_useless_retakes(self):
        """4.9 字／秒：以前再录 4 次、每次一样快；现在一次不录，照样放慢 8%。"""
        self.assertEqual(self.go(SERIOUS, 4.9), (1, 0.92, "后期调"))
        self.assertEqual(self.go(SERIOUS, 4.9, env="off"), (1 + Q.MIMO_RETAKES, 0.92, "重录"))

    def test_far_off_once(self):
        """5.3 字／秒，比平常也快 18%：再试一次，还这样就不再试。"""
        self.assertEqual(self.go(SERIOUS, 5.3), (2, 0.92, "重录"))
        self.assertEqual(self.go(SERIOUS, 5.3, env="off")[0], 1 + Q.MIMO_RETAKES)

    def test_other_tones_unchanged(self):
        for word in (CALM, UPBEAT):
            self.assertEqual(self.go(word, 5.3), self.go(word, 5.3, env="off"))
            self.assertEqual(self.go(word, 5.3)[0], 1 + Q.MIMO_RETAKES)

    def test_video_and_google_unchanged(self):
        self.assertEqual(self.go(SERIOUS, 4.9, patching=False), self.go(SERIOUS, 4.9, env="off", patching=False))
        self.assertEqual(self.go(SERIOUS, 5.3, engine="gemini"), self.go(SERIOUS, 5.3, env="off", engine="gemini"))
        self.assertGreater(self.go(SERIOUS, 4.9, patching=False)[0], 1)


class ToneRateSeries(unittest.TestCase):
    """只因语速才少录：漏念、音高、音色、英文名的重录次数照旧。"""

    def go(self, tries, first=None, **fault):
        """每条都语速不合格，再带上 fault 里的毛病；first：第 1 条单独给。"""
        tk = solo_taker()
        tk.mimo, tk.total, tk.rate_tries, tk.patching = True, 1, tries, False
        tk.one = lambda cfg, text, est, t, *a, **k: take(t + 1, rate="重录", **(first if first and t == 0 else fault))
        with mock.patch.object(tts, "STARTED", tts.time.monotonic()):
            takes, _, info = tk.series(tts.VoiceConfig("mimo"), "甲。", 10.0, "块1", 1, measure=lambda x: {})
        return len(takes), {k: v for k, v in info.items() if v and k.startswith("为")}

    def test_counts(self):
        n = Q.MIMO_RETAKES
        self.assertEqual(self.go(None), (1 + n, {"为语速再录": n}))                                    # 以前
        self.assertEqual(self.go(1), (2, {"为语速再录": 1}))

    def test_other_faults_as_before(self):
        """音高超线、音色不像、漏念一大段（多半正是它让语速变快）、中文念错：一次不少。"""
        for fault in (dict(over=True, dev=2.0), dict(timbre="重录"), dict(lost=30), dict(zh=1)):
            self.assertEqual(self.go(1, **fault), self.go(None, **fault))
            self.assertGreater(self.go(1, **fault)[0], 2)

    def test_names_take_over(self):
        """语速那一次用完了，音高合适的那条还有常见英文名没念准：剩下的次数照老规矩留给英文名，总数和以前一样。"""
        first = dict(over=True, dev=2.0)
        self.assertEqual(self.go(None, first, latin=1), (5, {"为音高再录": 1, "为语速再录": 3}))
        self.assertEqual(self.go(1, first, latin=1), (5, {"为音高再录": 1, "为语速再录": 1, "为英文读音再录": 2}))


LOW, HIGH = 150.0, 150.0 * 2 ** (7 / 12)            # 差 7 个半音


def clip(*parts):
    """(秒, 赫兹) 一段段接起来；赫兹给 0 是静音。"""
    return T.np.concatenate([T.np.zeros(int(s * T.SR)) if not hz else T.tone(s, hz) for s, hz in parts])


class SeamRuler(unittest.TestCase):
    """量接缝的尺子：按有声的时长取窗，1.0 秒、1.5 秒各量一次，取差得少的那个。"""

    def test_edges(self):
        x = clip((0.5, 0), (2.0, LOW), (0.6, 0), (3.0, HIGH), (0.5, 0))
        head, tail = Q.edge_pitch(x), Q.edge_pitch(x, end=True)
        for got, hz in ((head, LOW), (tail, HIGH)):
            self.assertEqual(len(got), 2)
            for v in got:
                self.assertAlmostEqual(Q.semitones(v, hz), 0, delta=0.1)
        self.assertAlmostEqual(Q.seam_rise(tail, head), -7, delta=0.15)
        self.assertAlmostEqual(Q.seam_rise(head, tail), 7, delta=0.15)

    def test_smaller_of_two_windows(self):
        """只有短窗里高、长窗里不高（一个字扬起来）：不算高。"""
        self.assertAlmostEqual(Q.seam_rise((150.0, 150.0), (225.0, 168.4)), 2.0, delta=0.05)

    def test_too_short_is_not_judged(self):
        short = clip((0.3, 0), (0.6, LOW), (0.3, 0))
        self.assertEqual(Q.edge_pitch(short), (None, None))
        self.assertIsNone(Q.seam_rise((None, None), (150.0, 150.0)))
        self.assertIsNone(Q.seam_rise(None, (150.0, 150.0)))
        self.assertAlmostEqual(Q.seam_rise((150.0, None), (225.0, 150.0)), 7.0, delta=0.05)      # 只有一种窗量得到就用它


class SeamPick(unittest.TestCase):
    """最后定用哪条时，接缝只当靠后的参考。"""

    def choose(self, rises, takes, on=True):
        tk = solo_taker()
        tk.seam, tk.tail = on, (150.0, 150.0)
        ts = [dict(x, raw=str(i)) for i, x in enumerate(copy.deepcopy(takes))]
        with mock.patch.object(Q, "edge_pitch", lambda raw, end=False: (150.0 * 2 ** (rises[int(raw)] / 12),) * 2):
            return tk.choose(ts)

    def test_only_breaks_ties(self):
        """两条都合格、错得一样多：以前选音高最正的第 1 条，它开口高 7 个半音；现在选第 2 条。"""
        ts = [take(1, 0.1, latin=1), take(2, 0.9, latin=1)]
        got = self.choose([7.0, 1.0], ts)
        self.assertEqual((got["take"], got["接缝"]), (2, {"比前一段收尾高半音": 1.0, "超线": False, "各条": {"1": 7.0, "2": 1.0}, "不看接缝会选第几条": 1}))
        self.assertEqual(self.choose([7.0, 1.0], ts, on=False)["take"], 1)
        self.assertNotIn("接缝", self.choose([7.0, 1.0], ts, on=False))

    def test_under_the_line_changes_nothing(self):
        got = self.choose([4.9, 0.0], [take(1, 0.1), take(2, 0.9)])
        self.assertEqual((got["take"], got["接缝"]), (1, {"比前一段收尾高半音": 4.9, "超线": False, "各条": {"1": 4.9, "2": 0.0}}))

    def test_never_beats_a_fault(self):
        """重录线、中文错、英文名都排在接缝前面。"""
        for worse in (dict(zh=1), dict(latin=1), dict(unsure=1), dict(dev=2.0, over=True), dict(rate="重录"), dict(timbre="重录")):
            got = self.choose([9.0, 0.0], [take(1), take(2, **worse)])
            self.assertEqual((got["take"], got["接缝"]["超线"]), (1, True))

    def test_all_over_takes_the_least(self):
        self.assertEqual(self.choose([8.0, 5.4, 9.0], [take(1, 0.1), take(2, 0.9), take(3, 0.0)])["take"], 2)

    def test_whole_round_real_audio(self):
        """整段流程、真量音频：几条都只差英文名，开关两边录的条数一样；开着选开口不高的那条，下一段从它的收尾接着比。"""
        out = {}
        for on in (True, False):
            tk = solo_taker()
            tk.mimo, tk.total, tk.weights, tk.patching, tk.seam, tk.tail = True, 2, [1.0, 1.0], False, on, (LOW, LOW)
            tk.one = lambda cfg, text, est, t, *a, **k: dict(take(t + 1, dev=0.1 * (t + 1), latin=1), raw=clip((0.3, 0), (3.0, LOW if t == 2 else HIGH), (0.3, 0)))
            with mock.patch.object(tts, "STARTED", tts.time.monotonic()):
                takes, best, info = tk.series(tts.VoiceConfig("mimo"), "甲。", 10.0, "块2", 2, measure=lambda x: {})
            out[on] = (len(takes), info, best["take"])
            if on:
                self.assertAlmostEqual(Q.semitones(tk.tail[0], LOW), 0, delta=0.1)
        self.assertEqual(out[True][:2], out[False][:2])
        self.assertEqual((out[True][2], out[False][2]), (3, 1))

    def test_measuring_trouble_never_stops_the_episode(self):
        tk, logs = solo_taker(), []
        tk.seam, tk.tail, tk.log = True, (150.0, 150.0), logs.append
        with mock.patch.object(Q, "edge_pitch", side_effect=RuntimeError("读不了")):
            self.assertEqual(tk.choose([take(1, 0.5), take(2, 0.1)])["take"], 2)
        self.assertTrue(any("接缝" in x for x in logs))


class SeamEpisode(unittest.TestCase):
    """整条路：三段，第二段开口比第一段收尾高 7 个半音。录几次、录什么都不因接缝变。"""
    MD = "".join(f"## {t}\n\n{t}先看三件事，都和芯片有关系。" + "今天先看三件事，都和芯片有关系。" * 2 + "\n\n" for t in ("开场", "热点一", "结尾"))

    def go(self, env="on", engine="mimo", **kw):
        hz, asked, logs = iter([LOW, HIGH, HIGH]), [], []

        class Engine:
            def synthesize(self_, text, *a, **k):
                asked.append(text)
                x = clip((0.3, 0), (8.0, next(hz)), (0.3, 0))
                return T.wav_bytes(x), {"engine": engine, "seconds_audio": 8.6, "seconds_wall": 0.0, "cost_usd": 0.0, "finish_reason": "STOP"}
        cfg = tts.VoiceConfig("mimo") if engine == "mimo" else tts.VoiceConfig("gemini", voice="v", style="s")
        kw = {"patching": True, **kw}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(tts, "CACHE", Path(d)), mock.patch.object(tts, "_engine", lambda c: Engine()), \
                mock.patch.object(tts._Taker, "prefetch", NO_AHEAD), mock.patch.object(tts, "prune_cache", lambda: None), \
                mock.patch.dict(os.environ, {"FD_MIMO_SEAM": env}):
            tts.make_episode(self.MD, cfg, Path(d) / "out", qc=False, timbre=False, ledger=tts.Ledger(9), log=logs.append, **kw)
            q = json.loads((Path(d) / "out" / "qc.json").read_text(encoding="utf-8"))
            return q, asked, "\n".join(map(str, logs)), (Path(d) / "out" / "episode.mp3").read_bytes()

    def test_written_down(self):
        q, asked, log, _ = self.go()
        a, b, c = q["各块"]
        self.assertNotIn("接缝", a)
        self.assertEqual((b["接缝"]["比前一段收尾高半音"], b["接缝"]["超线"], b["接缝"]["换章"]), (7.0, True, True))
        self.assertEqual((c["接缝"]["比前一段收尾高半音"], c["接缝"]["超线"]), (0.0, False))
        self.assertEqual(q["整集"]["接缝"], {"超过几个半音算突兀": Q.SEAM_LINE_ST, "量了几处": 2, "超线": [{"块": "1→2", "高半音": 7.0, "换章": True}], "因接缝换了一条的块": []})
        self.assertIn("高 7.0 个半音", log)

    def test_no_extra_takes_and_same_sound(self):
        on, off = self.go(), self.go("off")
        self.assertEqual(len(on[1]), 3)
        self.assertEqual(on[1], off[1])
        self.assertEqual(on[3], off[3])
        self.assertNotIn("接缝", json.dumps(off[0], ensure_ascii=False) + off[2])

    def test_only_mimo_solo(self):
        for kw in (dict(patching=False), dict(engine="gemini")):
            q, _, log, _ = self.go(**kw)
            self.assertNotIn("接缝", json.dumps(q, ensure_ascii=False) + log)
        self.assertFalse(tts._Taker.seam)


del BASE                # 只借假引擎，别把那边的测试再跑一遍

if __name__ == "__main__":
    unittest.main()
