#!/usr/bin/env python3
"""只重录念错的那几句，接回原来那一条（2026-12-20 加；开关"只重录念错的句子"，环境变量 FD_SENTENCE_PATCH 优先，没写按关）。

为什么：一块约一分钟、八九句，错一个字就整块重录。12-14 至 12-17 四期播客，念错类重录占配音花费的 24%；整块重录还常在
别处念出新错（12-14 块 4 录了 5 条），最后只好挑一条字对、音高却偏的。只换错的那一句，别的句子一个样本都不动。

做法（tts._Taker.series 在整块重录之前先试这里；原来只用于 Gemini，2026-12-28 起 MiMo 备用也用，念错的多半只是一个英文名）：
  1. 底条：有错、但音高、音色、语速都过线的那一条里，错句最少的。没有这样的底条就不做，照旧整块重录。
  2. 找错句：按对稿结果（念错、数字、单位、漏念、专名）定位到第几句；定不了位就不做。
  3. 切口：只切在句子之间的停顿里（逐词时间定位，再找最长的一段静音）。停顿太短、对不上的句界不切，把相邻那句一起重录；
     要换的一段不到 MIN_GROUP_S 秒，也把相邻较短的一句带上（单独念两三秒的短句，响度、快慢常和整段不一样）。
  4. 补录：同一个声音、同一句语气，只念那一句（或那一组）。先单独对稿；还错、或接上去不合适就再录，最多 TRIES 次。
  5. 接得上才接（FIT）：快慢、响度和底条里同一段比要在线内，响度差再用固定增益补平；音高要么和底条同一段差不多，要么和前后
     两句的落差不超过这个声音平时相邻两句的落差；量不出音高的不接；音色判"重录"的不接。另外专看接缝两侧各 SEAM_S 秒：
     响度、音高的落差不能比底条原来同一处明显大（单独念的一句，句尾容易像收尾一样压下去，整句平均看不出来）。换掉的只有说话的那一段，
     句子前后的停顿用底条原来的；两头各 8 毫秒淡入淡出。
  6. 接好以后整块重新对稿、量音高音色（和别的条同一套）：多出底条没有的错就整条不要，退回整块重录。
qc.json 那一条写"句子补录"：底条第几条、换了哪几句、各录几次、音高差、时长比、增益、切口静音多长。
门槛怎么定的（2026-12-20 云端拿 12-17 的三块真录音量，花了 $0.10）：8 秒以上的句子单独补 4 句都接得上，2–3 秒的短句 5 句只成 1 句，
所以要换的一段至少 7 秒；同一块整块录两次，同一句音高本来就差 0.3–4.4 个半音、时长 0.81–1.30 倍、响度 1.6 分贝以内；
一条里相邻两句的音高落差，中间值 2.1 个半音，三成半超过 3 个。
第二轮（花了 $0.03）：指定换 4 句都接上了，7 处接缝里 6 处和原来同一处持平或更好，1 处句尾压低（响度差 4.8 分贝、音高差 10 个半音，
原来 0.9、1.4），所以加了接缝那道关。原录音自己的 23 处句界：响度差中间值 1.7、四分之三在 4.1 以内；音高差 2.8、4.6 以内。"""
import re
import subprocess
import wave

import numpy as np

import tts_qc as Q

KEY, ENV = "只重录念错的句子", "FD_SENTENCE_PATCH"
SR = 24000
TRIES = 3                 # 一组句子最多补录几次（一次约十来秒音频）
MIN_GAP_S = 0.12          # 句界两边的停顿至少这么长才切
MIN_GROUP_S = 7.0         # 一组至少这么长（不够就带上相邻的一句）
MAX_GROUP_S = 32.0        # 一组（错句＋切不开的邻句）最长多少秒
MAX_SHARE = 0.5           # 各组加起来超过这一块的一半，就不如整块重录
FREE_SHARE, FREE_TRIES = 0.9, 8      # MiMo（12-28 加）：重录不花钱，放宽到九成、最多试 8 次
RARE_TRIES = 2            # 只有生僻英文名听写对不上时（tts_qc.rare_only）
PACE_MOST = 1.15          # MiMo 补录的句子最多变速多少倍（match_pace）
FADE_S = 0.008
QUIET_DB = -45.0          # 和 tts_qc.chapter_cuts 同一条静音线（相对满刻度）
FIT = {"音高半音": 1.5, "和邻句音高半音": 3.0, "时长比": (0.85, 1.18), "增益dB": 3.0}
SEAM_S = 1.5              # 接缝两侧各看多长
SEAM = {"响度dB": (3.0, 1.0), "音高半音": (4.0, 1.5)}      # 不超过前一个数，或不超过原来同一处加后一个数


