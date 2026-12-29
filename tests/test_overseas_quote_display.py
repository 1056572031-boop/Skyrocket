# -*- coding: utf-8 -*-
"""美股 / 港股行情链路回归：实时前缀、来源时区、交易时段与分时窗口。"""
import datetime
import json
from types import SimpleNamespace
from unittest import mock

import sf_quote as q
from tests._base import SFCase

_TZ = datetime.timezone(datetime.timedelta(hours=8))
from zoneinfo import ZoneInfo
_NY = ZoneInfo("America/New_York")
minute_primary = q._fetch_minute_primary   # discipline-ok(R5): 分时主源解析层本身是被测对象


def _hk_payload(ts="2026/12/22 10:21:07", price="350.400", pre_close="349.400"):
    fields = [""] * 78
    fields[0] = "100"
    fields[1] = "腾讯控股"
    fields[2] = "00700"
    fields[3] = price
    fields[4] = pre_close
    fields[5] = "352.200"
    fields[6] = "4000000"
    fields[30] = ts
    fields[31] = "1.000"
    fields[32] = "0.29"
    fields[33] = "352.200"
    fields[34] = "348.000"
    fields[36] = "4000000"
    fields[47] = "1.51"
    fields[48] = "633.700"
    return 'v_r_hk00700="%s";' % "~".join(fields)


def _us_payload(ts="2026-12-21 16:00:01"):
    fields = [""] * 73
    fields[1:5] = ["苹果", "AAPL.OQ", "342.01", "337.76"]
    fields[30] = ts
    fields[31:35] = ["4.25", "1.26", "342.59", "336.00"]
    return 'v_usAAPL="%s";' % "~".join(fields)


def _sina_us_payload():
    fields = [""] * 38
    fields[0] = "苹果"
    fields[1] = "342.0100"
    fields[2] = "1.26"
    fields[4] = "4.2500"
    fields[6] = "342.5900"
    fields[7] = "336.0000"
    fields[25] = "Dec 21 04:00PM EST"
    fields[26] = "337.7600"
    fields[29] = "2026"
    return 'var hq_str_gb_aapl="%s";' % ",".join(fields)


class HongKongQuoteTests(SFCase):
    def test_primary_uses_realtime_prefix_and_passes_session_freshness(self):
        now = datetime.datetime(2026, 12, 22, 10, 21, 30, tzinfo=_TZ)
        with mock.patch.object(q, "http_get", return_value=_hk_payload()) as http:
            quote = q.fetch_quote("hk00700")
            self.assertIn("q=r_hk00700", http.call_args.args[0])
        self.assertEqual(quote["price"], "350.400")
        self.assertEqual(quote["name"], "腾讯控股")
        self.assertEqual((quote["limit_up"], quote["limit_down"]), ("", ""))
        self.assertEqual(quote.source_time.isoformat(), "2026-12-22T10:21:07+08:00")
        self.assertTrue(q.quote_is_current(quote, now))

    def test_sina_fallback_uses_realtime_prefix_and_keeps_layout(self):
        raw = ('var hq_str_rt_hk00700="TENCENT,腾讯控股,352.200,349.400,352.200,348.000,'
               '350.400,1.000,0.286,350.200,350.400,1432451392.380,4087153,12.751,0.000,'
               '631.641,333.000,2026/12/22,10:21:55,30|3,N|Y|Y,0.000|0.000|0";')
        now = datetime.datetime(2026, 12, 22, 10, 22, 5, tzinfo=_TZ)
        with mock.patch.object(q, "http_get", return_value=raw) as http:
            quote = q.fetch_quote_fallback("hk00700")
            self.assertIn("list=rt_hk00700", http.call_args.args[0])
        self.assertEqual(quote["price"], "350.400")
        self.assertEqual(quote["pre_close"], "349.400")
        self.assertEqual(quote["high"], "352.200")
        self.assertEqual(quote["low"], "348.000")
        self.assertEqual(quote.source_time.isoformat(), "2026-12-22T10:21:55+08:00")
        self.assertTrue(q.quote_is_current(quote, now))

    def test_friday_close_is_current_on_weekend_and_monday_preopen(self):
        quote = q.QuoteData({"price": "350.400"}, "2026/12/18 16:08:00", source_code="hk00700")
        saturday = datetime.datetime(2026, 12, 19, 11, 0, tzinfo=_TZ)
        monday_preopen = datetime.datetime(2026, 12, 21, 9, 0, tzinfo=_TZ)
        self.assertTrue(q.quote_is_current(quote, saturday))
        self.assertTrue(q.quote_is_current(quote, monday_preopen))

    def test_old_close_is_not_current_after_following_sessions_close(self):
        quote = q.QuoteData({"price": "350.400"}, "2026/12/18 16:08:00", source_code="hk00700")
        later_evening = datetime.datetime(2026, 12, 24, 17, 0, tzinfo=_TZ)
        self.assertFalse(q.quote_is_current(quote, later_evening))

    def test_after_close_keeps_same_day_close(self):
        quote = q.QuoteData({"price": "350.400"}, "2026/12/22 16:08:00", source_code="hk00700")
        evening = datetime.datetime(2026, 12, 22, 18, 0, tzinfo=_TZ)
        self.assertTrue(q.quote_is_current(quote, evening))

    def test_transition_into_closing_auction_keeps_recent_quote(self):
        quote = q.QuoteData({"price": "350.400"}, "2026/12/22 15:59:45", source_code="hk00700")
        auction_start = datetime.datetime(2026, 12, 22, 16, 1, 30, tzinfo=_TZ)
        self.assertTrue(q.quote_is_current(quote, auction_start))


