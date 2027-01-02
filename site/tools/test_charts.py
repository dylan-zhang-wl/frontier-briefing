#!/usr/bin/env python3
"""网页数据图表：缺一头、缺数的图不能让整张图空白，更不能拖到验收才把整期拦下（2026-12-30 那期就是：前后对比图里谷歌那行只有
"两次预测不变"一个点，画连线时找不到起点，三种视图都报错，当天没出刊）。
两层都测：make_issue_v3 组装前把图表数据补正或去掉；site/v3/app.js 的画图函数用 node 真跑一遍。不联网、不花钱。
2027-01-02 加 Lab：五种图都拿"缺一头、缺数、只有一个、数特别大（小、负）"的数据走一遍整理，再用 site/vendor 里的 ECharts 真画成 SVG，
数值都要在图上、坐标都在框里（那天在浏览器里画出来的毛病：阶梯图纵轴写死到 120，999 那一格飞出去；基准线缺数整张空白；
关系图节点排成一行被拉成长条、缺坐标或重名整张空白；负数画没了；手机上长名字把横条挤出去）。
用法：python site/tools/test_charts.py"""
import copy
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import make_issue_v3 as M  # noqa: E402

APP = HERE.parent / "v3" / "app.js"


def pt(role, v, v_en=None, **k):
    return dict({"role": role, "label_zh": "九月", "label_en": "Sep", "v": v}, **({} if v_en is None else {"v_en": v_en}), **k)


def row(*points, **k):
    return dict({"label_zh": "甲", "label_en": "A", "unit_zh": "万颗", "unit_en": "m", "max": 1000, "points": list(points)}, **k)


# 12-30 那张图的样子：一行有前有后，一行只有一个"不变"的数
DEC30 = {"type": "dumbbell", "title_zh": "出货预期", "title_en": "Forecast",
         "rows": [row(pt("from", 910, 9.1), pt("to", 860, 8.6)), row(pt("mark", 801, 8.01))]}


def draw(chart, lang="zh", width=600, height=330, svg=False):
    """用 node 跑 app.js 里的画图函数，返回 ECharts 的 option（函数去掉）。画不出来就抛错。
    svg=True：再用 ECharts 真画出来，返回 (option, 图上的字, 形状个数, 出框的字)。字的位置只按锚点算，字宽浏览器里才准。"""
    src = APP.read_text(encoding="utf-8")
    body = src[src.index("  function base(o, P) {"):src.index("  function initChart(el) {")]
    stub = """
var lang = %s, SANS = '', root = {}, CITE = {order: {}};
function pal() { return new Proxy({}, {get: function () { return '#000'; }}); }
function animOK() { return false; } function esc(s) { return String(s); } function t(k) { return k; }
function pick(o, k) { return o[k + '_' + lang] != null ? o[k + '_' + lang] : o[k]; }
%s
function hasCJK(s) { return /[\\u3400-\\u9fff]/.test(s || ''); } function srcNote() { return ''; }
""" % (json.dumps(lang), re.search(r"  var fmtNum = .*", src).group(0))
    js = stub + body + "\nvar W = %d, H = %d, o = buildOption(%s, {offsetWidth: W, offsetHeight: H}), x = null;\n" % (width, height, json.dumps(chart))
    if svg:
        js += """process.on('uncaughtException', function (e) { console.error(String(e.stack).split('\\n').slice(0, 3).join('\\n').slice(0, 400)); process.exit(1); });
var E = require(%s), c = E.init(null, null, {renderer: 'svg', ssr: true, width: W, height: H}); c.setOption(o);
var s = c.renderToSVGString(), T = [], off = [];
if (/NaN|Infinity/.test(s)) throw new Error('Error: 坐标里有 NaN');
s.replace(/<text([^>]*)>([^<]*)<\\/text>/g, function (m, a, t) {
  var M = /transform="[a-z]+\\(([^)]*)\\)/.exec(a), v = M ? M[1].split(/[ ,]+/).map(Number) : [0, 0], q = v.length > 2 ? v.slice(-2) : v;
  var x = q[0] + Number((/ x="([^"]*)"/.exec(a) || [0, 0])[1]), y = q[1] + Number((/ y="([^"]*)"/.exec(a) || [0, 0])[1]);
  T.push(t); if (x < -1 || x > W + 1 || y < -1 || y > H + 1) off.push(t);
});
x = [T, (s.match(/<path/g) || []).length, off];
""" % json.dumps(str(HERE.parent / "vendor" / "echarts.min.js"))
    js += "process.stdout.write(JSON.stringify([o, x]), function () { process.exit(0); });"
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError((re.findall(r"(?m)^\w*Error: .*", r.stderr) or [r.stderr[-300:]])[0])
    o, x = json.loads(r.stdout)
    return (o, *x) if svg else o


