#!/usr/bin/env python3
"""换章收线（2026-12-26 加；fd_开关.json"换章收线"，默认关）的测试。

12-23、12-24 审片：上一章时间轴、分岔路的线和节点不退场，横在下一章和片尾的画面上。

查三件事：
  1. 开关：先看环境变量 FD_LINE_EXIT，没设再看 fd_开关.json，都没有按关；组装程序和 fd 读到同一个值；
     第 14 步指纹多一项"=换章收线="（关着是空字符串，往期不重做）；组装数据只在开着时多写 lineexit。
  2. 播放器：新画法都挂在 LX 后面，关着走原来那一句（横轨淡到 0.35）。
  3. 浏览器（自己拼一份小样：时间轴带"等了多久"弧线、分岔路、时间轴三章，不要声音和配图；没有 node / Playwright / Chrome 就跳过）：
     关着，换章后和片尾线和节点还在（证明小样碰得到这个毛病）；开着，章末前一个不少，章末 0.85 秒后和片尾一个不剩，倒回章末前又都在。

用法（在项目根运行）：
    PYTHONDONTWRITEBYTECODE=1 ~/.venvs/frontier-daily/bin/python site/tools/test_video3_lineexit.py
不调用任何模型、不联网、不写项目文件。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parents[1]
SITE = ROOT / "site"
JS = SITE / "v3" / "video3.js"
PW = os.environ.get("PLAYWRIGHT") or str(Path.home() / ".npm/_npx/9833c18b2d85bc59/node_modules/playwright/index.mjs")
for _p in (TOOLS, ROOT / "pipeline"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import video3_storyboard as SB  # noqa: E402


class Switch(unittest.TestCase):
    def read(self, v, fv):
        """环境变量写 v（None＝不设）、开关文件里写 fv（None＝没有这一项）时，组装程序和 fd 各读到什么。"""
        from orchestrator import common
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "fd_开关.json"
            f.write_text(json.dumps({} if fv is None else {"换章收线": fv}, ensure_ascii=False), encoding="utf-8")
            env = {k: x for k, x in os.environ.items() if k != "FD_LINE_EXIT"}
            if v is not None:
                env["FD_LINE_EXIT"] = v
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(SB, "MOTION_SWITCH_FILE", f), \
                    mock.patch.object(common, "SWITCH_FILE", f):
                return SB.line_exit_switch()[0], common.line_exit_switch()[0]

    def test_env_file_default(self):
        for v, fv, want in (("on", "关", True), ("off", "开", False), (None, "开", True), (None, "关", False),
                            (None, None, False), ("maybe", "随便", False)):
            self.assertEqual(self.read(v, fv), (want, want), (v, fv))

    def test_repo_file(self):
        sw = json.loads((ROOT / "fd_开关.json").read_text(encoding="utf-8"))
        self.assertIn(sw.get("换章收线"), ("开", "关"))
        self.assertIn("换章收线_是什么", sw)

    def test_build_and_fingerprint(self):
        from orchestrator import runner
        src = (TOOLS / "video3_build.py").read_text(encoding="utf-8")
        self.assertEqual(src.count('data["lineexit"]'), 1)
        self.assertIn('xon, xwhy = SB.line_exit_switch()\n    if xon:\n        data["lineexit"] = True\n', src)
        st = (ROOT / "pipeline" / "orchestrator" / "steps.py").read_text(encoding="utf-8")
        self.assertIn('"=换章收线=" + ("开" if line_exit_switch()[0] else "")', st)
        old = {"=画面防叠压=": "开"}
        self.assertEqual(runner.diff_inputs(old, {"=画面防叠压=": "开", "=换章收线=": ""}), [])
        self.assertEqual(runner.diff_inputs(old, {"=画面防叠压=": "开", "=换章收线=": "开"}), ["=换章收线="])

    def test_player_gated(self):
        js = JS.read_text(encoding="utf-8")
        self.assertIn("var LX = false,", js)
        self.assertIn("LX = !!this.v.lineexit;", js)
        self.assertEqual(js.count("if (LX) {"), 2)                   # 时间轴一处、分岔路一处
        self.assertEqual(js.count("lineExit(a, ["), 2)
        self.assertIn("} else a.U(E.rail.material.uniforms.uFade, 1, 0.35, c.end + 0.2, 1);", js)


PAGE = """<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="video3.css">
<style>html,body{margin:0}.v3stage{width:100vw;height:100vh}</style></head><body><div id="r"></div>
<script src="gsap.min.js"></script><script src="three-bundle.min.js"></script><script src="echarts.min.js"></script><script src="video3.js"></script>
<script>var D=%s;window.__v3=FDVideo3.mount(document.getElementById('r'),D,{lang:function(){return 'zh'},asset:function(p){return p},
store:{get:function(k,d){return d},set:function(){}},jumpSource:function(){},eager:true});</script></body></html>"""

PROBE = r"""
import { pathToFileURL } from 'url';
const { chromium } = await import(pathToFileURL(process.env.PW).href);
const b = await chromium.launch({ channel: 'chrome', headless: true, args: (process.env.FD_CHROME_ARGS || '--use-angle=metal --ignore-gpu-blocklist').split(/\s+/).filter(Boolean) });
const out = [];
for (const page of process.argv.slice(2)) {
  const p = await (await b.newContext({ viewport: { width: 640, height: 360 } })).newPage();
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  await p.goto(pathToFileURL(page).href);
  await p.waitForFunction(() => window.__v3 && window.__v3.world, null, { timeout: 30000 });
  const r = await p.evaluate(() => {
    const v = window.__v3, w = v.world; w.draw = () => {};
    // 这一块里看得见的线、节点（影子不算）：自己的淡入淡出、画到哪、连同上面各层的缩放
    const left = bl => { let n = 0; bl._.g.updateMatrixWorld(true); bl._.g.traverse(o => {
      if (!o.material || o.material.type === 'MeshBasicMaterial') return;
      const u = o.material.uniforms || {}, a = u.uFade ? u.uFade.value : o.material.opacity, e = o.matrixWorld.elements;
      const s = Math.min(Math.hypot(e[0], e[1], e[2]), Math.hypot(e[4], e[5], e[6]), Math.hypot(e[8], e[9], e[10]));
      if (a > 0.01 && s > 0.01 && !(u.uReveal && u.uReveal.value < 0.001)) n++; }); return n; };
    return w.blocks.map(bl => { const c = bl._.c, at = t => { v.renderAt(t - 0.04); v.renderAt(t); return left(bl); };
      return { id: c.id, before: at(c.end - 0.05), after: at(c.end + 0.85), finale: at(v.duration - 0.1), back: at(c.end - 0.05) }; });
  });
  out.push({ rows: r, errs });
}
console.log(JSON.stringify(out)); await b.close();
"""


def demo(on):
    z = lambda s: {"zh": s, "en": s}                                         # noqa: E731
    ch = lambda i, k, s, e, bl: {"id": i, "kind": k, "label": z(i), "start": s, "end": e, "vs": s + 1, "ve": e - 1, "blocks": bl}  # noqa: E731
    tick = lambda d, hot=False: {"date": z(d), "cap": z("说明"), "hot": hot}  # noqa: E731
    d = {"v": 3, "date": "小样", "accent": "coral", "duration": 44, "fix1108": True, "cues": [], "T": {}, "S": {}, "images": {}, "logos": {}, "sources": {},
         "clusters": [{"id": i, "ch": i, "name": z(i), "key": z("一"), "sub": z("二"), "note": [], "src": []} for i in ("a", "b", "c")],
         "chapters": [ch("open", "open", 0, 6, []),
                      ch("a", "story", 6, 16, [{"type": "timeline", "id": "ta", "ticks": [tick("周一"), tick("周二"), tick("周三", True)],
                                                "wait": {"from": 0, "to": 2, "label": z("等了很久")}, "t": {"ticks0": 8, "ticks1": 9.5, "ticks2": 11, "wait": 12}}]),
                      ch("b", "story", 16, 26, [{"type": "fork", "id": "fb", "a": z("一条"), "b": z("另一条"), "t": {"fork": 18, "a": 19, "b": 21}}]),
                      ch("c", "story", 26, 36, [{"type": "timeline", "id": "tc", "ticks": [tick("周四"), tick("周五", True)], "t": {"ticks0": 28, "ticks1": 30}}]),
                      ch("close", "close", 36, 44, [])]}
    if on:
        d["lineexit"] = True
    return d


@unittest.skipUnless(shutil.which("node") and Path(PW).exists() and (Path("/Applications/Google Chrome.app").exists() or os.environ.get("FD_CHROME_ARGS")),
                     "没有 node / Playwright / Chrome")
class Browser(unittest.TestCase):
    def test_lines_leave_with_their_chapter(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            for f in (JS, SITE / "v3/video3.css", SITE / "vendor/gsap.min.js", SITE / "vendor/echarts.min.js", SITE / "vendor/three/three-bundle.min.js"):
                shutil.copy2(f, td / f.name)
            pages = []
            for on in (False, True):
                p = td / ("on.html" if on else "off.html")
                p.write_text(PAGE % json.dumps(demo(on), ensure_ascii=False), encoding="utf-8")
                pages.append(str(p))
            (td / "probe.mjs").write_text(PROBE, encoding="utf-8")
            res = subprocess.run(["node", str(td / "probe.mjs")] + pages, capture_output=True, text=True, env=dict(os.environ, PW=PW), timeout=180)
        self.assertEqual(res.returncode, 0, res.stderr[-2000:])
        off, on = json.loads(res.stdout.strip().splitlines()[-1])
        self.assertEqual((off["errs"], on["errs"]), ([], []))
        self.assertEqual([r["id"] for r in on["rows"]], ["a", "b", "c"])
        for a, b in zip(off["rows"], on["rows"]):
            self.assertGreater(a["before"], 3, a)
            self.assertGreater(min(a["after"], a["finale"]), 3, a)           # 关着：线和节点留着（小样碰得到这个毛病）
            self.assertEqual(b["before"], a["before"], b)                    # 开着：章末前一个不少
            self.assertEqual((b["after"], b["finale"]), (0, 0), b)           # 章末 0.85 秒后、片尾一个不剩
            self.assertEqual(b["back"], a["before"], b)                      # 倒回去又都在


if __name__ == "__main__":
    unittest.main(verbosity=2)