class UnitedStatesQuoteTests(SFCase):
    def test_primary_timestamp_is_new_york_time(self):
        with mock.patch.object(q, "http_get", return_value=_us_payload()):
            quote = q.fetch_quote("usaapl")
        self.assertEqual(quote["price"], "342.01")
        self.assertEqual(quote.source_time.isoformat(), "2026-12-22T05:00:01+08:00")
        daytime = datetime.datetime(2026, 12, 22, 10, 0, tzinfo=_TZ)
        self.assertTrue(q.quote_is_current(quote, daytime))

    def test_sina_us_fallback_layout_is_parsed(self):
        with mock.patch.object(q, "http_get", return_value=_sina_us_payload()) as http:
            quote = q.fetch_quote_fallback("usaapl")
            self.assertIn("list=gb_aapl", http.call_args.args[0])
        self.assertEqual(quote["name"], "苹果")
        self.assertEqual(quote["price"], "342.01")
        self.assertEqual(quote["pre_close"], "337.7600")
        self.assertAlmostEqual(float(quote["pct"]), (342.01 - 337.76) / 337.76 * 100, places=6)
        self.assertEqual(quote["high"], "342.5900")
        self.assertEqual(quote["low"], "336.0000")
        self.assertEqual(quote.source_time.isoformat(), "2026-12-22T05:00:00+08:00")

    def test_same_day_delayed_quote_stays_current_past_fifteen_minutes(self):
        now = datetime.datetime(2026, 12, 22, 23, 0, tzinfo=_TZ)
        stamp = datetime.datetime(2026, 12, 22, 9, 44, tzinfo=_NY)
        quote = q.QuoteData({"price": "342.01"}, stamp.strftime("%Y-%m-%d %H:%M:%S"), source_code="usAAPL")
        self.assertTrue(q.quote_is_current(quote, now))

    def test_short_sina_row_has_no_extended_print(self):
        self.assertEqual(q._sina_us_extended_time([""] * 10), ("", ""))  # discipline-ok(R5): 盘前价解析没有公开入口

    def test_newer_extended_print_replaces_the_delayed_regular_close(self):
        fields = [""] * 38
        fields[0] = "苹果"
        fields[1] = "345.67"
        fields[6] = "345.83"
        fields[7] = "342.60"
        fields[21] = "345.54"
        fields[24] = "Dec 27 10:36PM EST"
        fields[25] = "Dec 24 01:00PM EST"
        fields[26] = "342.43"
        fields[29] = "2026"
        raw = 'var hq_str_gb_aapl="%s";' % ",".join(fields)
        now = datetime.datetime(2026, 12, 28, 11, 36, 20, tzinfo=_TZ)
        with mock.patch.object(q, "http_get", return_value=raw), \
                mock.patch.object(q, "_beijing_now", return_value=now):
            quote = q.fetch_quote("usaapl")
        self.assertEqual(quote["price"], "345.54")
        self.assertEqual(quote.source_time.isoformat(), "2026-12-28T11:36:00+08:00")
        self.assertAlmostEqual(float(quote["change"]), 345.54 - 342.43, places=6)
        self.assertTrue(q.quote_is_current(quote, now))
        self.assertEqual(q.get_last_quote_source(), "sina")

    def _extended_payload(self, regular, extended, regular_clock, extended_clock):
        fields = [""] * 38
        fields[0] = "苹果"
        fields[1] = regular
        fields[21] = extended
        fields[24] = extended_clock
        fields[25] = regular_clock
        fields[26] = "342.43"
        fields[29] = "2026"
        return 'var hq_str_gb_aapl="%s";' % ",".join(fields)

    def test_open_session_uses_todays_newer_extended_print(self):
        # 纽约 10:00，常规交易正在进行。更新的那一笔如果是今天的，就不要停在延时价上。
        now = datetime.datetime(2026, 12, 22, 23, 0, tzinfo=_TZ)
        raw = self._extended_payload("345.67", "346.10", "Dec 22 09:45AM EST", "Dec 22 09:58AM EST")
        with mock.patch.object(q, "http_get", return_value=raw), \
                mock.patch.object(q, "_beijing_now", return_value=now):
            quote = q.fetch_quote_fallback("usaapl")
        self.assertEqual(quote["price"], "346.10")
        self.assertEqual(quote.source_time.isoformat(), "2026-12-22T22:58:00+08:00")
        self.assertTrue(q.quote_is_current(quote, now))

    def test_open_session_ignores_yesterdays_extended_print(self):
        now = datetime.datetime(2026, 12, 22, 23, 0, tzinfo=_TZ)
        raw = self._extended_payload("345.67", "345.54", "Dec 22 09:45AM EST", "Dec 21 10:36PM EST")
        with mock.patch.object(q, "http_get", return_value=raw), \
                mock.patch.object(q, "_beijing_now", return_value=now):
            quote = q.fetch_quote_fallback("usaapl")
        self.assertEqual(quote["price"], "345.67")
        self.assertEqual(quote.source_time.isoformat(), "2026-12-22T22:45:00+08:00")

    def test_older_extended_print_does_not_replace_regular_price(self):
        now = datetime.datetime(2026, 12, 22, 23, 0, tzinfo=_TZ)
        raw = self._extended_payload("345.67", "345.20", "Dec 22 09:45AM EST", "Dec 22 09:20AM EST")
        with mock.patch.object(q, "http_get", return_value=raw), \
                mock.patch.object(q, "_beijing_now", return_value=now):
            quote = q.fetch_quote_fallback("usaapl")
        self.assertEqual(quote["price"], "345.67")

    def test_regular_session_delayed_quote_is_current_but_expires_later(self):
        now = datetime.datetime(2026, 12, 22, 23, 0, tzinfo=_TZ)   # 纽约 10:00 EST
        fresh = q.QuoteData({"price": "342.01"}, "2026-12-22 09:50:00", source_code="usAAPL")
        expired = q.QuoteData({"price": "342.01"}, "2026-12-22 09:40:00", source_code="usAAPL")
        self.assertTrue(q.quote_is_current(fresh, now))
        self.assertFalse(q.quote_is_current(expired, now))

    def test_open_grace_keeps_prior_close_until_delayed_feed_arrives(self):
        prior_close = q.QuoteData({"price": "342.01"}, "2026-12-21 16:00:00", source_code="usAAPL")
        early = datetime.datetime(2026, 12, 22, 22, 35, tzinfo=_TZ)   # 纽约 09:35 EST
        late = datetime.datetime(2026, 12, 22, 23, 0, tzinfo=_TZ)    # 纽约 10:00 EST
        self.assertTrue(q.quote_is_current(prior_close, early))
        self.assertFalse(q.quote_is_current(prior_close, late))


