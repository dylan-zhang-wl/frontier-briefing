#!/usr/bin/env python3
"""小米停顿分层（2027-01-02 加，同日按用户听后的意见重做；开关"小米停顿分层"，环境变量 FD_PAUSE_TIERS 优先，没写按关）。
三档：关；开（只放长句末、段落）；开，逗号略收（句末、段落照放，逗号再收短一点）。

为什么：01-01 第一期小米当主声音，用户听着该停的地方不够；试听后选"多停一点"，但要"别刻意停，做到最自然"。
把 12-30、12-31（谷歌）和 01-01（小米）的成品按标点量过：句末两家差不多（中位 0.61 对 0.58 秒），段落小米短一截（0.82 对 0.69），
逗号小米反而停得更久、更勤（0.245 对 0.29；四成多对八成的逗号有停顿）。逗号、句号、段落三层挨得近，听不出哪里是一句、一段的结尾。

做法（只管小米配的播客；各块都选定以后一起做，不重录；"开"只放长、不收短）：
  1. 逐词时间（再听写一遍，带每个字的起止时刻）和原稿逐字对齐，找到每个标点落在哪段静音里（find）。
  2. 只放长句末和段落（lift）。不往一条线上拉：原来越长的加得越多，最短的几处（顺着往下说，谷歌也这样）几乎不加；
     快到"够长"那条线时加得越来越少，过了线不动。改完先后次序不变，同类停顿的标准差（长短差别有多大）不小于改前。
     逗号、顿号、分号、冒号和没有标点的停顿都不动。没有随机数，同样的录音每次结果一样。
  3. 整期不能因为停顿超线（fit）：按声音包真实的排法算成片，要超过"区间上限减 20 秒"（工作日 14 分 40 秒）就按比例少放，
     直到一处不放；整期人声最多长 TOTAL。
  4. 只在静音里垫（stretch）：静音两头各留 KEEP_S 秒不碰，在最轻的那一小段垫它自己的底噪，接缝 FADE_S 秒淡入淡出。
  5. 写"开，逗号略收"才做（trim）：句末、段落再往上加就超过谷歌、显得刻意，改为把逗号往谷歌那边收一点，三层才拉得开，省下的时间还能抵掉
     放长的。0.2 秒以内的短逗号、0.7 秒以上的特别长的不动，中间的每处最多收 0.07 秒；先后次序不变，收完同类的标准差不小于谷歌的
     0.118（会小就按比例少收，直到不收）；顿号仍不动。也只剪静音，两头各 KEEP_S 秒不碰。省下的秒数先算进成片，再定第 3 步放几成。
对不准就不动：标点前后那两个字没对上、附近没有静音、有两段差不多长的静音、一段静音被两个标点同时认领。"""
import json
import os
import re

import numpy as np

import tts_qc as Q

KEY, ENV = "小米停顿分层", "FD_PAUSE_TIERS"
SR = 24000
# 每一类：(最多放长几秒, 原来停多久的放得最多, 停到多久就算够长、不动)。
# 怎么定的：逗号不收短，而小米的逗号比谷歌长两成（中位 0.29 对 0.245 秒），要听出层次，句末、段落也得按同样的比例长一点：谷歌的中位
# 0.61、0.82 乘 1.18 是 0.72、0.97，"够长"取谷歌 95% 分位（0.88、1.09）乘 1.18，约 1.0、1.25。01-01 整期算下来句末中位
# 0.58 → 0.70、段落 0.69 → 0.90，人声长 1.6%。要再多停一点就加大第一个数（不要超过第三个减第二个，否则次序会乱）。
LIFT = {"句末": (0.16, 0.65, 1.00), "段落": (0.28, 0.80, 1.25)}
# 逗号略收：(最多收几秒, 停多久以内不收, 停到多久收满, 停过多久开始少收, 停到多久又不收)。01-01 的逗号 211 处，10%／25%／中位／75%／90% 是
# 0.14／0.21／0.29／0.38／0.50，收完 0.14／0.21／0.26／0.33／0.43，谷歌 0.13／0.17／0.245／0.34／0.44；标准差 0.135 → 0.119。
# 特别长的不收，是因为谷歌也有 0.5–0.6 秒的逗号，再收标准差就不够了。第一个数必须小于第三个减第二个，否则次序会乱。
TRIM = {"逗号": (0.07, 0.20, 0.30, 0.50, 0.70)}
SPREAD = 0.118            # 收完同类的标准差不小于这个（谷歌逗号的）
COMMAS = "开，逗号略收"
TOTAL = 0.03              # 整期人声最多变长多少
SPARE_S = 20.0            # 离成片时长上限至少留几秒
LEAST = 0.01              # 算下来不到这么多就不改（接缝本身要 10 毫秒）
MIN_RUN_S = 0.10          # 静音至少这么长才算停顿
CLICK_S = 0.03            # 两段静音之间只隔这么短的一点响动（轻微的口水声、换气），算同一个停顿；垫只垫在其中较长的那段里
KEEP_S = 0.05             # 静音两头各留多少秒不碰
FADE_S = 0.01
REACH_S = 0.15            # 逐词时间有误差：标点前后各放宽多少秒找静音
BELOW_DB, FLOOR_DB = 40.0, -60.0         # 比最响一窗低 40 分贝（或低于 −60）算静音，和句子级找平同一条线


