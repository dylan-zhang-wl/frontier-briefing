#!/usr/bin/env python3
"""网页数字卡：长的值要能缩小、换行，不许压到旁边的卡；短的值和原来一样一行 20 像素（2027-01-02 加）。
2027-01-01 要闻第一条的"2024 年 6 月至 2026 年 12 月"宽 245 像素、框只有 152，压住了旁边的"不到 10%"。
两层都测：app.js 的 figText 用 node 跑（在哪里可以断行、估多宽）；有 Chrome 时用真的 style.css 画出来，
由验收那个 check_cards.js 量。也证明 check_cards.js 抓得到老毛病。不联网、不花钱。
用法：python site/tools/test_cards.py"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
V3 = HERE.parent / "v3"
PW = os.environ.get("PW") or str(Path.home() / ".npm/_npx/9833c18b2d85bc59/node_modules/playwright")
CHROME = Path("/Applications/Google Chrome.app").exists() or os.environ.get("FD_CHROME_ARGS") is not None
SHORT = {"zh": ["90%", "不到 10%", "1.5 万亿", "3,000 万", "约 40 亿", "2.1 万亿", "12 天", "$500 亿"], "en": ["90%", "under 10%", "$1.5tn", "30 million", "12 days", "No. 1"]}
LONG = {"zh": ["2024 年 6 月至 2026 年 12 月", "1.26 万亿至 1.4 万亿美元", "约 130 万亿个词元", "400 万至 500 万美元", "2027 年 7 月 19 日", "1,234,567,890,123 美元",
               "从每月二十美元涨到一百美元"],
        "en": ["June 2024 – December 2026", "$1.26 trillion to $1.4 trillion", "RMB 4 per million tokens", "approximately 130 trillion tokens", "July 19, 2027"]}


def grid(vals, lang):
    """用 node 跑 app.js 的 numbersGrid。"""
    src = (V3 / "app.js").read_text(encoding="utf-8")
    body = src[src.index("  function figText("):src.index("  function srcLine(")]
    stub = "var lang = %s; function esc(s) { return String(s); } function citeTag() { return ''; } function pick(o, k) { return o[k + '_' + lang]; }" % json.dumps(lang)
    nums = [{"value": v, "value_en": v, "label_zh": "说明文字", "label_en": "Label"} for v in vals]
    r = subprocess.run(["node", "-e", stub + body + "\nprocess.stdout.write(numbersGrid(%s));" % json.dumps(nums)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr[-400:]
    return r.stdout


@unittest.skipUnless(shutil.which("node"), "没有 node")
class Breaks(unittest.TestCase):
    def cut(self, v, lang="zh"):
        html = re.search(r"<b[^>]*>(.*?)</b>", grid([v], lang)).group(1)
        self.assertEqual(re.sub(r"\s", " ", html.replace("\u200b", "")), v)      # 只动空格的种类、加看不见的换行点，字一个不改
        return re.split(r"[ \u200b]", html)

    def test_where_it_may_break(self):
        N = "\u00a0"
        self.assertEqual(self.cut("2024 年 6 月至 2026 年 12 月"), ["2024 年".replace(" ", N), "6 月至".replace(" ", N), "2026 年".replace(" ", N), "12 月".replace(" ", N)])
        self.assertEqual(self.cut("1.26 万亿至 1.4 万亿美元"), ["1.26 万亿至".replace(" ", N), "1.4 万亿美元".replace(" ", N)])
        self.assertEqual(self.cut("约 130 万亿个词元"), ["约 130 万亿个".replace(" ", N), "词元"])
        self.assertEqual(self.cut("不到 10%"), ["不到 10%".replace(" ", N)])
        self.assertEqual(self.cut("June 2024 – December 2026", "en"), ["June 2024".replace(" ", N), "–", "December 2026".replace(" ", N)])
        self.assertEqual(self.cut("$1.26 trillion to $1.4 trillion", "en"), ["$1.26 trillion".replace(" ", N), "to", "$1.4 trillion".replace(" ", N)])

    def test_short_values_keep_their_size(self):
        for lang in SHORT:                     # 估宽不超过 6.2 个字：最窄的卡里也放得下一行 20 像素
            for w in re.findall(r'--w:([\d.]+)', grid(SHORT[lang], lang)):
                self.assertLessEqual(float(w), 6.2)


@unittest.skipUnless(shutil.which("node"), "没有 node")
class Dates(unittest.TestCase):
    """预告看板、时间线左边那一栏窄：日期整个粘住就会在月、日中间硬断（01-01 手机版"2028 年 1 月｜1 日"）。年后面让它可以断。"""

    def test_date_breaks_after_the_year(self):
        src = (V3 / "app.js").read_text(encoding="utf-8")
        fn = re.search(r"\n  function dateBr\(s\) \{.*?\n", src).group(0)
        N = "\u00a0"
        for s, want in (("2028 年 1 月 1 日", ["2028 年", "1 月 1 日"]), ("2 月 23 日", ["2 月 23 日"]), ("2027 年底", ["2027 年底"]), ("June 2026", ["June", "2026"])):
            r = subprocess.run(["node", "-e", fn + "process.stdout.write(dateBr(%s));" % json.dumps(s.replace(" ", N) if "年" in s or "月" in s else s)], capture_output=True, text=True, timeout=30)
            self.assertEqual(r.stdout.split(" "), [x.replace(" ", N) for x in want])
        for cls in ('"wn-when"', '"wp-when"', '"w"'):                       # 三处都用上了
            self.assertRegex(src, r"<span class=%s>' \+ esc\(dateBr\(pick\(" % cls)


@unittest.skipUnless(shutil.which("node") and Path(PW).exists() and CHROME, "没有 node、Playwright 或 Chrome")
class Measured(unittest.TestCase):
    def check(self, extra_css=""):
        """数字卡两种语言都画在真页面的样式里（栏宽按要闻卡那一栏），用 check_cards.js 量。"""
        part = "".join('<div class="L" data-l="%s" style="width:326px">%s</div>' % (lang, grid(SHORT[lang] + LONG[lang], lang)) for lang in ("zh", "en"))
        tiles = "".join('<div class="numt" style="width:%dpx"><p class="num-v"><span class="num-vv"><span class="sym pre">%s</span><span class="cnt">%s</span><span class="u suf">%s</span></span></p></div>' % (w, a, n, u)
                        for w in (150, 205) for a, n, u in (("约", "1,234,567", "平方公里"), ("$", "1,300", "亿"), ("", "36", "款手机应用程序开发工具")))
        html = ('<!doctype html><html lang="zh"><meta charset="utf-8"><style>%s%s</style><body><button data-act="lang" data-l="zh"></button>%s%s</body></html>'
                % ((V3 / "style.css").read_text(encoding="utf-8"), extra_css, part, tiles))
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "x.html"
            f.write_text(html, encoding="utf-8")
            r = subprocess.run(["node", str(HERE / "check_cards.js"), f.as_uri()], capture_output=True, text=True, timeout=120, env=dict(os.environ, PW=PW))
        self.assertEqual(r.returncode, 0, r.stderr[-400:])
        rows = [json.loads(x) for x in r.stdout.splitlines()]
        self.assertEqual([(x["w"], x["lang"]) for x in rows], [(1440, "zh"), (1440, "en"), (390, "zh"), (390, "en")])
        self.assertTrue(all(x["cards"] >= 26 for x in rows), rows)
        return [o["text"] for x in rows for o in x["out"]]

    def test_nothing_sticks_out(self):
        self.assertEqual(self.check(), [])

    def test_checker_catches_the_old_look(self):
        old = self.check(".kn-i b { white-space: nowrap !important; font-size: 20px !important; }")
        self.assertTrue(any("2024" in x and "12" in x for x in old), old)


if __name__ == "__main__":
    sys.exit(unittest.main())
