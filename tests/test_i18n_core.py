# -*- coding: utf-8 -*-
"""语言标签、启动上下文和格式化。不读取本机真实偏好。"""
import os
import unittest
from unittest import mock

import sf_i18n
from tests._base import SFCase


class LanguageTagTests(SFCase):
    def test_case_encoding_and_duplicates_collapse_to_zh_hans(self):
        self.assertEqual(sf_i18n.match_resource_id(sf_i18n.normalize_language_tag("ZH_cn.UTF-8")),
                         "zh-Hans")
        self.assertEqual(sf_i18n.match_resource_id(sf_i18n.normalize_language_tag("zh-CN")),
                         "zh-Hans")
        chosen = sf_i18n.select_language(["ZH_cn.UTF-8", "zh-CN"])
        self.assertEqual(chosen, "zh-Hans")

    def test_extensions_do_not_change_language_or_enter_region_formatter(self):
        tag = sf_i18n.normalize_language_tag("en-GB-u-hc-h12")
        self.assertEqual(tag, "en-GB")
        self.assertNotIn("-u-", tag)
        self.assertEqual(sf_i18n.match_resource_id(sf_i18n.normalize_language_tag("en-GB-oxendict")),
                         "en-GB")

    def test_other_english_and_script_priority(self):
        self.assertEqual(sf_i18n.match_resource_id(sf_i18n.normalize_language_tag("en-AU")), "en-US")
        self.assertEqual(sf_i18n.match_resource_id(sf_i18n.normalize_language_tag("en-HK")), "en-US")
        self.assertEqual(sf_i18n.match_resource_id(sf_i18n.normalize_language_tag("en-001")), "en-US")
        self.assertEqual(sf_i18n.match_resource_id(sf_i18n.normalize_language_tag("zh-Hans-HK")),
                         "zh-Hans")

    def test_unlisted_chinese_codes_are_not_guessed(self):
        for tag in ("zh-Latn", "yue", "cmn", "zh-MY", "eng", "zho", "in", "iw", "und", "i-default"):
            self.assertIsNone(sf_i18n.match_resource_id(sf_i18n.normalize_language_tag(tag)), tag)

    def test_ascii_case_does_not_use_turkish_rules(self):
        self.assertEqual(sf_i18n.normalize_language_tag("I"), "i")
        self.assertEqual(sf_i18n.normalize_language_tag("ID"), "id")
        self.assertEqual(sf_i18n.match_resource_id("id"), "id")

    def test_control_and_overlong_tags_are_dropped_without_echoing_text(self):
        self.assertIsNone(sf_i18n.normalize_language_tag("ja\n"))
        self.assertIsNone(sf_i18n.normalize_language_tag("ja\x00"))
        self.assertIsNone(sf_i18n.normalize_language_tag("a" * 65))

    def test_ignored_tags_log_only_that_they_were_ignored(self):
        samples = ("ja\n", "ja\x00", "en\u202eUS", "a" * 65)
        with mock.patch("sf_logging.log_line") as log:
            for sample in samples:
                self.assertIsNone(sf_i18n.normalize_language_tag(sample))
        logged = " ".join(str(call) for call in log.call_args_list)
        self.assertIn("已忽略", logged)
        for sample in samples:
            self.assertNotIn(sample, logged)

    def test_ji_and_mo_do_not_match(self):
        for tag in ("ji", "mo"):
            self.assertIsNone(
                sf_i18n.match_resource_id(sf_i18n.normalize_language_tag(tag)), tag)

    def test_item_after_32_is_ignored(self):
        tags = ["no"] * 32 + ["ja"]
        selection = sf_i18n.choose_language(tags, ["zh-Hans"], app_domain_present=True)
        self.assertEqual(selection.language_id, "en-US")
        self.assertTrue(selection.input_truncated)
        self.assertEqual(selection.decision_code, "app_domain_explicit_unsupported")
        self.assertFalse(selection.read_system)

    def test_app_domain_table(self):
        samples = [
            (False, None, ["ja"], "ja", "system_domain_match", True),
            (True, None, ["ja"], "ja", "system_domain_match", True),
            (True, "", ["ja"], "ja", "system_domain_match", True),
            (True, [], ["ja"], "ja", "system_domain_match", True),
            (True, "ja", ["en-US"], "en-US", "system_domain_match", True),
            (True, ["zh_CN.UTF-8", 1, "ja"], ["en-US"], "zh-Hans", "app_domain_partial_match", False),
            (True, ["no", "ar"], ["ja"], "en-US", "app_domain_explicit_unsupported", False),
            (True, ["zh-Hans", "zh-Hans"], ["en-US"], "zh-Hans", "app_domain_match", False),
            (True, ["", None, "en-GB-u-hc-h12"], ["ja"], "en-GB", "app_domain_partial_match", False),
            (True, ["no"], [], "en-US", "app_domain_explicit_unsupported", False),
        ]
        for present, app_value, system, language_id, code, read_system in samples:
            selection = sf_i18n.choose_language(app_value, system, app_domain_present=present)
            self.assertEqual(selection.language_id, language_id, app_value)
            self.assertEqual(selection.decision_code, code, app_value)
            self.assertEqual(selection.read_system, read_system, app_value)

    def test_source_runtime_does_not_call_macos_reader(self):
        def explode():
            raise AssertionError("source run must not read macOS")
        context, selection = sf_i18n.startup_context(
            frozen=False, injected_languages=None, injected_region=None, reader=explode,
            resource_root=sf_i18n.default_resource_root())
        self.assertEqual(context.language_id, "en-US")
        self.assertEqual(selection.decision_code, "source_default")
        os.environ.pop("LANG", None)

    def test_contexts_do_not_share_mutable_language_state(self):
        root = sf_i18n.default_resource_root()
        first = sf_i18n.create_i18n_context("zh-Hans", "zh-CN", root)
        second = sf_i18n.create_i18n_context("ja", "ja-JP", root)
        self.assertEqual(first.language_id, "zh-Hans")
        self.assertEqual(second.language_id, "ja")
        self.assertEqual(sf_i18n.message(first, "target_price.rises_to"), "涨到")
        self.assertNotEqual(sf_i18n.message(second, "target_price.rises_to"), "涨到")

    def test_quote_precision_ignores_region_decimal_comma(self):
        context = sf_i18n.create_i18n_context("de", "de-DE", sf_i18n.default_resource_root())
        self.assertEqual(sf_i18n.format_quote_value(context, 610.5, 3, "HKD", "Asia/Hong_Kong"),
                         "610.500")
        self.assertEqual(sf_i18n.format_quote_value(context, 1297.5, 2), "1297.50")
        rendered = sf_i18n.format_percent(context, -0.012)
        self.assertNotIn("(", rendered)
        self.assertTrue(rendered.endswith("%"))
        self.assertNotIn(",", rendered)

    def test_explanatory_number_keeps_latin_digits(self):
        context = sf_i18n.create_i18n_context("de", "de-DE", sf_i18n.default_resource_root())
        rendered = sf_i18n.format_number(context, 12.5)
        self.assertEqual(rendered, "12,5")
        self.assertTrue(all(ch in "0123456789," for ch in rendered))
        self.assertEqual(sf_i18n.format_date(context, "2026-12-17"), "2026-12-17")


if __name__ == "__main__":
    unittest.main()