def switch():
    """(哪一档, 从哪来的一句话)：""＝关，"开"，或 COMMAS。别的值认不出，按关。"""
    def commas(v):
        return re.sub(r"[\s，,、+＋]", "", str(v or "").lower()) in ("开逗号略收", "逗号略收", "comma", "commas", "oncomma")
    env = str(os.environ.get(ENV) or "").strip()
    if commas(env):
        return COMMAS, f"环境变量 {ENV}={env}"
    on, why = Q._switch(KEY, ENV)
    if not on and env.lower() not in Q._OFF:
        try:
            if commas(json.loads(Q.SWITCH_FILE.read_text(encoding="utf-8")).get(KEY)):
                return COMMAS, f"fd_开关.json 的“{KEY}”写着“{COMMAS}”"
        except (OSError, ValueError, AttributeError):
            pass
    return "开" if on else "", why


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


def find(x, text, words, paras=None, spoken=lambda t: t, tempo=1.0):
    """一条录音里能动的停顿：{"停顿": [(类别, 停几秒, 静音起, 静音止)], "没把握": 几处, "本来没停": 几处}。
    tempo：这一条后面还要变速几倍；"停几秒"按变速以后（听众听到的）算，静音起止是这条录音里的时间。"""
    marks, unsure, none = boundaries(x, text, words, paras, spoken)
    return {"停顿": [(kind, float(q - p) / tempo, float(a), float(b)) for kind, (p, q, a, b) in marks], "没把握": unsure, "本来没停": none}


def _rise(kind, p):
    """停了 p 秒的一处，按曲线该放长几秒：到"放得最多"那一点之前按平方涨，之后直线落到 0。"""
    most, peak, line = LIFT[kind]
    return most * (p / peak) ** 2 if p <= peak else max(0.0, most * (line - p) / (line - peak))


def lift(pairs, scale=1.0):
    """pairs＝整期的 [(类别, 停几秒)]，返回每处放长几秒。scale：时长不够时只放几成。
    同类的标准差要是反而小了（原来就有几处特别长时会这样），就从最短的起一处处不放，直到不小于原来
    （最多退到只放比平均长的，那时一定成立）；长短次序始终不变。"""
    out = [0.0] * len(pairs)
    for kind in LIFT:
        idx = [i for i, (k, _) in enumerate(pairs) if k == kind]
        p = np.array([pairs[i][1] for i in idx])
        d = np.array([scale * _rise(kind, v) for v in p])
        d[d < LEAST] = 0.0
        for v in [None] + sorted(set(p)):
            if v is not None:
                d[p <= v] = 0.0
            if not d.any() or (p + d).std() >= p.std() - 1e-12:
                break
        for i, v in zip(idx, d):
            out[i] = float(v)
    return out


def room(a, b, tempo=1.0):
    """[a, b] 这段静音最多能收几秒（变速以后的秒数）：两头各留 KEEP_S，中间还要留一个接缝。"""
    return (b - a - 2 * KEEP_S - FADE_S) / tempo


