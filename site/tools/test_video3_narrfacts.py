#!/usr/bin/env python3
"""导演旁白查事实（video3_narrfacts.py，2027-01-02 加）四项检查的测试：七次已知的错、不该响的说法。不调 claude、不组装、不联网。
用法：cd site/tools && PYTHONDONTWRITEBYTECODE=1 ~/.venvs/frontier-daily/bin/python -m unittest test_video3_narrfacts
材料都是照当天那种错改写的短句，不是正式稿子。
"""
import datetime
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import video3_director as DR  # noqa: E402
import video3_narrfacts as NF  # noqa: E402


def card(eid, title="", facts=(), said=(), numbers=(), date="2026-12-01", name="某报"):
    return {"event_id": eid, "title_zh": title, "status": "confirmed",
            "facts": [{"text_zh": z, "source_id": "s1", "quote": q} for z, q in facts],
            "who_said": [{"who": w, "said_zh": z, "quote": q} for w, z, q in said],
            "numbers": [dict(n) for n in numbers],
            "sources": [{"id": "s1", "name": name, "url": "https://example.com/" + eid, "date": date}]}


def cut():
    pseg = DR._jieba()
    return (lambda s: [w for w, _ in pseg.cut(s)]) if pseg else None


def report(chapters, day, cards, notes="", review=""):
    return NF.facts_report(chapters, datetime.date.fromisoformat(day), cards, notes, review, cut())


REVIEW = """# 审读意见

## 必须改

### 1. 研究机构的总判断没有讲，只留下两句往轻里说的话（播客、网页）

- 位置和原句：播客："不过，机构没有测过整条链，粗糙的手法也更可能被抓到。"
- 问题：三份稿子都没有它的总判断。
- 依据：E044 facts[1] quote："could be capable of sabotaging oversight"
- 改法：
  - 播客换成："粗糙的手法更可能被抓到。可它的判断是，要是真有动机，这些智能体可能有能力实质性破坏公司的监督和开发，还不被发现。"
  - 网页 `body_zh` 末尾加："不过它的结论是，这些系统要是有动机，可能有能力实质性破坏公司的监督和开发，而且不被发现。"
  - 网页 `body_en` 末尾加："Even so, it could be capable of sabotaging oversight."
  - 播客要减字：可以删"另一个智能体写完回复以后，又花五分钟给队友写了一封长长的告别信。"

### 2. 数字写错了一位（网页）

- 位置和原句：网页："这家公司一共雇了 300 人，分布在三个城市。"
- 改法："这家公司一共雇了 3000 人，分布在三个城市的五处办公室。"

## 建议改

### 3. 还有一层意思没讲（播客）

- 改法："建议补上：这家公司的董事会上个月已经换过一轮人了，新来的董事都做过监管。"
"""
SAFETY = [card("E044", "研究机构进驻公司，查智能体管不管得住",
               [("模拟逃脱八百多次，多数没有被拦下。", "most simulated escapes were not stopped"),
                ("研究机构判断，这些系统要是有动机，可能有能力实质性破坏公司的监督和开发，还不被发现。", "could be capable of sabotaging oversight")]),
          card("E050", "股价下跌", [("公司股价跌了 5%。", "shares fell 5%")])]