@unittest.skipUnless(shutil.which("node"), "没有 node")
class Draw(unittest.TestCase):
    def test_row_with_a_single_point(self):
        for lang, want in (("zh", [910, 860, 801]), ("en", [9.1, 8.6, 8.01])):
            o = draw(DEC30, lang)
            self.assertEqual([d["value"][0] for s in o["series"] if s["type"] == "scatter" for d in s["data"]], want)
            self.assertEqual([s["xAxisIndex"] for s in o["series"] if s["type"] == "line"], [0])       # 只有有前有后的那行画连线

    def test_other_charts_still_draw(self):
        item = {"label_zh": "甲", "label_en": "A", "v": 5}
        for c in ({"type": "bars", "unit": "%", "items": [item, dict(item, v=3)]},
                  {"type": "steps", "unit_zh": "美元", "unit_en": "$", "items": [item, dict(item, v=3)]},
                  {"type": "graph", "nodes": [{"id": "a", "zh": "甲", "en": "A", "x": 1, "y": 1, "kind": "core"}], "links": []}):
            for lang in ("zh", "en"):
                self.assertTrue(draw(c, lang)["series"], c["type"])


class Tidy(unittest.TestCase):
    def tidy(self, c):
        c = copy.deepcopy(c)
        n = len(M.WARN)
        why = M.tidy_chart(c, "图表 x")
        return c, why, M.WARN[n:]

    def test_bars_with_chinese_unit_only(self):
        """2027-01-02：横条图只写中文单位，提醒补英文单位，图照画；补了、本来就不是汉字的不提醒。"""
        two = [{"label_zh": "甲", "label_en": "A", "v": 2}, {"label_zh": "乙", "label_en": "B", "v": 11}]
        for unit, hit in (({"unit": "分钟"}, 1), ({"unit_zh": "分钟", "unit_en": " min"}, 0), ({"unit": "%"}, 0)):
            c, why, warns = self.tidy(dict({"type": "bars", "items": two}, **unit))
            self.assertEqual((why, sum("英文页会露出中文" in w for w in warns)), (None, hit), unit)
        if shutil.which("node"):
            o = json.dumps(draw(dict({"type": "bars", "items": two}, unit_zh="分钟", unit_en=" min"), "en"), ensure_ascii=False)
            self.assertNotIn("分钟", o)

    def test_good_charts_untouched(self):
        c, why, warns = self.tidy(DEC30)
        self.assertEqual((c, why, warns), (DEC30, None, []))

    def test_half_a_pair_becomes_a_mark(self):
        for role in ("from", "to"):
            c, why, warns = self.tidy({"type": "dumbbell", "rows": [row(pt(role, 801, 8.01))]})
            self.assertEqual((why, c["rows"][0]["points"][0]["role"], len(warns)), (None, "mark", 1))
        c, _, _ = self.tidy({"type": "dumbbell", "rows": [row(pt("from", 1, 1), pt("from", 2, 2), pt("to", 3, 3), pt("别的", 4, 4))]})
        self.assertEqual([p["role"] for p in c["rows"][0]["points"]], ["from", "mark", "to", "mark"])

    def test_broken_rows_dropped(self):
        c, why, _ = self.tidy({"type": "dumbbell", "rows": [row(), row(pt("from", None), pt("to", "八")), row(pt("mark", 5, 5))]})
        self.assertEqual((why, len(c["rows"])), (None, 1))
        for bad in ({"type": "dumbbell", "rows": [row()]}, {"type": "dumbbell"}, {"type": "bars", "items": []},
                    {"type": "steps", "items": [{"label_zh": "甲", "v": None}]}):
            self.assertTrue(self.tidy(bad)[1], bad)

    def test_axis_and_english_numbers(self):
        for mx in (None, 0, "一千", 100):
            c, _, _ = self.tidy({"type": "dumbbell", "rows": [row(pt("from", 910, 9.1), pt("to", 860, 8.6), max=mx)]})
            self.assertGreater(c["rows"][0]["max"], 910)
        c, why, _ = self.tidy({"type": "dumbbell", "rows": [row(pt("from", 9), pt("to", 8), unit_zh="%", unit_en="%")]})
        self.assertEqual((why, [p["v_en"] for p in c["rows"][0]["points"]]), (None, [9, 8]))         # 单位一样：英文用同一个数
        c = {"type": "dumbbell", "rows": [row(pt("from", 910), pt("to", 860))]}                       # 单位不同又没写：不能猜
        self.assertIn("英文", M.tidy_chart(c, "图表 x", probs := []) or "" .join(probs))

    @unittest.skipUnless(shutil.which("node"), "没有 node")
    def test_whatever_passes_can_be_drawn(self):
        for rows in ([row(pt("from", 801, 8.01))], [row(pt("to", 5, 5), max=None)], [row(), row(pt("mark", 5, 5), pt("mark", 6, 6))]):
            c, why, _ = self.tidy({"type": "dumbbell", "title_zh": "", "rows": rows})
            self.assertIsNone(why)
            for lang in ("zh", "en"):
                draw(c, lang)


