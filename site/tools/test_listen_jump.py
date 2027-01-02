#!/usr/bin/env python3
"""“听这一段”跳转测试（11-05 新建）：网页里某条放在一栏、播客却在别的章里讲它时，应跳到播客里主讲它的那一段。

起因：11-04 网页把墨芯（E010）放在“要闻”，播客却在“热点三”里讲（6:11 左右），“要闻”一章根本没提；
build_v3.py 的 listen_at 只在“要闻”里按文字找，找不到就退回“要闻”开头 7:37。

两部分：
    一、真实数据：用 11-04 这一期组装一次（期目录用软链接只读接过来，输出放项目外），
       E010 要落在热点三“国内这边，同一天也有几笔芯片融资见报”那一段（约 370 秒），
       其余 12 条和修之前完全一样；组装时不再报“听这一段”可能跳错。
    二、构造的几种情况（借第一部分组装后的函数，换掉分段和章节）：
       1. 网页在要闻、播客在热点三讲、开场也预告过 → 跳热点三那一段，不跳开场
       2. 要闻里讲了、热点里也顺带提到 → 仍在要闻里（本章讲了的不挪）
       3. 只在开场预告里提过、哪章都没讲 → 退回要闻开头（开场、结尾不算主讲）
       4. 热点一顺带提一句、热点三正式展开两段 → 跳热点三第一段（主讲那一章的开头，不是第一次提到）
       5. 快讯、今日一词照旧在本章里找

11-06 加（段首时间改用配音时的对齐数据，见 build_v3.py 的 para_times）：
    一、11-04 组装两遍：转写缓存换成空目录（FD_TTS_CACHE）时退回估算，13 条和修之前逐字相同；用真的缓存时，
       各条落在同一章、离原来不超过 2 秒，每段跳点都落在人声版的停顿里、离开口不到 1 秒。
       （转写缓存 14 天不用会被清掉；清掉以后这一半只核对退回估算，打印“跳过”。）
    三、11-06 真实数据（期目录先复制到草稿目录，不软链接、不碰 测试版/2026-11-06）：16 处“听这一段”和回听核对报告
       （11-06 检查报告里的播客与旁白回听，只在私有仓库）里转写出的这一条开头比，都在 ±1 秒以内、都落在停顿里、不切掉第一个字；
       E006、E206 不再落在上一条中间；E003（热点一）照旧跳本章开头（先放转场声，1.7 秒后开口，报告认为对）。
    二里另加：本章第一段是一句和这条沾边的短引子时从引子听；引子不沾边、两句以上的不算；停顿查找的几种情况。

11-16 加（六）：单人稿跳晚（11-16 E040、E028，11-11 E047、E005，11-13 E055 都跳到了这一条的第二段）。编的文字：
    网页写 89%、播客念"百分之八十九"；后一段念到长英文名；开讲那一段分数不到六成但比别的条目都像（往前找到它）；
    往前找不走进上一条、不越过开场白；FD_LISTEN_SCORE=off 照旧跳原来那一段。

12-08 加（七）：同一个事件号的"今日一词"算自己人（FD_LISTEN_SAME_EVENT）、本栏只有套话相同时跳主讲段（FD_LISTEN_MAIN）、
    周末深谈跳第一段人声前而不是桥段音乐开头（FD_LISTEN_VOICE）。文字是编的；从 build_v3.py 里取出找跳点那一截单独跑，
    不用样期、不组装网页，公开仓库里也能跑。每一处都核对关掉以后和原来一样。

用法（在项目根目录 frontier-daily/ 下）：
    ~/.venvs/frontier-daily/bin/python site/tools/test_listen_jump.py
草稿在项目外的 ~/.cache/frontier-daily/test_listen_jump/（每次重来）；项目里的文件、测试版/ 下的期目录都不改。
全部通过时退出码为 0。
"""
import contextlib
import io
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True          # 项目在 iCloud 里，不生成 __pycache__
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DAY = "2026-11-04"
POD = os.path.join("05_配音", "播客_v3_带音效", "episode.mp3")     # 组装网页要的播客成品


def sample_issue(day, need=POD):
    """完整样期：仓库的 测试版/ 只存跨天要用的文字（选题、事件卡、文稿），没有配音、网页。
    按顺序找有 need 的那一份：环境变量 FD_SAMPLE_ROOT/<日期>、本机资料/归档/mini试运行_1031-1109/<日期>
    （mini 试运行那周的原件，只在本机、靠 iCloud 同步，不进 git）、测试版/<日期>。都没有返回 None（11-09 晚加）。"""
    bases = ([os.path.expanduser(os.environ["FD_SAMPLE_ROOT"])] if os.environ.get("FD_SAMPLE_ROOT") else []) + [
        os.path.join(ROOT, "本机资料", "归档", "mini试运行_1031-1109"), os.path.join(ROOT, "测试版")]
    return next((os.path.join(b, day) for b in bases if os.path.exists(os.path.join(b, day, need))), None)


REAL = sample_issue(DAY) or os.path.join(ROOT, "测试版", DAY)
CFG = os.path.join(HERE, "v3_issues", DAY + ".py")
SCR = os.path.expanduser("~/.cache/frontier-daily/test_listen_jump")

# 修之前（11-04 实际组装）的各条跳转；只有 E010 应该变
BEFORE = {"E001": 46.95, "E003": 197.87, "E002": 334.4, "E004": 468.2, "E010": 457.25, "E059": 528.6,
          "E058": 600.0, "E060": 612.7, "E046": 622.5, "E206": 576.1, "E005": 635.6, "E057": 648.9, "term": 661.3}
EMPTY_CACHE = os.path.join(SCR + "_空缓存")       # 转写缓存换成空目录：退回按字数比例估算

# 11-06：回听核对报告里整期转写（审查_音频1106/whisper/podcast_segments.txt）这一条开头那句的起点（秒）。
# E003 是热点一，跳本章开头（先放 2.25 秒转场声），不和这句比
DAY6 = "2026-11-06"
REPORT_1106 = {"E029": 150.58, "E002": 189.74, "E142": 259.68, "E001": 322.90, "E004": 460.18, "E019": 494.86,
               "E006": 540.02, "E007": 576.62, "E009": 597.98, "E021": 617.58, "E012": 639.56, "E206": 655.82,
               "term": 673.22, "E176": 709.32, "E017": 748.90}
# 11-06 白天重做以后（播客只重配了块 4、5、10，整期从 800.1 秒变成 804.4 秒，后面各条往后挪了 1–4 秒）：
# 同一个办法（mlx-whisper large-v3-turbo，中文，不拿上一句当提示，整期转一遍）在重做后的网页版播客上重新量的这一条开头
REPORT_1106_REDO = {"E029": 150.58, "E002": 189.30, "E142": 261.94, "E001": 323.98, "E004": 461.14, "E019": 495.46,
                    "E006": 540.96, "E007": 577.20, "E009": 601.16, "E021": 620.62, "E012": 643.78, "E206": 660.08,
                    "term": 677.50, "E176": 713.64, "E017": 753.20}
POD_SECONDS_1106 = {800.1: REPORT_1106, 804.4: REPORT_1106_REDO}     # 期目录里播客成品的时长 → 用哪一套转写时间
BEFORE_1106 = {"E003": 51.76, "E029": 151.3, "E002": 189.92, "E142": 259.8, "E001": 323.1, "E004": 459.9, "E019": 495.6,
               "E006": 535.1, "E007": 576.3, "E009": 596.7, "E021": 619.8, "E012": 638.7, "E206": 652.5, "term": 672.7,
               "E176": 712.2, "E017": 748.7}

FAILS = []


def check(ok, what):
    print(("  通过  " if ok else "  不对  ") + what)
    if not ok:
        FAILS.append(what)