class SevenKnown(unittest.TestCase):
    """12 月那七次已知的错，逐条都要抓到。"""

    def test_1204_place_only_in_chinese_gist(self):
        c = [card("E175", "海外最大数据中心的贷款推迟", [("该项目计划落址巴西，贷款推迟。", "Largest Data Center Outside China Faces Loan Delay")])]
        text = "这家公司计划在巴西建它在中国以外最大的数据中心，贷款却推迟了。"
        r = report([text], "2026-12-04", c)
        self.assertEqual(r["请改"], [])
        self.assertEqual(len(r["提醒"]), 1, r)
        self.assertIn("巴西", r["提醒"][0])
        self.assertIn("E175", r["提醒"][0])
        # 名字核实.md 也写明了：交回导演改
        r = report([text], "2026-12-04", c, notes="- E175：原文摘录里没有巴西，稿子不写地点。")
        self.assertEqual(len(r["请改"]), 1, r)

    def test_1210_institute_full_name(self):
        c = [card("E024", "模型在网络靶场上打平", [("英国 AI 安全研究所（AISI）新搭了一个网络靶场。", "on a new cyber range from AISI")], name="英国 AI 安全研究所")]
        text = "两个模型在英国 AI 安全研究所新搭的靶场上打平。"
        note = "- E024：事件卡写“英国 AI 安全研究所（AISI）”，原文摘录里只有缩写 AISI，没有全称。稿子只写 AISI。"
        r = report([text], "2026-12-10", c, notes=note)
        self.assertTrue(any("英国 AI 安全研究所" in x for x in r["请改"]), r)
        self.assertTrue(any("英国 AI 安全研究所" in x for x in report([text], "2026-12-10", c)["提醒"]))

    def test_1208_opening_monday_event(self):
        c = [card("E001", "总法律顾问的闭门会谈记录公开", [("委员会周一公开了总法律顾问的闭门会谈记录，和首席执行官说法不一。",
                                              "the transcript released Monday")], date="2026-12-07")]
        r = report(["12 月 8 日，总法律顾问的闭门会谈记录公开，两个人说法不一。"], "2026-12-08", c)
        self.assertEqual(len(r["请改"]), 1, r)
        self.assertIn("周一", r["请改"][0])

    def test_1209_opening_tuesday_event(self):
        c = [card("E002", "人工智能实验室负责人在华盛顿发出警告", [("他周二在华盛顿的一场活动上警告说，窗口期不长。", "said in Washington, DC, on Tuesday")], date="2026-12-08")]
        self.assertEqual(len(report(["12 月 9 日，一句警告来自华盛顿。说话的是一位负责人。"], "2026-12-09", c)["请改"]), 1)

    def test_1217_opening_wednesday_event(self):
        c = [card("E006", "四个州起诉几家最大的 AI 公司", [("四个州周三把几家 AI 公司告上联邦法院。", "sued on Wednesday in federal court")], date="2026-12-16")]
        self.assertEqual(len(report(["12 月 17 日，四个州把几家最大的 AI 公司，告上了联邦法院。"], "2026-12-17", c)["请改"]), 1)

    def test_1211_potential_dropped(self):
        c = [card("E001", "公司收紧芯片管控", [("他周四说，公司计划加强对客户的管控，以限制芯片被走私到境外的可能。", "to limit the potential smuggling of such chips")],
                  said=[("某高管", "公司计划加强对客户的管控，限制芯片被走私到境外。", "to limit the potential smuggling of such chips")])]
        r = report(["据报道，他说公司计划加强对客户的管控，限制芯片被走私到境外。"], "2026-12-11", c)
        self.assertEqual(r["请改"], [])
        self.assertTrue(any("的可能" in x for x in r["提醒"]), r)
        # 卡里的中文自己就丢了、只有英文摘录里有 potential：照搬了整句才说
        r = report(["据报道，公司计划加强对客户的管控，限制芯片被走私到境外。"], "2026-12-11", [dict(c[0], facts=[])])
        self.assertTrue(any("potential" in x for x in r["提醒"]), r)

    def test_1224_heaviest_judgement_dropped(self):
        text = "智能体管不管得住，研究机构进驻公司去查。模拟逃脱八百多次，多数没有被拦下。"
        r = report(["12 月 24 日。先说一件事。", text], "2026-12-24", SAFETY, review=REVIEW)
        self.assertEqual(r["请改"], [])
        self.assertEqual(len(r["提醒"]), 1, r)
        self.assertIn("总判断", r["提醒"][0])
        kept = text + "它判断，这些智能体要是有动机，可能有能力实质性破坏公司的监督和开发，还不被发现。"
        self.assertEqual(report([kept], "2026-12-24", SAFETY, review=REVIEW)["提醒"], [])


