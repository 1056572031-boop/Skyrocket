# -*- coding: utf-8 -*-
"""资源契约、安全字典和更新说明字段。正反样例不写回 resources/i18n。"""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

import sf_i18n
from tests._base import SFCase


def _canonical(payload):
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


class ResourceContractTests(SFCase):
    def test_safe_dictionary_has_only_four_keys_without_variables(self):
        sf_i18n.validate_safe_dictionary()
        self.assertEqual(set(sf_i18n.SAFE_MESSAGES), {
            "bootstrap.starting", "bootstrap.resource_error", "bootstrap.exit", "error.safe_generic",
        })

    def test_catalogs_share_keys_and_display_name(self):
        catalog, _digest, errors = sf_i18n.load_message_catalog(sf_i18n.default_resource_root())
        self.assertEqual(errors, [])
        english = catalog["en-US"]["messages"]
        chinese = catalog["zh-Hans"]["messages"]
        self.assertEqual(set(english), set(chinese))
        for resource_id in sf_i18n.RESOURCE_IDS:
            messages = catalog[resource_id]["messages"]
            self.assertEqual(set(messages), set(english), resource_id)
            self.assertEqual(messages["app.display_name"], "Skyrocket")
            self.assertNotIn("元", messages.get("target_price.distance_from_last", ""))

    def test_positive_and_negative_schema_samples(self):
        good = {
            "schema": 1,
            "locale": "en-US",
            "direction": "ltr",
            "messages": {"target_price.rises_to": "Rises to", "error.network_detail": "Network error {detail}"},
        }
        self.assertEqual(sf_i18n.validate_resource_bytes(
            json.dumps(good).encode("utf-8"), "en-US")["locale"], "en-US")
        broken = dict(good)
        broken["schema"] = True
        with self.assertRaises(sf_i18n.ResourceError) as raised:
            sf_i18n.validate_resource_bytes(json.dumps(broken).encode("utf-8"), "en-US")
        self.assertEqual(raised.exception.code, "top_level_field")
        mismatch = dict(good, locale="zh-CN")
        with self.assertRaises(sf_i18n.ResourceError) as raised:
            sf_i18n.validate_resource_bytes(json.dumps(mismatch).encode("utf-8"), "zh-Hans")
        self.assertEqual(raised.exception.code, "locale_mismatch")
        with self.assertRaises(sf_i18n.ResourceError) as raised:
            sf_i18n.validate_resource_bytes(b'{"schema":1,"schema":2}', "en-US")
        self.assertEqual(raised.exception.code, "duplicate_key")
        spec = dict(good)
        spec["messages"] = {"error.network_detail": "Hello {name!s}"}
        with self.assertRaises(sf_i18n.ResourceError) as raised:
            sf_i18n.validate_resource_bytes(json.dumps(spec).encode("utf-8"), "en-US")
        self.assertEqual(raised.exception.code, "message_key_invalid")

    def test_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / "real.json"
            target.write_text("{}", encoding="utf-8")
            link = root / "en-US.json"
            os.symlink(target, link)
            with self.assertRaises(sf_i18n.ResourceError) as raised:
                sf_i18n._inspect_file(link, root)  # discipline-ok(R5): 符号链接拒绝没有公开入口，只能直接调用文件检查。
            self.assertEqual(raised.exception.code, "symlink_or_special_file")

    def test_one_bad_message_does_not_drop_the_rest_of_the_language(self):
        """空译文或非法字符只回退那一个键；文件级错误才整份改用 en-US。"""
        keys = {
            "quote.loading": "Loading...",
            "quote.halted": "Halted",
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for resource_id in sf_i18n.RESOURCE_IDS:
                messages = dict(keys)
                if resource_id == "ja":
                    messages["quote.loading"] = "読み込み中"
                    messages["quote.halted"] = "   "
                if resource_id == "de":
                    messages["quote.loading"] = "Wird geladen..."
                payload = {"schema": 1, "locale": resource_id, "direction": "ltr", "messages": messages}
                (root / f"{resource_id}.json").write_text(
                    json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            context = sf_i18n.create_i18n_context("ja", "ja-JP", root)
            self.assertEqual(context.language_id, "ja")
            self.assertEqual(sf_i18n.message(context, "quote.loading"), "読み込み中")
            self.assertEqual(sf_i18n.message(context, "quote.halted"), "Halted")
            self.assertNotEqual(sf_i18n.message(context, "quote.loading"),
                                sf_i18n.message(context, "quote.halted"))

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for resource_id in sf_i18n.RESOURCE_IDS:
                messages = dict(keys)
                if resource_id == "en-US":
                    messages["quote.halted"] = "bad\u0001"
                payload = {"schema": 1, "locale": resource_id, "direction": "ltr", "messages": messages}
                (root / f"{resource_id}.json").write_text(
                    json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            context = sf_i18n.create_i18n_context("en-US", "en-US", root)
            self.assertEqual(context.language_id, "en-US")
            self.assertEqual(sf_i18n.message(context, "quote.loading"), "Loading...")
            self.assertEqual(sf_i18n.message(context, "quote.halted"), "Something went wrong.")

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for resource_id in sf_i18n.RESOURCE_IDS:
                messages = dict(keys)
                direction = "rtl" if resource_id == "ja" else "ltr"
                payload = {"schema": 1, "locale": resource_id, "direction": direction, "messages": messages}
                (root / f"{resource_id}.json").write_text(
                    json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            context = sf_i18n.create_i18n_context("ja", "ja-JP", root)
            self.assertEqual(context.language_id, "en-US")
            self.assertEqual(sf_i18n.message(context, "quote.loading"), "Loading...")
            self.assertEqual(sf_i18n.message(context, "quote.halted"), "Halted")

    def test_missing_message_uses_safe_text_and_does_not_return_blank(self):
        context = sf_i18n.source_context()
        rendered = sf_i18n.message(context, "missing.key")
        self.assertEqual(rendered, "Something went wrong.")
        self.assertNotEqual(rendered, "")
        self.assertNotIn("missing.key", rendered)

    def test_manifest_notes_contract_and_canonical_vectors(self):
        notes = {locale: "1. Example." for locale in sf_i18n.NOTES_LOCALES}
        sf_i18n.validate_notes_by_locale(notes["en-US"], notes)
        with self.assertRaises(sf_i18n.ResourceError):
            sf_i18n.validate_notes_by_locale("1. Example.", {key: "1. Example." for key in notes if key != "vi"})
        payload = {"schema": 1, "channel": "stable", "notes": "1. Example.", "size": 1500.0}
        swapped = {"notes": "1. Example.", "size": 1500.0, "schema": 1, "channel": "stable"}
        self.assertEqual(_canonical(payload), _canonical(swapped))
        self.assertEqual(hashlib.sha256(_canonical(payload)).hexdigest(),
                         "bb23cfbb363f0fa1514221e9cee8f1aba7a87c5bfe867f0ca846aeb5521543e9")
        changed = dict(payload, notes="1. Changed.")
        self.assertEqual(hashlib.sha256(_canonical(changed)).hexdigest(),
                         "65cac1a2d22249de50aede7bee4ba5fc81c06490542ffde8a1f156845d6cfd4b")
        self.assertFalse(sf_i18n.numbered_notes_ok("1、跳过"))
        self.assertGreater(sf_i18n.notes_whitespace_count("1. " + ("字" * 201)), 200)

    def test_resource_fingerprint_covers_catalog_bytes(self):
        first = sf_i18n.resource_bundle_fingerprint(Path(__file__).resolve().parents[1])
        self.assertEqual(len(first), 64)
        self.assertEqual(first, sf_i18n.resource_bundle_fingerprint(Path(__file__).resolve().parents[1]))


if __name__ == "__main__":
    unittest.main()