class SinaUsFallbackRejectionTests(SFCase):
    def _payload(self, **overrides):
        fields = [""] * 38
        fields[0] = "苹果"
        fields[1] = "342.01"
        fields[25] = "Dec 21 04:00PM EST"
        fields[26] = "337.76"
        fields[29] = "2026"
        for key, value in overrides.items():
            fields[int(key[1:])] = value
        return 'var hq_str_gb_aapl="%s";' % ",".join(fields)

    def test_incomplete_and_invalid_us_payloads_are_rejected(self):
        cases = [
            'var hq_str_gb_aapl="苹果,342.01";',
            self._payload(f1="nan"),
            self._payload(f25=""),
            self._payload(f25="Xxx 21 04:00PM EST"),
            self._payload(f25="Dec 21 0400PM EST"),
            self._payload(f25="Feb 30 04:00PM EST"),
            self._payload(f29="20"),
        ]
        for raw in cases:
            with self.subTest(raw=raw[:40]), mock.patch.object(q, "http_get", return_value=raw):
                with self.assertRaises(q.QuoteDataError):
                    q.fetch_quote_fallback("usaapl")

    def test_midnight_and_noon_us_timestamps_convert_from_new_york(self):
        with mock.patch.object(q, "http_get", return_value=self._payload(f25="Dec 21 12:00AM EST")):
            midnight = q.fetch_quote_fallback("usaapl")
        self.assertEqual(midnight.source_time.isoformat(), "2026-12-21T13:00:00+08:00")
        with mock.patch.object(q, "http_get", return_value=self._payload(f25="Dec 21 12:00PM EST")):
            noon = q.fetch_quote_fallback("usaapl")
        self.assertEqual(noon.source_time.isoformat(), "2026-12-22T01:00:00+08:00")


