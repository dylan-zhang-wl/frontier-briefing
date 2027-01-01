#!/usr/bin/env python3
"""小米停顿分层（2027-01-02 加；开关"小米停顿分层"，环境变量 FD_PAUSE_TIERS 优先，没写按关，等用户听过样音再开）。

为什么：01-01 第一期小米当主声音，听着偏快、偏平。量下来句内语速和谷歌几乎一样，差在停顿：小米不到 0.4 秒的短停只占 35%（谷歌 47–49%），
0.4–0.6 秒的占 30%（谷歌 22–25%），逗号常停得和句号一样久，听不出哪里是一句的结尾。

做法（只在选定的那一条上做，不重录；tts.make_episode 在统一响度之前调）：
  1. 逐词时间（再听写一遍，带每个字的起止时刻）和原稿逐字对齐，找到每个逗号、顿号、句末、段落末落在哪段静音里。
  2. 逗号、顿号停得久的收短，句末不够长的放长一点，段落末再长一点（TIERS）；分号、冒号、没有标点的停顿不动。
  3. 每处最多收、放 MOST 秒；整块长度变化不超过 TOTAL，超了就按比例少改。
  4. 只动静音：静音两头各留 KEEP_S 秒一个样本都不碰，在最轻的那一小段里剪掉或垫进去，垫的是这段静音自己的底噪，接缝 FADE_S 秒淡入淡出。
切不准就不动：标点前后那两个字没对上、附近没有静音、有两段差不多长的静音、一段静音被两个标点同时认领。"""
import re
import wave

import numpy as np

import tts_qc as Q

KEY, ENV = "小米停顿分层", "FD_PAUSE_TIERS"
SR = 24000
# 每一类：停顿超过（逗号、顿号）或不到（句末、段落）这个数才改，往这个数靠几成。留一点不拉齐，免得每处一样长，听着机械。
TIERS = {"顿号": ("收短", 0.22, 0.7), "逗号": ("收短", 0.30, 0.7), "句末": ("放长", 0.60, 0.7), "段落": ("放长", 0.85, 0.7)}
MOST = {"收短": 0.30, "放长": 0.25}      # 每一处最多改多少秒
TOTAL = 0.03              # 整块长度最多变多少
LEAST = 0.03              # 算下来改不到这么多就不改
MIN_RUN_S = 0.10          # 静音至少这么长才算停顿
CLICK_S = 0.03            # 两段静音之间只隔这么短的一点响动（轻微的口水声、换气），算同一个停顿；剪和垫只在其中较长的那段里
KEEP_S = 0.05             # 静音两头各留多少秒不碰
FADE_S = 0.01
REACH_S = 0.15            # 逐词时间有误差：标点前后各放宽多少秒找静音
BELOW_DB, FLOOR_DB = 40.0, -60.0         # 比最响一窗低 40 分贝（或低于 −60）算静音，和句子级找平同一条线


def switch():
    return Q._switch(KEY, ENV)


def pieces(text, paras=None):
    """按停顿标点切开：[(这一截文字, 后面是哪一类)]，最后一截是 None。分号、冒号也切，类别给 None（只认位置、不改）。
    半角逗号、句点、冒号不切（1,000、3.5、12:30）。paras＝这一章的各段：一段太长时程序会一句一行，那种换行按句末算。"""
    parts = [p for p in re.findall(r"[^，、；：。！？!?…\n]*[，、；：。！？!?…]*[”」’』）)]*\n*", text) if p]
    out = []
    ends = {re.sub(r"\s", "", p)[-12:] for p in paras} if paras is not None else None
    for p in parts:
        if out and not re.search(r"[\w\u4e00-\u9fff]", p):
            p = out.pop()[0] + p
        kind = None
        if "\n" in p and (ends is None or re.sub(r"\s", "", p)[-12:] in ends or any(e.endswith(re.sub(r"\s", "", p)) for e in ends)):
            kind = "段落"
        elif re.search(r"[。！？!?]", p) or "\n" in p:
            kind = "句末"
        elif re.search(r"，[”」’』）)]*$", p):
            kind = "逗号"
        elif re.search(r"、[”」’』）)]*$", p):
            kind = "顿号"
        out.append((p, kind))
    return out[:-1] + [(out[-1][0], None)] if out else []


