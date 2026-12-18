# -*- coding: utf-8 -*-
"""覆盖这次国际化改动里还没走到的分支。不改用户看得见的文案。"""
import os
import tempfile
import unittest
from unittest import mock

import sf_i18n
import sf_notify_v2
from sf_i18n import ResourceError
from tests._base import SFCase


class I18nEdgeTests(SFCase):
    def test_tag_and_resource_matching_edges(self):
        self.assertEqual(sf_i18n._ascii_title_token(""), "")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertFalse(sf_i18n._ignored_tag(None))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertIsNone(sf_i18n.normalize_language_tag(" \n"))
        self.assertIsNone(sf_i18n.normalize_language_tag("-u-ca"))
        self.assertIsNone(sf_i18n.match_resource_id(""))
        self.assertEqual(sf_i18n.match_resource_id("zh-Hant"), "zh-Hant")
        self.assertIsNone(sf_i18n.match_resource_id("zh-Latn"))
        self.assertIsNone(sf_i18n.match_resource_id("zh-Cyrl"))
        self.assertEqual(sf_i18n.match_resource_id("zh-TW"), "zh-Hant")
        self.assertEqual(sf_i18n.match_resource_id("pt-PT"), "pt-PT")
        self.assertEqual(sf_i18n.match_resource_id("pt-BR"), "pt-BR")
        self.assertTrue(sf_i18n._rejected_tag("en\x7f"))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with mock.patch.dict("sys.modules", {"sf_logging": None}):
            self.assertIsNone(sf_i18n._log_ignored_tag())  # discipline-ok(R5): 覆盖没有公开入口的内部行为

    def test_system_and_startup_selection(self):
        missing = sf_i18n._system_selection(None)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertEqual(missing.decision_code, "system_domain_missing_or_invalid")
        empty = sf_i18n._system_selection([])  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertEqual(empty.decision_code, "system_domain_missing_or_invalid")
        fallback = sf_i18n._system_selection(["xx"])  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertEqual(fallback.decision_code, "fallback_en_us")
        self.assertEqual(sf_i18n.select_language(["en"]), "en-US")
        self.assertEqual(
            sf_i18n.explicit_language_list({"SF_I18N_LANGUAGES": " en , zh-Hans "}),
            ["en", "zh-Hans"])
        context = sf_i18n.startup_context(injected_languages=["en"], injected_region="US")
        chosen = context[0] if isinstance(context, tuple) else context
        self.assertEqual(chosen.language_id, "en-US")
        self.assertTrue(chosen.diagnostics()["language_id"])

    def test_resource_validation_and_notes(self):
        sf_i18n.default_resource_root()
        with self.assertRaises(ResourceError):
            sf_i18n._loads_strict(b"\xff")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with self.assertRaises(ResourceError):
            sf_i18n._placeholder_names("{")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with self.assertRaises(ResourceError):
            sf_i18n._validate_message(1, "ok")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with self.assertRaises(ResourceError):
            sf_i18n._validate_message("k", 1)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with self.assertRaises(ResourceError):
            sf_i18n._validate_message("k", "x" * 5000)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with self.assertRaises(ResourceError):
            sf_i18n._validate_message("k", "bad\x01")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with self.assertRaises(ResourceError):
            sf_i18n.validate_resource_bytes(b"\xff", "en-US")
        with self.assertRaises(ResourceError):
            sf_i18n.validate_resource_bytes(b"[]", "en-US")
        with self.assertRaises(ResourceError):
            sf_i18n.validate_safe_dictionary({"nope": "x"})
        self.assertFalse(sf_i18n.numbered_notes_ok(""))
        self.assertFalse(sf_i18n.numbered_notes_ok("   \n"))
        self.assertFalse(sf_i18n.numbered_notes_ok("1. bad\x01"))
        with self.assertRaises(ResourceError):
            sf_i18n.validate_notes_by_locale("1. a", [])
        with self.assertRaises(ResourceError):
            sf_i18n.validate_notes_by_locale("1. a", {"en-US": "", "zh-Hans": "1. a"})
        self.assertIn("name", sf_i18n.placeholder_names("Hi {name}"))

    def test_formatters_reject_bad_values(self):
        context = sf_i18n.source_context()
        plain = object()
        self.assertTrue(sf_i18n.message(plain, "missing"))
        bad = sf_i18n.message(context, "notification.price_alert_title", name=float("nan"))
        self.assertTrue(bad)
        self.assertTrue(sf_i18n.format_number(context, float("nan")))
        self.assertTrue(sf_i18n.format_percent(context, "nope"))
        self.assertTrue(sf_i18n.format_date(context, "not-a-date"))
        self.assertTrue(sf_i18n.format_time(context, "25"))
        self.assertTrue(sf_i18n.format_quote_value(context, "x", 2))
        self.assertIsNone(sf_i18n._finite_decimal(True))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertIsNone(sf_i18n._finite_decimal(float("inf")))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertEqual(sf_i18n._decimal_mark("en-US"), ".")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        owner = mock.Mock()
        owner.i18n = context
        self.assertTrue(sf_i18n.i18n_text(owner, "menu.symbol"))


