"""自检.md 最前面补"第 10–17 步实际结果"（2026-11-09 加，原来补在末尾；2026-12-08 挪到最前）。

为什么要有它：云端的 自检.md 是第 9 步时主会话写的（那时还没配音、没配图、没出视频），第 17 步以后没人更新，
11-09 那期写着"没配音、没花钱""第 10–17 步这次没跑"，和成品对不上。审片和人看 自检.md 时会被它带偏。

做法：第 17 步（写本期报告）每次跑完，由程序在 自检.md 标题下面写一节（只用 fd 的步骤记录 logs/fd_state.json、
花费.json、月度账本、06_配图/ 里的文件和 来源.json，不用模型）：第 10–17 步各步的状态和说明、声音、配图张数和来源、
视频是导演版还是老路（旁白谁写的）、花费、验收。这一节以固定标题开头；再跑一次就整节换掉，不会越补越长。
自检.md 不在（第 9 步没写）就不补。

2026-12-08 改（12-03、12-04、12-07、12-08 审片第 6 项都不过）：前几行是写稿那次会话第 9 步时写的"云端不配图""这一期花费 $0"，
程序补的实际结果在一百行以后，先看到的是错的；需人工复听、音高超出的块也没人提。现在：
  · 这一节放到"# 自检"下面、主会话写的前面；原来写的那段一个字不改，前面加一行标题 MARK，说明是第 9 步时写的、以上面为准；
  · 这一节里先写几行要点（步骤齐不齐、配图、花费、请你耳听），再放各步的表：审片清单第 6 项看"前 6 行"，
    试听页（listen_page.first_lines，11-07 起停用）也取前 6 行；
  · 加"请你耳听"一行：播客和成片用的那份视频旁白，配音记录 qc.json 里标了需人工复听、音高仍超出的块（对谈是轮）；
  · 老格式（这一节在末尾）的文件再跑第 17 步，会挪到前面。
放行判定（cloud/release/）不读 自检.md；MiMo 审片（cloud/backup_review.py）整份交给模型，不按位置、标题切。
"""
import json
import re
from pathlib import Path

from .common import EDITIONS

HEAD = "## 第 10–17 步实际结果（程序补写）"
NOTE = ("先看这一节：它是第 17 步后程序按 fd 的步骤记录和期目录里的文件补的，不经模型。后面“第 9 步时写的”那一段，"
        "写的时候还没配音、配图、出视频；两边说法不一样时以这一节为准。")
MARK = "## 第 9 步时写的（那时还没配音、配图、出视频；和上面不一样的，以上面为准）"     # 这一行以后是主会话写的原文；write() 靠它认，别改字
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")
STEP_KEYS = [(10, "images", "配图"), (11, "voice", "配音"), (12, "mix", "混音"), (13, "web", "网页组装"),
             (14, "video", "视频"), (15, "web2", "网页带视频"), (16, "accept", "验收"), (17, "report", "写本期报告")]
BACKEND = {"codex": "Codex", "agy": "agy"}


def _read(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _cut(s, n=160):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1] + "…"


VIDEO_OFF_LINE = "视频：关，这一期不出视频（第 14 步跳过，第 15 步网页不带视频）"


def video_off(steps):
    """这一期是不是按"视频"开关不出视频（2026-11-17 加）：看 fd 记录里第 14、15 步的 附加.视频开关 是不是"关"。
    读记录、不读开关本身：fd status、放行判定跑的时候不一定带着 FD_VIDEO。steps：fd_state 的"步骤"。"""
    return any(((((steps or {}).get(k) or {}).get("附加")) or {}).get("视频开关") == "关" for k in ("video", "web2"))