def it(label, v=None, **k):
    return dict({"label_zh": label, "label_en": label, "v": v}, **k)


def steps(*items, **k):
    return dict({"type": "steps", "unit_zh": "美元", "unit_en": "$", "items": list(items)}, **k)


def node(i, x=None, y=None, **k):
    return dict({"id": i, "zh": "节点" + i, "en": "Node " + i, "x": x, "y": y, "kind": "feat"}, **k)


def graph(nodes, *links):
    return {"type": "graph", "nodes": nodes, "links": [{"s": a, "t": b, "zh": "供货", "en": "supplies"} for a, b in links]}


@unittest.skipUnless(shutil.which("node"), "没有 node")
class Lab(unittest.TestCase):
    """坏数据先整理、再真画：中英文 × 电脑（560 宽）和手机（300 宽）。"""

    def paint(self, chart, want_zh, want_en=None, heights=(330, 300)):
        c = copy.deepcopy(chart)
        self.assertIsNone(M.tidy_chart(c, "图表 x"))
        out = []
        for lang, want in (("zh", want_zh), ("en", want_en or want_zh)):
            for w, h in zip((560, 300), heights):
                o, texts, shapes, off = draw(c, lang, w, h, svg=True)
                flat = "".join(texts)
                for t in want:
                    self.assertIn(t, flat, (lang, w, texts))
                self.assertEqual(off, [], (lang, w))
                out.append(o)
        return out

    def test_steps_axis_follows_data(self):
        """12-23 真的登过这张：999 美元，纵轴写死 120，后两格飞出图外。"""
        pct = [it("甲", 9.99), it("乙", 19.99), it("丙", 199), it("丁", 999)]
        for o in self.paint(steps(*pct), ["9.99", "19.99", "199", "999"], heights=(190, 190)):
            self.assertGreaterEqual(o["yAxis"]["max"], 999)
        for top, hi, step in ((100, 120, 40), (60, 75, 25), (32.63, 45, 15), (220000000, 300000000, 100000000), (0.0125, 0.015, 0.005), (0, None, None)):
            o = draw(steps(it("甲", top / 4), it("乙", top)))
            if hi:
                self.assertAlmostEqual(o["yAxis"]["max"], hi)
                self.assertAlmostEqual(o["yAxis"]["interval"], step)
            self.assertGreater(o["yAxis"]["max"], top)

    def test_steps_base_line(self):
        for o in self.paint(steps(it("甲", 20), it("乙", 60), base=it("去年", 300)), ["去年", "60"], heights=(190, 190)):
            self.assertGreater(o["yAxis"]["max"], 300)                       # 基准线也要装得下
        c = steps(it("甲", 20), it("乙", 60), base={"label_zh": "去年", "label_en": "Last year"})
        draw(c, svg=True)                                                    # 往期数据不过整理，网页自己也要挡得住
        for o in self.paint(c, ["20", "60"], heights=(190, 190)):
            self.assertNotIn("markLine", o["series"][0])

    def test_steps_units_in_english(self):
        self.assertIn("-$20", draw(steps(it("甲", -20), it("乙", 60)), "en", svg=True)[1])
        for unit, want in (("$", "$20"), ("$B", "$20bn"), ("%", "20%"), ("tokens", "20 tokens"), (None, "$20")):
            _, texts, _, _ = draw(steps(it("甲", 20), it("乙", 60), unit_en=unit), "en", svg=True)
            self.assertIn(want, texts, unit)
        _, texts, _, _ = draw(steps(it("甲", 200, v_en=20), it("乙", 600, v_en=60), unit_zh="亿美元", unit_en="$B"), "en", svg=True)
        self.assertIn("$20bn", texts)

    def test_currency_sign_goes_first_in_english(self):
        """11-11、11-13、11-29、12-20 的英文图写成 3$tn、230.9$M、26.54$：货币符号要在数字前面，前后对比、横条和阶梯一样。"""
        for unit, want in (("$tn", "$26.54tn"), ("$M", "$26.54M"), ("$", "$26.54"), ("$B", "$26.54bn"), ("£", "£26.54"), ("%", "26.54%"), ("GB", "26.54GB")):
            d = {"type": "dumbbell", "rows": [row(pt("from", 3, 3), pt("to", 26.54, 26.54), unit_zh="万亿美元", unit_en=unit, max=30)]}
            b = {"type": "bars", "unit_zh": "万亿美元", "unit_en": unit, "items": [it("甲", 26.54), it("乙", 3)]}
            for c in (d, b):
                texts = draw(c, "en", svg=True)[1]
                self.assertIn(want, texts, (c["type"], unit))
        b = {"type": "bars", "unit_zh": "亿美元", "pre_en": "$", "unit_en": "B", "items": [it("甲", 420, v_en=42), it("乙", -30, v_en=-3)]}
        self.assertIn("$42B", draw(b, "en", svg=True)[1])                    # 另写 pre_en 的照旧
        self.assertIn("-$3tn", draw({"type": "bars", "unit_zh": "万亿美元", "unit_en": "$tn", "items": [it("甲", -3), it("乙", 4)]}, "en", svg=True)[1])
        self.assertTrue(any("3 万亿美元" in x for x in draw(d, "zh", svg=True)[1]))

    def test_single_and_missing(self):
        self.paint(steps(it("甲", 20)), ["20"], heights=(190, 190))
        self.paint(steps(it("甲", 20), it("乙"), it("丙", 60)), ["20", "60"], heights=(190, 190))
        self.paint({"type": "bars", "unit": "%", "items": [it("甲", 65), it("乙"), "不是一格"]}, ["65%"], heights=(200, 200))
        self.paint({"type": "dumbbell", "rows": [row(pt("mark", 5, 5), unit_zh="%", unit_en="%")]}, ["5"], heights=(270, 270))

    def test_negative_numbers_are_drawn(self):
        for vs in ((-12, 30), (-12, -3)):
            for o in self.paint({"type": "bars", "unit": "%", "items": [it("甲", vs[0]), it("乙", vs[1])]}, ["%s%%" % v for v in vs], heights=(200, 200)):
                self.assertLess(o["xAxis"]["min"], min(vs))
                self.assertGreaterEqual(o["xAxis"]["max"], max(vs))
        for o in self.paint(steps(it("甲", -20), it("乙", 60)), ["20", "60"], heights=(190, 190)):
            self.assertLess(o["yAxis"]["min"], -20)
        for o in self.paint({"type": "dumbbell", "rows": [row(pt("from", -12, -1.2), pt("to", 8, 0.8), max=10)]}, ["-12", "8"], ["-1.2", "0.8"], heights=(270, 270)):
            self.assertLess(o["xAxis"][0]["min"], -1.2)

    def test_small_numbers_are_not_rounded_away(self):
        self.paint({"type": "bars", "unit": "%", "items": [it("甲", 0.003), it("乙", 0.0125)]}, ["0.003%", "0.0125%"], heights=(200, 200))
        self.paint({"type": "dumbbell", "rows": [row(pt("from", 2.147, 2.147), pt("to", 2.309, 2.309), max=3)]}, ["2.147", "2.309"], heights=(270, 270))

    def test_dumbbell_axis(self):
        c, warns = {"type": "dumbbell", "rows": [row(pt("from", 3, 3), pt("to", 5, 5), max=100000)]}, len(M.WARN)
        M.tidy_chart(c, "图表 x")
        self.assertLess(c["rows"][0]["max"], 10)                             # 轴写得大得离谱，两个点都挤在零上
        self.assertEqual(len(M.WARN), warns + 1)
        c = {"type": "dumbbell", "rows": [row(pt("from", 3, 3), pt("to", 5, 5), max=100)]}
        M.tidy_chart(c, "图表 x")
        self.assertEqual(c["rows"][0]["max"], 100)                           # 百分制这种是有意的，不动
        o = draw({"type": "dumbbell", "rows": [row(pt("from", 0, 0), pt("to", 420, 42), max=500)]}, "en")
        self.assertAlmostEqual(o["xAxis"][0]["max"], 50)                     # 第一个点是 0 时，英文口径的轴也要跟着换
        draw({"type": "dumbbell", "rows": [dict(row(pt("from", 3), pt("to", 5)), max=None), row()]}, svg=True)

    def test_crowded_points_get_their_own_place(self):
        """一行里三个点挨着：三个标签不能都挤在上面。"""
        pts = [pt("from", 910, 91), pt("to", 860, 86), pt("mark", 900, 90)]
        for o in self.paint({"type": "dumbbell", "rows": [row(*pts, max=1200)]}, ["910", "860", "900"], ["91", "86", "90"], heights=(270, 270)):
            labs = [(d["label"]["position"], d["label"]["distance"]) for d in o["series"][-1]["data"]]
            self.assertEqual(labs, [("top", 7), ("bottom", 7), ("top", 39)])
        o = draw({"type": "dumbbell", "rows": [row(pt("mark", 900), pt("mark", 910), max=1200)]})
        self.assertEqual([d["label"]["position"] for d in o["series"][-1]["data"]], ["top", "bottom"])
        self.assertEqual([d["label"]["position"] for d in draw(DEC30)["series"][1]["data"]], ["top", "bottom"])      # 平常的图不变

    def test_three_rows_fit_in_the_box(self):
        """11-03、12-21 登过三行的前后对比，框高写死 270，第三行整行被切掉。"""
        src = APP.read_text(encoding="utf-8")
        fn = src[src.index("  function chartH(c) {"):src.index("  function chartPanel(st) {")]
        r = subprocess.run(["node", "-e", "var window = {innerWidth: 1280};" + fn + "console.log([1, 2, 3, 4].map(function (n) { return chartH({type: 'dumbbell', rows: Array(n).fill(0)}); }).join());"],
                           capture_output=True, text=True, timeout=30)
        hs = [int(x) for x in r.stdout.split(",")]
        self.assertEqual(hs[:2], [270, 270])                                 # 一两行和原来一样
        for n, h in zip((3, 4), hs[2:]):
            self.paint({"type": "dumbbell", "rows": [row(pt("from", 20, 20), pt("to", 30 + i, 30 + i), max=100) for i in range(n)]}, [str(30 + n - 1)], heights=(h, h))

    def test_long_values_stay_inside(self):
        """11-30 登过"4 元/百万 Token"：最长那条右边的字出框 11 像素。"""
        c = {"type": "bars", "unit_zh": "元/百万 Token", "items": [it("甲", 4), it("乙", 1)]}
        self.assertGreater(draw(c, "zh", 300, 200)["grid"]["right"], 64)
        self.assertEqual(draw({"type": "bars", "unit": "%", "items": [it("甲", 4)]}, "zh", 300, 200)["grid"]["right"], 64)

    def test_long_names_leave_room_for_bars(self):
        name = "Design target of standards such as ML-KEM and ML-DSA"            # 12-06 那期的真名字，手机上 343 像素宽
        zh = "一个名字特别长特别长的开源模型最新预览版（高算力档）"
        c = {"type": "bars", "unit": "%", "items": [dict(it("甲", 65), label_zh=zh, label_en=name), it("乙", 30)]}
        o = draw(c, "en", 300, 200)
        lab = o["yAxis"]["data"][1]
        self.assertIn("\n", lab)
        self.assertEqual(lab.replace("\n", " "), name)                       # 只在词之间断，一个词都不丢
        self.assertEqual(draw(c, "zh", 300, 200)["yAxis"]["data"][1].replace("\n", ""), zh)
        self.assertEqual(draw(c, "en", 900, 200)["yAxis"]["data"][1], name)   # 放得下就和原来一样
        o = draw({"type": "dumbbell", "rows": [row(pt("mark", 5, 5), label_zh="AgentReplay 不当行为发生率")]}, "zh", 560, 270)
        self.assertGreater(len(o["yAxis"][0]["data"][0].split("\n")[-1]), 1)   # 不留一个字单独一行（12-20 那张）
        for line in draw(c, "zh", 300, 200)["yAxis"]["data"][1].split("\n"):
            self.assertNotRegex(line, r"^[）。，、]|（$")

    def test_graph_degenerate_layouts(self):
        ab = [("a", "b"), ("b", "c")]
        row3 = [node("a", 10, 50, kind="core"), node("b", 50, 50), node("c", 90, 50)]
        col3 = [dict(n, x=n["y"], y=n["x"]) for n in row3]
        none = [node("a", kind="core"), node("b"), node("c")]
        far = [node("a", 50, 50, kind="core"), node("b", 5000, 20), node("c", 10, 90)]
        same = [node(i, 50, 50) for i in "abc"]
        for ns in (row3, col3, none, far, same, [node("a", 50, 50), node("b"), node("c", 90, 85)]):
            self.paint(graph(ns, *ab), ["节点a", "节点b", "节点c"], ["Node a", "Node b", "Node c"])
            for o in (draw(graph(ns, *ab)), draw(graph(ns, *ab), width=300, height=300)):
                xs, ys = zip(*((d["x"], d["y"]) for d in o["series"][0]["data"]))
                self.assertGreater(max(xs) - min(xs), 20)
                self.assertGreater(max(ys) - min(ys), 20)
                pts = {(round(d["x"]), round(d["y"])) for d in o["series"][0]["data"] if d.get("lbl")}
                self.assertEqual(len(pts), 3)
        self.paint(graph([node("a", 50, 50)]), ["节点a"], ["Node a"])

    def test_graph_bad_nodes(self):
        c = graph([node("a", 50, 50), node("a", 80, 20), node("b", 10, 20, kind="别的"), {"id": "c", "x": 90, "y": 90}, {"zh": "没有编号"}, "不是节点"], ("a", "b"))
        draw(dict(c, nodes=c["nodes"][:4]), svg=True)
        self.paint(c, ["节点a", "节点b", "c"], ["Node a", "Node b", "c"])
        M.tidy_chart(c, "图表 x")
        self.assertEqual([(n["id"], n["kind"]) for n in c["nodes"]], [("a", "feat"), ("b", "feat"), ("c", "feat")])
        self.assertTrue(M.tidy_chart(graph([]), "图表 x"))

    def test_timeline_cells(self):
        ok = {"when_zh": "现在", "when_en": "Now", "text_zh": "承认", "text_en": "Admits"}
        c = {"type": "timeline", "items": [ok, dict(ok, when_zh="", when_en=""), dict(ok, text_zh="", text_en=""), dict(ok, text_en=""), None]}
        self.assertIsNone(M.tidy_chart(c, "图表 x"))
        self.assertEqual(len(c["items"]), 2)                                 # 没写时间、没写事的去掉；只缺英文的留着（页面显示中文）
        self.assertTrue(M.tidy_chart({"type": "timeline", "items": [ok]}, "图表 x"))

    def test_bars_english_number_missing(self):
        """写了英文单位、中文按万或亿记，却没写英文的数：英文页会把 420 亿写成 420，要写稿补。"""
        items = [it("甲", 420), it("乙", 300)]
        for unit_zh, unit_en, want in (("亿美元", "B", True), ("万块", "", True), ("块", "", False), ("%", "%", False), ("亿美元", None, False)):
            probs = []
            c = {"type": "bars", "unit_zh": unit_zh, "items": copy.deepcopy(items)}
            if unit_en is not None:
                c["unit_en"] = unit_en
            self.assertIsNone(M.tidy_chart(c, "图表 x", probs))
            self.assertEqual(bool(probs), want, (unit_zh, unit_en, probs))