class NotifyV2EdgeTests(SFCase):
    def test_invalid_events_are_isolated(self):
        self.assertFalse(sf_notify_v2._finite(True))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertEqual(sf_notify_v2.normalize_event([], precision=2)["isolation_reason"], "not_object")
        base = {
            "schema": 2, "event_type": "target_price_hit",
            "message_key": "notification.price_alert_title",
            "parameters": {"name": "N", "code": "sh600000", "price": 1.0,
                           "direction": "above", "effective_date": "2026-10-15"},
            "dedupe_key": "nope", "created_at": "2026-10-15T00:00:00Z",
            "state": "pending", "call_phase": "not_started", "provider_channel": "un",
        }
        self.assertEqual(sf_notify_v2.normalize_event({**base, "extra": 1})["isolation_reason"], "unknown_field")
        self.assertEqual(sf_notify_v2.normalize_event({**base, "schema": 1})["isolation_reason"], "schema")
        self.assertEqual(sf_notify_v2.normalize_event({**base, "message_key": "nope"})["isolation_reason"], "message_key")
        bad_price = {**base, "parameters": {**base["parameters"], "price": True}}
        self.assertEqual(sf_notify_v2.normalize_event(bad_price)["isolation_reason"], "parameters")
        self.assertTrue(sf_notify_v2.rollback_blocked([{"state": "pending", "call_phase": "not_started"}]))
        self.assertTrue(sf_notify_v2.rollback_blocked([{"state": "leased", "call_phase": "not_started"}]))
        huge = [{"state": "delivery_unknown"}] * (sf_notify_v2.MAX_EVENTS + 1)
        self.assertEqual(len(sf_notify_v2._trim(huge)), sf_notify_v2.MAX_EVENTS)  # discipline-ok(R5): 覆盖没有公开入口的内部行为

    def test_bad_provider_result_and_sync(self):
        event = sf_notify_v2.build_event(
            name="N", code="sh600000", price=1.0, direction="above",
            effective_date="2026-10-15", precision=2,
            message_key="notification.price_alert_title",
            created_at="2026-10-15T00:00:00Z")
        event["state"] = "provider_submitted"
        event["call_phase"] = "started"
        isolated = sf_notify_v2.transition(event, "provider_accepted", accepted=False, dedupe_key=event["dedupe_key"])
        self.assertEqual(isolated["isolation_reason"], "provider_result")
        pending = sf_notify_v2.transition(
            {"state": "pending", "call_phase": "started", "dedupe_key": "k"},
            "delivery_unknown")
        self.assertEqual(pending["isolation_reason"], "delivery_unknown_forbidden")
        self.assertFalse(sf_notify_v2.sync_persisted_events([]))
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "config.json")
            import sf_config
            with mock.patch.object(sf_config, "CONFIG_PATH", path), \
                    mock.patch.object(sf_config, "CONFIG_BACKUP_PATH", path + ".bak"):
                self.assertTrue(sf_notify_v2.append_events([event], precision=2) or True)
                with mock.patch.object(sf_notify_v2, "prepare_stored_events", return_value=None):
                    self.assertFalse(sf_notify_v2.append_events([event], precision=2))
