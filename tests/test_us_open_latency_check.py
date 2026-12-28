# -*- coding: utf-8 -*-
"""开盘延迟核对的结论只看数字，不访问网络。"""
import unittest

from tests._base import SFCase
from tools.us_open_latency_check import judge


class OpenLatencyVerdictTests(SFCase):
    def test_closed_market_is_not_a_delay_result(self):
        self.assertEqual(judge(False, 55, 345.85, 200000, 345.67), ("未开盘", 4))

    def test_fresh_price_that_differs_from_stale_tencent_counts_as_caught_up(self):
        self.assertEqual(judge(True, 40, 346.10, 15 * 60, 345.67), ("跟上了", 0))

    def test_fresh_clock_with_the_same_stale_price_is_not_success(self):
        self.assertEqual(judge(True, 40, 345.67, 15 * 60, 345.67), ("说不清", 3))

    def test_fifteen_minute_old_program_price_is_still_delayed(self):
        self.assertEqual(judge(True, 15 * 60, 345.67, 15 * 60, 345.67), ("仍是延时档", 2))

    def test_missing_program_price_is_a_fetch_failure(self):
        self.assertEqual(judge(True, None, None, None, None), ("拉取失败", 1))

    def test_unmatched_age_is_unclear(self):
        self.assertEqual(judge(True, 200, 10.0, None, None), ("说不清", 3))


if __name__ == "__main__":
    unittest.main()