def build(day=DAY, cache=None, copy=False, tag=""):
    """把期目录的各子文件夹软链接（copy=True 时复制）到草稿目录（只读），组装到草稿目录，返回组装脚本的全局变量和输出。
    cache：转写缓存目录（FD_TTS_CACHE），不给就用真的 ~/.cache/frontier-daily/tts。"""
    real = sample_issue(day) or os.path.join(ROOT, "测试版", day)
    base = os.path.join(SCR, day + tag)
    shutil.rmtree(base, ignore_errors=True)
    iss = os.path.join(base, day)
    os.makedirs(iss)
    for name in os.listdir(real):
        if name.startswith(".") or name == "10_网页v3":
            continue
        src, dst = os.path.join(real, name), os.path.join(iss, name)
        if copy:
            (shutil.copytree if os.path.isdir(src) else shutil.copy2)(src, dst)
        else:
            os.symlink(src, dst)
    argv0, env0 = sys.argv, os.environ.get("FD_TTS_CACHE")
    sys.argv = ["build_v3.py", iss, "--config", os.path.join(HERE, "v3_issues", day + ".py"), "--out", os.path.join(base, "site")]
    if cache:
        os.makedirs(cache, exist_ok=True)
        os.environ["FD_TTS_CACHE"] = cache
    else:
        os.environ.pop("FD_TTS_CACHE", None)
    buf = io.StringIO()
    cwd = os.getcwd()
    try:
        os.chdir(ROOT)
        with contextlib.redirect_stdout(buf):
            g = runpy.run_path(os.path.join(HERE, "build_v3.py"), run_name="__main__")
    finally:
        os.chdir(cwd)
        sys.argv = argv0
        if env0 is None:
            os.environ.pop("FD_TTS_CACHE", None)
        else:
            os.environ["FD_TTS_CACHE"] = env0
    return g, buf.getvalue(), iss


def voice_db(iss):
    """人声版 episode.mp3 每 10 毫秒的响度，和换到带音效时间线的偏移（按章）。"""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", os.path.join(iss, "05_配音", "播客_v3", "episode.mp3"),
                        "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], capture_output=True, check=True)
    x = np.frombuffer(r.stdout, dtype=np.float32)
    m = len(x) // 80
    db = 20 * np.log10(np.sqrt((x[:m * 80].reshape(m, 80) ** 2).mean(axis=1)) + 1e-9)
    sq = json.load(open(os.path.join(iss, "05_配音", "播客_v3_带音效", "qc.json"), encoding="utf-8"))
    pq = json.load(open(os.path.join(iss, "05_配音", "播客_v3", "qc.json"), encoding="utf-8"))
    tl = {e["段"][3:]: e["开始秒"] for e in sq["时间线"] if e["段"].startswith("人声·")}
    first = {}
    for b in pq["各块"]:
        first.setdefault(b["章"], b["开始秒"])
    return db, {c: tl[c] - first[c] for c in tl if c in first}


def gap_to_voice(db, offs, ch, t):
    """带音效时间线上的跳点 t：(跳点是不是在停顿里, 离之后第一次连续 0.1 秒开口多少秒)。
    跳点在人声开始之前（开场第一段跳到片头里、人声进来前 0.3 秒）算停顿，从人声开头往后找开口。"""
    i = int(round((t - offs[ch]) * 100))
    if i < 0:
        k = 0
        while k < len(db) - 10 and not (db[k:k + 10] > -40).all():
            k += 1
        return True, round(k / 100 - i / 100, 2)
    k = i
    while k < len(db) - 10 and not (db[k:k + 10] > -40).all():
        k += 1
    return bool(db[i] < -40), round((k - i) / 100, 2)


def aligned(out):
    """组装输出里“听这一段的段首时间”那一行：有没有用上对齐数据。"""
    line = next((x for x in out.splitlines() if x.startswith("听这一段的段首时间")), "")
    return "对齐" in line.split("（")[0]


def real_data(g, out, label):
    print("一、11-04 真实数据（%s）" % label)
    got = {k: v.get("listen") for k, v in g["STORIES"].items()}
    check(set(got) == set(BEFORE), "条目和修之前一样（%d 条）" % len(got))
    t = got.get("E010")
    check(t is not None and g["chapter_at"](t) == "热点三", "E010 跳到热点三（%s，%s）" % (g["fmt_mmss"](t), g["chapter_at"](t) if t is not None else "-"))
    para = next((p for p in g["PARAS"] if p["text"].startswith("国内这边，同一天也有几笔芯片融资见报")), None)
    check(para is not None and t == g["jump_of"](para),
          "E010 落在“国内这边……芯片融资见报”那一段开头前（%s 秒，留 %s 秒）" % (t, para.get("lead") if para else "-"))
    check(t is not None and 365 <= t <= 375, "E010 在 6:05–6:15 之间（%s）" % g["fmt_mmss"](t))
    warns = [x for x in out.splitlines() if x.startswith("注意") and "听这一段" in x]
    check(not warns, "组装时不再报“听这一段”可能跳错" + ("：" + "；".join(warns) if warns else ""))
    return got


def fallback_1104():
    """转写缓存换成空目录：每段退回按字数比例估算，和 11-06 改之前逐字相同。"""
    g, out, _iss = build(cache=EMPTY_CACHE, tag="_估算")
    got = real_data(g, out, "没有对齐数据，退回估算")
    check(all(p.get("how") == "估算" for p in g["PARAS"]), "每段都标“估算”（%d 段）" % len(g["PARAS"]))
    same = [k for k in BEFORE if k != "E010" and got.get(k) == BEFORE[k]]
    check(len(same) == len(BEFORE) - 1, "其余 %d 条跳转和修之前完全一样（%d 条一样）" % (len(BEFORE) - 1, len(same)))
    check(got.get("E010") == 370.3, "E010 和 11-05 修好时一样（%s，应为 370.3）" % got.get("E010"))


def aligned_1104():
    """用真的转写缓存：各条还在同一章、离原来不超过 2 秒；每段跳点都在停顿里、离开口不到 1 秒。返回组装结果给第二部分用。"""
    g, out, iss = build(tag="_对齐")
    if not aligned(out):
        print("  跳过  11-04 的转写缓存已经清掉（14 天不用就清），只核对了退回估算")
        return g
    got = real_data(g, out, "用配音时的对齐数据")
    moved = {k: (BEFORE[k], got.get(k)) for k in BEFORE if k != "E010" and got.get(k) is not None
             and (abs(got[k] - BEFORE[k]) > 2 or g["chapter_at"](got[k]) != g["chapter_at"](BEFORE[k]))}
    check(not moved, "其余 12 条还在原来那一章、离原来不超过 2 秒" + ("：%s" % moved if moved else ""))
    db, offs = voice_db(iss)
    bad = []
    for p in g["PARAS"]:
        if p["how"] == "估算":
            continue
        j = g["jump_of"](p)
        quiet, gap = gap_to_voice(db, offs, p["ch"], j)
        if not quiet or gap > 1.0:
            bad.append("%s %s：%s 秒，%s，离开口 %s 秒" % (p["ch"], p["text"][:10], j, "停顿里" if quiet else "说话中", gap))
    n = sum(1 for p in g["PARAS"] if p["how"] != "估算")
    check(not bad, "对齐过的 %d 段，跳点都在人声版的停顿里、离开口不到 1 秒" % n + ("：" + "；".join(bad) if bad else ""))
    return g


