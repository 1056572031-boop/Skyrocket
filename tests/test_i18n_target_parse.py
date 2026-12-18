# -*- coding: utf-8 -*-
"""目标价解析必须与 target_panel 的现有数值结果一致。"""
import unittest

import sf_i18n
from tests._base import SFCase


class ParseTargetTests(SFCase):
    def parse(self, text, price=100.0):
        return sf_i18n.parse_target_input(text, "above", price)

    def test_signed_number_is_percent_not_absolute(self):
        parsed = self.parse("+5", 100)
        self.assertIsInstance(parsed, sf_i18n.ParsedTarget)
        self.assertEqual(parsed.kind, "percent")
        self.assertEqual(parsed.number, 5.0)
        self.assertNotEqual(parsed.price, 5.0)
        self.assertEqual(self.parse("+5%").kind, "percent")
        self.assertEqual(self.parse("-3.5").kind, "percent")
        self.assertEqual(self.parse("5%").kind, "percent")

    def test_comma_is_not_a_decimal_mark(self):
        for text in ("12,5", "1,234", "1.234,5"):
            parsed = self.parse(text)
            self.assertIsInstance(parsed, sf_i18n.ParseError, text)
            self.assertEqual(parsed.code, "invalid_number")

    def test_python_float_forms_are_absolute_prices(self):
        cases = {".5": 0.5, "5.": 5.0, "12.500": 12.5, "1e2": 100.0, "12": 12.0}
        for text, number in cases.items():
            parsed = self.parse(text)
            self.assertIsInstance(parsed, sf_i18n.ParsedTarget, text)
            self.assertEqual(parsed.kind, "absolute", text)
            self.assertEqual(parsed.number, number)

    def test_existing_dash_table_becomes_ascii_minus_but_plus_minus_does_not(self):
        parsed = self.parse("\u22125%", 100)
        self.assertEqual(parsed.kind, "percent")
        self.assertEqual(parsed.number, -5.0)
        for dash in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2043", "\ufe63", "\uff0d"):
            self.assertEqual(self.parse(dash + "5%", 100).number, -5.0, dash)
        self.assertIsInstance(self.parse("\u00b15"), sf_i18n.ParseError)

    def test_nan_inf_and_missing_price_are_rejected(self):
        self.assertIsInstance(self.parse("nan"), sf_i18n.ParseError)
        self.assertIsInstance(self.parse("inf"), sf_i18n.ParseError)
        self.assertEqual(self.parse("+5", None).code, "no_current_price")
        absolute = self.parse("12", None)
        self.assertEqual(absolute.kind, "absolute")
        self.assertEqual(absolute.number, 12.0)

    def test_language_tags_are_not_nfkc_normalized(self):
        self.assertIsNone(sf_i18n.normalize_language_tag("ｊａ"))


if __name__ == "__main__":
    unittest.main()
