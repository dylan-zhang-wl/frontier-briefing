#!/usr/bin/env python3
"""11-21 维护：画面空档自动补图（开关"画面空档自动补图"）、卡片数值跟着旁白出（开关"卡片数值跟着旁白出"）的测试。
经验库第五部分第 94、95 件。

查这几件事：
  1. 新量法（screen_model 的 bare）：白卡上的动效（数字递进、摘录、分岔路的线和字牌、传播链）不算"有图"，立体关系模板动起来照算；
     11-18 评审章、11-20 口译章那种排法量得出来；
  2. fix_bare：白卡期间垫上一张露过脸的图（数字递进、传播链、摘录卡 _fb_photo，对比卡 photo，只有字的要点卡 image），
     分岔路章把路尽头的图提到画路的时候；补不了的留着；补完再量没有空档；
  3. card_cues：对比卡没写触发词的条、大数字、底注按旁白补时刻，写了的不动，一位数不找；
  4. 开关：默认关，环境变量能开，和 pipeline/orchestrator/common.py 同一套规则；关着时 post_align 什么都不做；
     第 14 步输入指纹关着是空字符串（往期不重做），开了才变；
  5. blank_spans 开着时写 opener、bare（章首那段不再被吞），关着时和原来一样；导演第二轮的空档说明认得 bare；
  6. compile_chapters：数字递进、传播链垫的图编成 photo_img，补图的标记不进播放器数据。
  7. 12-08 加（FD_CARD_CUE，默认开）：对比卡各根条的触发词只在出卡以后、下一块以前找，数按整个数认（bar_cues）；
     对比卡的条、大数字、底注在收卡前出齐（把播放器里对比卡那一截取出来用 node 跑，记下每样东西排在几秒；没有 node 就跳过）；
     关掉时 T、时刻都和原来一样。
画面（播放器那一半）的核对用新旧并排截帧做，见 本机资料/试验/维护_1121/对比说明.md；这里不开浏览器。

用法（在项目根运行）：~/.venvs/frontier-daily/bin/python site/tools/test_video3_gaps.py
不调用任何模型、不联网、不写项目文件（临时目录里做）。
"""
import copy
import json
import os
import re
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
for p in (TOOLS, ROOT / "pipeline"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import video3_storyboard as SB  # noqa: E402
import video_align  # noqa: E402

NOFILE = Path("/nonexistent/fd_开关.json")


def marks(*spans):
    """[(开口, 说完, 章末)] → marks；第 0 章是开场（不量）。"""
    out = [{"chapter": "open", "voice_start": 0.0, "voice_end": 5.0, "end": 9.0}]
    for v0, v1, end in spans:
        out.append({"chapter": "x", "voice_start": v0, "voice_end": v1, "end": end})
    return out


def sb_of(*chs):
    return {"chapters": [{"id": "open", "kind": "open", "blocks": []}] + list(chs)}


def review_case():
    """照 11-18 评审章的排法：带题图的要点卡 → 数字递进（白卡）→ 截图退回的摘录（没有垫图）。"""
    c = {"id": "review", "kind": "story", "narration": "", "blocks": [
        {"type": "quote_card", "id": "paper", "text": {"zh": "覆盖 718 家公司"}, "image": "v_tray"},
        {"type": "num_chain", "id": "flow", "items": [{"label": {"zh": "30%"}}, {"label": {"zh": "49%"}}, {"label": {"zh": "没有"}}]},
        {"type": "source_excerpt", "id": "peer", "quote": "x", "fact": "f"}]}
    T = {"review.paper.show": 10.1, "review.flow.head": 15.0, "review.flow.items0": 17.0, "review.flow.items1": 20.0,
         "review.flow.items2": 24.0, "review.peer.show": 28.0, "review.peer.mark": 29.0}
    return sb_of(c), T, marks((10.0, 40.0, 42.0))


def fork_case():
    """照 11-20 口译章的排法：分岔路打头，路尽头的配图 13 秒以后才出来，要点卡压在它上面。"""
    c = {"id": "interp", "kind": "story", "narration": "", "blocks": [
        {"type": "fork", "id": "split_paths", "a": {"zh": "常规问诊"}, "b": {"zh": "知情同意等"}},
        {"type": "image_card", "id": "clinic", "image": "e192"},
        {"type": "quote_card", "id": "pilot", "text": {"zh": "20 万欧元"}, "over_photo": True}]}
    T = {"interp.split_paths.fork": 10.1, "interp.split_paths.a": 14.0, "interp.split_paths.b": 17.0,
         "interp.clinic.in": 23.0, "interp.clinic.in.end": 23.6, "interp.pilot.show": 26.0}
    return sb_of(c), T, marks((10.0, 32.0, 34.0))


class BareModel(unittest.TestCase):
    def test_white_card_motion_is_not_a_picture(self):
        sb, T, mk = review_case()
        ch = SB.screen_model(sb, T, mk)[0]
        self.assertEqual([(round(a, 1), round(z, 1)) for a, z in ch["bare"] if z - a > 1], [(15.0, 40.0)])   # 要点卡的图 15 秒被数字递进接走
        self.assertFalse(any(a <= 18 and z >= 22 for a, z in ch["gaps"]))                    # 旧量法把数字递进算"有东西"

    def test_fork_lines_and_signs_are_not_a_picture(self):
        sb, T, mk = fork_case()
        ch = SB.screen_model(sb, T, mk)[0]
        self.assertAlmostEqual(ch["hero"], 23.0)
        self.assertEqual(SB.bare_spans(sb, T, mk), {"interp": [[10.0, 23.0, "opener"]]})

    def test_fork_sign_does_not_take_camera(self):
        """照 11-15"要他回来"：分岔路尽头先立起带图的帖子卡，字牌 a 晚一点出来——镜头还在帖子卡上，不算空档。"""
        c = {"id": "voices", "kind": "story", "blocks": [
            {"type": "fork", "id": "split", "a": {"zh": "a"}, "b": {"zh": "b"}},
            {"type": "post_card", "id": "letter", "text": {"zh": "x"}, "who": {"zh": "y"}, "image": "v_letter"},
            {"type": "post_card", "id": "fake", "text": {"zh": "x"}, "who": {"zh": "y"}, "image": "v_lab"}]}
        T = {"voices.split.fork": 10.1, "voices.letter.show": 11.0, "voices.split.a": 12.5, "voices.fake.show": 17.0,
             "voices.split.b": 25.0}
        sb, mk = sb_of(c), marks((10.0, 27.0, 28.0))
        self.assertEqual(SB.bare_spans(sb, T, mk), {})

    def test_3d_relation_motion_still_counts(self):
        c = {"id": "q", "kind": "story", "blocks": [
            {"type": "quote_card", "id": "a", "text": {"zh": "x"}, "image": "v1"},
            {"type": "column_compare", "id": "b", "items": [{"label": {"zh": "1"}}, {"label": {"zh": "2"}}]}]}
        T = {"q.a.show": 10.1, "q.b.head": 13.0, "q.b.items0": 14.0, "q.b.items1": 17.0}
        sb, mk = sb_of(c), marks((10.0, 21.0, 22.0))
        self.assertEqual([x for x in SB.screen_model(sb, T, mk)[0]["bare"] if x[1] - x[0] > SB.SCREEN_GAP], [])


class FixBare(unittest.TestCase):
    def test_backdrop_previous_image(self):
        sb, T, mk = review_case()
        notes = SB.fix_bare(sb, T, mk, lambda n: True)
        bl = {b["id"]: b for b in sb["chapters"][1]["blocks"]}
        self.assertEqual(bl["flow"].get("_fb_photo"), "v_tray")
        self.assertEqual(bl["peer"].get("_fb_photo"), "v_tray")
        self.assertEqual(SB.bare_spans(sb, T, mk), {})
        self.assertTrue(notes and all("v_tray" in n for n in notes))

    def test_fork_image_moves_to_fork(self):
        sb, T, mk = fork_case()
        SB.fix_bare(sb, T, mk, lambda n: True)
        self.assertAlmostEqual(T["interp.clinic.in"], 10.1 + SB.BARE_LEAD)
        self.assertAlmostEqual(T["interp.clinic.in.end"] - T["interp.clinic.in"], 0.6)
        self.assertEqual(SB.bare_spans(sb, T, mk), {})

    def test_card_slots(self):
        c = {"id": "k", "kind": "story", "blocks": [
            {"type": "post_card", "id": "p0", "text": {"zh": "x"}, "who": {"zh": "y"}, "image": "v_first"},
            {"type": "compare_panel", "id": "cp", "head": {"zh": "h"}, "bars": [{"value": 1}, {"value": 0.5}]},
            {"type": "quote_card", "id": "qc", "text": {"zh": "z"}},
            {"type": "tile_row", "id": "tr", "items": [{"name": {"zh": "a"}}, {"name": {"zh": "b"}}]}]}
        T = {"k.p0.show": 10.1, "k.cp.show": 13.0, "k.cp.bars0": 14.0, "k.cp.bars1": 15.0, "k.qc.show": 20.0,
             "k.tr.head": 26.0, "k.tr.items0": 27.0, "k.tr.items1": 28.0}
        sb, mk = sb_of(c), marks((10.0, 34.0, 35.0))
        SB.fix_bare(sb, T, mk, lambda n: True)
        bl = {b["id"]: b for b in sb["chapters"][1]["blocks"]}
        self.assertEqual(bl["cp"].get("photo"), "v_first")
        self.assertEqual(bl["qc"].get("image"), "v_first")
        self.assertEqual(bl["tr"].get("photo"), "v_first")
        self.assertEqual(SB.bare_spans(sb, T, mk), {})

    def test_first_image_of_chapter_when_nothing_before(self):
        c = {"id": "n", "kind": "story", "blocks": [
            {"type": "num_chain", "id": "nc", "items": [{"label": {"zh": "1"}}, {"label": {"zh": "2"}}]},
            {"type": "quote_card", "id": "late", "text": {"zh": "x"}, "image": "v_late"}]}
        T = {"n.nc.head": 10.1, "n.nc.items0": 12.0, "n.nc.items1": 15.0, "n.late.show": 19.0}
        sb, mk = sb_of(c), marks((10.0, 24.0, 25.0))
        SB.fix_bare(sb, T, mk, lambda n: True)
        self.assertEqual(sb["chapters"][1]["blocks"][0].get("_fb_photo"), "v_late")

    def test_unfixable_left_alone(self):
        c = {"id": "t", "kind": "story", "blocks": [
            {"type": "timeline", "id": "tl", "ticks": [{"label": {"zh": "周一"}}, {"label": {"zh": "周二"}}]}]}
        T = {"t.tl.start": 10.1, "t.tl.ticks0": 12.0, "t.tl.ticks1": 15.0}
        sb, mk = sb_of(c), marks((10.0, 24.0, 25.0))
        before = copy.deepcopy((sb, T))
        self.assertEqual(SB.fix_bare(sb, T, mk, lambda n: True), [])
        self.assertEqual((sb, T), before)
        self.assertEqual(SB.bare_spans(sb, T, mk)["t"][0][2], "opener")

    def test_missing_image_not_used(self):
        sb, T, mk = review_case()
        self.assertEqual(SB.fix_bare(sb, T, mk, lambda n: False), [])


def fake_al(text, t0, step=0.2, scene=1):
    """旁白每个字 step 秒，从 t0 开始；和 video_align 的对齐结果一样只留字、字母、数字。"""
    units, t = [], t0
    for ch in text:
        if video_align.is_unit(ch):
            units.append({"c": ch.lower(), "s": round(t, 3), "e": round(t + step, 3), "scene": scene})
        t += step
    return {"units": units}


class CardCues(unittest.TestCase):
    NARR = "扩大发行以后，它募资 813 亿美元，超过 SpaceX 今年 6 月最初的 750 亿美元；算上超额配售，SpaceX 的总额还要更高。"

    def case(self):
        c = {"id": "ipo", "kind": "story", "narration": self.NARR, "blocks": [
            {"type": "compare_panel", "id": "raise", "head": {"zh": "上市募资"},
             "kpi": {"value": {"zh": "813 亿美元"}},
             "bars": [{"value": 0.92, "val": {"zh": "750 亿"}}, {"value": 1.0, "val": {"zh": "813 亿"}}],
             "foot": {"zh": "算上超额配售，SpaceX 总额更高"}}]}
        return sb_of(c), {"ipo.raise.show": 20.0}, marks((19.0, 45.0, 46.0))

    def test_derive(self):
        sb, T, mk = self.case()
        notes = SB.card_cues(sb, T, mk, fake_al(self.NARR, 19.0))
        self.assertGreater(T["ipo.raise.bars0"], T["ipo.raise.bars1"])          # 先说 813、后说 750
        self.assertGreater(T["ipo.raise.kpi"], 20.0 + SB.SYNC_KPI_LATE)
        self.assertGreater(T["ipo.raise.foot"], T["ipo.raise.bars0"])
        self.assertEqual(len(notes), 4)

    def test_explicit_cue_kept_and_single_digit_skipped(self):
        sb, T, mk = self.case()
        b = sb["chapters"][1]["blocks"][0]
        T["ipo.raise.bars0"] = 21.0
        b["kpi"]["value"] = {"zh": "跌超 2%"}
        SB.card_cues(sb, T, mk, fake_al(self.NARR, 19.0))
        self.assertEqual(T["ipo.raise.bars0"], 21.0)
        self.assertNotIn("ipo.raise.kpi", T)

    def test_number_boundary(self):
        al = fake_al("开盘冲到 111.50 美元，收盘 97.17 美元，发行价 83 美元，去年 183 家。", 10.0)
        self.assertIsNone(SB.find_in(al, "50", 9.0, 1, num=True))                   # 不落进 111.50
        self.assertIsNotNone(SB.find_in(al, "50", 9.0, 1, num=False))
        f = SB.find_in(al, "83", 9.0, 1, num=True)
        g = SB.find_in(al, "183", 9.0, 1, num=True)
        self.assertLess(f[0], g[0])                                                 # 找到的是"83 美元"，不是"183"
        self.assertIsNone(SB.find_in(al, "18", 9.0, 1, num=True))                  # "18" 后面还跟着数字

    def test_not_after_next_block(self):
        sb, T, mk = self.case()
        sb["chapters"][1]["blocks"].append({"type": "quote_card", "id": "nx", "text": {"zh": "x"}})
        T["ipo.nx.show"] = 22.0                       # 下一块 22 秒就来了：旁白后面才说到的都不补
        SB.card_cues(sb, T, mk, fake_al(self.NARR, 19.0))
        self.assertNotIn("ipo.raise.foot", T)


class BarCues(unittest.TestCase):
    """12-08：触发词"50%"原来从章首找、只剩"50"，落在出卡以前的"50 分"上。文字是编的。"""
    NARR = "工程师说，它内部评分只有 50 分。再看规格，北岸 950T 的带宽是对手的 3 倍，容量只有它的 50%，价格低 13%。最后看交货。"

    def case(self, *cues):
        c = {"id": "chip", "kind": "story", "narration": self.NARR, "blocks": [
            {"type": "quote_card", "id": "eng", "text": {"zh": "x"}, "cues": {"show": "工程师说"}},
            {"type": "compare_panel", "id": "spec", "head": {"zh": "规格"}, "cues": {"show": "再看规格"},
             "bars": [{"value": 0.5, "cue": q} for q in cues]},
            {"type": "tile_row", "id": "ship", "cues": {"show": "最后看交货"}}]}
        sb, al = sb_of(c), fake_al(self.NARR, 10.0)
        T = {}
        for b in c["blocks"]:
            T["chip.%s.show" % b["id"]] = video_align.find(al, b["cues"]["show"], scene=1)[0]
        for k, q in enumerate(cues):                             # 和 video3_build.align 一样：从章首找第一次出现
            f = video_align.find(al, q, after=9.7, scene=1)
            T["chip.spec.bars%d" % k], T["chip.spec.bars%d.end" % k] = f[0], f[1]
        return sb, T, marks((10.0, 24.0, 26.0)), al

    def at(self, word):
        return round(10.0 + 0.2 * self.NARR.index(word), 3)

    def run_post(self, env, *cues):
        import video3_build as VB
        sb, T, mk, al = self.case(*cues)
        before = dict(T)
        with mock.patch.dict(os.environ, {"FD_BARE_FIX": "off", "FD_CARD_SYNC": "off", "FD_CARD_CUE": env}), mock.patch.object(VB, "say", lambda *a: None):
            VB.post_align(Path("/nonexistent"), sb, T, mk, al)
        return before, T

    def test_whole_number_after_card(self):
        before, T = self.run_post("", "50%", "13%")
        self.assertEqual(before["chip.spec.bars0"], self.at("50 分"))          # 原来的找法：出卡以前的"50 分"
        self.assertLess(before["chip.spec.bars0"], before["chip.spec.show"])
        self.assertEqual(T["chip.spec.bars0"], self.at("50%"))                # 现在：不是"50 分"，也不是"950T"
        self.assertGreater(T["chip.spec.bars0.end"], T["chip.spec.bars0"])
        self.assertEqual({k: v for k, v in T.items() if "bars0" not in k}, {k: v for k, v in before.items() if "bars0" not in k})

    def test_off_same_as_before(self):
        before, T = self.run_post("off", "50%", "13%")
        self.assertEqual(T, before)

    def test_fallback_keeps_old_time(self):
        before, T = self.run_post("", "内部评分", "带宽")                        # 只在出卡以前说过的、本来就对的：都不动
        self.assertEqual(T, before)

    def test_not_past_next_block(self):
        sb, T, mk, al = self.case("50%")
        T["chip.ship.show"] = self.at("容量")                                # "50%"落在下一块开始以后：照旧用原来的时刻
        before = dict(T)
        SB.bar_cues(sb, T, mk, al)
        self.assertEqual(T, before)

    def test_words_after_digit_still_found(self):
        al = fake_al("2026 年发布，型号 950 带宽翻倍。", 10.0)
        self.assertIsNotNone(SB.find_in(al, "带宽翻倍", 9.0, 1, num=True))    # 不以数字开头的字，前面挨着数字也算
        self.assertIsNone(SB.find_in(al, "50", 9.0, 1, num=True))


class CardInTime(unittest.TestCase):
    """12-08：对比卡的条、大数字、底注在收卡前出齐。把播放器里对比卡那一截原样取出来在 node 里跑，记下每样东西从几秒开始动。"""

    def times(self, t, next_t, sync=True, cue=True, bars=2, end=99.0):
        node = shutil.which("node")
        if not node:
            self.skipTest("没有 node")
        js = (ROOT / "site" / "v3" / "video3.js").read_text(encoding="utf-8")
        fns = ""
        for name in ("bt", "firstT", "fillTimes", "listT"):
            m = re.search(r"\n  function %s\(.*?\n(?=  function |  //|  /\*|  var |  TPL)" % name, js, re.S)
            self.assertIsNotNone(m, name)
            fns += m.group(0)
        a = js.index("  // 11-08（K45）：同章下一块开始前 0.4 秒收起卡片")
        part = js[a:js.index("  /* ---- 玻璃卡片：从 A 到 B 两个大字")]
        prog = ("var FX=true,LG=false,DEG=Math.PI/180,TPL={},log={},clamp=function(v,a,b){return Math.min(b,Math.max(a,v));};" + fns + part) + (
                "CS=%s;CC=%s;var N=%d,bar=[],val=[];for(var i=0;i<N;i++){bar.push('bar'+i);val.push('val'+i);}"
                "var el={querySelectorAll:function(q){return q==='[data-bar]'?bar:val;},querySelector:function(q){return q==='.kpi'?'kpi':'foot';}};"
                "var b={t:%s,_:{c:{vs:0,end:%s},nextT:%s,o:{bars:bar.map(function(){return{value:0.5};}),lb:{el:el},pan:{material:{uniforms:{uFade:{}}}}}}};"
                "var rec={ST:function(){},U:function(){},show:function(){},hide:function(x,at){log.hide=at;},"
                "tl:{fromTo:function(e,f,to,at){log[e]=at;}}};"
                "TPL.compare_panel.tl(b,rec);console.log(JSON.stringify(log));") % (
            json.dumps(sync), json.dumps(cue), bars, json.dumps(t), json.dumps(end), json.dumps(next_t))
        return json.loads(subprocess.run([node, "-e", prog], capture_output=True, text=True, check=True).stdout)

    def test_last_number_after_card_closes(self):
        t = {"show": 20.0, "bars0": 21.0, "bars1": 24.7, "kpi": 24.7}             # 下一块 25.0 秒：24.6 秒收卡
        r = self.times(t, 25.0)
        self.assertAlmostEqual(r["hide"], 24.6)
        for k, dur in (("bar1", 0.9), ("val1", 0.5), ("kpi", 0.5), ("foot", 0.5)):
            self.assertLessEqual(r[k] + dur, r["hide"] - 0.35, k)                  # 动完还留一会儿才收
        self.assertAlmostEqual(r["bar0"], 20.9)                                   # 来得及的不动
        old = self.times(t, 25.0, cue=False)
        self.assertGreater(old["val1"], old["hide"])                              # 关着和原来一样：收卡以后才排到
        self.assertAlmostEqual(old["bar1"], 24.6)

    def test_in_time_untouched(self):
        t = {"show": 20.0, "bars0": 21.0, "bars1": 24.0, "kpi": 24.0, "foot": 25.0}
        self.assertEqual(self.times(t, 30.0), self.times(t, 30.0, cue=False))
        self.assertEqual(self.times(t, None), self.times(t, None, cue=False))     # 章里最后一块

    def test_needs_card_sync(self):
        t = {"show": 20.0, "bars0": 21.0, "bars1": 24.7}
        self.assertEqual(self.times(t, 25.0, sync=False), self.times(t, 25.0, sync=False, cue=False))

    def test_short_card(self):
        r = self.times({"show": 20.0, "bars0": 21.9, "bars1": 22.5}, 20.5)        # 只停 2 秒的卡：也不早于卡片出来
        self.assertGreater(min(r["bar0"], r["bar1"]), 20.0)
        self.assertLess(r["val1"], r["hide"])

    def test_data_key(self):
        src = (TOOLS / "video3_build.py").read_text(encoding="utf-8")
        self.assertRegex(src, r'data\["cardsync"\] = True\n        if SB\.card_cue_on\(\):[^\n]*\n            data\["cardcue"\] = True\n')
        for v, want in (("", True), ("on", True), ("off", False), ("关", False)):
            with mock.patch.dict(os.environ, {"FD_CARD_CUE": v}):
                self.assertEqual(SB.card_cue_on(), want, v)


class Switches(unittest.TestCase):
    def test_default_off_and_env(self):
        with mock.patch.object(SB, "MOTION_SWITCH_FILE", NOFILE):
            for env in ("FD_BARE_FIX", "FD_CARD_SYNC"):
                with mock.patch.dict(os.environ, {env: ""}):
                    self.assertFalse((SB.bare_fix_switch if env == "FD_BARE_FIX" else SB.card_sync_switch)()[0])
                with mock.patch.dict(os.environ, {env: "on"}):
                    self.assertTrue((SB.bare_fix_switch if env == "FD_BARE_FIX" else SB.card_sync_switch)()[0])

    def test_same_rule_as_fd(self):
        from orchestrator import common
        for env in ("", "on", "off", "开", "关"):
            with mock.patch.dict(os.environ, {"FD_BARE_FIX": env, "FD_CARD_SYNC": env}):
                self.assertEqual(SB.bare_fix_switch()[0], common.bare_fix_switch()[0], env)
                self.assertEqual(SB.card_sync_switch()[0], common.card_sync_switch()[0], env)

    def test_fingerprint_default_does_not_redo(self):
        from orchestrator import runner
        old = {"=摘录卡压图=": ""}
        self.assertEqual(runner.diff_inputs(old, {"=摘录卡压图=": "", "=空档补图=": "", "=卡片数值跟旁白=": ""}), [])
        self.assertEqual(runner.diff_inputs(old, {"=摘录卡压图=": "", "=空档补图=": "开", "=卡片数值跟旁白=": ""}), ["=空档补图="])

    def test_post_align_off_does_nothing(self):
        import video3_build as VB
        sb, T, mk = review_case()
        before = copy.deepcopy((sb, T))
        with mock.patch.dict(os.environ, {"FD_BARE_FIX": "off", "FD_CARD_SYNC": "off"}):
            self.assertEqual(VB.post_align(Path("/nonexistent"), sb, T, mk, {"units": []}), {})
            self.assertEqual(SB.blank_spans(sb, T, mk), {"review": [[33.0, 40.0, "gap"]]})     # 旧量法，和原来一样
        self.assertEqual((sb, T), before)

    def test_blank_spans_on(self):
        sb, T, mk = fork_case()
        with mock.patch.dict(os.environ, {"FD_BARE_FIX": "on"}):
            self.assertEqual(SB.blank_spans(sb, T, mk), {"interp": [[10.0, 23.0, "opener"]]})
            w = SB.check_gaps(sb, T, mk)
        self.assertTrue(any("开口 3 秒内没有主角" in x for x in w))

    def test_director_note_knows_bare(self):
        import video3_director as VD
        media = {"chapters": [{"id": "r", "label": {"zh": "评审"}, "blank": [[86.0, 98.9, "bare"]]}]}
        self.assertIn("没有图", VD.blank_note(media))


class Compile(unittest.TestCase):
    def test_backdrop_compiled(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            issue = Path(td) / "2026-11-18"
            (issue / "06_配图/视频").mkdir(parents=True)
            Image.new("RGB", (64, 36), (120, 110, 100)).save(issue / "06_配图/视频/v_tray.png")
            sb, T, mk = review_case()
            sb["_issue"] = str(issue)
            for c in sb["chapters"]:
                c.setdefault("label", {"zh": c["id"]})
                c.setdefault("narration", "")
            SB.fix_bare(sb, T, mk, lambda n: SB.find_image(issue, n) is not None)
            photos = {}
            out = SB.compile_chapters(sb, T, mk, photos)
            bl = {b["id"]: b for b in out[1]["blocks"]}
            self.assertEqual(bl["flow"]["photo_img"], "flow.photo")
            self.assertIn("flow.photo", photos)
            for b in bl.values():
                self.assertFalse({"_bare_fix", "_bare_early", "_fb_photo"} & set(b))



@unittest.skipUnless(shutil.which("node"), "没有 node")
class Dispose(unittest.TestCase):
    """2027-01-02：切中英文、离开页面时释放画面。材质是一组（数组）时以前报 map.dispose is not a function，后面的画布都没释放。"""
    JS = """
const s = require('fs').readFileSync(process.argv[1], 'utf8'), i = s.indexOf('W.dispose = function () {'), W = {}, log = [];
eval(s.slice(i, s.indexOf('\\n  };', i) + 5));
const mk = x => ({ dispose() { log.push(x); } }), mat = (x, t) => ({ map: t ? mk('贴图' + x) : null, dispose() { log.push('材质' + x); } });
const objs = [{ geometry: mk('形状1'), material: mat(1, 1) }, { material: [mat(2, 1), mat(3, 0)] }, {}, { material: mat(4, 0) }];
W.dispose.call({ charts: [], scene: { traverse(f) { objs.forEach(f); } }, comp: mk('合成'), renderer: mk('画布'), tl: null });
console.log(log.join(' '));
"""

    def test_material_arrays(self):
        r = subprocess.run(["node", "-e", self.JS, str(ROOT / "site/v3/video3.js")], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.stdout.strip(), "形状1 贴图1 材质1 贴图2 材质2 材质3 材质4 合成 画布", r.stderr[-300:])


if __name__ == "__main__":
    unittest.main(verbosity=1)