def trim(pairs, rooms):
    """逗号略收：返回 (收了几成, 每处改几秒（0 或负数）)。rooms＝每处最多能收几秒。一处没收就是 0 成。
    收得动的先按 TRIM 的曲线收；有的静音太短收不够，比它长的就跟着少收，次序不乱。标准差小于 SPREAD 就整体按比例少收，直到不收。"""
    share, out = 0.0, [0.0] * len(pairs)
    for kind, (most, start, full, less, none) in TRIM.items():
        idx = sorted((i for i, (k, _) in enumerate(pairs) if k == kind), key=lambda i: pairs[i][1])
        p = np.array([pairs[i][1] for i in idx])
        if not len(p):
            continue
        want = most * np.clip((p - start) / (full - start), 0, 1) * np.clip((none - p) / (none - less), 0, 1)
        can = np.maximum([rooms[i] for i in idx], 0.0)
        for k in range(20, 0, -1):
            d = np.minimum(want * k / 20, can)
            d[d < LEAST] = 0.0
            d = p - np.maximum.accumulate(p - d)
            d[d < LEAST] = 0.0
            if (p - d).std() >= SPREAD:
                for i, v in zip(idx, d):
                    out[i] = -float(v) if v else 0.0
                share = k / 20 if d.any() else share
                break
    return share, out


def fit(pairs, total, limit, voice_s, cut=None):
    """整期放几成：total(每处改几秒) → 成片几秒，不许超过 limit；放长的加起来不超过人声 voice_s 秒的 TOTAL。
    cut＝trim 算好的每处收几秒：照收，省下的算进成片。返回 (几成, 每处改几秒)。"""
    cut = cut or [0.0] * len(pairs)
    for k in range(20, 0, -1):
        up = lift(pairs, k / 20)
        add = [u + c for u, c in zip(up, cut)]
        if sum(up) <= TOTAL * voice_s and total(add) <= limit:
            return k / 20, add
    return 0.0, list(cut)


def _quietest(x, lo, hi, n):
    """[lo, hi) 里最轻的连续 n 个样本从哪儿开始。"""
    c = np.concatenate([[0.0], np.cumsum(np.asarray(x[lo:hi], dtype=np.float64) ** 2)])
    return lo + int(np.argmin(c[n:] - c[:-n]))


def stretch(x, edits, sr=SR):
    """edits＝[(静音起, 静音止, 放长几秒；负数是收短)]，返回新音频。静音太短、改不到 LEAST 的不动。"""
    k, f = int(KEEP_S * sr), int(FADE_S * sr)
    up = (1 - np.cos(np.linspace(0, np.pi, f))) / 2
    out, pos = [], 0
    for a, b, d in sorted(edits):
        lo, hi, n = int(round(a * sr)) + k, int(round(b * sr)) - k, int(round(d * sr))
        if n < 0:
            n = min(-n, hi - lo - f)
            if n >= f:                                                   # 抽掉最轻的 n 个样本，接缝淡入淡出
                i = _quietest(x, lo, hi, n + f)
                out += [x[pos:i], x[i:i + f] * (1 - up) + x[i + n:i + n + f] * up]
                pos = i + n + f
            continue
        if n < f or hi - lo < 2 * f:
            continue
        m = min(hi - lo, int(0.12 * sr))
        i = _quietest(x, lo, hi, m)
        seg = x[i:i + m]
        fill = np.resize(np.concatenate([seg, seg[-2:0:-1]]), n + f)     # 这段静音自己的底噪，来回铺
        p = i + (m - f) // 2
        out += [x[pos:p], x[p:p + f] * (1 - up) + fill[:f] * up, fill[f:n], fill[n:] * (1 - up) + x[p:p + f] * up]
        pos = p + f
    return np.concatenate(out + [x[pos:]]) if out else x


def table(pairs, add=None):
    """各类停顿的分位数和标准差（秒），写进 qc.json。"""
    out = {}
    for kind in ("顿号", "逗号", "句末", "段落"):
        p = np.array([v + (add[i] if add else 0.0) for i, (k, v) in enumerate(pairs) if k == kind])
        if len(p):
            out[kind] = {"处": len(p), **{n: round(float(np.percentile(p, q)), 3) for n, q in
                                         (("10%", 10), ("25%", 25), ("中位", 50), ("75%", 75), ("90%", 90))}, "标准差": round(float(p.std()), 4)}
    return out