class OverseasSessionTests(SFCase):
    def test_hk_market_status_covers_session_labels(self):
        def status(hour, minute, day=22):
            when = datetime.datetime(2026, 12, day, hour, minute, tzinfo=_TZ)
            return q.market_status(when, "hk00700")

        self.assertEqual(status(9, 0)[0], "未开盘")
        self.assertIsNone(status(10, 0))
        self.assertEqual(status(12, 30)[0], "午间休市")
        self.assertIsNone(status(14, 0))
        self.assertEqual(status(16, 30)[0], "已收盘")
        self.assertEqual(status(10, 0, day=26)[0], "休市")

    def test_market_status_renders_market_session_auction_labels(self):
        hk = datetime.datetime(2026, 12, 22, 16, 5, tzinfo=_TZ)
        a_end = datetime.datetime(2026, 12, 22, 9, 27, tzinfo=_TZ)
        self.assertEqual(q.market_status(hk, "hk00700")[0], "收市竞价")
        self.assertEqual(q.market_status(a_end, "sh600519")[0], "竞价结束")

        when = datetime.datetime(2026, 12, 22, 9, 20, tzinfo=_TZ)
        with mock.patch.object(q, "auction_status", return_value="集合竞价"):
            self.assertEqual(q.market_status(when, "sh600519")[0], "集合竞价")
        with mock.patch.object(q, "auction_status", return_value="竞价结束"):
            self.assertEqual(q.market_status(when, "sh600519")[0], "竞价结束")

    def test_market_status_a_share_auction_end_label_is_rendered(self):
        when = datetime.datetime(2026, 12, 22, 9, 27, tzinfo=_TZ)
        with mock.patch.object(q, "auction_status", return_value="竞价结束"):
            self.assertEqual(q.market_status(when, "sh600519")[0], "竞价结束")

    def test_us_market_status_before_new_york_open(self):
        preopen = datetime.datetime(2026, 12, 22, 22, 0, tzinfo=_TZ)   # 纽约 09:00 EST
        self.assertEqual(q.market_status(preopen, "usAAPL")[0], "未开盘")
        self.assertFalse(q._is_trading_time(preopen, "usAAPL"))  # discipline-ok(R5): 时段判定本身是被测对象

    def test_market_session_names_a_share_auction_phases(self):
        auction = datetime.datetime(2026, 12, 22, 9, 20, tzinfo=_TZ)
        auction_end = datetime.datetime(2026, 12, 22, 9, 27, tzinfo=_TZ)
        self.assertEqual(q.market_session("sh600519", auction).phase, "auction")
        self.assertEqual(q.market_session("sh600519", auction_end).phase, "auction_end")

        holiday = datetime.datetime(2026, 12, 25, 10, 0, tzinfo=_TZ)
        close = q.QuoteData({"price": "350.400"}, "2026/12/24 16:08:00", source_code="hk00700")
        self.assertFalse(q._is_trading_time(holiday, "hk00700"))  # discipline-ok(R5): 会话判定本身是被测对象
        self.assertEqual(q.market_status(holiday, "hk00700")[0], "休市")
        # 全日休市仍展示上一交易日收市价。当成“不是当下行情”丢掉后，界面会报网络异常。
        self.assertTrue(q.quote_is_current(close, holiday))

    def test_us_weekday_holiday_is_closed_and_not_current(self):
        holiday = datetime.datetime(2026, 12, 25, 23, 0, tzinfo=_TZ)  # 纽约 10:00 EST
        close = q.QuoteData({"price": "342.01"}, "2026-12-24 16:00:00", source_code="usAAPL")
        self.assertFalse(q._is_trading_time(holiday, "usAAPL"))  # discipline-ok(R5): 会话判定本身是被测对象
        self.assertEqual(q.market_status(holiday, "usAAPL")[0], "休市")
        self.assertFalse(q.quote_is_current(close, holiday))

    def test_us_holiday_calendar_covers_2026_2027_weekdays(self):
        for iso in (
            "2026-01-19", "2026-02-16", "2026-05-25", "2026-07-03", "2026-09-07", "2026-11-26",
            "2027-01-18", "2027-02-15", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06",
            "2027-11-25", "2027-12-24",
        ):
            with self.subTest(iso=iso):
                day = datetime.date.fromisoformat(iso)
                self.assertFalse(q.market_trading_day("usAAPL", day))  # discipline-ok(R5): 市场假期辅助逻辑
                when = datetime.datetime(day.year, day.month, day.day, 10, 0, tzinfo=_NY)
                self.assertEqual(q.market_session("usAAPL", when).phase, "holiday")
                self.assertEqual(q.market_status(when, "usAAPL")[0], "休市")

    def test_us_holiday_quote_is_not_current_on_holiday(self):
        for iso in ("2026-01-19", "2026-05-25", "2026-09-07", "2026-11-26"):
            day = datetime.date.fromisoformat(iso)
            when = datetime.datetime(day.year, day.month, day.day, 10, 0, tzinfo=_NY)
            quote = q.QuoteData({"price": "100.00"}, f"{(day - datetime.timedelta(days=1)).isoformat()} 16:00:00", source_code="usAAPL")
            with self.subTest(iso=iso):
                self.assertFalse(q._is_trading_time(when, "usAAPL"))  # discipline-ok(R5): 会话判定本身是被测对象
                self.assertFalse(q.quote_is_current(quote, when))

    def test_us_early_close_days_stop_at_new_york_1300(self):
        for iso, pre, post in (
            ("2026-11-27", (12, 59), (13, 1)),
            ("2026-12-24", (12, 59), (13, 1)),
            ("2027-11-26", (12, 59), (13, 1)),
        ):
            day = datetime.date.fromisoformat(iso)
            with self.subTest(iso=iso):
                before = datetime.datetime(day.year, day.month, day.day, pre[0], pre[1], tzinfo=_NY)
                after = datetime.datetime(day.year, day.month, day.day, post[0], post[1], tzinfo=_NY)
                self.assertTrue(q._is_trading_time(before, "usAAPL"))  # discipline-ok(R5): 时段判定本身是被测对象
                self.assertEqual(q.market_session("usAAPL", before).phase, "regular")
                self.assertEqual(q.market_session("usAAPL", before).clear_at.astimezone(_NY).strftime("%H:%M:%S"), "13:00:30")
                self.assertFalse(q._is_trading_time(after, "usAAPL"))  # discipline-ok(R5): 同上
                self.assertEqual(q.market_session("usAAPL", after).phase, "closed")
                self.assertEqual(q.market_clear_at("usAAPL", day).astimezone(_NY).strftime("%H:%M:%S"), "13:00:30")

    def test_us_quote_is_not_current_more_than_four_days_old(self):
        quote = q.QuoteData({"price": "100.00"}, "2026-10-12 16:00:00", source_code="usAAPL")
        now = datetime.datetime(2026, 10, 18, 10, 0, tzinfo=_TZ)
        self.assertFalse(q.quote_is_current(quote, now))

    def test_us_quote_is_not_current_when_a_trading_day_separates_it(self):
        quote = q.QuoteData({"price": "100.00"}, "2026-10-15 16:00:00", source_code="usAAPL")
        now = datetime.datetime(2026, 10, 18, 10, 0, tzinfo=_TZ)
        self.assertFalse(q.quote_is_current(quote, now))

    def test_market_session_exposes_clear_time_for_overseas_markets(self):
        hk = q.market_session("hk00700", datetime.datetime(2026, 12, 22, 15, 30, tzinfo=_TZ))
        us = q.market_session("usAAPL", datetime.datetime(2026, 12, 22, 23, 0, tzinfo=_TZ))
        self.assertTrue(hk.is_trading)
        self.assertEqual(hk.phase, "regular")
        self.assertEqual(hk.clear_at.isoformat(), "2026-12-22T16:10:30+08:00")
        self.assertTrue(us.is_trading)
        self.assertEqual(us.phase, "regular")
        self.assertEqual(us.clear_at.isoformat(), "2026-12-23T05:00:30+08:00")

    def test_market_session_covers_hk_auction_and_a_share_auction_phases(self):
        hk_auction = q.market_session("hk00700", datetime.datetime(2026, 12, 22, 16, 5, tzinfo=_TZ))
        self.assertEqual(hk_auction.phase, "auction")
        self.assertFalse(hk_auction.is_trading)
        a_auction_end = q.market_session("sh600519", datetime.datetime(2026, 12, 22, 9, 27, tzinfo=_TZ))
        self.assertEqual(a_auction_end.phase, "auction_end")
        a_lunch = q.market_session("sh600519", datetime.datetime(2026, 12, 22, 12, 0, tzinfo=_TZ))
        self.assertEqual(a_lunch.phase, "lunch")

    def test_unknown_market_holiday_falls_back_to_weekday_rule(self):
        self.assertFalse(q._market_holiday("unknown", datetime.date(2026, 12, 22)))  # discipline-ok(R5): 市场会话辅助函数是本测试的被测对象。

    def test_market_date_helpers_accept_iso_strings(self):
        self.assertTrue(q.market_trading_day("hk00700", "2026-12-22"))
        self.assertEqual(q.market_clear_at("usAAPL", "2026-12-22").isoformat(),
                         "2026-12-23T05:00:30+08:00")

    def test_hk_holiday_keeps_last_close_for_lenovo_and_wuxi(self):
        holiday = datetime.datetime(2026, 12, 25, 11, 15, tzinfo=_TZ)
        for code, price in (("hk00992", "18.930"), ("hk02269", "52.500")):
            with self.subTest(code=code):
                close = q.QuoteData({"price": price}, "2026/12/24 11:59:59", source_code=code)
                self.assertFalse(q._is_trading_time(holiday, code))  # discipline-ok(R5): 会话判定本身是被测对象
                self.assertEqual(q.market_status(holiday, code)[0], "休市")
                self.assertTrue(q.quote_is_current(close, holiday))
                self.assertIs(q.ensure_current_quote(code, close, holiday), close)

    def test_hk_christmas_eve_afternoon_is_closed(self):
        morning = datetime.datetime(2026, 12, 24, 10, 30, tzinfo=_TZ)
        afternoon = datetime.datetime(2026, 12, 24, 15, 30, tzinfo=_TZ)
        noon_close = q.QuoteData({"price": "18.930"}, "2026/12/24 11:59:59", source_code="hk00992")
        fresh = q.QuoteData({"price": "18.800"}, "2026/12/24 10:29:30", source_code="hk00992")
        stale = q.QuoteData({"price": "18.100"}, "2026/12/24 09:30:00", source_code="hk00992")
        self.assertTrue(q._is_trading_time(morning, "hk00992"))  # discipline-ok(R5): 时段判定本身是被测对象
        self.assertTrue(q.quote_is_current(fresh, morning))
        self.assertFalse(q.quote_is_current(stale, morning))
        self.assertFalse(q._is_trading_time(afternoon, "hk00992"))  # discipline-ok(R5): 同上
        self.assertEqual(q.market_status(afternoon, "hk00992")[0], "已收盘")
        self.assertTrue(q.quote_is_current(noon_close, afternoon))

    def test_hk_afternoon_session_extends_to_1600(self):
        afternoon = datetime.datetime(2026, 12, 22, 15, 30, tzinfo=_TZ)
        self.assertTrue(q._is_trading_time(afternoon, "hk00700"))  # discipline-ok(R5): 时段判定本身是被测对象
        self.assertIsNone(q.market_status(afternoon, "hk00700"))
        self.assertFalse(q._is_trading_time(afternoon, "sh600519"))  # discipline-ok(R5): 同上，A 股 15:00 已收盘

    def test_us_trading_time_follows_new_york_session(self):
        session = datetime.datetime(2026, 12, 22, 23, 0, tzinfo=_TZ)   # 纽约 10:00 EST
        daytime = datetime.datetime(2026, 12, 22, 10, 0, tzinfo=_TZ)   # 纽约前一日 21:00
        weekend = datetime.datetime(2026, 12, 19, 23, 0, tzinfo=_TZ)   # 周六
        self.assertTrue(q._is_trading_time(session, "usAAPL"))  # discipline-ok(R5): 时段判定本身是被测对象
        self.assertIsNone(q.market_status(session, "usAAPL"))
        self.assertFalse(q._is_trading_time(daytime, "usAAPL"))  # discipline-ok(R5): 同上
        self.assertEqual(q.market_status(daytime, "usAAPL")[0], "已收盘")
        self.assertFalse(q._is_trading_time(weekend, "usAAPL"))  # discipline-ok(R5): 同上
        self.assertEqual(q.market_status(weekend, "usAAPL")[0], "休市")

    def test_us_session_change_boundary_uses_new_york_clock(self):
        before = datetime.datetime(2026, 12, 22, 22, 29, 50, tzinfo=_TZ)
        self.assertAlmostEqual(q.seconds_to_session_change(before, "usAAPL"), 10.0, places=3)
        mid = datetime.datetime(2026, 12, 22, 23, 0, 30, tzinfo=_TZ)
        self.assertAlmostEqual(q.seconds_to_session_change(mid, "usAAPL"),
                               6 * 3600 + 30, places=3)

    def test_us_holiday_skips_to_next_session_boundary(self):
        holiday = datetime.datetime(2026, 11, 26, 12, 0, tzinfo=_NY)
        self.assertGreater(q.seconds_to_session_change(holiday, "usAAPL"), 0)

    def test_hk_session_change_boundaries(self):
        before_open = datetime.datetime(2026, 12, 22, 9, 29, 50, tzinfo=_TZ)
        lunch_start = datetime.datetime(2026, 12, 22, 12, 0, 30, tzinfo=_TZ)
        self.assertAlmostEqual(q.seconds_to_session_change(before_open, "hk00700"), 10.0, places=3)
        self.assertAlmostEqual(q.seconds_to_session_change(lunch_start, "hk00700"), 30.0, places=3)

    def test_window_trading_time_uses_current_stock_market(self):
        from stock_float_window import FloatWindow
        afternoon = datetime.datetime(2026, 12, 22, 15, 30, tzinfo=_TZ)
        self.assertTrue(FloatWindow._is_trading_time(SimpleNamespace(code="hk00700"), afternoon))  # discipline-ok(R5): 主窗绑定层本身是被测对象
        self.assertFalse(FloatWindow._is_trading_time(SimpleNamespace(code="sh600519"), afternoon))  # discipline-ok(R5): 同上

    def test_market_today_uses_market_local_date(self):
        # 北京 2026-12-22 10:00 = 纽约 2026-12-21 21:00
        now = datetime.datetime(2026, 12, 22, 10, 0, tzinfo=_TZ)
        self.assertEqual(q.market_today("usAAPL", now), "2026-12-21")
        self.assertEqual(q.market_today("hk00700", now), "2026-12-22")
        self.assertEqual(q.market_today("sh600519", now), "2026-12-22")