def issue_1106():
    """11-06：16 处“听这一段”和回听核对报告的转写比。期目录复制过来再组装，不碰 测试版/2026-11-06。"""
    print("三、11-06 真实数据（回听核对报告里的转写时间）")
    if not sample_issue(DAY6):
        print("  跳过  没有 11-06 的完整样期（仓库的 测试版/ 只存文字，没有播客）")
        return
    g, out, iss = build(DAY6, copy=True)
    got = {k: v.get("listen") for k, v in g["STORIES"].items()}
    check(set(got) == set(BEFORE_1106), "条目和组装那天一样（%d 条）" % len(got))
    if not aligned(out):
        print("  跳过  11-06 的转写缓存已经清掉（14 天不用就清），下面只看退回估算的结果")
        return
    check(got.get("E003") == BEFORE_1106["E003"], "E003（热点一）照旧跳本章开头（%s）" % got.get("E003"))
    ep = os.path.join(iss, "05_配音", "播客_v3_带音效", "episode.mp3")
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", ep],
                               capture_output=True, text=True).stdout.strip() or 0)
    refs = next((v for d, v in POD_SECONDS_1106.items() if abs(dur - d) < 0.5), None)
    if refs is None:
        print("  跳过  11-06 的播客又重配过（成品 %.1f 秒，不是早上的 800.1 秒或白天重做后的 804.4 秒），手里没有对应的转写时间" % dur)
        return
    print("  （播客成品 %.1f 秒：按%s的转写时间比）" % (dur, "早上原件" if refs is REPORT_1106 else "白天重做后"))
    db, offs = voice_db(iss)
    rows = []
    for k, ref in refs.items():
        t = got.get(k)
        ch = g["chapter_at"](t)
        quiet, gap = gap_to_voice(db, offs, ch, t)
        ok = abs(t - ref) <= 1.0 and quiet and gap <= 1.0
        rows.append(ok)
        check(ok, "%s 跳到 %s（改前 %s），报告转写这一条开头 %s，差 %+.2f 秒；%s，离开口 %s 秒"
              % (k, t, BEFORE_1106[k], ref, t - ref, "落在停顿里" if quiet else "落在说话中", gap))
    check(got.get("E006", 0) >= 539.5 and got.get("E206", 0) >= 655.0, "E006、E206 不再早跳（%s、%s）" % (got.get("E006"), got.get("E206")))
    warns = [x for x in out.splitlines() if x.startswith("注意") and "听这一段" in x]
    check(not warns, "组装时没有报“听这一段”可能跳错" + ("：" + "；".join(warns) if warns else ""))


def synthetic(g):
    print("二、构造的几种情况")
    real_paras, real_ch = list(g["PARAS"]), list(g["chapters"])
    ch = [{"start": 0.0, "title_zh": "开场"}, {"start": 50.0, "title_zh": "热点一"}, {"start": 200.0, "title_zh": "热点二"},
          {"start": 300.0, "title_zh": "热点三"}, {"start": 400.0, "title_zh": "要闻"}, {"start": 500.0, "title_zh": "快讯"},
          {"start": 600.0, "title_zh": "今日一词"}, {"start": 650.0, "title_zh": "结尾"}]
    MO = "深圳的墨芯宣布完成近十亿元人民币的 C+ 轮融资，距上一轮只隔了约五个月，两轮累计近二十亿元。"
    MO_WEB = "墨芯完成近十亿元 C+ 轮融资墨芯近十亿元 C+ 轮投向推理芯片，距上一轮约五个月，两轮累计近二十亿元。"
    filler = {"热点一": "谷歌发布了一批教育方面的更新，学校管理员没法只关掉一项。",
              "热点二": "苹果随开发者测试版向中国用户开放了新的功能。",
              "要闻": "ChatGPT 的搜索量追到了谷歌的两成，这是 OpenAI 自己的口径。",
              "快讯": "Meta 发行美元债券融资一百五十亿美元，认购需求稳健。",
              "今日一词": "今天的词是推理，英文叫 inference，就是让训练好的模型去干活。",
              "结尾": "今天就到这里，明天见。"}

    def setup(extra):
        """extra：{章名: [文字, …]}，加在各章填充段后面；每段 10 秒。"""
        paras = []
        for c in ch:
            texts = ([filler[c["title_zh"]]] if c["title_zh"] in filler else ["欢迎收听。"]) + extra.get(c["title_zh"], [])
            for i, x in enumerate(texts):
                paras.append({"ch": c["title_zh"], "t": c["start"] + 1 + 10 * i, "text": x})
        g["PARAS"][:] = paras
        g["chapters"][:] = ch

    setup({"开场": ["后面还会说到墨芯近十亿元的 C+ 轮融资，两轮累计近二十亿元。"], "热点三": [MO, "墨芯做的是稀疏推理芯片。"]})
    t = g["listen_at"]("brief", MO_WEB)
    check(t == 310.5, "1. 网页在要闻、播客在热点三讲、开场也预告过 → 跳热点三那一段（%s，应为 310.5）" % t)

    setup({"热点三": ["国内也有芯片公司融资，墨芯两轮累计近二十亿元。"], "要闻": [MO]})
    t = g["listen_at"]("brief", MO_WEB)
    check(t == 410.5, "2. 要闻里讲了、热点里也顺带提到 → 仍在要闻（%s，应为 410.5）" % t)

    setup({"开场": [MO]})
    t = g["listen_at"]("brief", MO_WEB)
    check(t is None, "3. 只在开场预告里提过、正文没讲 → 不放按钮（%s，应为 None；2027-01-02 起）" % t)
    gg = g["listen_at"].__globals__                # 函数真正读的那一份（run_path 给的 g 是副本，改它不起作用）
    on, gg["LISTEN_SKIP"] = gg["LISTEN_SKIP"], False
    t = g["listen_at"]("brief", MO_WEB)
    gg["LISTEN_SKIP"] = on
    check(t == 400.0, "3b. 同上，FD_LISTEN_SKIP 关掉 → 照旧退回要闻开头（%s，应为 400.0）" % t)

    setup({"热点一": ["顺带一提，墨芯也在融资。"], "热点三": [MO, "墨芯近十亿元 C+ 轮融资投向推理芯片，两轮累计近二十亿元。"]})
    t = g["listen_at"]("brief", MO_WEB)
    check(t == 310.5, "4. 热点一顺带一句、热点三正式展开 → 跳热点三第一段（%s，应为 310.5）" % t)

    setup({"热点三": [MO], "快讯": ["墨芯完成近十亿元 C+ 轮融资。"]})
    t = g["listen_at"]("flash", "墨芯完成近十亿元 C+ 轮融资")
    check(t == 510.5, "5a. 快讯里讲了 → 仍在快讯（%s，应为 510.5）" % t)
    setup({"热点三": [MO]})
    t = g["listen_at"]("term", "今日一词：推理让已经训练好的模型去干活，英文叫 inference")
    check(t == 600.5, "5b. 今日一词照旧在本章（%s，应为 600.5）" % t)

    # 6. 11-06 加：本章第一段是一句和这条沾边的短引子 → 从引子听；不沾边的、两句以上的不算
    TEASE = "在美国国会那边，有一个更激进的声音。"
    ANS = "亚利桑那州的民主党众议员 Yassamin Ansari 发帖说，民主党第一天的议程最该做的，是暂停先进 AI 开发。"
    ANS_WEB = "美国众议员发帖呼吁暂停先进 AI 开发：亚利桑那州民主党众议员 Yassamin Ansari 在 X 上称，民主党第一天就该暂停先进 AI 开发。"
    teaser_ch = [{"start": 0.0, "title_zh": "开场"}, {"start": 700.0, "title_zh": "预告观察"}]

    def setup2(first, rest):
        g["chapters"][:] = teaser_ch
        g["PARAS"][:] = [{"ch": "开场", "t": 1.0, "text": "欢迎收听。"}] + [
            {"ch": "预告观察", "t": 701.0 + 4 * i, "text": x} for i, x in enumerate([first] + rest)]
    setup2(TEASE, [ANS])
    t = g["listen_at"]("teaser", ANS_WEB)
    check(t == 700.5, "6a. 预告观察第一段是一句沾边的短引子 → 从引子听（%s，应为 700.5）" % t)
    setup2("欢迎收听。", [ANS])
    t = g["listen_at"]("teaser", ANS_WEB)
    check(t == 704.5, "6b. 第一段和这条不沾边 → 照旧从讲它的那段听（%s，应为 704.5）" % t)
    setup2("再快看几条消息。先说美国国会那边。", [ANS])
    t = g["listen_at"]("teaser", ANS_WEB)
    check(t == 704.5, "6c. 第一段有两句 → 不算引子（%s，应为 704.5）" % t)
    setup2(TEASE, ["另一条来自 Airbnb，公司计划推出旅行智能体。", ANS])
    t = g["listen_at"]("teaser", ANS_WEB)
    check(t == 708.5, "6d. 讲它的是本章第三段 → 不往前找引子（%s，应为 708.5）" % t)

    # 7. 11-06 加：停顿查找（人声版每 10 毫秒的响度）
    import numpy as np
    db = np.full(1000, -20.0)                    # 10 秒，全是说话
    db[300:360] = -60                            # 3.0–3.6 秒：段落之间的停顿
    db[500:520] = -60                            # 5.0–5.2 秒：逗号那样的短停顿
    db[700:715] = -60                            # 7.0–7.15 秒：一段停顿
    db[715:720] = -30                            # 中间冒一下气声
    db[720:760] = -60                            # 7.2–7.6 秒：气声后面接着停
    pn = g["pause_near"]
    check(pn(db, 3.3, 0, 10) == (3.0, 3.6), "7a. 估计落在停顿里 → 就是这一段（%s）" % (pn(db, 3.3, 0, 10),))
    check(pn(db, 2.6, 0, 10) == (3.0, 3.6), "7b. 估计早了 0.4 秒（Whisper 常这样）→ 吸到后面的停顿（%s）" % (pn(db, 2.6, 0, 10),))
    check(pn(db, 5.1, 0, 10) == (5.0, 5.2), "7c. 附近只有短停顿 → 用短停顿（%s）" % (pn(db, 5.1, 0, 10),))
    check(pn(db, 4.2, 0, 10) == (3.0, 3.6), "7d. 1 秒内长短都有 → 挑长的（%s）" % (pn(db, 4.2, 0, 10),))
    check(pn(db, 7.3, 0, 10) == (7.0, 7.6), "7e. 中间冒一下气声的停顿算一段（%s）" % (pn(db, 7.3, 0, 10),))
    check(pn(db, 9.0, 0, 10) is None, "7f. 1 秒内没有停顿 → 不吸（%s）" % (pn(db, 9.0, 0, 10),))
    check(pn(db, 3.3, 3.2, 10) is None, "7g. 停顿伸到查找范围外 → 不算（%s）" % (pn(db, 3.3, 3.2, 10),))

    # 8. 11-06 加：没有对齐数据的块（对谈稿 qc 里没有原始音频）→ 按字数比例、往前留 0.5 秒，和原来一样
    blk = {"秒数": 30.0, "原稿": "一二三四五六七八九十\n一二三四五六七八九十一二三四五六七八九十", "各条": [{}], "选用第几条": 1}
    ps = blk["原稿"].split("\n")
    check(g["para_times"](blk, ps) == [(0.0, 0.5, "估算"), (10.0, 0.5, "估算")],
          "8. 没有对齐数据 → 按字数比例（%s）" % (g["para_times"](blk, ps),))

    # 11. 11-15 加：网页和播客的热点顺序不同（11-12 网页第二条百度、第三条台积电，播客热点二讲台积电、热点三讲百度，
    #     原来按排第几跳，两个按钮对调了）。文字是编的（两家虚构的公司）。热点跳章开头。
    A_POD = "国内这边，远帆科技在年度大会上发布了新一代办公助手，创始人说下一步是让数字员工进入销售和客服环节。"
    A_WEB = "远帆科技发布新一代办公助手远帆科技创始人在年度大会上说，下一步要让数字员工进入销售、客服各个环节。"
    B_POD = "说到芯片，星河半导体这周准备入股两家模型公司，各投一笔数额不大的钱。"
    B_WEB = "星河半导体准备入股两家模型公司星河半导体这周计划分别投资两家模型公司，金额不大。"
    H = g["head_chapter"].__globals__        # runpy 返回的是全局变量的副本；开关要改函数真正读的那一份
    moved0 = len(H["LISTEN_HEAD_MOVED"])
    setup({"热点二": [B_POD], "热点三": [A_POD]})
    t = g["listen_at"]("headline", A_WEB, 1)
    check(t == 300.0, "11a. 网页第 2 条、播客在热点三讲 → 跳热点三开头（%s，应为 300.0）" % t)
    t = g["listen_at"]("headline", B_WEB, 2)
    check(t == 200.0, "11b. 网页第 3 条、播客在热点二讲 → 跳热点二开头（%s，应为 200.0）" % t)
    check([m[1:] for m in H["LISTEN_HEAD_MOVED"][moved0:]] == [("热点二", "热点三"), ("热点三", "热点二")],
          "11c. 改了章的两条都记下来，组装时报出（%s）" % (H["LISTEN_HEAD_MOVED"][moved0:],))
    setup({"热点二": [A_POD], "热点三": [B_POD]})
    t = g["listen_at"]("headline", A_WEB, 1)
    check(t == 200.0, "11d. 顺序一致 → 照旧按排第几（%s，应为 200.0）" % t)
    setup({"热点二": [B_POD, "远帆科技也在年度大会上发布了办公助手，数字员工要进入销售和客服。"], "热点三": [A_POD]})
    t = g["listen_at"]("headline", A_WEB, 1)
    check(t == 200.0, "11e. 排第几那一章也正经讲了它 → 照旧按排第几（%s，应为 200.0）" % t)
    setup({"热点二": [B_POD]})
    t = g["listen_at"]("headline", A_WEB, 1)
    check(t == 200.0, "11f. 哪个热点章都没讲它 → 照旧按排第几（%s，应为 200.0）" % t)
    setup({"热点二": [B_POD], "热点三": [A_POD]})
    H["LISTEN_HEADLINE"] = False
    try:
        t = g["listen_at"]("headline", A_WEB, 1)
    finally:
        H["LISTEN_HEADLINE"] = True
    check(t == 200.0, "11g. FD_LISTEN_HEADLINE=off → 和改之前一样按排第几（%s，应为 200.0）" % t)

    g["PARAS"][:], g["chapters"][:] = real_paras, real_ch
    mid_turn(g)
    score_walk(g)