@unittest.skipUnless(shutil.which("node"), "没有 node")
class V2(unittest.TestCase):
    """第二版视频播放器的前后对比（dumbbell、split）：少一头时只画有数的那一头，不画连线、箭头和差值。
    新的日子不再出第二版视频（make_issue_v3 的 VIDEO_SCRIPT 恒为空），只有用旧格式的往期会走到这里。"""

    def build(self, tpl, beat):
        src = (HERE.parent / "v3" / "video2.js").read_text(encoding="utf-8")
        cut = lambda a, b: src[src.index(a):src.index(b, src.index(a))]
        js = """var ICON = {}, out = [];
function N() { return {style: {}, firstChild: {}, html: '', kids: [], appendChild: function (x) { this.kids.push(x); return x; }, set innerHTML(v) { this.html = v; }, get innerHTML() { return this.html; },
  querySelector: function () { return N(); }, querySelectorAll: function () { return []; }}; }
function el(t, c, h) { var n = N(); n.cls = c; n.html = h || ''; return n; }
function esc(s) { return String(s); } function head() { return N(); } function srcLine() {}
var TPL = {kinetic: function () { return {node: N(), kinetic: true}; }};
%s
%s
%s
%s
var r = TPL[%s](%s, 'zh', {}), A = {}, bad = [];
['in', 'set', 'go', 'count'].forEach(function (k) { A[k] = function () { Array.prototype.forEach.call(arguments, function (x) { if (x !== x || /NaN|undefined/.test(JSON.stringify(x) || '')) bad.push(k); }); }; });
if (r.anim) r.anim(A);
var all = function (n) { return (n.html || '') + n.kids.map(all).join(''); };
process.stdout.write(JSON.stringify({html: all(r.node), kinetic: !!r.kinetic, bad: bad}));""" % (
            cut("  var clamp = ", "\n"), cut("  var txt = function", "  function fmtNum"),
            cut("  TPL.dumbbell = ", "  /* 4 "), cut("  TPL.split = ", "  /* 6 "), json.dumps(tpl), json.dumps(beat))
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        return json.loads(r.stdout)

    def test_half_a_pair(self):
        a, b = {"v": 9, "text_zh": "9", "label_zh": "之前", "t": 1}, {"v": 5, "text_zh": "5", "label_zh": "之后", "t": 2}
        for tpl, line in (("dumbbell", "db-seg"), ("split", "sp-mid")):
            full = self.build(tpl, {"start": 0, "frm": a, "to": b, "delta": {"zh": "少了 4", "t": 3}})
            self.assertIn(line, full["html"])
            self.assertEqual(full["bad"], [])
            for k, v, gone in (("frm", a, "之后"), ("to", b, "之前")):
                x = self.build(tpl, {"start": 0, k: v, "delta": {"zh": "少了 4", "t": 3}})
                self.assertEqual((x["kinetic"], x["bad"]), (False, []), (tpl, k))
                self.assertIn(v["label_zh"], x["html"])
                for t in (line, gone, "少了 4", "NaN", "undefined"):
                    self.assertNotIn(t, x["html"], (tpl, k))
            self.assertTrue(self.build(tpl, {"start": 0, "label_zh": "甲"})["kinetic"])
        self.assertNotIn("之前", self.build("dumbbell", {"start": 0, "frm": dict(a, v=None), "to": b})["html"])      # 有这一头、没有数，也算缺


@unittest.skipUnless(shutil.which("node"), "没有 node")
class GlueCites(unittest.TestCase):
    """01-02：引用小标和前面那一小段粘住不换行（app.js 的 glueCites）。"Hardware）[9]"隔着右括号没粘住，窄卡片里小标单独掉行，第 16 步不过。"""

    def test_what_is_glued(self):
        src = APP.read_text(encoding="utf-8")
        line = re.search(r"var m = (/.*/)\.exec\(prev\.data\);", src[src.index("function glueCites()"):]).group(1)
        want = {"出自 Tom’s Hardware）": "Hardware）", "机器人 CloudRobo-WM1.2": "WM1.2", "一共 41 个": "个", "他说“可以”。": "以”。", "接近 30%": "30%", "末尾有空格 ": None}
        js = "const r=%s;console.log(JSON.stringify(%s.map(x=>(r.exec(x)||[null])[0])))" % (line, json.dumps(list(want), ensure_ascii=False))
        got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(dict(zip(want, got)), want)


if __name__ == "__main__":
    unittest.main()