class CannotPatch(Exception):
    """这一块不适合补句子（说明原因），调用方照旧整块重录。"""


def switch():
    return Q._switch(KEY, ENV)


def split_units(text):
    """按句末标点和换行切成句；拼回去一字不差。"""
    out = re.findall(r"[^。！？!?\n]*[。！？!?]+[”」’』）)]*\n*|[^。！？!?\n]+\n*|\n+", text)
    units = []
    for u in out:
        if units and not re.search(r"[\w\u4e00-\u9fff]", u):
            units[-1] += u
        else:
            units.append(u)
    assert "".join(units) == text
    return units


def _owner(units, spoken, tok):
    """每个记号属于第几句；逐句切记号和整段切记号对不上（数字跨句之类）就返回 None。"""
    whole, owner = tok(spoken("".join(units))), []
    parts = []
    for i, u in enumerate(units):
        t = tok(spoken(u))
        parts += t
        owner += [i] * len(t)
    return owner if parts == whole else None


def error_units(units, qc, spoken):
    """对稿结果 → 哪几句有错（下标集合）。定不了位就抛 CannotPatch。"""
    ref_text, hyp_text = spoken("".join(units)), qc.get("转写") or ""
    if qc.get("废条") or not hyp_text:
        raise CannotPatch("这一条没有转写")
    bad, want = set(), 0
    own2 = _owner(units, spoken, Q.qc_tokens)
    own = _owner(units, spoken, Q.tokens)
    if own is None or own2 is None:
        raise CannotPatch("句子和记号对不上")
    R2, H2 = Q.qc_tokens(ref_text), Q.qc_tokens(hyp_text)
    if qc.get("数字不符"):
        pairs = {(x["原稿"], x["转写"]) for x in qc["数字不符"]}
        want += 1
        for x in Q.number_mismatches(ref_text, hyp_text, R2, H2, Q.align(R2, H2)):
            if (x["原稿"], x["转写"]) in pairs:
                bad |= {own2[k] for k in range(x["起"], min(x["止"], len(own2)))}
    if qc.get("复核念错"):
        pairs = {(x["原稿"], x["转写"]) for x in qc["复核念错"]}
        want += 1
        rows = Q.suspects(R2, H2, numbers=Q.numbers_switch()[0]) + Q.number_mismatches(ref_text, hyp_text, R2, H2, Q.align(R2, H2))
        for x in rows:
            if (x["原稿"], x["转写"]) in pairs:
                bad |= {own2[k] for k in range(x["起"], min(x["止"], len(own2)))}
    if qc.get("英文读音"):                    # 12-28：MiMo 念错的英文名，对稿时已记下是第几个记号
        want += 1
        for x in qc["英文读音"]:
            bad |= {own[k] for k in range(x["起"], min(x["止"], len(own)))}
    old = [r for r in qc.get("原因") or [] if not r.startswith(Q._NEW_REASONS + (Q._LATIN_REASON,))]
    if old:                                   # 单位、漏念、专名、多念：把转写按句分开，逐句再对一次
        want += 1
        R, H = Q.tokens(ref_text), Q.tokens(hyp_text)
        at, last = [], 0
        for _, ri, hj in Q._ref_positions(Q.align(R, H)):
            if ri is not None:
                at.append(hj if hj is not None else last)
            last = hj + 1 if hj is not None else last
        starts = [at[own.index(i)] if i in own else None for i in range(len(units))]
        for i, u in enumerate(units):
            if starts[i] is None:
                continue
            nxt = next((s for s in starts[i + 1:] if s is not None), len(H))
            sub = Q.check(spoken(u), "".join(t if not re.match(r"[a-z]", t) else f" {t} " for t in H[starts[i]:nxt]))
            if [r for r in sub["原因"] if r.split("：")[0][:4] in {x.split("：")[0][:4] for x in old}]:
                bad.add(i)
    if not bad or (want > 1 and len(bad) > max(3, len(units) // 2) and not qc.get("英文读音")):
        raise CannotPatch("错在哪一句定不下来" if not bad else f"错句太多（{len(bad)} 句）")
    return bad


def latin_in(units, qc, spoken, a, z):
    """第 a–z 句（下标，含两头）里有几处英文名没念准。"""
    own = _owner(units, spoken, Q.tokens) or []
    return sum(1 for x in qc.get("英文读音") or [] if x["起"] < len(own) and a <= own[x["起"]] <= z)


def read_wav(path):
    with wave.open(str(path)) as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1 or w.getframerate() != SR:
            return np.asarray(Q.read_audio(path, SR), dtype=np.float64)
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768


def write_wav(path, x):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(np.round(np.clip(x, -1, 32767 / 32768) * 32768).astype(np.int16).tobytes())


def speech_edges(x, pad=0.02):
    """说话从第几个样本到第几个样本（10 毫秒一窗，静音线 QUIET_DB，两头各留 pad 秒）。"""
    w = int(SR * 0.01)
    m = len(x) // w
    if not m:
        return 0, len(x)
    db = 20 * np.log10(np.sqrt((x[:m * w].reshape(m, w) ** 2).mean(axis=1)) + 1e-9)
    on = np.where(db >= QUIET_DB)[0]
    if not len(on):
        return 0, len(x)
    p = int(pad * SR)
    return max(0, on[0] * w - p), min(len(x), (on[-1] + 1) * w + p)


def speech_db(x):
    """说话部分的平均响度（分贝）：只算比最响一窗低 30 分贝以内的窗，停顿不拉低它。"""
    w = int(SR * 0.02)
    m = len(x) // w
    if not m:
        return None
    e = (x[:m * w].reshape(m, w) ** 2).mean(axis=1)
    e = e[e > e.max() * 1e-3]
    return float(10 * np.log10(e.mean() + 1e-12)) if len(e) else None


def plan_groups(units, bad, cuts, n_samples, share=MAX_SHARE):
    """错句 → 要重录的几组 [(起句, 止句)]，左右句界都能切。cuts：tts_qc.chapter_cuts 的结果（len(units)-1 个）。"""
    def ok(b):                  # 第 b 句和第 b+1 句之间
        return b < 0 or b >= len(units) - 1 or (cuts[b]["对上"] and cuts[b]["静音秒"] >= MIN_GAP_S)

    def t(b):
        return 0.0 if b < 0 else n_samples / SR if b >= len(units) - 1 else cuts[b]["秒"]
    def widen(a, z):
        while not ok(a - 1):
            a -= 1
        while not ok(z):
            z += 1
        return a, z
    last, groups = len(units) - 1, []
    for i in sorted(bad):
        a, z = widen(i, i)
        while t(z) - t(a - 1) < MIN_GROUP_S:
            more = [widen(*g) for g in ((a - 1, z), (a, z + 1)) if g[0] >= 0 and g[1] <= last]
            if not more:
                break
            a, z = min(more, key=lambda g: t(g[1]) - t(g[0] - 1))
        while groups and a <= groups[-1][1] + 1:
            b = groups.pop()
            a, z = min(a, b[0]), max(z, b[1])
        groups.append((a, z))
    spans = [(t(a - 1), t(z)) for a, z in groups]
    total = n_samples / SR
    if any(e - s > MAX_GROUP_S for s, e in spans):
        raise CannotPatch("切得开的一组太长")
    if sum(e - s for s, e in spans) > share * total:
        raise CannotPatch("要换的超过这一块的一半" if share == MAX_SHARE else "差不多整块都要换")
    return groups, spans


def _hz(x, least):
    p = Q.pitch_stats(x) if x is not None and len(x) else {}
    return p.get("音高中位数Hz") if (p.get("有声秒数") or 0) >= least else None


def seam(left, right):
    """接缝两侧的落差：左边最后、右边开头各 SEAM_S 秒说话 → (响度差 dB, 音高差 半音或 None)。"""
    n = int(SEAM_S * SR)
    p, q = left[-n:], right[:n]
    a, b, f, g = speech_db(p), speech_db(q), _hz(p, 0.4), _hz(q, 0.4)
    return (round(abs(a - b), 2) if a is not None and b is not None else None,
            round(abs(Q.semitones(f, g)), 2) if f and g else None)


FREE_SEAM_DB = 2.5        # MiMo（12-28 加）：接缝响度最多比原来多几分贝。12-24 开场那句原来就差 5.3（句尾弱、句首强），补的 5 条差 6.4–7.9，
                          # 按多 1 分贝全被退回；后面还有逐句找平，放宽到多 2.5


def seams_ok(old, new, before, after, free=False):
    """补上以后每个接缝和底条原来同一处比 → (行不行, 记录)。new 已经补平响度。"""
    good, rows = True, []
    for name, was, now in (("前", before is not None and (before, old), before is not None and (before, new)),
                           ("后", after is not None and (old, after), after is not None and (new, after))):
        if not was:
            continue
        w, v = seam(*was), seam(*now)
        more = {k: FREE_SEAM_DB if free and k == "响度dB" else SEAM[k][1] for k in SEAM}
        bad = [k for k, x, y in zip(SEAM, w, v) if y is not None and y > max(SEAM[k][0], (x or 0) + more[k])]
        good &= not bad
        rows.append({"在": name, "原来": w, "现在": v, **({"变差": bad} if bad else {})})
    return good, rows


def fit(old, new, before=None, after=None, free=False):
    """补录的一段（只留说话部分）接不接得上 → (合不合适, 记录)。old：底条里同一段；before、after：底条里前一句、后一句（没有就不比）。"""
    ho, hn = _hz(old, Q.PITCH_MIN_VOICED_S), _hz(new, Q.PITCH_MIN_VOICED_S)
    st = round(Q.semitones(hn, ho), 2) if ho and hn else None
    jump = [round(Q.semitones(hn, h), 2) if h and hn else None for h in (_hz(before, 0.5), _hz(after, 0.5))]
    near = [abs(v) for v in jump if v is not None]
    ratio = round(len(new) / max(1, len(old)), 3)
    a, b = speech_db(old), speech_db(new)
    gain = round(a - b, 2) if a is not None and b is not None else None
    why = []
    if hn is None:
        why.append("有声部分太短，量不出音高")
    elif not (st is not None and abs(st) <= FIT["音高半音"]) and not (near and max(near) <= FIT["和邻句音高半音"]):
        why.append(f"音高和原来差 {st:+.1f} 个半音、和前后句差 {max(near, default=0):.1f} 个" if st is not None else "音高接不上")
    if not FIT["时长比"][0] <= ratio <= FIT["时长比"][1]:
        why.append(f"快慢差太多（时长是原来的 {ratio:.2f} 倍）")
    if gain is None or abs(gain) > FIT["增益dB"]:
        why.append("响度差太多")
    good, rows = seams_ok(old, new * 10 ** ((gain or 0) / 20), before, after, free)
    if not good:
        why.append("接缝比原来明显：" + "、".join(f"{r['在']}面{'和'.join(r['变差'])}" for r in rows if r.get("变差")))
    return not why, {"音高差半音": st, "和前后句音高差": jump, "时长比": ratio, "增益dB": gain, "接缝": rows, **({"不合适": "、".join(why)} if why else {})}


def misfit(rec):
    """几条都能用时挑哪条：各项偏差折成门槛的倍数相加，小的好。"""
    return (abs(rec["音高差半音"] or 0) / FIT["音高半音"] + abs(np.log(rec["时长比"])) / np.log(FIT["时长比"][1])
            + abs(rec["增益dB"] or 0) / FIT["增益dB"])


def splice(x, spans, clips):
    """x 里每一组的说话部分换成 clips 里对应的那段（已乘增益）；停顿和别的句子原样。返回 (新音频, [换进去的起止秒])。"""
    out, pos, at, n = [], 0, [], int(FADE_S * SR)
    for (s, e), y in zip(spans, clips):
        lo, hi = int(s * SR), int(e * SR)
        a, b = speech_edges(x[lo:hi])
        a, b = lo + a, lo + b
        y = y.copy()
        k = min(n, len(y) // 2)
        ramp = (1 - np.cos(np.linspace(0, np.pi, k))) / 2
        y[:k] *= ramp
        y[-k:] *= ramp[::-1]
        out.append(x[pos:a])
        at.append([round(sum(map(len, out)) / SR, 2)])
        out.append(y)
        at[-1].append(round(sum(map(len, out)) / SR, 2))
        pos = b
    out.append(x[pos:])
    return np.concatenate(out), at


def match_pace(y, n_old, most=PACE_MOST):
    """补录的一两句单独念，常比夹在整块里念得慢一两成，接回去前后快慢不一（12-28 加，只用于 MiMo）。差 5% 以上就变速（ffmpeg atempo，
    不改音高）往原来那段的长短靠，最多变 most 倍。返回 (音频, 倍数或 None)；ffmpeg 出错就原样返回。"""
    r = len(y) / max(1, n_old)
    f = min(max(r, 1 / most), most)
    if abs(r - 1) <= 0.05:
        return y, None
    p = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", f"atempo={f:.4f}",
                        "-f", "f32le", "-ar", str(SR), "-ac", "1", "-"], input=np.asarray(y, dtype="<f4").tobytes(), capture_output=True)
    z = np.frombuffer(p.stdout, dtype="<f4").astype(np.asarray(y).dtype) if p.returncode == 0 else y[:0]
    return (z, round(f, 3)) if len(z) else (y, None)


def region(x, span):
    lo, hi = int(span[0] * SR), int(span[1] * SR)
    a, b = speech_edges(x[lo:hi])
    return x[lo + a:lo + b]