def mid_turn(g):
    """9. 11-15 加：对谈一轮里，上一条的尾巴讲完才接着讲这一条（mid_start）。文字是编的（两家虚构的公司），
    格局照 11-15 第 4–6 轮：第 4、5 轮讲钱包，第 6 轮前两句还是钱包的尾巴，第三句"国内这边"才讲接口。"""
    print("四、对谈一轮里换条目（mid_start）")
    saved = {k: (list(g[k]) if isinstance(g[k], list) else dict(g[k])) for k in ("PARAS", "chapters", "ITEM_TEXT", "PARA_SRC")}
    G = g["mid_start"].__globals__          # runpy 返回的是全局变量的副本；开关要改函数真正读的那一份
    voice0, sw0 = dict(g["VOICE_DB"]), G["LISTEN_SENTENCE"]
    A = "星河钱包上线，智能体能替人付款" + "星河公司周五推出星河钱包，智能体可替用户下单；每笔购买都要指纹验证。"
    B = "远帆开放全家桶接口" + "远帆的联网搜索、文件上传有了独立接口，可以单独调用、分别计费。"
    A_RICH = A + "星河承认智能体购物还在早期阶段；付费订阅用户先用，航空公司和网店都在设限。"
    T4 = "先说替人付款这件事。星河公司周五推出星河钱包，让智能体替用户下单付款。"
    T5 = "补一个细节。星河说，每一笔购买都要指纹验证一次。"
    T6 = ["首批只开放给付费订阅用户，智能体能替人付款。", "星河自己说，智能体购物还在早期阶段；航空公司和网店都在设限。",
          "国内这边，据报道，远帆正式开放全家桶接口。", "联网搜索、文件上传，都有了独立接口，可以单独调用、分别计费。"]
    SPANS = [[0.0, 4.9], [4.9, 15.3], [15.3, 22.1], [22.1, 34.0]]

    def setup(t6=None, spans=SPANS, dialog=True, voice=None):
        g["chapters"][:] = [{"start": 0.0, "title_zh": "开场"}, {"start": 60.0, "title_zh": "快讯"}]
        g["ITEM_TEXT"].clear()
        g["ITEM_TEXT"].update({A: A_RICH, B: B})
        g["PARA_SRC"].clear()
        paras = [{"ch": "开场", "t": 1.0, "text": "欢迎收听。", "lead": 0.5, "how": "估算"}]
        rows = [(T4, 60.0, 15.0), (T5, 75.5, 16.0), ("".join(t6 or T6), 92.0, 34.0)]
        for txt, st, sec in rows:
            b = {"秒数": sec, "开始秒": st, "_对谈轮": dialog, "_句子级找平": {"各句起止秒": spans} if spans else None,
                 "_人声目录": "/假的人声目录" if voice is not None else None, "_人声开始秒": st - 40.0}
            paras.append({"ch": "快讯", "t": st, "text": txt, "lead": 0.5, "how": "估算"})
            g["PARA_SRC"][id(paras[-1])] = (b, 0, [0.0])
        g["PARAS"][:] = paras
        g["VOICE_DB"].clear()
        if voice is not None:
            g["VOICE_DB"]["/假的人声目录"] = voice

    try:
        setup()
        t = g["listen_at"]("flash", B)
        check(t == 107.3, "9a. 第 6 轮第三句才讲这一条 → 跳到配音时切出的那个句界（%s，应为 92.0+15.3=107.3）" % t)
        check(g["listen_at"]("flash", A) == 59.5, "9b. 上一条照旧跳它那一轮开头（%s，应为 59.5）" % g["listen_at"]("flash", A))
        import numpy as np
        db = np.full(14000, -20.0)               # 人声版 140 秒，全是说话
        db[6720:6780] = -60                      # 第 6 轮第 15.2–15.8 秒（人声版 52+15.2 秒）：句间停顿
        setup(voice=db)
        t = g["listen_at"]("flash", B)
        check(t == 107.5, "9c. 有人声版 → 吸到停顿，跳开口前 0.3 秒（%s，应为 92.0+15.8−0.3=107.5）" % t)
        setup(spans=[[0.0, 8.0], [8.0, 34.0]])
        n0 = len(g["LISTEN_MID"])
        t = g["listen_at"]("flash", B)
        how = g["LISTEN_MID"][-1][3] if len(g["LISTEN_MID"]) > n0 else None
        check(how == "估算" and t is not None and 102 <= t <= 110,
              "9d. 句界和字数估的位置对不上、也没有人声版 → 按字数比例、提醒请核对（%s，%s）" % (t, how))
        setup(dialog=False)
        check(g["listen_at"]("flash", B) == 91.5, "9e. 单人稿的段 → 照旧跳段首（%s，应为 91.5）" % g["listen_at"]("flash", B))
        setup(t6=[T6[2], T6[3], T6[0], T6[1]])
        check(g["listen_at"]("flash", B) == 91.5, "9f. 这一轮开头就在讲这一条 → 跳轮首（%s，应为 91.5）" % g["listen_at"]("flash", B))
        setup(t6=["我们再看一件别的事。", T6[2], T6[3]], spans=[[0.0, 2.0], [2.0, 9.0], [9.0, 20.0]])
        check(g["listen_at"]("flash", B) == 91.5,
              "9g. 前面只是和哪条都不沾的过渡句 → 跳轮首（%s，应为 91.5）" % g["listen_at"]("flash", B))
        G["LISTEN_SENTENCE"] = False
        setup()
        check(g["listen_at"]("flash", B) == 91.5, "9h. FD_LISTEN_SENTENCE=off → 和改之前一样跳轮首（%s，应为 91.5）"
              % g["listen_at"]("flash", B))
    finally:
        G["LISTEN_SENTENCE"] = sw0
        for k, v in saved.items():
            if isinstance(g[k], list):
                g[k][:] = v
            else:
                g[k].clear()
                g[k].update(v)
        g["VOICE_DB"].clear()
        g["VOICE_DB"].update(voice0)


