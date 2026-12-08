#!/usr/bin/env python3
"""网页配图的画面描述（brief_en）检查（make_issue_v3.check_briefs，2026-12-08 加）。

来历：11-29 周日网页稿 page.images 的 card、D1 都没写 brief_en，云端画图程序（cloud/web_images.py）一张没画，
网页退回程序封面，第 7 步的网页预检照样"过了"。
查：第 7 步的跑法（--out 文件名带"预检"）缺了就退出码 1，每张一行、fd 的 web_must 摘得到，不说成"数字核对不上"；
补上就过；工作日、周六、周日该有的键；06_配图 里已有图、11-02 以前的旧期不查；MiMo 备用写稿那天、--lenient 只提醒；
第 13 步组装（文件名不带"预检"）不查；要哪几张图和 cloud/web_images.py、fd 第 10 步同一份单子。

用法（在项目根运行）：~/.venvs/frontier-daily/bin/python site/tools/test_make_issue_briefs.py
不联网、不调模型、不画图；期目录是临时造的。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "cloud"), str(HERE)]

WEEKDAY, SATURDAY, SUNDAY = "2026-12-01", "2026-12-05", "2026-11-29"
B = {"alt_zh": "配图：机房", "alt_en": "Illustration: a data hall", "brief_en": "a quiet data hall at dawn"}
NOB = {k: v for k, v in B.items() if k != "brief_en"}


def sections(day):
    it = lambda i: {"id": i, "title_zh": "标题", "title_en": "Title"}      # noqa: E731
    if day in (SATURDAY, SUNDAY):
        return [{"kind": "deep", "items": [it("D1")]}, {"kind": "flash", "items": [it("E009")]}]
    return [{"kind": "headline", "items": [it("E001")]}, {"kind": "brief", "items": [it("E002")]},
            {"kind": "flash", "items": [it("E009")]}, {"kind": "term", "items": [it("E001")]}]


def keys(day):
    return ["card", "D1"] if day in (SATURDAY, SUNDAY) else ["card", "E001", "E002", "term"]


class Briefs(unittest.TestCase):
    def issue(self, day, images, files=()):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name) / day
        for rel, v in (("04_文稿/claude_网页.json", {"sections": sections(day), "page": {"images": images}}),
                       ("03_事件卡/cards_写稿用.json", [{"event_id": i} for i in ("E001", "E002", "E009", "D1")])):
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
        for rel in files:
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_text("{}", encoding="utf-8")
        return d

    def run_it(self, d, *extra, out="logs/网页配置_预检.py", day=None):
        r = subprocess.run([sys.executable, str(HERE / "make_issue_v3.py"), "--day", day or d.name, "--issue-dir", str(d),
                            "--podcast", "05_配音/_本期没有播客", "--out", str(d / out), *extra],
                           capture_output=True, text=True, cwd=str(ROOT), env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertNotIn("Traceback", r.stderr)
        return r.returncode, r.stdout + r.stderr

    def must(self, out):
        from orchestrator.steps import web_must
        return web_must(out)

    def test_1129_sunday_missing_both(self):
        d = self.issue(SUNDAY, {"card": NOB, "D1": NOB})
        rc, out = self.run_it(d)
        self.assertEqual(rc, 1)
        rows = self.must(out)
        self.assertEqual(len(rows), 2, rows)                   # 一张一行，不夹带别的
        self.assertIn("配图 card 找不到画面描述", rows[0])
        self.assertIn("page.images 的 D1 里补 brief_en", rows[1])
        self.assertNotIn("编造", out)                           # 不是数字的事，不说"可能是编造的"
        self.assertFalse((d / "logs/网页配置_预检.py").exists())

    def test_backup_rerun_sees_it_too(self):                   # 备用写稿自己那次预检的文件名也带"预检"
        rc, _ = self.run_it(self.issue(SUNDAY, {"card": NOB, "D1": B}), out="logs/备用写稿_网页预检.py")
        self.assertEqual(rc, 1)

    def test_all_editions_complete_pass(self):
        for day in (WEEKDAY, SATURDAY, SUNDAY):
            rc, out = self.run_it(self.issue(day, {k: B for k in keys(day)}))
            self.assertEqual(rc, 0, out)
            self.assertNotIn("画面描述", out)
        rc, out = self.run_it(self.issue(WEEKDAY, {k.lower(): B for k in keys(WEEKDAY)}))      # 键写成小写也认
        self.assertEqual(rc, 0, out)

    def test_each_key_is_needed(self):
        for day in (WEEKDAY, SATURDAY, SUNDAY):
            for k in keys(day):
                for bad in (NOB, dict(B, brief_en="  "), None):
                    im = {x: B for x in keys(day) if x != k}
                    if bad is not None:
                        im[k] = bad
                    rc, out = self.run_it(self.issue(day, im))
                    self.assertEqual(rc, 1, (day, k))
                    self.assertEqual(len(self.must(out)), 1)
                    self.assertIn("配图 %s 找不到画面描述" % k.lower(), out)

    def test_existing_picture_is_fine(self):
        d = self.issue(SUNDAY, {"card": NOB, "D1": NOB}, files=("06_配图/card.png", "06_配图/d1.webp"))
        self.assertEqual(self.run_it(d)[0], 0)
        d = self.issue(SUNDAY, {"card": NOB, "D1": NOB}, files=("06_配图/card.png", "06_配图/log_d1.png.txt"))
        rc, out = self.run_it(d)                                # 只有画图日志、没有图，不算有
        self.assertEqual((rc, len(self.must(out))), (1, 1))

    def test_old_issues_not_checked(self):
        d = self.issue("2026-11-01", {"card": NOB, "D1": NOB, "E001": NOB, "E002": NOB, "term": NOB})
        self.assertEqual(self.run_it(d)[0], 0)

    def test_only_remind(self):
        for files, extra in ((("logs/备用写稿_记录.json",), ()), (("备用写稿.json",), ()), ((), ("--lenient",))):
            rc, out = self.run_it(self.issue(SUNDAY, {"card": NOB, "D1": NOB}, files=files), *extra)
            self.assertEqual(rc, 0, out)
            self.assertEqual(out.count("找不到画面描述"), 2)
            self.assertIn("提醒：配图 card", out)

    def test_assembly_not_blocked(self):                        # 第 13、15 步：缺图照旧用程序封面
        rc, out = self.run_it(self.issue(SUNDAY, {"card": NOB, "D1": NOB}), out="10_网页配置.py")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("画面描述", out)

    def test_same_list_as_drawing(self):
        import make_issue_v3 as M
        import web_images as WI
        from orchestrator.steps import Images

        class C:
            def __init__(self, d):
                self.d = d

            def p(self, rel):
                return self.d / rel
        for day in (WEEKDAY, SATURDAY, SUNDAY):
            web = {"sections": sections(day)}
            self.assertEqual(M.wanted_images(web), WI.wanted(web))
            self.assertEqual(M.wanted_images(web), Images().wanted(C(self.issue(day, {})))[0])
            self.assertEqual(M.wanted_images(web), [k.lower() for k in keys(day)])

    def test_prompts_say_required(self):
        """提示词和检查说法一致：原来写"可省"，11-29 那天就没写。"""
        for fn in ("写稿_网页.md", "写稿_网页_周末.md"):
            s = (ROOT / "pipeline/prompts" / fn).read_text(encoding="utf-8")
            self.assertIn("都必须写 `brief_en`", s)
            self.assertNotIn("画面描述（可省）", s)


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False, verbosity=1).result.wasSuccessful() else 1)