class OverseasMinuteWindowTests(SFCase):
    def test_hk_minute_keeps_points_until_1600(self):
        rows = ["0930 352.20 1000 352200", "1500 350.00 2000 700000", "1600 351.00 3000 1053000"]
        raw = json.dumps({"data": {"hk00700": {"data": {"date": "20261222", "data": rows}}}})
        now = datetime.datetime(2026, 12, 22, 16, 30, tzinfo=_TZ)
        with mock.patch.object(q, "http_get", return_value=raw), \
                mock.patch.object(q, "_beijing_now", return_value=now):
            points = minute_primary("hk00700")
        self.assertEqual([p[0] for p in points], ["0930", "1500", "1600"])
        self.assertEqual(points.day, "2026-12-22")

    def test_us_minute_uses_new_york_clock_after_close(self):
        rows = ["0930 336.00 100", "1600 342.01 39085316"]
        raw = json.dumps({"data": {"usAAPL": {"data": {"date": "", "data": rows}}}})
        now = datetime.datetime(2026, 12, 22, 10, 0, tzinfo=_TZ)   # 纽约 12-21 21:00
        with mock.patch.object(q, "http_get", return_value=raw), \
                mock.patch.object(q, "_beijing_now", return_value=now):
            points = minute_primary("usAAPL")
        self.assertEqual([p[0] for p in points], ["0930", "1600"])

    def test_single_us_close_point_is_marked_degraded(self):
        points = q.MinutePoints([("1600", 342.01, None)], day="")
        self.assertTrue(q.minute_points_degraded("usAAPL", points))
        self.assertFalse(q.minute_points_degraded("hk00700", points))
        self.assertFalse(q.minute_points_degraded("sh600519", points))

    def test_single_us_intraday_point_is_marked_degraded_during_session(self):
        points = q.MinutePoints([("1048", 342.79, None)], day="")
        now = datetime.datetime(2026, 12, 22, 23, 50, tzinfo=_TZ)
        with mock.patch.object(q, "_beijing_now", return_value=now):
            self.assertTrue(q.minute_points_degraded("usAAPL", points))

    def test_single_us_point_is_not_marked_degraded_outside_session(self):
        points = q.MinutePoints([("1048", 342.79, None)], day="")
        now = datetime.datetime(2026, 12, 23, 5, 10, tzinfo=_TZ)
        with mock.patch.object(q, "_beijing_now", return_value=now):
            self.assertFalse(q.minute_points_degraded("usAAPL", points))

    def test_single_us_point_survives_market_session_error(self):
        points = q.MinutePoints([("1048", 342.79, None)], day="")
        with mock.patch.object(q, "market_session", side_effect=RuntimeError("clock")):
            self.assertFalse(q.minute_points_degraded("usAAPL", points))

    def test_us_early_close_fallback_uses_1300_cutoff(self):
        import json
        keep = datetime.datetime(2026, 11, 27, 12, 59, tzinfo=_NY)
        drop = datetime.datetime(2026, 11, 27, 13, 1, tzinfo=_NY)
        raw = json.dumps({"data": {"trends": [
            "%s,1,341.0,1,1,1,1,341.0" % keep.astimezone(_TZ).strftime("%Y-%m-%d %H:%M"),
            "%s,1,342.0,1,1,1,1,342.0" % drop.astimezone(_TZ).strftime("%Y-%m-%d %H:%M"),
        ]}})
        now = datetime.datetime(2026, 11, 27, 13, 1, tzinfo=_NY)
        with mock.patch.object(q, "http_get", return_value=raw), \
                mock.patch.object(q, "_beijing_now", return_value=now):
            points = q.fetch_minute_fallback("usAAPL")
        self.assertEqual([p[0] for p in points], ["12:59"])

    def test_us_minute_trims_to_new_york_session_minute(self):
        rows = ["0930 336.00 100", "1000 340.00 200", "1600 342.01 300"]
        raw = json.dumps({"data": {"usAAPL": {"data": {"date": "", "data": rows}}}})
        now = datetime.datetime(2026, 12, 22, 23, 0, tzinfo=_TZ)   # 纽约 10:00 EST 盘中
        with mock.patch.object(q, "http_get", return_value=raw), \
                mock.patch.object(q, "_beijing_now", return_value=now):
            points = minute_primary("usAAPL")
        self.assertEqual([p[0] for p in points], ["0930", "1000"])