def score_walk(g):
    """12. 11-16 加：单人稿跳晚（11-16 E040、E028，11-11 E047、E005，11-13 E055 都跳到了这一条的第二段）。
    打分数字统一写法、英文按词（grams），按分数找到那一段以后往前找开讲的那一段（run_start）。文字是编的（几家虚构的公司）。"""
    print("六、单人稿跳晚：数字写法、长英文名、往前找开讲段（FD_LISTEN_SCORE）")
    saved = {k: (list(g[k]) if isinstance(g[k], list) else dict(g[k])) for k in ("PARAS", "chapters", "ITEM_TEXT")}
    G = g["run_start"].__globals__          # runpy 返回的是全局变量的副本；开关要改函数真正读的那一份
    sw0 = G["LISTEN_SCORE"]
    gr, bg = g["grams"], g["bigr"]
    # 12a、12b：打分本身
    a, b = "海外开发者的钱，89% 付给了中国模型", "海外开发者的钱，百分之八十九付给了中国模型"
    check({("8", "9"), ("9", "%")} <= (gr(a) & gr(b)) and not any("89" in x for x in bg(a) & bg(b)),
          "12a. 网页写 89%%、播客念百分之八十九 → 数字统一以后对得上（相同 %d 处，原来 %d 处）" % (len(gr(a) & gr(b)), len(bg(a) & bg(b))))
    check(len(gr("Times Higher Education")) == 2 and len(bg("Times Higher Education")) >= 15,
          "12b. 长英文名一个词算一个：Times Higher Education 2 处（原来按字母两两 %d 处）" % len(bg("Times Higher Education")))
    Y = "远帆日搜索量追到行业第一的两成远帆说，它的日搜索量已经追到行业第一的两成；上个月它还发布过一款翻译耳机。"
    YP = "远帆上个月也发布过一款翻译耳机；日搜索量追到两成，是远帆自己的说法。"
    X = ("调研：海外调用量 89% 流向中国模型据北岸风投统计，海外开发者经聚合平台调用的开源模型里，89% 付给了中国模型；"
         "前三名是 Brightwater、Kestrel、Larkspur。")
    X1 = "账算到海外，还有一组数字值得放在一起读。一家风投机构的数据说，海外的开发者花在模型上的钱，百分之八十九付给了中国模型。"
    X2 = "前三名是 Brightwater、Kestrel、Larkspur，它们都是开源模型；海外开发者经聚合平台调用的开源模型里，它们拿走了大半。"
    Z = ("AI 垃圾论文冒充学者一位研究推荐系统的教授收到学术搜索推送，发现一篇署他名字的论文不是他写的；"
         "他对 Times Higher Education 说，这类 AI 垃圾论文正在冒充学者。")
    Z1 = "还有一件学术圈的事。一位研究推荐系统的教授，收到学术搜索的推送，说他又发表了一篇新论文。"
    Z2 = "论文是发表了，可这篇论文不是他写的。这位教授对 Times Higher Education 说，AI 垃圾论文正在冒充学者。"
    W = "青禾发布离线翻译耳机青禾的新耳机不联网也能做 12 种语言的同声传译，售价 1999 元，下个月开卖。"
    W1 = "说回翻译这件事。青禾这周也拿出了新耳机，主打离线。"
    W2 = "这款耳机不联网也能做十二种语言的同声传译，售价一千九百九十九元，下个月开卖。"

    def setup(ch, texts):
        """ch 章从 400 秒开始，各段 10 秒：texts 前面先放一段和哪条都不沾的开场白。"""
        g["chapters"][:] = [{"start": 0.0, "title_zh": "开场"}, {"start": 400.0, "title_zh": ch}, {"start": 600.0, "title_zh": "结尾"}]
        g["PARAS"][:] = [{"ch": "开场", "t": 1.0, "text": "欢迎收听。", "lead": 0.5, "how": "估算"}] + [
            {"ch": ch, "t": 401.0 + 10 * i, "text": x, "lead": 0.5, "how": "估算"} for i, x in enumerate(["再看几条消息。"] + texts)]
        g["PARAS"].append({"ch": "结尾", "t": 601.0, "text": "今天就到这里。", "lead": 0.5, "how": "估算"})
        g["ITEM_TEXT"].clear()
        g["ITEM_TEXT"].update({k: k for k in (Y, X, Z, W)})

    def both(kind, text):
        G["LISTEN_SCORE"] = False
        try:
            off = g["listen_at"](kind, text)
        finally:
            G["LISTEN_SCORE"] = sw0
        return g["listen_at"](kind, text), off

    try:
        setup("要闻", [YP, X1, X2])
        on, off = both("brief", X)
        check(on == 420.5 and off == 430.5, "12c. 数字写法（门罗风投 89%% 那种）→ 跳开讲那一段 %s（应为 420.5；FD_LISTEN_SCORE=off 照旧 %s，应为 430.5）" % (on, off))
        setup("快讯", [YP, Z1, Z2])
        on, off = both("flash", Z)
        check(on == 420.5 and off == 430.5, "12d. 后一段念到长英文名（AI 垃圾论文那种）→ 跳开讲那一段 %s（应为 420.5；关掉照旧 %s，应为 430.5）" % (on, off))
        setup("要闻", [YP, W1, W2])
        on, off = both("brief", W)
        check(on == 420.5 and off == 430.5,
              "12e. 开讲那一段分数不到六成、但比别的条目都像 → 往前找到它 %s（应为 420.5；关掉照旧 %s，应为 430.5）" % (on, off))
        check(g["run_start"](g["PARAS"][4], W) is g["PARAS"][3],
              "12f. 往前找停在上一条（远帆那段也提到翻译耳机，但更像远帆）、不走进上一条")
        setup("要闻", [W1, W2])
        on, _ = both("brief", W)
        check(on == 410.5, "12g. 开讲那一段前面只有和哪条都不沾的开场白 → 停在开讲那一段 %s（应为 410.5）" % on)
        setup("要闻", [X2, W2])
        on, off = both("brief", W)
        check(on == off == 420.5, "12h. 前一段是别的条目 → 不往前走 %s（关掉 %s，都应为 420.5）" % (on, off))
    finally:
        G["LISTEN_SCORE"] = sw0
        for k, v in saved.items():
            if isinstance(g[k], list):
                g[k][:] = v
            else:
                g[k].clear()
                g[k].update(v)