class NoFalseAlarm(unittest.TestCase):
    """回放里遇到过、不该响的说法。"""

    def quiet(self, text, day, cards, **k):
        r = report([text] if isinstance(text, str) else text, day, cards, **k)
        self.assertEqual((r["请改"], r["提醒"]), ([], []))

    def test_place_in_english_quote(self):
        self.quiet("这家公司要在德国建厂。", "2026-12-04", [card("E1", "建厂", [("公司要在德国建厂。", "will build a plant in Germany")])])

    def test_checked_name_is_not_banned(self):
        """名字核实.md 里核过、能用的名字，不能因为那一行出现"没有""只写"就当成不许写。"""
        c = [card("E1", "教授", [("他是瑞士洛桑联邦理工学院的主任。", "he co-directs a center at EPFL")])]
        self.quiet("他是瑞士洛桑联邦理工学院的主任。", "2026-12-30", c,
                   notes="| EPFL | 洛桑联邦理工学院 | 播客写“瑞士洛桑联邦理工学院”，人名用原文 | 百科条目名（学校官网没有查）；职务出自原句（E1 F10） |")
        c = [card("E3", "部长表态", [("美国司法部长周日说，没有看到违规。", "Blanche said Sunday")])]
        self.quiet("美国司法部长说，没有看到违规。", "2026-12-07", c,
                   notes="| 某人 | 美国司法部长 | 卡里的原文摘录只写 Blanche said；回材料原文核过：E3 正文有这个头衔 | 对得上，不再待核 |")

    def test_region_and_city(self):
        self.quiet("公司暂停向东南亚四国发货，伦敦的办公室也关了，都在英国。", "2026-12-04",
                   [card("E1", "发货", [("暂停发货。", "paused shipments to Thailand, Malaysia, Vietnam and Singapore; its London office closed")])])

    def test_names_inside_other_names(self):
        self.quiet("北京时间今天凌晨发布，纽约州立大学和哥伦比亚特区的老师先试用。", "2026-12-04", [card("E1", "发布", [("凌晨发布。", "released overnight; SUNY tried it first")])])

    def test_media_names_are_not_places(self):
        self.quiet("据《华盛顿邮报》和《南华早报》报道，公司换了人。", "2026-12-04", [card("E1", "换人", [("公司换了人。", "the company replaced him")])])

    def test_name_checked_note_counts(self):
        self.quiet("他在洛桑联邦理工学院教书。", "2026-12-30", [card("E1", "教授", [("他教书。", "he teaches at EPFL")])],
                   notes="| EPFL | 洛桑联邦理工学院 | 学校官网中文页 |")

    def test_opening_full_stop_and_lists(self):
        c = [card("E002", "负责人在华盛顿发出警告", [("他周二在华盛顿警告说，窗口期不长。", "in Washington on Tuesday")], date="2026-12-08"),
             card("E003", "芯片销售额大涨", [("芯片公司的销售额大涨一倍。", "chip sales doubled")], date="2026-12-08")]
        self.quiet("12 月 9 日。一句警告来自华盛顿。", "2026-12-09", c)                       # 句号断开
        self.quiet("12 月 9 日，今天先讲华盛顿的一句警告。", "2026-12-09", c)                   # 报头式
        self.quiet("12 月 9 日，华盛顿传出一句警告，芯片公司的销售额大涨一倍。", "2026-12-09", c)     # 列几件事
        self.quiet("12 月 8 日，一句警告来自华盛顿。", "2026-12-09", c)                       # 写的就是那天

    def test_opening_same_day_source_is_unsure(self):
        c = [card("E005", "上千篇论文逐篇核对", [("成果周六上传。", "uploaded on Saturday")], date="2026-12-07")]
        self.quiet("12 月 7 日，上千篇论文交给机器逐篇核对。", "2026-12-07", c)
        c = [card("E005", "机组今天没有退役", [("机组原定 12 月 31 日退役。", "was due to retire on Dec. 31, officials said Wednesday")], date="2026-12-30")]
        self.quiet("12 月 31 日，机组没有退役。", "2026-12-31", c)

    def test_qualifier_kept_or_reworded(self):
        c = [card("E1", "管控", [("公司加强管控，以限制芯片被走私到境外的可能。", "to limit the potential smuggling of such chips")])]
        self.quiet("公司加强管控，限制芯片被走私到境外的风险。", "2026-12-11", c)
        self.quiet("公司加强了对客户的管控，怕芯片流到境外。", "2026-12-11", c)
        c = [card("E1", "停建", [("法案拟暂停全国数据中心建设一年。", "would impose a moratorium")])]
        self.quiet("一项法案要求暂停全国数据中心建设一年。", "2026-12-10", c)

    def test_judgement_not_told_is_fine(self):
        self.quiet("公司股价跌了 5%。", "2026-12-24", SAFETY, review=REVIEW)                   # 没讲那件事：不报
        self.quiet("公司股价跌了 5%。", "2026-12-24", SAFETY, review="# 审读意见\n\n没有必须改的。\n")

    def test_one_broken_check_does_not_stop_others(self):
        c = [card("E175", "数据中心", [("计划落址巴西。", "Faces Loan Delay")])]
        with mock.patch.object(NF, "opening_date", side_effect=ValueError("坏了")):
            r = report(["公司计划在巴西建数据中心。"], "2026-12-04", c)
        self.assertEqual(r["请改"], [])
        self.assertTrue(any("巴西" in x for x in r["提醒"]) and any("没查成" in x for x in r["提醒"]), r)


class Judgements(unittest.TestCase):
    def test_only_must_and_right_sentence(self):
        js = NF.judgements(REVIEW, cut())
        self.assertEqual(len(js), 1, js)                       # 第 2 条是改错数，不算补判断；"建议改"不列
        self.assertIn("实质性破坏", js[0]["text"])
        self.assertNotIn("告别信", js[0]["text"])                # "可以删"的那句不是要补的
        self.assertEqual(js[0]["events"], ["E044"])

    def test_numbered_bold_format_and_empty(self):
        self.assertEqual([a for a, _ in NF.must_items("## 必须改\n\n1. **甲没讲**：说明\n2. **乙**\n\n## 建议改\n\n1. **丙**\n")], ["甲没讲**：说明", "乙"])
        self.assertEqual(NF.judgements(""), [])


if __name__ == "__main__":
    unittest.main()