def images_summary(issue, want_web=None, want_vid=None, video_off=False):
    """配图：网页图几张（谁画的）、视频图几张（按 来源.json 分来源）。want_* 是第 10 步要的图（没给就只数有的）。
    video_off（2026-11-17 加）：这一期视频开关关着，视频图那一行只写"不要"。"""
    issue = Path(issue)
    web_dir, vid_dir = issue / "06_配图", issue / "06_配图" / "视频"
    web = {f.stem.lower() for f in web_dir.glob("*") if f.suffix.lower() in IMG_EXT} if web_dir.is_dir() else set()
    vid = {f.stem for f in vid_dir.glob("*") if f.suffix.lower() in IMG_EXT} if vid_dir.is_dir() else set()
    lines = []
    if want_web is not None:
        miss = [w for w in want_web if w not in web]
        codex = sum(1 for w in want_web if w in web and (web_dir / ("log_%s.png.txt" % w)).exists())
        lines.append("网页图：要 %d 张，有 %d 张%s%s" % (
            len(want_web), len(want_web) - len(miss),
            "（Codex 画的 %d 张，按 06_配图/log_<名字>.png.txt 数）" % codex if codex else "",
            "；缺 %s，网页上用程序画的主题色封面" % "、".join(miss) if miss else ""))
    else:
        lines.append("网页图：06_配图/ 里 %d 张" % len(web))
    meta = _read(vid_dir / "来源.json", {}) or {}
    kinds = {}
    for k in sorted(vid):
        m = meta.get(k) or {}
        if m.get("kind") == "commons":
            src = "维基共享资源"
        elif m.get("kind") == "generated":
            src = BACKEND.get(m.get("backend"), "新画（来源.json 没写后端）")
        else:
            src = "来源.json 里没记"
        kinds[src] = kinds.get(src, 0) + 1
    by = "、".join("%s %d 张" % (k, n) for k, n in kinds.items())
    if video_off:
        lines.append("视频图：视频：关，这一期不要视频图")
    elif want_vid is not None:
        miss = [v for v in want_vid if v not in vid]
        lines.append("视频图：分镜要新画 %d 张，06_配图/视频/ 里共 %d 张%s%s" % (
            len(want_vid), len(vid), "（%s）" % by if by else "", "；缺 %s，那几块不带图" % "、".join(miss) if miss else ""))
    else:
        lines.append("视频图：06_配图/视频/ 里 %d 张%s" % (len(vid), "（%s）" % by if by else ""))
    return lines


VIDEO_QC = "05_配音/视频旁白_v3/qc.json"               # 第 11 步配的视频旁白
DIRECTOR_QC = "11_视频v3_导演/终版_配音/qc.json"       # 导演写的旁白重配的那一份（video3_director.py；05_配音/ 里的不动）
EAR = "（请你耳听）"


def _ear_rows(qc):
    """一份配音记录里要人听的：(单位"块"或"轮", [需人工复听的说法], [音高仍超出的说法])；认不出各块、各轮返回 None。
    对谈（dialog_tts.py）的"跑偏""音色需人工听"也算进需人工复听，和它自己的"需人工复听轮数"同一个数法。"""
    unit = "轮" if isinstance((qc or {}).get("各轮"), list) else "块"
    rows = (qc or {}).get("各" + unit)
    if not isinstance(rows, list):
        return None
    again, pitch = [], []
    for r in rows:
        where = "%s %s（%s）" % (unit, r.get(unit), r.get("章") or "没写章名")
        timbre, odd = r.get("音色需人工听"), (r.get("跑偏把关") or {}).get("跑偏")
        if r.get("需人工复听") or timbre or odd:
            words = [str(x.get("名字") or x.get("原稿") or "") for k, v in r.items() if str(k).endswith(EAR) and isinstance(v, list)
                     for x in v if isinstance(x, dict)]
            words = [w for w in dict.fromkeys(words) if w]
            why = (["“%s”" % _cut(w, 12) for w in words[:4]] + (["等 %d 处" % len(words)] if len(words) > 4 else [])
                   + (["音色"] if timbre else []) + (["念得跑偏"] if odd else []))
            again.append(where + ("：" + "".join(why) if why else ""))
        p = r.get("音高") or {}
        if p.get("超出"):
            d = p.get("偏差半音")
            pitch.append(where + (" %+.1f 半音" % d if isinstance(d, (int, float)) else ""))
    return unit, again, pitch