def judge_cases():
    """五、第 16 步的转写核对（check_listen_text.judge）：编好的转写小段，不跑转写模型。"""
    print("五、第 16 步：'听这一段'转写核对的判断（check_listen_text.judge）")
    sys.path.insert(0, HERE)
    import check_listen_text as T
    grams = T.make_grams()
    texts = {"A": "星河钱包上线，智能体能替人付款。星河公司周五推出星河钱包，每笔购买都要指纹验证；智能体购物还在早期阶段。",
             "B": "远帆开放全家桶接口。远帆的联网搜索、文件上传有了独立接口，可以单独调用、分别计费。",
             "C": "英国卫报 11 月 13 日报道，逻辑学家用模型读懂速记笔记。"}
    r = T.judge("B", [(0.0, 4.5, "首批只开放给付费订阅用户智能体能替人付款"), (4.5, 10.0, "星河自己说智能体购物还在早期阶段"),
                      (10.0, 15.0, "国内这边远帆正式开放全家桶接口")], texts, grams)
    check(r["判断"] == "跳早了" and r["在讲"] == "A" and r["这一条开口（跳点后几秒）"] == 10.0,
          "10a. 前 10 秒在讲上一条 → 跳早了，在讲 A、10 秒后开口（%s）" % r)
    r = T.judge("B", [(0.0, 1.5, "字幕由某某提供"), (1.5, 6.0, "国内这边远帆正式开放全家桶接口")], texts, grams)
    check(r["判断"] == "对上", "10b. 片头音乐里编出来的字不算 → 对上（%s）" % r["判断"])
    r = T.judge("C", [(0.0, 3.0, "和做研究的朋友贴得最近的是英国卫报11月13日的一篇报道"), (3.0, 8.0, "逻辑学家用模型读懂速记笔记")],
                texts, grams)
    check(r["判断"] == "对上", "10c. 日期、虚字不算相同（“11 月 13 日”哪条都有）→ 对上（%s）" % r["判断"])
    r = T.judge("B", [(0.0, 4.0, "星河钱包每笔购买都要指纹验证"), (4.0, 9.0, "远帆开放全家桶接口")], texts, grams)
    check(r["判断"] == "对上", "10d. 开头只有 4 秒在讲别的、后面听到这一条 → 不判跳早（%s）" % r["判断"])
    r = T.judge("A", [(0.0, 20.0, "远帆的联网搜索文件上传有了独立接口可以单独调用分别计费")], texts, grams)
    check(r["判断"] == "跳早了" and r["这一条开口（跳点后几秒）"] is None, "10e. 整段都在讲别的条目、没听到这一条 → 跳早了（%s）" % r["判断"])
    # 11-16 加：跳点之前那一截（check_listen_text.judge_late；起止是距跳点前多少秒）
    r = T.judge_late("B", [(-12.0, -7.0, "星河自己说智能体购物还在早期阶段"), (-7.0, -3.0, "国内这边远帆正式开放全家桶接口"),
                           (-3.0, 0.0, "联网搜索文件上传都有了独立接口")], texts, grams)
    check(r.get("跳晚") == "可能跳晚了" and r["跳点前在讲这一条（秒）"] == 7.0 and r["这一条约从（跳点前几秒）"] == 7.0,
          "10f. 跳点前 7 秒已经在讲这一条、再往前是上一条 → 可能跳晚了，约从跳点前 7 秒起（%s）" % r)
    r = T.judge_late("B", [(-9.0, -4.0, "星河钱包每笔购买都要指纹验证"), (-4.0, -1.0, "再快看几条消息"), (-1.0, 0.0, "嗯")], texts, grams)
    check(not r.get("跳晚") and r["跳点前在讲这一条（秒）"] == 0.0, "10g. 跳点前是上一条和过渡句 → 不报（%s）" % r)
    r = T.judge_late("B", [(-10.0, -4.0, "首批只开放给付费订阅用户智能体能替人付款"), (-4.0, 0.0, "国内这边远帆正式开放全家桶接口")],
                     texts, grams)
    check(not r.get("跳晚") and r["跳点前在讲这一条（秒）"] == 4.0, "10h. 跳点前只有 4 秒像这一条（引子）→ 不到 5 秒，不报（%s）" % r)
    r = T.judge_late("B", [(-15.0, -6.0, "国内这边远帆正式开放全家桶接口"), (-6.0, 0.0, "星河自己说智能体购物还在早期阶段")],
                     texts, grams)
    check(not r.get("跳晚"), "10i. 这一条的话在上一条前面（中间隔着在讲别的条目的）→ 不报（%s）" % r)


NEW_1208 = ("FD_LISTEN_SAME_EVENT", "FD_LISTEN_MAIN", "FD_LISTEN_VOICE")


def listen_only(items, paras, _g=None, **env):
    """只跑 build_v3.py 里找跳点的那一截（从 PARAS 到"7. 视频"之前，和填 ITEM_TEXT 的那一截），返回 {条目: 跳几秒}。
    items：[(栏目, 事件号, 标题, 摘要)]；paras：[(章, 章开头秒, [(段开口秒, 文字)])]。env：这一次的环境变量，没给的按默认。"""
    src = open(os.path.join(HERE, "build_v3.py"), encoding="utf-8").read()

    def cut(a, b):
        return src[src.index(a):src.index(b, src.index(a))]
    web = {"sections": [{"kind": k, "items": [{"id": i, "title_zh": t, "summary_zh": s}]} for k, i, t, s in items]}
    g = {"os": os, "re": re, "sys": sys, "json": json, "subprocess": subprocess, "ROOT": ROOT, "SRC": "", "pdir": "", "HAS_POD": False,
         "WEB": web, "chapters": [{"start": c0, "title_zh": c} for c, c0, _ in paras]}
    saved = {k: os.environ.pop(k, None) for k in NEW_1208 + ("FD_LISTEN_SCORE", "FD_LISTEN_SENTENCE", "FD_LISTEN_HEADLINE", "FD_LISTEN_SHARED", "FD_LISTEN_SKIP", "FD_LISTEN_TERM")}
    os.environ.update(env)
    try:
        for a, b in (("def bigr(", "STOP = set("), ("PARAS = []\n", "# ---------------------------------------------------------------- 7. 视频"),
                     ("def _zh_text(", "STORIES, ORDER = {}, {}")):
            exec(compile(cut(a, b), "build_v3.py", "exec"), g)
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
    g["HAS_POD"] = True
    g["PARAS"][:] = [{"ch": c, "t": t, "text": x, "lead": 0.5, "how": "估算"} for c, _, ps in paras for t, x in ps]
    if _g is not None:
        _g.update(g)
    heads = [x for x in items if x[0] == "headline"]       # 热点要告诉它是网页上第几条
    return {("term" if k == "term" else i): g["listen_at"](k, t + s, heads.index((k, i, t, s)) if k == "headline" else None) for k, i, t, s in items}


