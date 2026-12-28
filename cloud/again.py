#!/usr/bin/env python3
"""第 10–17 步没做成时，要不要当场再来一次、从哪一步来（2026-12-28 加；流程里"第 10–17 步再来一次"用）。

为什么要它：以前制作那一段半路停了，只发一封"没出刊"的邮件，要等人回来手动接着跑。用小米当主声音以后还多一件事：小米录得久，
它没配成的时候，谷歌一小时的通行证多半已经过期，同一步里的接应也会跟着不成，要换一张新的再来。
只看 logs/fd_state.json，不调模型、不联网。规则：
  · 第 4–9 步没做完：不来（没有稿子，重来没用）。
  · 播客没配成：从第 11 步重来；这一期小米是主声音、又有谷歌通行证，就改让谷歌配（FD_MIMO_MAIN=关），否则照旧再试一次。
  · 播客好的、视频旁白没配成：也从第 11 步重来（播客用缓存里录好的）。
  · 第 10–15 步有哪一步没做成：从那一步重来。
  · 只有验收没过：不来（同样的东西再验一遍还是不过，要人看）。
  · 离这台机器的六小时上限太近：不来。
只来一次，不会一直重试。--writing 给写稿那一步用：第 4–9 步没走完，就另开一个会话接着做一次。输出给 GITHUB_OUTPUT：need、step、google。
用法：python cloud/again.py 测试版/<日期> --started <job 开始的秒数> [--google]"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "release"))
import gate  # noqa: E402

KEYS = [k for k, _ in gate.STEPS]
FINE = (gate.DONE, gate.SKIPPED)
JOB_S = 345 * 60                             # job 上限 360 分钟，留 15 分钟打包上传
NEED_S = {"voice": 140 * 60, "google": 90 * 60, "other": 80 * 60}   # 从配音重来：小米最多录 90 分钟、谷歌约 20 分钟，再加视频和审片；别的步骤


def decide(state, started, google=False, now=None):
    """→ {"need", "step", "google", "why"}。"""
    no = lambda why: {"need": False, "step": "", "google": False, "why": why}      # noqa: E731
    st = (state or {}).get("步骤") or {}
    how = lambda k: (st.get(k) or {}).get("状态")                                   # noqa: E731
    if not written(state):
        return no("第 4–9 步没做完，重来没用")
    ex = (st.get("voice") or {}).get("附加") or {}
    if ex.get("播客") == "没配成":
        step, use = "voice", bool(google and (ex.get("决定") or {}).get("小米主声音"))
    elif ex.get("视频旁白") == "没配成":               # 播客是好的，录好的几段在这台机器的缓存里，重来不用再录
        step, use = "voice", False
    else:
        step, use = next((k for k in KEYS[9:15] if how(k) not in FINE), ""), False
    if not step:
        return no("第 10–15 步都做成了")
    left = started + JOB_S - (now or time.time())
    if left < NEED_S.get("google" if use else step, NEED_S["other"]):
        return no("离六小时上限只剩 %d 分钟，来不及" % max(0, left // 60))
    return {"need": True, "step": step, "google": use, "why": "第 %d 步（%s）没做成" % (KEYS.index(step) + 1, dict(gate.STEPS)[step])}


def written(state):
    """第 4–9 步都做完了没有（写稿那一步用：没走完就另开一个会话接着做一次）。"""
    st = (state or {}).get("步骤") or {}
    return all((st.get(k) or {}).get("状态") in FINE for k in KEYS[3:9])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("issue")
    ap.add_argument("--started", type=float, default=0.0)
    ap.add_argument("--writing", action="store_true", help="只看第 4–9 步走完没有：走完了退出码 0，没走完 1")
    ap.add_argument("--google", action="store_true", help="这次运行有谷歌配音身份")
    a = ap.parse_args()
    state = gate.read_json(Path(a.issue) / "logs" / "fd_state.json")
    if a.writing:
        sys.exit(0 if written(state) else 1)
    d = decide(state, a.started, a.google)
    print("再来一次：%s（%s）%s" % ("要" if d["need"] else "不用", d["why"], "，改由谷歌配音" if d["google"] else ""), file=sys.stderr)
    print("need=%s\nstep=%s\ngoogle=%s" % (str(d["need"]).lower(), KEYS.index(d["step"]) + 1 if d["step"] else "", str(d["google"]).lower()))


if __name__ == "__main__":
    main()