def listen_again_line(issue, steps):
    """"请你耳听"那一行（2026-12-08 加）：播客、视频旁白各自哪几块需人工复听、哪几块音高仍超出。都按 qc.json 里逐块的记录，
    只写块号和章名，不写时间（记录里的秒数是没加音乐的人声，和成品对不上）。一份配音记录都没有就返回空字符串。"""
    issue = Path(issue)
    v = (steps.get("voice") or {}).get("附加") or {}
    srcs = []
    if v.get("播客") != "没配成":
        have = [issue / e["人声"] / "qc.json" for e in EDITIONS.values()]
        have = sorted({p for p in have if p.exists()}, key=lambda p: p.stat().st_mtime)
        if have:
            srcs.append(("播客", have[-1]))
    if not video_off(steps) and v.get("视频旁白") != "没配成":
        dr = ((steps.get("video") or {}).get("附加") or {}).get("视频导演")
        used = isinstance(dr, dict) and dr.get("结果") == "用导演版" and dr.get("旁白") == "导演写"
        p = issue / (DIRECTOR_QC if used else VIDEO_QC)
        if used or p.exists():
            srcs.append(("视频旁白", p))
    parts = []
    for name, p in srcs:
        got = _ear_rows(_read(p))
        if got is None:
            parts.append("%s的配音记录读不出来（%s），没列" % (name, p.relative_to(issue)))
            continue
        unit, again, pitch = got
        bits = ["需人工复听 %d %s%s" % (len(again), unit, "：" + "、".join(again) if again else ""),
                "音高仍超出 %d %s%s" % (len(pitch), unit, "：" + "、".join(pitch) if pitch else "")]
        parts.append("%s %s" % (name, "，".join(bits)) if again or pitch else "%s没有标出来的" % name)
    return "请你耳听（按配音记录 qc.json，机器标的，不一定真有错）：" + "；".join(parts) if parts else ""


def steps_line(steps):
    """第 10–16 步齐不齐一句话（第 17 步就是写这一节的这一步，不算）。"""
    bad = ["第 %d 步%s（%s）" % (no, name, (steps.get(key) or {}).get("状态") or "没跑")
           for no, key, name in STEP_KEYS if key != "report" and (steps.get(key) or {}).get("状态") != "做完"]
    return "第 10–16 步：" + ("都做完" if not bad else "不是“做完”的有 %s，原因见下面的表" % "、".join(bad))


