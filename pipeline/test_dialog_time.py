#!/usr/bin/env python3
"""周日对谈用 MiMo 备用声音时"重录看剩余时间"（pipeline/dialog_tts.py 的 TimeGate，2026-12-08 加；fd_开关.json"备用声音重录看时间"）的测试。

假引擎、假时钟：配音、转写、量音高都是假的，不联网、不读密钥、不载模型、不花钱；拼接、响度、编码真跑（每轮两三秒的嗡嗡声）。
假时钟只在主程序干等结果时往前拨；拨过 5400 秒就抛 Killed，等于总调度把它停掉。

  · 11-29 重演（每轮用时照那天的日志）：关着超时；开着按时做完，没重录的 38 轮、偏多少都记下来；
  · 关着：不走新路，qc.json 不多写；时间充裕时开着和关着一样；两人都是 Gemini 时开着也不起作用；
  · 时间只够几条：先录偏得最多的；录着的一条卡住：到点不等，程序也退得出去；念错类也看时间；重录出错用已有录音。

    ~/.venvs/frontier-daily/bin/python -m unittest pipeline/test_dialog_time.py
"""
import concurrent.futures as CF
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

sys.dont_write_bytecode = True
PIPE = Path(__file__).resolve().parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

import dialog_tts as D           # noqa: E402
import tts                       # noqa: E402
import tts_engines as E          # noqa: E402
import tts_qc as Q               # noqa: E402

LIMIT = 5400
# 11-29 日志：第 1–57 轮第一条各用了多少秒
WALL_1129 = [87, 118, 144, 240, 106, 84, 64, 212, 75, 125, 71, 135, 109, 145, 124, 59, 89, 113, 100, 123, 121, 127, 114, 123, 99,
             108, 115, 93, 98, 131, 159, 128, 178, 105, 81, 123, 179, 138, 156, 121, 131, 129, 141, 141, 118, 127, 101, 123, 110,
             123, 84, 227, 91, 129, 98, 113, 118]
BAD_1129 = {2: 1, 8: 1, 12: 2, 14: 1, 15: 1, 20: 1, 45: 1, 48: 1, 57: 1}     # 第几轮：对稿不过几条（9 条，再 1 条）
PITCH_1129 = [1, 3, 14, 15, 16, 17, 18, 20, 22, 23, 24, 25] + list(range(26, 41))   # 27 轮音高（前 12 轮在日志的把关批里，是音高还是语速看不出；其余是假设）
RATE_1129 = list(range(41, 52))                                                      # 11 轮语速（哪几轮是假设）


class Killed(BaseException):
    """过了 5400 秒：总调度把它停掉。"""


class Clock:
    def __init__(self):
        self.now, self.cond, self.wakes, self.dead = 0.0, threading.Condition(), {}, False

    def sleep(self, d):                      # 假引擎：这条请求要 d 秒
        me = object()
        with self.cond:
            self.wakes[me] = self.now + d
            self.cond.notify_all()
            while self.now < self.wakes[me] and not self.dead:
                self.cond.wait()
            del self.wakes[me]
            if self.dead:
                raise E.TTSError("停了")

    def to(self, t):
        with self.cond:
            self.now = max(self.now, t)
            if self.now > LIMIT:
                self.dead = True
            self.cond.notify_all()
        if self.dead:
            raise Killed

    def spend(self, d):                      # 主程序自己干活（转写、拼接）用了 d 秒
        self.to(self.now + d)

    def idle(self, until=None):              # 主程序干等：拨到最近一条做完的时刻（或 until）
        with self.cond:
            ts = list(self.wakes.values()) + ([until] if until is not None else [])
        if ts:
            self.to(min(ts))


