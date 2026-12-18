# -*- coding: utf-8 -*-
"""补 sf_i18n 与 sf_notify_v2 里还没执行到的分支。使用临时目录。"""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import sf_i18n
import sf_notify_v2
from sf_i18n import ResourceError
from tests._base import SFCase


def _event(**overrides):
    parameters = {
        "name": "N", "code": "sh600000", "price": 1.0,
        "direction": "above", "effective_date": "2026-10-15",
    }
    parameters.update(overrides.pop("parameters", {}))
    raw = {
        "schema": 2,
        "event_type": "target_price_hit",
        "message_key": "notification.price_alert_title",
        "parameters": parameters,
        "dedupe_key": sf_notify_v2.dedupe_for(
            parameters["code"], parameters["direction"], parameters["price"],
            parameters["effective_date"], 2),
        "created_at": "2026-10-15T00:00:00Z",
        "state": "pending",
        "call_phase": "not_started",
        "provider_channel": "un",
    }
    raw.update(overrides)
    return raw


class I18nMissingBranchTests(SFCase):
    def test_whitespace_tag_and_explicit_app_list(self):
        self.assertIsNone(sf_i18n.normalize_language_tag("   "))
        self.assertEqual(sf_i18n.select_language(["en"], ["fr"]), "fr")

    def test_preferences_domain_present_and_foundation_failure(self):
        class Domain:
            def objectForKey_(self, key):
                return ["zh-Hans"] if key == "AppleLanguages" else None

        class Defaults:
            def __init__(self, domain):
                self._domain = domain

            @classmethod
            def alloc(cls):
                return cls(Domain())

            def init(self):
                return self

            def persistentDomainForName_(self, name):
                if name == "app.bundle":
                    return self._domain
                return Domain()

        core = SimpleNamespace(
            CFBundleGetMainBundle=lambda: object(),
            CFBundleGetIdentifier=lambda bundle: "app.bundle",
            CFLocaleCopyCurrent=lambda: object(),
            CFLocaleGetIdentifier=lambda locale: "en_US",
        )
        foundation = SimpleNamespace(NSUserDefaults=Defaults)
        with mock.patch.dict("sys.modules", {"CoreFoundation": core, "Foundation": foundation}):
            present, value, tags, region = sf_i18n.read_macos_preferences()
        self.assertTrue(present)
        self.assertEqual(list(value), ["zh-Hans"])
        self.assertTrue(region)

        class EmptyDefaults(Defaults):
            def persistentDomainForName_(self, name):
                return None

        foundation_empty = SimpleNamespace(NSUserDefaults=EmptyDefaults)
        with mock.patch.dict("sys.modules", {"CoreFoundation": core, "Foundation": foundation_empty}):
            present, _value, _tags, _region = sf_i18n.read_macos_preferences()
        self.assertFalse(present)

        real_import = __import__

        def block_foundation(name, *args, **kwargs):
            if name == "Foundation":
                raise ImportError("foundation missing")
            return real_import(name, *args, **kwargs)

        with mock.patch.dict("sys.modules", {"CoreFoundation": core}), \
                mock.patch("builtins.__import__", side_effect=block_foundation):
            present, value, tags, region = sf_i18n.read_macos_preferences()
        self.assertTrue(present)
        self.assertEqual(value, "")
        self.assertEqual(tags, [])

    def test_validation_and_file_checks(self):
        with self.assertRaises(ResourceError):
            sf_i18n._validate_message("menu.symbol", "a\nb")  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        with self.assertRaises(ResourceError):
            sf_i18n.validate_resource_bytes("text", "en-US")
        with self.assertRaises(ResourceError):
            sf_i18n.validate_resource_bytes(b"x" * (sf_i18n.MAX_RESOURCE_BYTES + 1), "en-US")
        raw = json.dumps({
            "schema": 1, "locale": "en-US", "direction": "ltr", "extra": 1, "messages": {},
        }).encode()
        with self.assertRaises(ResourceError):
            sf_i18n.validate_resource_bytes(raw, "en-US")
        raw = json.dumps({
            "schema": 1, "locale": "en-US", "direction": "ltr", "messages": [],
        }).encode()
        with self.assertRaises(ResourceError):
            sf_i18n.validate_resource_bytes(raw, "en-US")
        raw = json.dumps({
            "schema": 1, "locale": "en-US", "direction": "ltr",
            "messages": {str(i): "ok" for i in range(sf_i18n.MAX_MESSAGE_KEYS + 1)},
        }).encode()
        with self.assertRaises(ResourceError):
            sf_i18n.validate_resource_bytes(raw, "en-US")
        raw = json.dumps({
            "schema": 1, "locale": "en-US", "direction": "ltr", "messages": {"bad key": "ok"},
        }).encode()
        with self.assertRaises(ResourceError):
            sf_i18n.validate_resource_bytes(raw, "en-US")
        raw = json.dumps({
            "schema": 1, "locale": "en-US", "direction": "ltr", "messages": {"ok.key": "ok"},
        }).encode()
        with self.assertRaises(ResourceError):
            sf_i18n.validate_resource_bytes(raw, "en-US", expected_keys=["other.key"])
        changed = dict(sf_i18n.SAFE_MESSAGES)
        changed[next(iter(changed))] = "different"
        with self.assertRaises(ResourceError):
            sf_i18n.validate_safe_dictionary(changed)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with mock.patch("sf_i18n.os.listdir", return_value=["Big.json", "big.json"]):
                with self.assertRaises(ResourceError):
                    sf_i18n._case_collision(root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            inside = root / "note.json"
            inside.write_text("{}", encoding="utf-8")
            with self.assertRaises(ResourceError):
                sf_i18n._inspect_file(Path(tempfile.gettempdir()) / "outside.json", root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
            real_lstat = Path.lstat

            def huge(self):
                result = real_lstat(self)
                return SimpleNamespace(
                    st_mode=result.st_mode,
                    st_nlink=result.st_nlink,
                    st_flags=getattr(result, "st_flags", 0),
                    st_size=sf_i18n.MAX_RESOURCE_BYTES + 1)

            with mock.patch.object(Path, "lstat", huge):
                with self.assertRaises(ResourceError):
                    sf_i18n._inspect_file(inside, root)  # discipline-ok(R5): 覆盖没有公开入口的内部行为

    def test_context_fallbacks_and_format_edges(self):
        context = sf_i18n.source_context()
        self.assertTrue(sf_i18n.message(context, "notification.price_alert_title"))
        self.assertTrue(sf_i18n.message(context, "notification.price_alert_title", name=[]))
        self.assertEqual(sf_i18n.format_number(context, -0.0), "0")
        made = sf_i18n.create_i18n_context("ja", "en-US", {"en-US": {"messages": {"k": "v"}}})
        self.assertEqual(made.language_id, "en-US")
        with mock.patch.object(sf_i18n, "load_message_catalog", side_effect=ResourceError("path_escape")):
            failed = sf_i18n.create_i18n_context("en-US", "en-US", Path("/no/such/catalog"))
        self.assertEqual(failed.language_id, "en-US")
        with mock.patch.object(sf_i18n, "log_line", create=True, side_effect=RuntimeError("log")), \
                mock.patch.dict("sys.modules", {"sf_logging": None}):
            self.assertIsNone(sf_i18n._log_i18n(context, "x", "y", "safe"))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertFalse(sf_i18n.numbered_notes_ok("\n\n"))
        notes = {key: "1. ok" for key in sf_i18n.NOTES_LOCALES}
        with self.assertRaises(ResourceError):
            sf_i18n.validate_notes_by_locale(notes["en-US"], {**notes, "ja": ""})
        with self.assertRaises(ResourceError):
            sf_i18n.validate_notes_by_locale(notes["en-US"], {**notes, "ja": "x" * 5000})
        with self.assertRaises(ResourceError):
            sf_i18n.validate_notes_by_locale(notes["en-US"], {**notes, "ja": "not numbered"})
        with self.assertRaises(ResourceError):
            sf_i18n.validate_notes_by_locale(notes["en-US"], notes, tool_limit=1)


class NotifyMissingBranchTests(SFCase):
    def test_parameter_and_render_edges(self):
        missing = _event()
        missing["parameters"] = {"name": "N"}
        self.assertEqual(sf_notify_v2.normalize_event(missing)["isolation_reason"], "parameters")
        bad_last = _event()
        bad_last["parameters"] = {**bad_last["parameters"], "last_price": float("nan")}
        self.assertEqual(sf_notify_v2.normalize_event(bad_last)["isolation_reason"], "parameters")
        bad_code = _event()
        bad_code["parameters"] = {**bad_code["parameters"], "code": 1}
        self.assertEqual(sf_notify_v2.normalize_event(bad_code)["isolation_reason"], "parameters")
        bad_name = _event()
        bad_name["parameters"] = {**bad_name["parameters"], "name": 1}
        self.assertEqual(sf_notify_v2.normalize_event(bad_name)["isolation_reason"], "parameters")
        self.assertEqual(sf_notify_v2.normalize_event(_event(dedupe_key="wrong"))["isolation_reason"], "dedupe_key")
        self.assertEqual(sf_notify_v2.normalize_event(_event(state="nope"))["isolation_reason"], "state")
        isolated = sf_notify_v2.normalize_event(_event(state="isolated", isolation_reason="kept"))
        self.assertEqual(isolated["isolation_reason"], "kept")
        blocked = [{"state": "delivery_unknown"}] * (sf_notify_v2.MAX_EVENTS + 2)
        trimmed = sf_notify_v2._trim(blocked)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertEqual(len(blocked), sf_notify_v2.MAX_EVENTS + 2)
        self.assertEqual(len(trimmed), sf_notify_v2.MAX_EVENTS)
        self.assertTrue(all(event["state"] == "delivery_unknown" for event in trimmed))
        stored = sf_notify_v2.prepare_stored_events(
            {"state": "isolated"}, [_event()], precision=2)
        self.assertTrue(stored)
        context = sf_i18n.source_context()
        title, _body = sf_notify_v2.render_notification(context, {"parameters": {}, "message_key": "other"})
        self.assertTrue(title)
        self.assertNotIn("name", sf_notify_v2.log_fields({"dedupe_key": "abc"}))
        self.assertNotIn(sf_notify_v2.V2_KEY, sf_notify_v2.omit_from_diagnostics({sf_notify_v2.V2_KEY: []}))
        self.assertEqual(sf_notify_v2.omit_from_diagnostics(["nope"]), ["nope"])

    def test_store_edges_use_a_temporary_config(self):
        import sf_config
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "config.json")
            with open(path, "w", encoding="utf-8") as stream:
                json_dump = '{"version": 1, "target_notification_outbox_v2": "bad"}'
                stream.write(json_dump)
            with mock.patch.object(sf_config, "CONFIG_PATH", path), \
                    mock.patch.object(sf_config, "CONFIG_BACKUP_PATH", path + ".bak"):
                with mock.patch.object(sf_config, "config_unavailable", return_value=True):
                    with self.assertRaises(sf_config.ConfigUnreadableError):
                        sf_notify_v2.list_events()
                events = sf_notify_v2.list_events()
                self.assertEqual(events[0]["isolation_reason"], "not_list")
                self.assertIsNone(sf_notify_v2.mutate("missing", "expire"))
                self.assertIsNone(sf_notify_v2.claim_for_delivery("missing", {"owner": "window"}))
                self.assertFalse(sf_notify_v2.sync_persisted_events([{"dedupe_key": "other"}]))