class OverseasChartAxisTests(SFCase):
    def test_hk_axis_spans_330_minutes_with_lunch_pinned(self):
        from sf_ui_render import _chart_minute_offset, chart_session_profile
        self.assertEqual(_chart_minute_offset("0930", 0, 10, "hk00700"), 0)
        self.assertEqual(_chart_minute_offset("1200", 0, 10, "hk00700"), 150)
        self.assertEqual(_chart_minute_offset("1230", 0, 10, "hk00700"), 150)
        self.assertEqual(_chart_minute_offset("1300", 0, 10, "hk00700"), 150)
        self.assertEqual(_chart_minute_offset("1600", 0, 10, "hk00700"), 330)
        self.assertEqual(chart_session_profile("hk00700")[1], 330)

    def test_us_axis_spans_390_minutes_without_lunch_gap(self):
        from sf_ui_render import _chart_minute_offset, chart_session_profile
        self.assertEqual(_chart_minute_offset("0930", 0, 10, "usaapl"), 0)
        self.assertEqual(_chart_minute_offset("1200", 0, 10, "usaapl"), 150)
        self.assertEqual(_chart_minute_offset("1600", 0, 10, "usaapl"), 390)
        self.assertEqual(chart_session_profile("usaapl")[1], 390)

    def test_a_share_axis_is_unchanged(self):
        from sf_ui_render import _chart_minute_offset
        self.assertEqual(_chart_minute_offset("0930", 0, 10), 0)
        self.assertEqual(_chart_minute_offset("1130", 0, 10), 120)
        self.assertEqual(_chart_minute_offset("1300", 0, 10), 120)
        self.assertEqual(_chart_minute_offset("1500", 0, 10), 240)

class UnitedStatesLiveGapTests(SFCase):
    def _http(self, sina, tencent):
        def http(url, *args, **kwargs):
            if "sinajs" in url:
                return sina
            return tencent
        return http

    def test_zero_sina_quote_uses_tencent_and_keeps_internal_code(self):
        fields = [""] * 38
        fields[0] = "BRKB"
        fields[1] = "0.0000"
        fields[25] = "Dec 28 09:10AM EST"
        fields[26] = "0.0000"
        fields[29] = "2026"
        sina = 'var hq_str_gb_brkb="%s";' % ",".join(fields)
        now = datetime.datetime(2026, 12, 28, 22, 55, 20, tzinfo=_TZ)
        with mock.patch.object(q, "http_get", side_effect=self._http(sina, _us_payload("2026-12-28 09:55:00"))), \
                mock.patch.object(q, "_beijing_now", return_value=now):
            quote = q.fetch_quote("usbrk.b")
        self.assertEqual(quote["price"], "342.01")
        self.assertEqual(quote["code"], "usbrk.b")
        self.assertEqual(q.get_last_quote_source(), "tencent")

    def test_sina_minute_curve_used_when_eastmoney_is_down(self):
        primary = json.dumps({"data": {"usBRK.B": {"data": {"date": "", "data": ["1032 589.5 1"]}}}})
        sina = ('var({"minline_1":[{"first_min":["2026-12-28","09:30:00","587.84","589.08","100"],'
                '"other_min":[["589.10","10"],["589.50","10"]]}]});')
        now = datetime.datetime(2026, 12, 28, 22, 32, tzinfo=_TZ)

        def http(url, *args, **kwargs):
            if "eastmoney" in url:
                raise ConnectionError("down")
            if "Minline" in url:
                self.assertIn("symbol=brk.b", url)
                return sina
            return primary

        q._us_minute_secid.clear()  # discipline-ok(R5): 段位缓存没有公开清空口
        q._us_minute_series.clear()  # discipline-ok(R5): 曲线缓存没有公开清空口
        q._us_minute_secid_dead.clear()  # discipline-ok(R5): 同上
        with mock.patch.object(q, "http_get", side_effect=http), \
                mock.patch.object(q, "_beijing_now", return_value=now):
            points = q.fetch_minute("usbrk.b")
        self.assertEqual([point[0] for point in points], ["09:30", "09:31", "09:32"])
        self.assertEqual(points.day, "2026-12-28")

    def test_brkb_search_retries_the_dotted_ticker(self):
        def http(url, *args, **kwargs):
            text = str(url).lower()
            if "brk.b" in text or "brk%2eb" in text:
                return 'v_hint="us~brk.b~Berkshire~x~GP";'
            return 'v_hint="N";'

        with mock.patch.object(q, "http_get", side_effect=http), \
                mock.patch.object(q, "eastmoney_search_bj", return_value=[]):
            rows = q.search_stocks("brkb")
        self.assertEqual(rows[0][0], "usbrk.b")



