#!/usr/bin/env python3
"""预告看板的先后：写了年份就按那一年比，没写年份的按出刊那一天补（月份比出刊月小的算明年）。
2026-12-31 那期"2027 年 12 月 31 日"排在"2027 年 3 月 31 日"后面、2027-01-01 那期"2028 年 1 月 1 日"排在"2 月 23 日"后面都是对的，
组装却提醒"日期更早"（原来只看月和日）。真排反的照旧提醒。不联网、不花钱。
用法：python site/tools/test_watch_order.py"""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_issue_v3 as M  # noqa: E402


class WatchOrder(unittest.TestCase):
    def dis(self, day, *whens):
        return M.watch_disorder([{"when_zh": w} for w in whens], day)

    def test_years_written_out(self):
        self.assertEqual(self.dis(date(2026, 12, 31), "2027 年 3 月 15 日", "2027 年 3 月 31 日", "2027 年", "2027 年 12 月 31 日"), [])
        self.assertEqual(self.dis(date(2027, 1, 1), "未来几天到几周", "2 月 23 日", "2027 年底", "2028 年 1 月 1 日"), [])

    def test_next_year_in_words(self):
        self.assertEqual(self.dis(date(2026, 12, 20), "12 月 28 日", "明年 3 月 31 日", "明年 12 月"), [])

    def test_no_year_crosses_new_year(self):
        self.assertEqual(self.dis(date(2026, 12, 20), "12 月 28 日", "1 月 5 日"), [])

    def test_real_disorder_still_reported(self):
        self.assertEqual(self.dis(date(2026, 11, 2), "12 月", "11 月 4 日"), [("11 月 4 日", "12 月")])
        self.assertEqual(self.dis(date(2026, 12, 31), "2028 年 1 月 1 日", "2027 年 3 月 31 日"), [("2027 年 3 月 31 日", "2028 年 1 月 1 日")])
        self.assertEqual(self.dis(date(2026, 12, 31), "2027 年 3 月 31 日", "2027 年 3 月 15 日"), [("2027 年 3 月 15 日", "2027 年 3 月 31 日")])

    def test_guess_date_uses_written_year(self):
        d = date(2027, 1, 1)                 # 稿子没给 sort_date 时，排序也靠它
        self.assertEqual(M.guess_date("2028 年 1 月 1 日", d), date(2028, 1, 1))
        self.assertEqual(M.guess_date("2 月 23 日", d), date(2027, 2, 23))
        self.assertEqual(M.guess_date("12 月", date(2026, 11, 2)), date(2026, 12, 15))
        self.assertIsNone(M.guess_date("2027 年底", d))
        self.assertIsNone(M.guess_date("2 月 30 日", d))


if __name__ == "__main__":
    unittest.main()