def build(issue, steps, costs, month, image_lines, now):
    """拼这一节（只读 issue 里的配音记录，别的都由参数给，好测）。steps：fd_state 的"步骤"；costs：{服务: 美元}；month：ledger.status()（可以是空的）。"""
    st = lambda k: steps.get(k) or {}         # noqa: E731
    L = [HEAD, "", "写于 %s（系统时钟，UTC）。%s" % (now, NOTE), ""]
    # 要点在前、表在后（12-08）：最容易和第 9 步说法打架的几样——齐不齐、配图、花费——放最前，接着是请你耳听
    L.append("- " + steps_line(steps))
    L += ["- " + x for x in image_lines]
    tot = "、".join("%s $%.4f" % (k, x) for k, x in costs.items() if x) or "没有花钱"
    mline = ""
    if month and month.get("上限美元") is not None:
        mline = "；本月 Gemini 已记 $%.2f / 上限 $%.2f" % (float(month.get("Gemini已记美元") or 0), float(month["上限美元"]))
    L.append("- 花费：这一期 %s（花费.json）%s" % (tot, mline))
    try:
        ear = listen_again_line(issue, steps)
    except Exception as e:      # noqa: BLE001  配音记录的格式变了也不能连累整节写不出来
        ear = "请你耳听：配音记录没读成（%s），哪几块需人工复听、音高超出没列，见 qc.json" % type(e).__name__
    if ear:
        L.append("- " + ear)
    v = st("voice").get("附加") or {}
    vid = st("video").get("附加") or {}
    dr = vid.get("视频导演")
    # 11-21：导演没做时第 14 步记的是一句话"不做（…）"（字符串，steps.Video.director），做了才是 dict；字符串当"没做"
    dr_skip = dr.strip() if isinstance(dr, str) else ""
    dr = dr if isinstance(dr, dict) else {}
    voice = "声音：播客 %s，视频旁白 %s" % (v.get("播客") or "（没记）", v.get("视频旁白") or "（没记）")
    if v.get("视频引擎"):
        voice += "（第 11 步引擎 %s）" % v["视频引擎"]
    if dr.get("旁白"):
        voice += "；视频旁白最后用的是：%s" % dr["旁白"]
        if dr.get("导演旁白配音"):
            p = dr["导演旁白配音"]
            voice += "（导演旁白重配 %s 次，%s $%.4f）" % (p.get("次数"), p.get("引擎"), float(p.get("美元") or 0))
    L.append("- " + voice)
    if video_off(steps):                       # 视频开关关着（2026-11-17 加）
        L.append("- " + VIDEO_OFF_LINE)
    elif not st("video"):
        L.append("- 视频：第 14 步没跑")
    elif dr.get("结果") == "用导演版":
        L.append("- 视频：导演版（导演环节 %s 分钟，新画 %d 张：%s）" % (
            dr.get("用时分钟"), len(dr.get("新画的图") or []), "、".join(dr.get("新画的图") or []) or "无"))
    elif dr.get("结果") == "退回":
        L.append("- 视频：老路那一版（导演环节退回：%s）" % (dr.get("原因") or "没写原因"))
    elif dr_skip:
        m = re.fullmatch(r"不做（(.*)）", dr_skip)
        L.append("- 视频：老路那一版（导演环节没做：%s）" % (m.group(1) if m else dr_skip))
    else:
        L.append("- 视频：老路那一版（%s）" % ("导演环节没做" if st("video").get("状态") else "第 14 步没跑"))
    nf = facts_line(vid)
    if nf:
        L.append("- " + nf)
    ov = overlap_line(vid)
    if ov:
        L.append("- " + ov)
    a = st("accept")
    L.append("- 验收：%s%s%s" % (a.get("状态") or "没跑", "，" + _cut(a.get("说明"), 220) if a.get("说明") else "",
                              "；提醒 %d 条（见 00_调度报告.md 第 16 步）" % len(a.get("提醒") or []) if a.get("提醒") else ""))
    lw = listen_line(steps)
    if lw:
        L.append("- " + lw)
    L += ["", "| 步 | 做什么 | 状态 | 说明 |", "|---|---|---|---|"]
    for no, key, name in STEP_KEYS:
        r = st(key)
        L.append("| %d | %s | %s | %s |" % (no, name, r.get("状态") or "没跑", _cut(r.get("说明"), 140).replace("|", "／") or "—"))
    return "\n".join(L) + "\n"


def facts_line(vid):
    """导演旁白查事实（2027-01-02 加，开关"导演旁白查事实"）：第 14 步记的 附加.视频导演.旁白查事实。没有这一项（开关关着、旁白没归导演、
    用的不是导演版）返回空字符串，自检.md 和以前逐字一样。vid：第 14 步的"附加"。"""
    d = (vid or {}).get("视频导演")
    k = d.get("旁白查事实") if isinstance(d, dict) else None
    if not isinstance(k, dict):
        return ""
    rows = [str(x) for x in k.get("条") or []]
    if not rows:
        return "旁白查事实：0 处（导演写的旁白对过事件卡原文：地名机构、开场日期、限定词、审读补的判断；没响不等于没错）"
    return "旁白查事实（只提醒，审片时逐条对原文）：%d 处——%s" % (len(rows), "；".join(_cut(x, 90) for x in rows[:5]))