class UnitedStatesBranchTests(SFCase):
    """改动行必须真的被跑到：废报价、空曲线、坏分时包。"""

    def setUp(self):
        super().setUp()
        self._secid = dict(q._us_minute_secid)  # discipline-ok(R5): 段位缓存没有公开读写口
        self._dead = dict(q._us_minute_secid_dead)  # discipline-ok(R5): 冷却缓存没有公开读写口
        self._series = dict(q._us_minute_series)  # discipline-ok(R5): 曲线缓存没有公开读写口
        q._us_minute_secid.clear()  # discipline-ok(R5): 段位缓存没有公开清空口
        q._us_minute_secid_dead.clear()  # discipline-ok(R5): 同上
        q._us_minute_series.clear()  # discipline-ok(R5): 曲线缓存没有公开清空口

    def tearDown(self):
        q._us_minute_secid.clear()  # discipline-ok(R5): 还回这条用例开始前的缓存
        q._us_minute_secid.update(self._secid)  # discipline-ok(R5): 段位缓存没有公开读写口
        q._us_minute_secid_dead.clear()  # discipline-ok(R5): 同上
        q._us_minute_secid_dead.update(self._dead)  # discipline-ok(R5): 冷却缓存没有公开读写口
        q._us_minute_series.clear()  # discipline-ok(R5): 同上
        q._us_minute_series.update(self._series)  # discipline-ok(R5): 曲线缓存没有公开读写口
        super().tearDown()

    def test_previous_trading_day_skips_the_weekend_and_then_stops(self):
        monday = datetime.date(2026, 12, 28)
        self.assertEqual(q._previous_us_trading_day(monday), datetime.date(2026, 12, 24))  # discipline-ok(R5): 上一交易日函数本身是被测对象
        with mock.patch.object(q, "_market_holiday", return_value=True):
            self.assertEqual(
                q._previous_us_trading_day(monday),  # discipline-ok(R5): 上一交易日函数本身是被测对象
                monday - datetime.timedelta(days=11))

    def test_bad_beijing_clock_does_not_invent_a_new_york_minute(self):
        self.assertEqual(q._beijing_text_to_new_york("not-a-time"), ("", ""))  # discipline-ok(R5): 时区换算本身是被测对象

    def test_unusable_sina_quote_is_not_used_when_tencent_is_down(self):
        dead = {"price": "0", "timestamp": ""}
        with mock.patch.object(q, "fetch_quote_fallback", return_value=dead), \
                mock.patch.object(q, "_fetch_quote_primary", side_effect=q.QuoteDataError("bad")):
            with self.assertRaises(q.QuoteDataError):
                q.fetch_quote("usbrk.b")
        with mock.patch.object(q, "fetch_quote_fallback", return_value=dead), \
                mock.patch.object(q, "_fetch_quote_primary", side_effect=ConnectionError("down")):
            with self.assertRaises(ConnectionError):
                q.fetch_quote("usaapl")

    def test_cached_eastmoney_segment_and_empty_answers(self):
        q._us_minute_secid_dead["brk.b"] = 10**12  # discipline-ok(R5): 判据就是这段冷却
        self.assertEqual(q._load_minute_trends("usbrk.b"), [])  # discipline-ok(R5): 分时段位选择本身是被测对象
        q._us_minute_secid_dead.clear()  # discipline-ok(R5): 接着测有缓存的段位
        q._us_minute_secid["brk.b"] = "105.brk.b"  # discipline-ok(R5): 同上
        with mock.patch.object(q, "http_get", return_value='{"data":{"trends":["2026-12-28 22:30,1,1,1"]}}'):
            self.assertEqual(q._load_minute_trends("usbrk.b"), ["2026-12-28 22:30,1,1,1"])  # discipline-ok(R5): 分时段位选择本身是被测对象

        def empty(url, *args, **kwargs):
            if "105.brk.b" in url:
                raise ConnectionError("cached down")
            return '{"data":{"trends":[]}}'

        with mock.patch.object(q, "http_get", side_effect=empty):
            self.assertEqual(q._load_minute_trends("usbrk.b"), [])  # discipline-ok(R5): 分时段位选择本身是被测对象
        self.assertEqual(q._us_minute_secid.get("brk.b"), "105.brk.b")  # discipline-ok(R5): 段位缓存没有公开读写口
        q._us_minute_secid["brk.b"] = "106.brk.b"  # discipline-ok(R5): 空包要忘掉这个段位
        with mock.patch.object(q, "http_get", return_value='{"data":{"trends":[]}}'):
            self.assertEqual(q._load_minute_trends("usbrk.b"), [])  # discipline-ok(R5): 分时段位选择本身是被测对象
        self.assertGreater(q._us_minute_secid_dead.get("brk.b", 0), 0)  # discipline-ok(R5): 冷却缓存没有公开读写口

    def test_saved_curve_merges_the_latest_minute(self):
        now = datetime.datetime(2026, 12, 28, 22, 40, tzinfo=_TZ)
        rows = [("09:30", 1.0, None), ("09:32", 1.2, None)]
        with mock.patch.object(q, "_beijing_now", return_value=now):
            q._us_minute_series["brk.b"] = ("2026-12-27", rows)  # discipline-ok(R5): 缓存没有公开写入口
            self.assertIsNone(q._merge_us_minutes("usbrk.b", None))  # discipline-ok(R5): 分时合并本身是被测对象
            q._us_minute_series["brk.b"] = ("2026-12-28", [])  # discipline-ok(R5): 同上
            self.assertIsNone(q._merge_us_minutes("usbrk.b", None))  # discipline-ok(R5): 分时合并本身是被测对象
            q._us_minute_series["brk.b"] = ("2026-12-28", list(rows))  # discipline-ok(R5): 同上
            kept = q._merge_us_minutes("usbrk.b", None)  # discipline-ok(R5): 分时合并本身是被测对象
            self.assertEqual([point[0] for point in kept], ["09:30", "09:32"])
            odd = q.MinutePoints([("abcd", "9", None)], day="2026-12-28")
            self.assertEqual(len(q._merge_us_minutes("usbrk.b", odd)), 2)  # discipline-ok(R5): 分时合并本身是被测对象
            gap = q.MinutePoints([("09:31", "1.1", None)], day="2026-12-28")
            merged = q._merge_us_minutes("usbrk.b", gap)  # discipline-ok(R5): 分时合并本身是被测对象
            self.assertEqual([point[0] for point in merged], ["09:30", "09:32"])
            mid = q.MinutePoints([("09:32", "9.9", None)], day="2026-12-28")
            merged = q._merge_us_minutes("usbrk.b", mid)  # discipline-ok(R5): 分时合并本身是被测对象
            self.assertEqual(merged[1][1], "9.9")
            later = q.MinutePoints([("0933", "1.3", "8")], day="2026-12-28")
            q._us_minute_series["brk.b"] = ("2026-12-28", list(rows))  # discipline-ok(R5): 同上
            merged = q._merge_us_minutes("usbrk.b", later)  # discipline-ok(R5): 分时合并本身是被测对象
            self.assertEqual(merged[-1][0], "09:33")

    def _minute(self, body):
        with mock.patch.object(q, "http_get", return_value=body), \
                mock.patch.object(q, "_beijing_now",
                                  return_value=datetime.datetime(2026, 12, 28, 22, 30, tzinfo=_TZ)):
            return q._sina_us_minute_points("usbrk.b")  # discipline-ok(R5): 新浪分时解析本身是被测对象

    def test_sina_minute_packet_rejects_bad_shapes(self):
        self.assertIsNone(q._sina_us_minute_points("us"))  # discipline-ok(R5): 新浪分时解析本身是被测对象
        self.assertIsNone(self._minute("no-brace"))
        self.assertIsNone(self._minute('{"minline_1":[null]}'))
        self.assertIsNone(self._minute('{"minline_1":[{"first_min":["2026-12-28","09:30:00"]}]}'))
        self.assertIsNone(self._minute('{"minline_1":[{"first_min":["2026-12-28","09:30:00","1","0"]}]}'))
        self.assertIsNone(self._minute('{"minline_1":[{"first_min":["bad-day","09:30:00","1","10"]}]}'))
        self.assertIsNone(self._minute(
            '{"minline_1":[{"first_min":["2026-12-28","09:30:00","1","10"],'
            '"other_min":[["11"],["12"]]}]}'))
        with mock.patch.object(q, "http_get", return_value=(
                '{"minline_1":[{"first_min":["2026-12-24","09:30:00","1","10"],'
                '"other_min":[["nope"],["0"],["11"]]}]}')), \
                mock.patch.object(q, "_beijing_now",
                                  return_value=datetime.datetime(2026, 12, 28, 22, 30, tzinfo=_TZ)):
            points = q._sina_us_minute_points("usbrk.b")  # discipline-ok(R5): 新浪分时解析本身是被测对象
        self.assertEqual([point[0] for point in points], ["09:30", "09:33"])

    def test_minute_fallback_uses_cache_or_the_single_point(self):
        now = datetime.datetime(2026, 12, 28, 22, 40, tzinfo=_TZ)
        one = q.MinutePoints([("10:00", "1", None)], day="2026-12-28")
        rows = [("09:30", 1.0, None), ("09:31", 1.1, None)]

        def degraded(code, points):
            return bool(points) and len(points) == 1

        q._us_minute_series["brk.b"] = ("2026-12-28", list(rows))  # discipline-ok(R5): 曲线缓存没有公开写入口
        with mock.patch.object(q, "_beijing_now", return_value=now), \
                mock.patch.object(q, "_is_trading_time", lambda *args, **kwargs: True), \
                mock.patch.object(q, "minute_points_degraded", side_effect=degraded), \
                mock.patch.object(q, "_fetch_minute_primary", return_value=one), \
                mock.patch.object(q, "fetch_minute_fallback", return_value=[]), \
                mock.patch.object(q, "_sina_us_minute_points", side_effect=RuntimeError("sina")):
            kept = q.fetch_minute("usbrk.b")
        self.assertEqual([point[0] for point in kept], ["09:30", "09:31", "10:00"])

        q._us_minute_series.clear()  # discipline-ok(R5): 没有缓存时应退回主源那一个点
        with mock.patch.object(q, "_is_trading_time", lambda *args, **kwargs: True), \
                mock.patch.object(q, "minute_points_degraded", side_effect=degraded), \
                mock.patch.object(q, "_fetch_minute_primary", return_value=one), \
                mock.patch.object(q, "fetch_minute_fallback", return_value=[]), \
                mock.patch.object(q, "_sina_us_minute_points", return_value=None):
            only = q.fetch_minute("usbrk.b")
        self.assertEqual(len(only), 1)

        with mock.patch.object(q, "_is_trading_time", lambda *args, **kwargs: True), \
                mock.patch.object(q, "minute_points_degraded", side_effect=degraded), \
                mock.patch.object(q, "_fetch_minute_primary", return_value=[]), \
                mock.patch.object(q, "fetch_minute_fallback", return_value=one), \
                mock.patch.object(q, "_sina_us_minute_points", return_value=None):
            stale = q.fetch_minute("usbrk.b")
        self.assertEqual(q.get_last_minute_source(), "fallback")
        self.assertEqual(len(stale), 1)