def quiet_runs(x, sr=SR):
    """音频里的停顿（开头、结尾的静音不算）：[(起秒, 止秒)]。"""
    w = int(sr * 0.01)
    m = len(x) // w
    if not m:
        return []
    db = 20 * np.log10(np.sqrt((np.asarray(x[:m * w], dtype=np.float64).reshape(m, w) ** 2).mean(axis=1)) + 1e-9)
    q = np.concatenate([[False], db < max(db.max() - BELOW_DB, FLOOR_DB), [False]])
    a, b = np.where(~q[:-1] & q[1:])[0], np.where(q[:-1] & ~q[1:])[0]
    return [(i * w / sr, j * w / sr) for i, j in zip(a, b) if i > 0 and j < m and (j - i) * w / sr >= MIN_RUN_S - 1e-9]


def pauses(x, sr=SR):
    """停顿：挨着的静音合成一个。[(起秒, 止秒, 其中最长那段静音的起, 止)]。"""
    out = []
    for a, b in quiet_runs(x, sr):
        if out and a - out[-1][1] <= CLICK_S + 1e-9:
            p, _, c, d = out[-1]
            out[-1] = (p, b) + ((a, b) if b - a > d - c else (c, d))
        else:
            out.append((a, b, a, b))
    return out


def boundaries(x, text, words, paras=None, spoken=lambda t: t):
    """每个停顿标点落在哪个停顿：([(类别, 停顿)], 没把握的有几处, 标点那里本来就没停的有几处)。"""
    parts = pieces(text, paras)
    toks = [Q.tokens(spoken(p)) for p, _ in parts]
    hit = Q.align_words([spoken(p) for p, _ in parts], words)[2]
    every, claim, unsure, none, at = pauses(x), {}, 0, 0, 0
    for (_, kind), tk, nx in zip(parts[:-1], toks, toks[1:]):
        at += len(tk)
        e, s, alone = hit.get(at - 1), hit.get(at), False  # 标点前最后一个字、后面第一个字
        if s and not e and len(tk) > 1 and hit.get(at - 2):           # 紧挨标点的英文名没听对：往外退一个字，那里只有一个停顿才算
            e, alone = hit[at - 2], True
        elif e and not s and len(nx) > 1 and hit.get(at + 1):
            s, alone = hit[at + 1], True
        if not (e and s):
            unsure += 1
            continue
        near = sorted((r for r in every if r[1] > e[1] - REACH_S and r[0] < s[0] + REACH_S and e[0] < (r[0] + r[1]) / 2 < s[1]),
                      key=lambda r: r[0] - r[1])
        if not near:
            none += 1
        elif len(near) > 1 and (alone or near[1][1] - near[1][0] > 0.5 * (near[0][1] - near[0][0])):
            unsure += 1
        else:
            claim.setdefault(near[0], []).append(kind)
    unsure += sum(len(v) for v in claim.values() if len(v) > 1)
    return [(v[0], r) for r, v in sorted(claim.items()) if len(v) == 1 and v[0]], unsure, none


def _want(kind, p, room):
    """停顿 p 秒、能动的那段静音 room 秒，这一处该改多少秒（负＝收短）。"""
    way, line, share = TIERS[kind]
    d = (line - p) * share
    if (way == "收短" and d >= 0) or (way == "放长" and d <= 0):
        return 0.0
    if way == "收短":
        d = -min(-d, room - 2 * (KEEP_S + FADE_S))            # 两头留着不碰，中间能剪多少算多少
    return float(np.clip(d, -MOST["收短"], MOST["放长"]))


def _quietest(x, lo, hi, n):
    """[lo, hi) 里最轻的连续 n 个样本从哪儿开始。"""
    c = np.concatenate([[0.0], np.cumsum(np.asarray(x[lo:hi], dtype=np.float64) ** 2)])
    return lo + int(np.argmin(c[n:] - c[:-n]))


def _ramp(n):
    return (1 - np.cos(np.linspace(0, np.pi, n))) / 2