class World:
    """一次假的配音。wall(轮, 第几条) → 秒；hz(轮, 第几条) → 离参考几个半音；rate → 语速快多少；bad(轮, 第几条) → 这条念错没有。"""

    def __init__(self, n, wall, hz=lambda i, t: 0.0, rate=lambda i, t: 0.0, bad=lambda i, t: False, fail=lambda i, t: False,
                 switch="on", backup=("甲", "乙"), qc_s=5.0, measure_s=2.0, tail_s=240.0):
        self.__dict__.update({k: v for k, v in locals().items() if k != "self"})
        self.clock, self.calls, self.logs, self.by_sig, self.lock = Clock(), [], [], {}, threading.Lock()
        digits = "零一二三四五六七八九"
        # 每轮的字都不一样，都带一个数（念错＝数字不符），够 2 秒
        self.texts = [f"这是第{digits[i // 10]}{digits[i % 10]}句话，我们说说那一千零九页的材料。" for i in range(1, n + 1)]

    def script(self):
        half = max(1, self.n // 2)
        rows = [f"{'甲' if i % 2 == 0 else '乙'}：{x}" for i, x in enumerate(self.texts)]
        return "## 开场\n" + "\n".join(rows[:half]) + "\n\n## 结尾\n" + "\n".join(rows[half:]) + "\n"

    # —— 假引擎（Gemini、MiMo 两种调用法都收）
    def synthesize(self, text, *a, **kw):
        i = self.texts.index(text) + 1
        with self.lock:
            t = sum(1 for c in self.calls if c[0] == i) + 1
            self.calls.append((i, t))
        w = self.wall(i, t)
        self.clock.sleep(w)
        if self.fail(i, t):
            raise E.TTSError("假的 500")
        mimo = "clone_ref" in kw
        ref = self.refs["甲" if i % 2 else "乙"]["语速"]
        secs = len(Q.tokens(text)) / (ref * (1 + self.rate(i, t))) - 0.1
        x = 0.2 * np.sin(2 * np.pi * 150 * np.arange(int(secs * 24000)) / 24000)
        pcm = np.round(x * 32767).astype(np.int16)
        pcm[:2] = [i, t]                     # 记下是哪一条，转写、量音高时认得出
        buf = io.BytesIO()
        with wave.open(buf, "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(24000)
            f.writeframes(pcm.tobytes())
        return buf.getvalue(), {"engine": "mimo" if mimo else "gemini", "model": "假", "seconds_audio": round(secs, 2),
                                "seconds_wall": w, "cost_usd": 0.0}

    @staticmethod
    def who(raw):
        with wave.open(str(raw)) as f:
            return tuple(int(v) for v in np.frombuffer(f.readframes(2), dtype=np.int16))

    def transcribe_many(self, items):
        self.clock.spend(self.qc_s * len(items))
        out = {}
        for raw, wdir in items:
            i, t = self.who(raw)
            hyp = self.texts[i - 1]
            out[str(raw)] = hyp.replace("一千零九", "一百零九") if self.bad(i, t) else hyp
        return out

    def pitch_stats(self, raw, sr=None):
        self.clock.spend(self.measure_s)
        i, t = self.who(raw)
        ref = self.refs["甲" if i % 2 else "乙"]["音高Hz"]
        return {"音高中位数Hz": round(ref * 2 ** (self.hz(i, t) / 12), 2), "有声秒数": 2.0}

    def as_completed(self, futs):
        left = set(futs)
        while left:
            done, left = CF.wait(left, timeout=0.03, return_when=CF.FIRST_COMPLETED)
            yield from done
            if not done:
                self.clock.idle()

    def run(self):
        """跑一遍 make_dialog（只出人声）。返回人声 qc.json；超时抛 Killed。"""
        w, sp = self, dict(D.load_pairing()[0], **{s: b for s, b in D.load_backups().items() if s in self.backup})
        self.refs = {s: sp[s].ref for s in ("甲", "乙")}
        master = D.M._master

        def slow_master(*a, **k):
            w.clock.spend(w.tail_s)
            return master(*a, **k)
        ps = [mock.patch.object(D._Run, "engine", lambda run, cfg: w), mock.patch.object(Q, "transcribe_many", self.transcribe_many),
              mock.patch.object(Q, "pitch_stats", self.pitch_stats), mock.patch.object(D, "as_completed", self.as_completed),
              mock.patch.object(tts, "voice_text", lambda x, *a: (x, [])), mock.patch.object(D.M, "_master", slow_master),
              mock.patch.object(tts, "tempo_settings", lambda p=None: dict(tts.TEMPO_DEFAULTS, 对谈一轮至少秒=1.0)),
              mock.patch.dict(os.environ, {"FD_QC_NUMBERS": "on", "FD_QC_ASR2": "off", "FD_BACKUP_TIME": self.switch}),
              mock.patch.dict(D.WORKERS, mimo=2)]          # 这些场景照 11-29 那天的实况写（同时 2 条）；12-28 正式改成 4
        if hasattr(D, "TimeGate"):
            def wait(tg, q, until):
                while True:
                    try:
                        return q.get(timeout=0.03)
                    except D.queue.Empty:
                        if w.clock.now >= until:
                            return None
                        w.clock.idle(until)
            ps += [mock.patch.object(D.TimeGate, "clock", lambda tg: w.clock.now), mock.patch.object(D.TimeGate, "wait", wait)]
        with tempfile.TemporaryDirectory() as d:
            ps += [mock.patch.object(D, "CACHE", Path(d) / "tts"), mock.patch.object(tts, "CACHE", Path(d) / "tts")]
            for p in ps:
                p.start()
            try:
                D.make_dialog(self.script(), Path(d) / "out", package=None, timbre=False, tempo=True, use_backup=self.backup,
                              log=lambda *a: self.logs.append(" ".join(map(str, a))))
                text = (Path(d) / "out" / "人声" / "qc.json").read_text(encoding="utf-8").replace(d, "")
                return json.loads(text)
            finally:
                with self.clock.cond:        # 放掉还睡着的假请求
                    self.clock.dead = True
                    self.clock.cond.notify_all()
                for p in reversed(ps):
                    p.stop()


def retakes(w):
    return [c for c in w.calls if c[1] > 1]


def world_1129(**kw):
    return World(57, lambda i, t: WALL_1129[i - 1] if t == 1 else 115,
                 hz=lambda i, t: 1.6 + i * 0.03 if i in PITCH_1129 else 0.5, rate=lambda i, t: 0.15 if i in RATE_1129 else 0.0,
                 bad=lambda i, t: t <= BAD_1129.get(i, 0), **kw)


def same(q):
    """去掉写文件的时间、按临时目录算的文件夹编号，别的都要一样。"""
    q = {k: v for k, v in q.items() if k != "生成于"}
    return json.loads(re.sub(r"_out_[0-9a-f]{6}", "_out", json.dumps(q, ensure_ascii=False)))


class Nov29(unittest.TestCase):
    def test_off_is_killed(self):
        w = world_1129(switch="off")
        with self.assertRaises(Killed):
            w.run()
        self.assertTrue(any("27 轮音高超出" in x and "11 轮语速差超过 12%，重录" in x for x in w.logs))
        n = sum(1 for x in w.logs if "第" in x and "用时" in x) - 57 - 10
        self.assertTrue(8 <= n <= 14, n)     # 那天掐断时把关批录好了 12 条

    def test_on_finishes_and_records(self):
        w = world_1129()
        q = w.run()
        self.assertLess(w.clock.now, LIMIT - 300)
        for i, n in BAD_1129.items():        # 念错类都录上了
            self.assertIn((i, n + 1), w.calls)
        self.assertEqual(q["整集"]["需人工复听轮数"], 0)
        rec = q["整集"]["因时间没重录"]
        rows = rec["各轮（偏得最多的在前）"]
        redone = {i for i, t in w.calls if t > 1 + BAD_1129.get(i, 0)}
        self.assertEqual({r["轮"] for r in rows}, set(PITCH_1129 + RATE_1129))
        self.assertLessEqual(len(redone), 4)
        self.assertEqual(rec["轮数"], 38)
        self.assertEqual(rows[0]["轮"], 40)
        self.assertIn("音高差 +2.8 个半音（允许 1.5）", rows[0]["偏多少"])
        self.assertTrue(any("语速差 +" in r["偏多少"] for r in rows))
        self.assertTrue(any("38 轮没重录" in x for x in q["整集"]["提醒"]))
        self.assertTrue(any("38 轮没重录" in x for x in w.logs))
        self.assertEqual(q["各轮"][39]["音高把关"]["说明"], "时间不够，没再录")
        self.assertIn(39, q["整集"]["音高把关"]["甲"]["时间不够没再录的轮"])


class SameAsBefore(unittest.TestCase):
    KW = dict(hz=lambda i, t: 2.0 if i in (3, 6) and t < 3 else 4.0 if i == 5 and t == 1 else 0.2,
              rate=lambda i, t: 0.2 if i == 4 and t == 1 else 0.0, bad=lambda i, t: i == 7 and t < 3)
    EXPECT = [(3, 2), (3, 3), (4, 2), (5, 2), (6, 2), (6, 3), (7, 2), (7, 3)]

    def test_plenty_of_time(self):
        for backup in (("甲", "乙"), ("甲",)):              # 两人都用备用；只有甲用备用、乙还是 Gemini
            with self.subTest(备用=backup):
                off = World(8, lambda i, t: 20 + i, switch="off", backup=backup, **self.KW)
                with mock.patch.object(D, "retake_in_time", side_effect=AssertionError("关着不该走这里")):
                    a = off.run()
                on = World(8, lambda i, t: 20 + i, switch="on", backup=backup, **self.KW)
                b = on.run()
                self.assertEqual(sorted(retakes(off)), self.EXPECT)
                self.assertEqual(sorted(on.calls), sorted(off.calls))
                self.assertEqual(same(a), same(b))
                self.assertNotIn("因时间没重录", json.dumps(b, ensure_ascii=False))

    def test_gemini_not_affected(self):
        """两人都是 Gemini：再慢、开着，也和关着一样（不走新路）。"""
        got = []
        for sw in ("off", "on"):
            w = World(8, lambda i, t: 400, switch=sw, backup=(), **self.KW)
            with mock.patch.object(D, "retake_in_time", side_effect=AssertionError("Gemini 不该走这里")):
                got.append((same(w.run()), sorted(w.calls), w.logs))
            self.assertEqual(sorted(retakes(w)), self.EXPECT)
        self.assertEqual(got[0][:2], got[1][:2])
        self.assertEqual([x for x in got[0][2] if "第" not in x], [x for x in got[1][2] if "第" not in x])


class Short(unittest.TestCase):
    def test_worst_first(self):
        """8 轮都偏，时间只够几条：录的是偏得最多的那几轮，没录的也从偏得多到少列出来。"""
        w = World(8, lambda i, t: 950, hz=lambda i, t: 1.6 + 0.1 * i if t == 1 else 0.0)   # 第一遍约 3800 秒
        with mock.patch.object(D, "TIME_TAIL_S", 300):
            q = w.run()
        self.assertEqual(sorted(i for i, t in retakes(w)), [7, 8])
        rows = q["整集"]["因时间没重录"]["各轮（偏得最多的在前）"]
        self.assertEqual([r["轮"] for r in rows], [6, 5, 4, 3, 2, 1])
        self.assertLess(w.clock.now, LIMIT)

    def test_stuck_request_is_dropped(self):
        """把关重录里一条卡了 5000 秒：到点不等，按时做完，别的重录照用。"""
        w = World(8, lambda i, t: 100 if t == 1 or i != 4 else 5000, hz=lambda i, t: 2.0 if i in (4, 5, 6) and t == 1 else 0.0)
        q = w.run()
        self.assertLess(w.clock.now, LIMIT)
        self.assertEqual([r["轮"] for r in q["整集"]["因时间没重录"]["各轮（偏得最多的在前）"]], [4])
        self.assertEqual([r["共录几条"] for r in q["各轮"]], [1, 1, 1, 1, 2, 2, 1, 1])

    def test_misread_also_timed(self):
        """第一遍就用了大半时间：念错的也不重录，标需人工复听、写明原因。"""
        w = World(8, lambda i, t: 1150, bad=lambda i, t: i == 3 and t == 1, hz=lambda i, t: 2.0 if i == 5 else 0.0)
        q = w.run()
        self.assertEqual(retakes(w), [])
        rows = q["整集"]["因时间没重录"]["各轮（偏得最多的在前）"]
        self.assertEqual([(r["轮"], r["没重录"]) for r in rows], [(3, ["念错漏念"]), (5, ["音高"])])
        self.assertIn("数字不符", rows[0]["偏多少"])
        self.assertTrue(q["各轮"][2]["需人工复听"])

    def test_failed_retake_keeps_old_take(self):
        w = World(8, lambda i, t: 60, hz=lambda i, t: 2.0 if i == 4 else 0.0, fail=lambda i, t: t > 1)
        q = w.run()
        self.assertEqual(len(retakes(w)), D.Q.MIMO_RETAKES)  # MiMo 开着看时间最多再录 4 次（12-28），不会一直试
        self.assertIn("假的 500", q["各轮"][3]["音高把关"]["重录出错"])
        off = World(8, lambda i, t: 60, hz=lambda i, t: 2.0 if i == 4 else 0.0, fail=lambda i, t: t > 1, switch="off")
        with self.assertRaises(D.SynthFailed):              # 关着照旧：整期报错
            off.run()

    def test_process_can_exit(self):
        """真时钟、真线程：一条卡住 60 秒，到点走人以后整个程序马上退得出去（线程池就退不出去）。"""
        code = ("import sys, time, threading; sys.path.insert(0, %r); import dialog_tts as D\n"
                "from pathlib import Path; import tempfile\n"
                "D.CACHE = Path(tempfile.mkdtemp()); (D.CACHE / 'chunks').mkdir()\n"
                "D.tts._synth = lambda *a: time.sleep(60)\n"
                "D._Run.engine = lambda *a: None\n"
                "run = D._Run(D.tts.Ledger(0), False, print); tg = D.TimeGate(); tg.clip_s = 0.1\n"
                "u = {'cfg': D.load_backups()['甲'].cfg, 'text': '一句话', 'index': 0, 'speaker': '甲', 'chapter_title': '开场', 'est': 1.0}\n"
                "print(len(D._synth_until(run, tg, [(u, 1)], 1.0)[1]))\n" % str(PIPE))
        t0 = time.time()
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=55)
        self.assertEqual((r.returncode, r.stdout.strip().splitlines()[-1]), (0, "1"), r.stderr[-500:])
        self.assertLess(time.time() - t0, 50)


class OffBy(unittest.TestCase):
    def test_score_and_words(self):
        gate, tst = {"允许偏差半音": 1.5}, tts.TEMPO_DEFAULTS
        timbre = {"音色": {"判定": "重录", "相似度": 0.4, "门槛": [0.6, 0.65]}}
        rate = {"语速判": tts.tempo_decision(5.0, 4.0, tst)}
        odd = {"跑偏": {"跑偏": True, "原因": ["时长是估计的 1.80 倍"]}}
        got = [D.off_by(r, gate, tst) for r in (timbre, rate, odd, {})]
        self.assertAlmostEqual(got[0][0], 1.5)
        self.assertEqual(got[0][1], "音色相似度 0.40（重录线 0.6）")
        self.assertAlmostEqual(got[1][0], 0.25 / 0.12)
        self.assertIn("语速差 +25%（允许 12%，后期变速后差 +15%）", got[1][1])
        self.assertGreater(got[2][0], 100 - 1)
        self.assertIn("时长是估计的 1.80 倍", got[2][1])
        self.assertEqual(got[3], (0.0, ""))


class Switch(unittest.TestCase):
    def test_same_workers_as_podcast(self):
        self.assertEqual(D.WORKERS["mimo"], tts.MIMO_WORKERS)

    def test_default_off(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ):
            os.environ.pop("FD_BACKUP_TIME", None)
            f = Path(d) / "fd_开关.json"
            with mock.patch.object(Q, "SWITCH_FILE", f):
                self.assertFalse(D.time_switch()[0])
                for v, want in (("开", True), ("关", False), ("什么", False)):
                    f.write_text(json.dumps({"备用声音重录看时间": v}), encoding="utf-8")
                    self.assertEqual(D.time_switch()[0], want)
                os.environ["FD_BACKUP_TIME"] = "on"
                self.assertTrue(D.time_switch()[0])
        self.assertIn(D.TIME_KEY, json.loads((PIPE.parent / "fd_开关.json").read_text(encoding="utf-8")))

    def test_limit_matches_fd(self):
        from orchestrator import steps
        self.assertLessEqual(D.TIME_LIMIT_S + 900, steps.Voice.timeout)


if __name__ == "__main__":
    unittest.main(verbosity=1)
