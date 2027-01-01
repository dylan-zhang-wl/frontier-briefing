#!/usr/bin/env python3
"""整屏照片的两处画面毛病（2027-01-02 加；只用环境变量管，默认开，写 off 和改以前逐像素一样）的测试。

  1. 章首大图跟上旁白（FD_PHOTO_LEAD，数据标记 photolead）：12-31"训练"一章分镜写开口就出图，照片按时溶解出来了，镜头却还在路上——
     压在配图上的对比卡，镜头落点只看卡片什么时候出（show + 0.9 秒），不看配图什么时候出，于是从换章起慢慢飞了 8.4 秒。
     开着时，章首的这种镜头在配图说到后 1.2 秒以内落到；章中的不动（前一张卡还在讲），没写配图时刻的不动。
  2. 照片后面的线不画到照片前面（FD_PHOTO_FRONT，数据标记 photofront）：12-31 第 78–85 秒，地图航线和上一章时间轴的红线
     压在整屏照片上。照片按透明物体画、不写深度，线又排在它后面画，所以线在照片背后也照样盖上来。
     开着时，视线穿过照片才看得到的那一截线不画；照片前面、照片外面的线一点不变。

浏览器那一组自己拼一份小样，没有 node / Playwright / Chrome 就跳过。
用法（在项目根运行）：
    PYTHONDONTWRITEBYTECODE=1 ~/.venvs/frontier-daily/bin/python site/tools/test_video3_photo.py
不调用任何模型、不联网、不写项目文件。
"""
import io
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
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
import test_video3_lineexit as LE  # noqa: E402  同一份演示页外壳
import video3_storyboard as SB  # noqa: E402

def pic():
    """一张纯深绿的图（data: 地址）：照片上有没有红线，一数像素就知道。"""
    import base64
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (32, 18), (20, 90, 50)).save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


Z = lambda s: {"zh": s, "en": s}  # noqa: E731


def panel(i, photo, show):
    t = {"show": show, "bars0": show + 0.6}
    if photo is not None:
        t["photo"] = photo
    return {"type": "compare_panel", "id": i, "head": Z("对比"), "bars": [{"label": Z("甲"), "value": 0.8, "val": Z("3")}], "photo_img": "pic", "t": t}


def demo(**marks):
    """三章：甲章首是压图对比卡（开口就要图，卡 7 秒后才出），章中还有一张（图比卡早 3 秒）；乙章首没写配图时刻；片尾。"""
    ch = lambda i, k, s, e, bl: {"id": i, "kind": k, "label": Z(i), "start": s, "end": e, "vs": s + 0.6, "ve": e - 1, "blocks": bl}  # noqa: E731
    return dict({"v": 3, "date": "小样", "accent": "coral", "duration": 54, "fix1108": True, "cues": [], "T": {}, "S": {}, "logos": {}, "sources": {},
                 "images": {"pic": {"src": pic(), "w": 1600, "h": 900}},
                 "clusters": [{"id": i, "ch": i, "name": Z(i), "key": Z("一"), "sub": Z("二"), "note": [], "src": []} for i in ("a", "b")],
                 "chapters": [ch("open", "open", 0, 6, []), ch("a", "story", 6, 30, [panel("pa", 6.1, 13), panel("pb", 20, 23)]),
                              ch("b", "story", 30, 44, [panel("pc", None, 36)]), ch("close", "close", 44, 54, [])]}, **marks)