def _edit(x, a, b, d, sr):
    """静音 [a, b) 秒改 d 秒：返回 (从哪个样本起, 到哪个样本止, 换成什么)。"""
    k, f = int(KEEP_S * sr), int(FADE_S * sr)
    lo, hi, n, up = int(round(a * sr)) + k, int(round(b * sr)) - k, int(round(abs(d) * sr)), _ramp(f)
    if d < 0:
        i = _quietest(x, lo, hi, n + f)
        return i, i + n + f, x[i:i + f] * (1 - up) + x[i + n:i + n + f] * up
    m = min(hi - lo, int(0.12 * sr))
    i = _quietest(x, lo, hi, m)
    seg = x[i:i + m]
    fill = np.resize(np.concatenate([seg, seg[-2:0:-1]]), n + f)         # 这段静音自己的底噪，来回铺
    p = i + (m - f) // 2
    return p, p + f, np.concatenate([x[p:p + f] * (1 - up) + fill[:f] * up, fill[f:n], fill[n:] * (1 - up) + x[p:p + f] * up])


def spread(p):
    """停顿长短的分布，写进记录用。"""
    p = [v for v in p if v >= 0.15]
    n = len(p) or 1
    return {"处": len(p), "不到0.4秒": round(sum(1 for v in p if v < 0.4) / n, 3),
            "0.4到0.6秒": round(sum(1 for v in p if 0.4 <= v < 0.6) / n, 3), "0.6秒以上": round(sum(1 for v in p if v >= 0.6) / n, 3)}


def adjust(x, text, words, sr=SR, paras=None, spoken=lambda t: t):
    """返回 (新音频, 记录)。一处都不改时原样返回 x。"""
    marks, unsure, none = boundaries(x, text, words, paras, spoken)
    rows = []
    for kind, (p, q, a, b) in marks:
        if b - a < 2 * (KEEP_S + FADE_S):
            continue
        d = _want(kind, q - p, b - a)
        if abs(d) >= LEAST:
            rows.append([kind, a, b, d, q - p])
    cut, add = -sum(min(r[3], 0) for r in rows), sum(max(r[3], 0) for r in rows)
    most = TOTAL * len(x) / sr * 0.98
    for r in rows:                                          # 净变化超了：只把多的那一边按比例减小
        if add - cut > most and r[3] > 0:
            r[3] *= (cut + most) / add
        elif cut - add > most and r[3] < 0:
            r[3] *= (add + most) / cut
    before = [b - a for a, b, _, _ in pauses(x, sr)]
    rec = {"标点处": len(marks) + unsure + none, "本来没停": none, "没把握不动": unsure, "改了几处": len(rows), "原长秒": round(len(x) / sr, 2)}
    out, pos = [], 0
    for _, a, b, d, _ in rows:
        i, j, y = _edit(x, a, b, d, sr)
        out += [x[pos:i], y]
        pos = j
    y = np.concatenate(out + [x[pos:]]) if rows else x
    after = [b - a for a, b, _, _ in pauses(y, sr)] if rows else before
    rec.update({"长度变化": round(len(y) / max(1, len(x)) - 1, 4), "改前": spread(before), "改后": spread(after),
                "各处": [{"标点": k, "秒": round(float(a), 2), "改前": round(float(p), 2), "改后": round(float(p + d), 2)} for k, a, b, d, p in rows]})
    return y, rec


def adjust_file(src, dst, text, words, paras=None, spoken=lambda t: t):
    """同上，读写 24 kHz 单声道 WAV。一处都没改就返回 src，不写新文件。"""
    x = Q.read_audio(src, SR)
    y, rec = adjust(x, text, words, SR, paras, spoken)
    if not rec["改了几处"]:
        return src, rec
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes(np.round(np.clip(y, -1, 32767 / 32768) * 32768).astype("<i2").tobytes())
    return dst, rec


def total(recs):
    """整集合计：改了几处、长度变化、分布。"""
    did = [r for r in recs if "没做" not in r]
    old = sum(r["原长秒"] for r in did)

    def mix(k):
        n = sum(r[k]["处"] for r in did) or 1
        return {"处": n if did else 0, **{c: round(sum(r[k][c] * r[k]["处"] for r in did) / n, 3) for c in ("不到0.4秒", "0.4到0.6秒", "0.6秒以上")}}
    return {"做了几块": len(did), "没做的块": len(recs) - len(did), "改了几处": sum(r["改了几处"] for r in did),
            "没把握不动": sum(r["没把握不动"] for r in did),
            "长度变化": round(sum(r["长度变化"] * r["原长秒"] for r in did) / old, 4) if old else 0.0, "改前": mix("改前"), "改后": mix("改后")}
