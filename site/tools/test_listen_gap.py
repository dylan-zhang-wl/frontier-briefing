#!/usr/bin/env python3
"""“听这一段”的测试：往前找开讲段时跨过中间一段弱段（FD_LISTEN_GAP）、周末深谈从人声听（FD_LISTEN_VOICE，以上 12-26）、
播客没讲到的要闻和快讯不放按钮（FD_LISTEN_SKIP，2027-01-02）。

文字是编的；从 build_v3.py 里取出找跳点那一截单独跑，不用样期、不组装网页，公开仓库里也能跑。
app.js 那一半（首屏“听深谈”、第一层“听这一层”）取出函数用 node 跑；没有 node 就跳过并写明。
用法（在仓库根目录）：
    ~/.venvs/frontier-daily/bin/python site/tools/test_listen_gap.py
全部通过时退出码为 0。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OFF = {"FD_LISTEN_GAP": "off", "FD_LISTEN_VOICE": "off"}


def jumps(items, paras, talk=False, **env):
    """items：[(栏目, 编号, 标题, 摘要)]；paras：[(章, 章开头秒, [(段开口秒, 文字)])] → {编号: 跳几秒}。talk：对谈稿。"""
    with open(os.path.join(HERE, "build_v3.py"), encoding="utf-8") as f:
        src = f.read()

    def cut(a, b):
        return src[src.index(a):src.index(b, src.index(a))]
    web = {"sections": [{"kind": k, "items": [{"id": i, "title_zh": t, "summary_zh": s}]} for k, i, t, s in items]}
    g = {"os": os, "re": re, "sys": sys, "json": json, "subprocess": subprocess, "ROOT": ROOT, "SRC": "", "pdir": "",
         "HAS_POD": False, "WEB": web, "chapters": [{"start": c0, "title_zh": c} for c, c0, _ in paras]}
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("FD_LISTEN_")}
    os.environ.update(env)
    try:
        for a, b in (("def bigr(", "STOP = set("), ("PARAS = []\n", "# ---------------------------------------------------------------- 7. 视频"),
                     ("def _zh_text(", "STORIES, ORDER = {}, {}")):
            exec(compile(cut(a, b), "build_v3.py", "exec"), g)
    finally:
        for k in env:
            os.environ.pop(k, None)
        os.environ.update(saved)
    g["HAS_POD"] = True
    for c, _, ps in paras:
        for t, x in ps:
            g["PARAS"].append({"ch": c, "t": t, "text": x, "lead": 0.5, "how": "估算"})
            g["PARA_SRC"][id(g["PARAS"][-1])] = ({"_对谈轮": talk, "秒数": 10.0}, 0, [0.0])
    return {i: g["listen_at"](k, t + s) for k, i, t, s in items}


# X1 四段：开讲（过渡句加背景）、弱段、主讲、再讲；前面是 X0
X0 = ("brief", "X0", "星河公司推出钱包", "星河公司推出钱包，每笔购买都要指纹验证。")
X1 = ("brief", "X1", "青禾公布智能体监督办法", "高风险操作停下来等人批准，将近九成九的操作没有被打断，得手的攻击减少一半。")
X2 = ("brief", "X2", "远帆推出巡检机器人", "远帆下月推出仓库巡检机器人，先在两个城市试。")
P0 = (100.0, "先看付款。星河公司推出钱包，每笔购买都要指纹验证。")
OPEN = (110.0, "谁来盯着它们？青禾公布了一套智能体监督办法，动手之前先查一遍。")
WEAK = (125.0, "平常的事直接放行，删掉没保存的工作这一类，会先拦下来。")
MAIN = (140.0, "管得严了会不会碍事？将近九成九的操作没有被打断，得手的攻击减少一半，高风险操作才停下来等人批准。")


def ch(*ps):
    return [("开场", 0.0, [(1.0, "欢迎收听。")]), ("要闻", 100.0, list(ps)), ("结尾", 300.0, [(300.5, "今天就到这里。")])]


class Gap(unittest.TestCase):
    def test_跨过一段弱段(self):
        a, b = jumps([X0, X1, X2], ch(P0, OPEN, WEAK, MAIN)), jumps([X0, X1, X2], ch(P0, OPEN, WEAK, MAIN), **OFF)
        self.assertEqual((a["X1"], b["X1"]), (109.5, 139.5))
        self.assertEqual(a["X0"], b["X0"])

    def test_中间那一段在讲别的条目_不跨(self):
        other = (125.0, "远帆下月推出仓库巡检机器人，先在两个城市试。")
        self.assertEqual(jumps([X0, X1, X2], ch(P0, OPEN, other, MAIN))["X1"], 139.5)

    def test_连着两段弱段_不跨(self):
        self.assertEqual(jumps([X0, X1, X2], ch(P0, OPEN, WEAK, (132.0, "这话听着简单。"), MAIN))["X1"], 139.5)

    def test_再前一段讲的是别的条目_不跨(self):
        self.assertEqual(jumps([X0, X1, X2], ch(P0, WEAK, MAIN))["X1"], 139.5)

    def test_不越过章(self):
        ps = [("开场", 0.0, [OPEN]), ("要闻", 120.0, [WEAK, MAIN]), ("结尾", 300.0, [(300.5, "今天就到这里。")])]
        self.assertEqual(jumps([X0, X1, X2], ps)["X1"], 139.5)

    def test_对谈稿不跨(self):
        self.assertEqual(jumps([X0, X1, X2], ch(P0, OPEN, WEAK, MAIN), talk=True)["X1"], 139.5)


class Skip(unittest.TestCase):
    """2027-01-02 加（FD_LISTEN_SKIP）：播客整集没讲到的要闻、快讯不放按钮，原来退回本章开头，放的是别的新闻。"""
    Z = ("flash", "Z", "长风汽车召回旧款车型", "长风汽车召回两年前出厂的旧款车型，检查刹车油管。")
    Y = ("flash", "Y", "远帆推出巡检机器人", "远帆下月推出仓库巡检机器人，先在两个城市试。")
    PS = [("开场", 0.0, [(1.0, "欢迎收听。")]), ("要闻", 100.0, [P0]), ("快讯", 200.0, [(201.0, "远帆下月推出仓库巡检机器人，先在两个城市试。")]),
          ("结尾", 300.0, [(300.5, "今天就到这里。")])]

    def test_没讲到的不放按钮_讲到的照旧(self):
        a, b = jumps([X0, self.Y, self.Z], self.PS), jumps([X0, self.Y, self.Z], self.PS, FD_LISTEN_SKIP="off")
        self.assertEqual((a["Z"], b["Z"]), (None, 200.0))
        self.assertEqual((a["Y"], a["X0"]), (b["Y"], b["X0"]))
        self.assertIsNotNone(a["Y"])

    def test_在别的章里讲到的_照旧跳过去(self):
        z = ("flash", "X0", X0[2], X0[3])                       # 网页放快讯，播客在要闻里讲
        self.assertEqual(jumps([z, self.Y], self.PS)["X0"], 99.5)

    def test_今日一词和热点不受影响(self):
        ps = [("开场", 0.0, [(1.0, "欢迎收听。")]), ("热点一", 50.0, [P0]), ("今日一词", 200.0, [(201.0, "这个词今天第一次讲。")]), ("结尾", 300.0, [(300.5, "今天就到这里。")])]
        t = ("term", "term", "刹车油管", "长风汽车召回。")
        self.assertEqual(jumps([t], ps)["term"], 200.5)          # 2027-01-02 起固定从那一章第一段听起（开口前半秒），原来退回章开头 200.0


D1 = ("deep", "D1", "这一周的深谈", "三种看法。")


def deep(ps):
    return [("开场", 0.0, [(1.0, "欢迎收听。")]), ("深谈·来龙去脉", 200.0, ps), ("深谈·怎么看", 300.0, [(300.0, "三种看法。")]),
            ("结尾", 400.0, [(400.0, "今天就到这里。")])]


class Voice(unittest.TestCase):
    def test_桥段后人声前半秒(self):
        ps = deep([(205.8, "先把时间理一遍。")])
        self.assertEqual((jumps([D1, X0], ps)["D1"], jumps([D1, X0], ps, **OFF)["D1"]), (205.3, 200.0))

    def test_没有桥段或没有配音记录_章开头(self):
        self.assertEqual(jumps([D1, X0], deep([(200.0, "先把时间理一遍。")]))["D1"], 200.0)
        self.assertEqual(jumps([D1, X0], deep([]))["D1"], 200.0)

    @unittest.skipUnless(shutil.which("node"), "没有 node，app.js 那一半没测")
    def test_页面按钮跟着走(self):
        with open(os.path.join(ROOT, "site", "v3", "app.js"), encoding="utf-8") as f:
            src = f.read()
        fn = src[src.index("  function layerListen("):src.index("  function deepChartBox(")]
        fn += src[src.index("  function deepSpan("):src.index("  /* 名词解释（11-01 晚定")]
        js = """
var zw=function(s){return s||''}, deepLayers=function(){return [{key:'来龙去脉'},{key:'怎么看'}]}, ST, ISSUE={media:{podcast:{chapters:[
 {start:200,title_zh:'深谈·来龙去脉'},{start:300,title_zh:'深谈·怎么看'},{start:425,title_zh:'结尾'}]}}};
function deepStory(){return ST}
%s
console.log(JSON.stringify([205.3,200,null,320].map(function(x){ST={listen:x};var s=deepSpan(ST);return [s.at,s.mins,layerListen('来龙去脉'),layerListen('怎么看')]})));
""" % fn
        out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out[0], [205.3, 4, 205.3, 300])       # 开着：首屏和第一层从人声听；分钟数、第二层不变
        self.assertEqual(out[1], [200, 4, 200, 300])           # 关着：listen 就是章开头，和原来一样
        self.assertEqual(out[2][:3], [200, 4, 200])
        self.assertEqual(out[3][:3], [200, 4, 200])            # listen 不在第一层那一章里：不用它


if __name__ == "__main__":
    unittest.main()