def demo2(**marks):
    """四章，照片在第三章：前面两章是时间轴，镜头隔着照片正好看得到后面的航线和时间轴（12-31 那期的样子）。"""
    d = demo(**marks)
    tick = lambda s: {"date": Z(s), "cap": Z("说明")}  # noqa: E731
    line = lambda i, t: {"type": "timeline", "id": i, "ticks": [tick("周一"), tick("周二"), tick("周三")], "t": {"ticks0": t, "ticks1": t + 1.5, "ticks2": t + 3}}  # noqa: E731
    ch = lambda i, k, s, e, bl: {"id": i, "kind": k, "label": Z(i), "start": s, "end": e, "vs": s + 0.6, "ve": e - 1, "blocks": bl}  # noqa: E731
    d["clusters"] = [dict(d["clusters"][0], id=i, ch=i, name=Z(i)) for i in "abcd"]
    d["chapters"] = [ch("open", "open", 0, 6, []), ch("a", "story", 6, 16, [line("ta", 8)]), ch("b", "story", 16, 26, [line("tb", 18)]),
                     ch("c", "story", 26, 40, [panel("pc", 26.1, 34)]), ch("d", "story", 40, 48, [line("td", 42)]), ch("close", "close", 48, 54, [])]
    return d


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
  await p.waitForTimeout(500);
  const r = await p.evaluate(() => {
    // 镜头落点：头三个是片头（开场、全图、起飞），接着每张卡一个，最后是片尾
    const w = window.__v3.world, ids = w.blocks.map(bl => bl.id), t = w.ck.map(k => +k.t.toFixed(2));
    return { ids, keys: t, land: Object.fromEntries(ids.map((id, i) => [id, t[3 + i]])) };
  });
  out.push(Object.assign(r, { errs }));
}
console.log(JSON.stringify(out)); await b.close();
"""


def probe(js, datas):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for f in (LE.JS, LE.SITE / "v3/video3.css", LE.SITE / "vendor/gsap.min.js", LE.SITE / "vendor/echarts.min.js", LE.SITE / "vendor/three/three-bundle.min.js"):
            shutil.copy2(f, td / f.name)
        pages = []
        for i, d in enumerate(datas):
            p = td / ("%d.html" % i)
            p.write_text(LE.PAGE % json.dumps(d, ensure_ascii=False), encoding="utf-8")
            pages.append(str(p))
        (td / "probe.mjs").write_text(js, encoding="utf-8")
        res = subprocess.run(["node", str(td / "probe.mjs")] + pages, capture_output=True, text=True, env=dict(os.environ, PW=LE.PW), timeout=180)
    assert res.returncode == 0, res.stderr[-2000:]
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert all(o["errs"] == [] for o in out), out
    return out


HAS = shutil.which("node") and Path(LE.PW).exists() and (Path("/Applications/Google Chrome.app").exists() or os.environ.get("FD_CHROME_ARGS"))


class Switches(unittest.TestCase):
    def test_default_on(self):
        src = (TOOLS / "video3_build.py").read_text(encoding="utf-8")
        for env, fn, key in (("FD_PHOTO_LEAD", "photo_lead_on", "photolead"), ("FD_PHOTO_FRONT", "photo_front_on", "photofront")):
            for v, want in (("", True), ("on", True), ("off", False), ("关", False), ("0", False)):
                with mock.patch.dict(os.environ, {env: v}):
                    self.assertEqual(getattr(SB, fn)(), want, (env, v))
            self.assertRegex(src, r'if SB\.%s\(\):[^\n]*\n\s+data\["%s"\] = True\n' % (fn, key))


    def test_tally_trial_is_off(self):
        """计数模板大字挪到地图下面是尝试版：不写 on 就不进数据，样式也只在 below 上。"""
        src = (TOOLS / "video3_build.py").read_text(encoding="utf-8")
        for v, want in (("", False), ("off", False), ("随便", False), ("on", True)):
            with mock.patch.dict(os.environ, {"FD_TALLY_BELOW": v}):
                self.assertEqual(SB.tally_below_on(), want, v)
        self.assertRegex(src, r'if SB\.tally_below_on\(\):[^\n]*\n\s+data\["tallybelow"\] = True\n')
        self.assertEqual(LE.JS.read_text(encoding="utf-8").count("tallybelow"), 1)


@unittest.skipUnless(HAS, "没有 node / Playwright / Chrome")
class Lead(unittest.TestCase):
    def test_camera_lands_with_the_picture(self):
        off, on = probe(PROBE, [demo(), demo(photolead=True)])
        self.assertGreater(off["land"]["pa"], 13, off)                # 关着：等卡片出来才到（小样碰得到这个毛病）
        self.assertLessEqual(on["land"]["pa"], 6.1 + 1.3, on)         # 开着：配图说到后 1.2 秒左右就到
        self.assertGreater(on["land"]["pa"], 6.1 + 0.4, on)
        self.assertEqual(on["ids"], ["pa", "pb", "pc"])
        for k in ("pb", "pc"):                                        # 章中的、没写配图时刻的：一点不变
            self.assertEqual(on["land"][k], off["land"][k], k)
        self.assertEqual(len(on["keys"]), len(off["keys"]))


SHOTS = PROBE[:PROBE.index("  const r = await p.evaluate")] + r"""
  const shots = [];
  for (const t of [5.5, 14, 30, 45]) {
    await p.evaluate(t => { window.__v3.renderAt(t - 0.04); window.__v3.renderAt(t); }, t); await p.waitForTimeout(150);
    await p.evaluate(t => window.__v3.renderAt(t), t); shots.push((await p.screenshot()).toString('base64'));
  }
  out.push({ shots, errs });
}
console.log(JSON.stringify(out)); await b.close();
"""


@unittest.skipUnless(HAS, "没有 node / Playwright / Chrome")
class Front(unittest.TestCase):
    def test_lines_behind_the_picture_stay_behind(self):
        import base64
        import numpy as np
        from PIL import Image
        off, on = probe(SHOTS, [demo2(photolead=True), demo2(photolead=True, photofront=True)])
        a, b = ([np.asarray(Image.open(io.BytesIO(base64.b64decode(s))).convert("RGB")).astype(int) for s in o["shots"]] for o in (off, on))
        # 画面中间那一块（字幕、章名以外），照片铺满时应该只有绿：红比绿多就是线压上来了
        red = lambda im: int((im[40:280, 60:580, 0] > im[40:280, 60:580, 1] + 12).sum())  # noqa: E731
        self.assertGreater(red(a[2]), 60)             # 关着：红线压在照片上（小样碰得到这个毛病）
        self.assertEqual(red(b[2]), 0)
        for i in (0, 1, 3):                           # 没有照片的时候（俯瞰全图、两章时间轴）：一点不变
            self.assertLessEqual(int(np.abs(a[i] - b[i]).max()), 1, i)
            self.assertGreater(red(a[i]), 60)         # 那时航线、时间轴本来就在


if __name__ == "__main__":
    unittest.main(verbosity=2)
