#!/usr/bin/env python3
"""网页数据图表：缺一头、缺数的图不能让整张图空白，更不能拖到验收才把整期拦下（2026-12-30 那期就是：前后对比图里谷歌那行只有
"两次预测不变"一个点，画连线时找不到起点，三种视图都报错，当天没出刊）。
两层都测：make_issue_v3 组装前把图表数据补正或去掉；site/v3/app.js 的画图函数用 node 真跑一遍。不联网、不花钱。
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


def draw(chart, lang="zh"):
    """用 node 跑 app.js 里的画图函数，返回 ECharts 的 option（函数去掉）。画不出来就抛错。"""
    src = APP.read_text(encoding="utf-8")
    body = src[src.index("  function base(o, P) {"):src.index("  function initChart(el) {")]
    stub = """
var lang = %s, SANS = '', root = {}, CITE = {order: {}};
function pal() { return new Proxy({}, {get: function () { return '#000'; }}); }
function animOK() { return false; } function esc(s) { return String(s); } function t(k) { return k; }
function pick(o, k) { return o[k + '_' + lang] != null ? o[k + '_' + lang] : o[k]; }
function fmtNum(v) { return String(v); } function hasCJK(s) { return /[\\u3400-\\u9fff]/.test(s || ''); } function srcNote() { return ''; }
""" % json.dumps(lang)
    js = stub + body + "\nprocess.stdout.write(JSON.stringify(buildOption(%s, {offsetWidth: 600})));" % json.dumps(chart)
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError((re.findall(r"\w*Error: .*", r.stderr) or [r.stderr[-300:]])[0])
    return json.loads(r.stdout)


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