def kin_main_voice():
    """13. 12-08 加：同一事件号的"今日一词"、套话得分过门槛、桥段音乐开头。"""
    print("七、同一事件号算自己人、套话不算讲它、深谈从人声听（FD_LISTEN_SAME_EVENT / MAIN / VOICE）")
    off = {k: "off" for k in NEW_1208}
    # 同一个事件号：正条 X1 讲榜单，"今日一词"讲这个词；开讲那一段主要在解释词，和正条只有两处相同
    items = [("flash", "X1", "青禾实验室测刷分，北岸两款模型最少", "25 道题里，北岸七号刷分率 3%；远山二号 41%。"),
             ("term", "X1", "今日一词：刷分", "模型找到打分办法的空子拿满分，却没把题目真做出来。"),
             ("flash", "X2", "星河钱包上线", "星河公司推出钱包，每笔购买都要指纹验证。")]
    paras = [("开场", 0.0, [(1.0, "欢迎收听。")]),
             ("快讯", 100.0, [(100.5, "先看付款。星河公司推出钱包，每笔购买都要指纹验证。"),
                              (110.5, "青禾实验室有个新榜，量的是模型找到打分办法的空子拿满分，却没把题目真做出来。"),
                              (120.5, "25 道题里，北岸七号刷分率最低，百分之三；远山二号是百分之四十一。")]),
             ("今日一词", 200.0, [(200.5, "今天的词是刷分。")]), ("结尾", 300.0, [(300.5, "今天就到这里。")])]
    on, old = listen_only(items, paras), listen_only(items, paras, **off)
    check(on["X1"] == 110.0 and old["X1"] == 120.0, "13a. 开讲那一段更像同一事件号的今日一词 → 跳开讲段 %s（应为 110.0；关掉 %s，应为 120.0）" % (on["X1"], old["X1"]))
    check(on["X2"] == old["X2"] == 100.0, "13b. 别的条目不变（%s）" % on["X2"])
    other = [items[0], ("term", "X9") + items[1][2:], items[2]]
    check(listen_only(other, paras)["X1"] == 120.0, "13c. 今日一词是别的事件号 → 照旧当别的条目，不往前走")
    far = [paras[0], ("快讯", 100.0, [paras[1][2][0], (110.5, "换个话题，有人找到打分办法的空子拿满分。"), paras[1][2][2]])] + paras[2:]
    check(listen_only(items, far)["X1"] == 120.0, "13d. 前一段只和今日一词相同、和正条自己一处都不沾（过渡句）→ 不往前走")
    out_ch = [paras[0], ("热点一", 50.0, [(50.5, "青禾实验室请北岸出了 25 道题，量刷分，也看有没有空子。"),
                                          (60.5, "它量的是模型找到打分办法的空子拿满分，却没把题目真做出来。")]),
              ("今日一词", 200.0, [(200.5, "这个词先放一放。")]), paras[3]]
    check(listen_only(items, out_ch)["term"] == 200.0, "13e0. 今日一词固定从那一章第一段听起，别的章讲得再多也不跳过去（2027-01-02 起）")
    old = {"FD_LISTEN_TERM": "off"}
    a, b = listen_only(items, out_ch, **old)["term"], listen_only(items, out_ch, **off, **old)["term"]
    check(a == b == 60.0, "13e. 今日一词落在别的章里 → 不顺着正条往前退（%s，关掉 %s，都应为 60.0）" % (a, b))

    # 套话：Y1 网页在快讯、播客在要闻讲；快讯里 Y2 那一段只有"据……援引两位知情人士"这类话和 Y1 相同
    items = [("flash", "Y1", "远帆拟推仓库巡检", "据晨报援引两位知情人士，远帆计划下月推出仓库巡检机器人。"),
             ("flash", "Y2", "青禾自研车载芯片", "据晨报援引两位知情人士，青禾计划明年量产车载芯片，交给南湖工厂代工。")]
    main_ = ("要闻", 100.0, [(100.5, "据晨报援引知情人士，远帆要推出仓库巡检机器人，下月先在两个城市试。")])
    paras = [("开场", 0.0, [(1.0, "欢迎收听。")]), main_,
             ("快讯", 200.0, [(200.5, "据晨报援引两位知情人士，青禾计划明年量产车载芯片，交给南湖工厂代工。")]),
             ("结尾", 300.0, [(300.5, "今天就到这里。")])]
    on, old = listen_only(items, paras), listen_only(items, paras, **off)
    check(on["Y1"] == 100.0 and old["Y1"] == 200.0, "13f. 本栏只有套话相同 → 跳要闻里主讲它的那一段 %s（应为 100.0；关掉 %s，应为 200.0）" % (on["Y1"], old["Y1"]))
    check(on["Y2"] == old["Y2"] == 200.0, "13g. 那一段真正讲的条目不变（%s）" % on["Y2"])
    both = paras[:2] + [("快讯", 200.0, paras[2][2] + [(210.5, "远帆计划下月推出仓库巡检机器人。")])] + paras[3:]
    a, b = listen_only(items, both)["Y1"], listen_only(items, both, **off)["Y1"]
    check(a == b, "13h. 本栏有一段确实在讲它 → 不挪到别的章（%s，关掉 %s）" % (a, b))

    # 深谈：章开头 200 秒是桥段音乐，人声 205.8 秒进来
    items = [("deep", "D1", "这一周的深谈", "三种看法。"), ("flash", "Z1", "星河钱包上线", "每笔购买都要指纹验证。")]
    paras = [("开场", 0.0, [(1.0, "欢迎收听这一周的深谈。")]), ("快讯", 100.0, [(100.5, "星河钱包上线，每笔购买都要指纹验证。")]),
             ("深谈·来龙去脉", 200.0, [(205.8, "先把时间理一遍。"), (215.0, "再往后看。")]), ("深谈·怎么看", 300.0, [(305.8, "三种看法。")])]
    on, old = listen_only(items, paras)["D1"], listen_only(items, paras, **off)["D1"]
    check(on == 205.3 and old == 200.0, "13i. 章前有桥段音乐 → 跳人声前 0.5 秒 %s（应为 205.3；关掉 %s，应为 200.0）" % (on, old))
    paras[2] = ("深谈·来龙去脉", 200.0, [(200.0, "先把时间理一遍。")])
    check(listen_only(items, paras, FD_LISTEN_VOICE="on")["D1"] == 200.0, "13j. 章前没有桥段 → 不早于章开头，不落进上一章")
    paras[2] = ("深谈·来龙去脉", 200.0, [])
    check(listen_only(items, paras, FD_LISTEN_VOICE="on")["D1"] == 200.0, "13k. 没有配音记录 → 照旧跳章开头")