def overlap_line(vid):
    """画面叠压检查（2026-11-22 加，开关"画面叠压检查"）：第 14 步记的 附加.画面叠压检查。开关关着时第 14 步不记这一项，
    这里返回空字符串，自检.md 和加这一项以前逐字一样。vid：第 14 步的"附加"。"""
    k = (vid or {}).get("画面叠压检查")
    if not isinstance(k, dict):
        return ""
    if k.get("结果") != "跑了":
        return "画面叠压检查：没跑成（只是少了这道提醒，见 00_调度报告.md 第 14 步）"
    n = int(k.get("处数") or 0)
    if not n:
        return "画面叠压检查：0 处（第 14 步成片上量的：同侧小卡相交、卡片内容超出卡片、卡片字压在字幕条下）"
    kinds = "、".join("%s %s" % (a, b) for a, b in (k.get("各类") or {}).items())
    return "画面叠压检查（只提醒，不挡）：%d 处%s，时刻见 %s" % (n, "（%s）" % kinds if kinds else "", k.get("文件") or "logs/视频_叠压检查.json")


LISTEN_ID = re.compile(r"“听这一段”\s*(\S+?)\s")


def listen_line(steps):
    """网页组装报的"听这一段"请核对（2026-11-21 加）：11-16 三条头条跳串，第 13 步报了"请核对"，这一节却只抄了验收的"正常"。
    看最后组出网页的那一步（第 15 步带视频再组装；没有记录就看第 13 步）的提醒里提到"听这一段"、写着"请核对"的几条；
    第 16 步转写核对的跳早、跳晚写在验收那句话里（steps.listen_said），这里不重复。一条都没有返回空字符串。"""
    for key, no in (("web2", 15), ("web", 13)):
        r = steps.get(key) or {}
        if not r.get("状态"):
            continue
        ws = [str(w) for w in r.get("提醒") or [] if "听这一段" in str(w) and "请核对" in str(w)]
        if not ws:
            return ""
        ids = list(dict.fromkeys(m.group(1) for m in (LISTEN_ID.search(w) for w in ws) if m))
        return "'听这一段'：第 %d 步组装网页时报了 %d 条请核对%s，验收没逐条核，见 00_调度报告.md 第 %d 步" % (
            no, len(ws), "（%s）" % "、".join(ids[:8]) if ids else "", no)
    return ""


def original(text):
    """自检.md 去掉程序补的那一节，还原成 (标题行, 主会话写的原文)。三种样子：没补过；老格式（这一节在末尾）；现在的格式（在 MARK 前面）。
    补过、却认不出原文从哪开始（MARK 那行被人改了）就报错，不猜：猜错会把主会话写的删掉。"""
    lines = text.splitlines(keepends=True)
    at = lambda h: next((i for i, x in enumerate(lines) if x.rstrip() == h), None)      # noqa: E731
    title = lines[0] if lines and lines[0].startswith("# ") else ""
    start, i, m = (1 if title else 0), at(HEAD), at(MARK)
    if i is None:
        body = lines[start:]
    elif m is not None and m > i and not "".join(lines[start:i]).strip():
        body = lines[m + 1:]
    elif "".join(lines[start:i]).strip():                 # 老格式：前面是原文，这一节到文件末尾
        return title, "".join(lines[start:i]).rstrip("\n") + "\n"
    else:
        raise ValueError("自检.md 里找不到“第 9 步时写的”那一行标题，分不清哪些是主会话写的，没动")
    return title, "".join(body)


def write(path, section):
    """把这一节写到 自检.md 标题下面、主会话写的原文前面；已有这一节就整节换掉，原文一个字不动。文件不在就不写，返回 False。"""
    p = Path(path)
    if not p.exists():
        return False
    title, body = original(p.read_text(encoding="utf-8"))
    head = title.rstrip("\n") + "\n\n" if title else ""
    p.write_text(head + section.rstrip("\n") + "\n\n" + MARK + "\n" + body, encoding="utf-8")
    return True


def costs_of(issue_file):
    d = _read(issue_file, {}) or {}
    out = {}
    for e in d.get("条目") or []:
        k = e.get("服务") or "其他"
        out[k] = round(out.get(k, 0.0) + float(e.get("美元") or 0), 4)
    return out