def shared_skip_pause():
    """14. 2027-01-02 加：两条热点一章、碰巧几处相同不算讲到、停顿放长后的时刻。文字都是编的。"""
    print("八、两条热点同在一章、没讲到的快讯不放按钮、停顿放长以后的时刻（2027-01-02）")
    off = {"FD_LISTEN_SHARED": "off"}
    A = ("headline", "H1", "远帆科技发布新一代办公助手", "创始人在年度大会上说，下一步让数字员工进入销售、客服环节。")
    B = ("headline", "H2", "星河半导体入股两家模型公司", "星河半导体计划分别投资两家模型公司，金额不大。")
    C = ("headline", "H3", "北岸大学测出翻译模型的漏译", "三百篇病历里，十二篇漏掉了用药剂量。")
    pa = "远帆科技在年度大会上发布了新一代办公助手，创始人说，下一步是让数字员工进入销售和客服环节。"
    pb = "投资这头，星河半导体这周计划分别投资两家模型公司，金额不大。"
    pc = "北岸大学拿三百篇病历测翻译模型，有十二篇漏掉了用药剂量。"
    two = [("开场", 0.0, [(1.0, "欢迎收听。")]), ("热点一", 50.0, [(50.5, pa), (90.5, pb), (110.5, "星河半导体没有公布两家模型公司的名字。")]),
           ("热点二", 200.0, [(200.5, pc)]), ("结尾", 300.0, [(300.5, "今天就到这里。")])]
    on, old = listen_only([A, B, C], two), listen_only([A, B, C], two, **off)
    check(on == {"H1": 50.0, "H2": 90.0, "H3": 200.0}, "14a. 前两条热点同在热点一 → 第二条跳它自己那一段（%s，应为 50、90、200）" % on)
    check(old["H2"] == 50.0, "14b. 关掉 → 照旧跳热点一开头（%s，应为 50.0）" % old["H2"])
    later = [two[0], ("热点一", 50.0, [(50.5, pc)]), ("热点二", 200.0, [(200.5, pa), (240.5, pb)]), two[3]]
    on = listen_only([C, A, B], later)
    check(on == {"H3": 50.0, "H1": 200.0, "H2": 240.0}, "14c. 后两条同在热点二 → 也各跳各的（%s，应为 50、200、240）" % on)
    each = [two[0], ("热点一", 50.0, [(50.5, "先说一件办公的事。"), (60.5, pa)]), ("热点二", 200.0, [(200.5, "再看投资。"), (210.5, pb)]), two[3]]
    on, old = listen_only([A, B], each), listen_only([A, B], each, **off)
    check(on == old == {"H1": 50.0, "H2": 200.0}, "14d. 一章一条 → 照旧跳章开头，开头有引子也一样（%s）" % on)

    # 没讲到，只和别的新闻共用几个词（4–6 处相同）→ 不放按钮；讲到的照放
    items = [A, ("brief", "N1", "青禾汽车年底让机器人进厂", "据晨报，创始人说下一步多雇人。"),
             ("flash", "N2", "南湖书店开出夜读专场", "周五起每晚开到十二点，凭学生证免费入场。")]
    paras = two[:2] + [("要闻", 200.0, [(200.5, pc)]), ("快讯", 250.0, [(250.5, "南湖书店开出夜读专场，周五起每晚开到十二点，学生凭学生证免费入场。")]), two[3]]
    g = {}
    on = listen_only(items, paras, _g=g)
    top_ = g["main_talk"]("".join(items[1][2:]))[1]
    check(4 <= top_ < g["SKIP_MIN"] and on["N1"] is None, "14e. 没讲到、碰巧 %d 处相同 → 不放按钮（%s，应为 None）" % (top_, on["N1"]))
    check(on["N2"] == 250.0, "14f. 讲到的照放（%s，应为 250.0）" % on["N2"])
    check(listen_only(items, paras, FD_LISTEN_SKIP="off")["N1"] is not None, "14g. 关掉 → 照旧放按钮")
    # 14i. 01-01 试跑：没讲到的 Kimi 一条，靠套话和《神鬼寓言》那一段凑到 7 处以上，可那一段更像《神鬼寓言》那一条
    items = [("flash", "K1", "网友贴图称 Kimi K3.2 Flash 有 3350 亿参数", "依据是第三方平台的模型页截图，我们没有看到月之暗面官方确认，也没有看到回应。"),
             ("flash", "K2", "据报因训练条款，《神鬼寓言》少三种配音", "网友爆料微软想留下配音的录音，法国演员证实微软不愿意让步，我们没有看到微软的回应。")]
    paras = [("开场", 0.0, [(0.5, "早上好。")]),
             ("快讯", 200.0, [(200.5, "先看一款游戏，微软的《神鬼寓言》上线以后，少三种配音。"),
                            (220.0, "有网友爆料微软想留下配音的录音，多位法国演员证实微软不愿意让步。有网友贴图，也有第三方平台的截图，不过我们没有看到官方确认，也没有看到微软的回应。")])]
    g = {}
    on = listen_only(items, paras, g)
    m = max(g["para_scores"](items[0][2] + items[0][3], g["PARAS"][1:]))
    check(g["SKIP_MIN"] <= m < g["SKIP_SURE"] and on["K1"] is None and on["K2"] is not None,
          "14i. 凑到 %d 处、可那一段更像别的条目 → 不放按钮；讲到的照放（%s）" % (m, on))

    # 停顿分层放长、收短以后：转写时间是原录音的，要把前面各处差的秒数加上
    with tempfile.TemporaryDirectory() as d:
        ps, segs, t = ["甲乙丙丁戊己庚辛壬癸", "子丑寅卯辰巳午未申酉", "天地玄黄宇宙洪荒日月"], [], 0.0
        for p in ps:
            segs.append({"start": t, "end": t + 10.0, "text": p})
            t += 10.0
        os.makedirs(os.path.join(d, "whisper", "k"))
        json.dump({"segments": segs}, open(os.path.join(d, "whisper", "k", "k_whisper.json"), "w", encoding="utf-8"))
        g["para_times"].__globals__["TTS_CACHE"] = d        # g 是副本，要改函数真正读的那一份
        b = {"块": 1, "秒数": 31.0, "选用第几条": 1, "各条": [{"原始音频": os.path.join(d, "k.wav")}]}
        flat = [round(x[0], 2) for x in g["para_times"](b, ps)]
        b["停顿分层"] = {"放长": [{"秒": 9.5, "改前": 0.5, "改后": 1.2}, {"秒": 19.5, "改前": 0.5, "改后": 1.0}], "收短": [{"秒": 5.0, "改前": 0.3, "改后": 0.2}]}
        moved = [round(x[0], 2) for x in g["para_times"](b, ps)]
        # 接着跑换了机器：缓存不在，用配音目录里存的那一份；那一份也没有才按字数估
        g["para_times"].__globals__["TTS_CACHE"] = os.path.join(d, "没有")
        json.dump({"k": {"开口秒": 0.58, "句": [[x["start"] + 0.5, x["end"] + 0.5, x["text"]] for x in segs]}},
                  open(os.path.join(d, "逐句时间.json"), "w", encoding="utf-8"), ensure_ascii=False)
        kept = [(round(x[0], 2), x[2]) for x in g["para_times"](dict(b, _人声目录=d, 停顿分层={}), ps)]
        none = {x[2] for x in g["para_times"](dict(b, _人声目录=os.path.join(d, "没有")), ps)}
    check(flat == [0.0, 10.0, 20.0] and moved == [0.0, 10.6, 21.1], "14h. 段首跟着前面放长、收短的停顿挪（%s → %s，应为 10.6、21.1）" % (flat, moved))
    check(kept == [(0.0, "块首"), (10.0, "对齐"), (20.0, "对齐")] and none == {"估算"},
          "14i. 缓存不在 → 用配音目录里的逐句时间.json，扣掉开头静音（%s）；也没有才估（%s）" % (kept, none))


def main():
    judge_cases()                            # 不用样期、不跑转写模型，先跑
    kin_main_voice()                         # 同上
    shared_skip_pause()                      # 同上
    if not os.path.isdir(REAL):
        sys.exit("找不到 %s" % REAL)
    if not os.path.exists(os.path.join(REAL, POD)):
        print("跳过：%s 的完整样期（%s）不在。仓库的 测试版/ 只存文字；要跑这个测试，设 FD_SAMPLE_ROOT 指向完整样期所在的文件夹，"
              "或在有 本机资料/归档/mini试运行_1031-1109/ 的本机上跑" % (DAY, POD))
        sys.exit(1 if FAILS else 0)
    if not os.path.exists(CFG):              # 旧期网页配置只在私有仓库（2026-11 拆仓库）
        print("跳过：%s 不在（往期内容只在私有仓库；把私有仓库的 site/tools/v3_issues/ 拷进来再跑）" % os.path.relpath(CFG, ROOT))
        sys.exit(0)
    fallback_1104()
    g = aligned_1104()
    synthetic(g)
    issue_1106()
    print("全部通过" if not FAILS else "没通过 %d 项：%s" % (len(FAILS), "；".join(FAILS)))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
