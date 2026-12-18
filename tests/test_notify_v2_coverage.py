# -*- coding: utf-8 -*-
"""补 sf_notify_v2 里参数非法、裁剪、渲染失败和同步比对。只用临时配置。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SF_CONFIG_PATH", str(Path(tempfile.mkdtemp(prefix="sf-notify-v2-cov-")) / "config.json"))

import sf_config  # noqa: E402
import sf_i18n  # noqa: E402
import sf_notify_v2  # noqa: E402
import sf_quote  # noqa: E402
from tests._base import SFCase  # noqa: E402


def _event(**overrides):
    event = sf_notify_v2.build_event(
        name="Example Security", code="TEST-0001", price=1500.0, direction="above",
        effective_date="2026-12-11", precision=2,
        message_key="notification.price_alert_title", created_at="2026-12-11T09:30:00Z")
    event.update(overrides)
    return event


class NotifyV2CoverageTests(SFCase):
    def setUp(self):
        super().setUp()
        path = Path(sf_config.CONFIG_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            path.unlink()
        path.write_text(json.dumps({"version": 1, "target_notification_outbox": [{"id": "old"}]}),
                        encoding="utf-8")

    def test_invalid_parameters_become_isolated_in_the_same_record(self):
        self.assertFalse(sf_notify_v2._finite("12"))  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertEqual(sf_notify_v2.normalize_event(["not", "object"])["isolation_reason"], "not_object")
        self.assertEqual(sf_notify_v2.normalize_event({"schema": 2, "extra": 1})["isolation_reason"],
                         "unknown_field")
        missing = _event()
        del missing["parameters"]["effective_date"]
        self.assertEqual(sf_notify_v2.normalize_event(missing)["isolation_reason"], "parameters")
        extra = _event()
        extra["parameters"] = dict(extra["parameters"], currency="USD")
        self.assertEqual(sf_notify_v2.normalize_event(extra)["isolation_reason"], "parameters")
        bad_schema = _event(schema=1)
        self.assertEqual(sf_notify_v2.normalize_event(bad_schema)["isolation_reason"], "schema")
        bad_key = _event(message_key="notification.missing")
        self.assertEqual(sf_notify_v2.normalize_event(bad_key)["isolation_reason"], "message_key")
        bad_direction = _event()
        bad_direction["parameters"] = dict(bad_direction["parameters"], direction="sideways")
        self.assertEqual(sf_notify_v2.normalize_event(bad_direction)["isolation_reason"], "parameters")
        bad_last = _event()
        bad_last["parameters"] = dict(bad_last["parameters"], last_price="high")
        self.assertEqual(sf_notify_v2.normalize_event(bad_last)["isolation_reason"], "parameters")
        bad_code = _event()
        bad_code["parameters"] = dict(bad_code["parameters"], code=1)
        self.assertEqual(sf_notify_v2.normalize_event(bad_code)["isolation_reason"], "parameters")
        bad_name = _event()
        bad_name["parameters"] = dict(bad_name["parameters"], name=None)
        self.assertEqual(sf_notify_v2.normalize_event(bad_name)["isolation_reason"], "parameters")
        bad_dedupe = _event(dedupe_key="target_price_hit:wrong")
        self.assertEqual(sf_notify_v2.normalize_event(bad_dedupe)["isolation_reason"], "dedupe_key")
        bad_state = _event(state="sent")
        self.assertEqual(sf_notify_v2.normalize_event(bad_state)["isolation_reason"], "state")
        isolated = _event(state="isolated")
        self.assertEqual(sf_notify_v2.normalize_event(isolated)["isolation_reason"], "isolated")
        isolated["isolation_reason"] = "kept"
        self.assertEqual(sf_notify_v2.normalize_event(isolated)["isolation_reason"], "kept")

    def test_illegal_delivery_and_rollback_do_not_send(self):
        started = _event(state="provider_submitted", call_phase="started")
        rejected = sf_notify_v2.transition(
            started, "provider_accepted", accepted=False, dedupe_key=started["dedupe_key"])
        self.assertEqual(rejected["isolation_reason"], "provider_result")
        pending_started = _event(state="pending", call_phase="started")
        forbidden = sf_notify_v2.transition(pending_started, "delivery_unknown")
        self.assertEqual(forbidden["isolation_reason"], "delivery_unknown_forbidden")
        self.assertTrue(sf_notify_v2.rollback_blocked([_event()]))
        leased = _event(state="leased", call_phase="not_started")
        self.assertTrue(sf_notify_v2.rollback_blocked([leased]))

    def test_trim_drops_other_states_before_unknown_audits(self):
        pending = [_event(state="pending") for _ in range(sf_notify_v2.MAX_EVENTS + 2)]
        unknown = {"state": "delivery_unknown", "dedupe_key": "audit"}
        trimmed = sf_notify_v2._trim(pending + [unknown])  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertEqual(len(trimmed), sf_notify_v2.MAX_EVENTS)
        self.assertEqual(trimmed[-1]["dedupe_key"], "audit")
        only_unknown = [{"state": "delivery_unknown", "dedupe_key": str(i)}
                        for i in range(sf_notify_v2.MAX_EVENTS + 3)]
        capped = sf_notify_v2._trim(only_unknown)  # discipline-ok(R5): 覆盖没有公开入口的内部行为
        self.assertEqual(len(capped), sf_notify_v2.MAX_EVENTS)
        self.assertEqual(capped[0]["dedupe_key"], "3")

    def test_prepare_keeps_isolated_skips_duplicate_and_refuses_overflow(self):
        isolated = {"state": "isolated", "dedupe_key": "stay", "extra": "leave"}
        event = _event()
        stored = sf_notify_v2.prepare_stored_events(
            "not-a-list", [event, dict(event)], precision=2)
        self.assertEqual(stored[0]["isolation_reason"], "not_list")
        kept = sf_notify_v2.prepare_stored_events([isolated], [event, dict(event)], precision=2)
        self.assertEqual(kept[0]["extra"], "leave")
        self.assertEqual(sum(item.get("dedupe_key") == event["dedupe_key"] for item in kept), 1)
        with mock.patch.object(sf_notify_v2, "_trim", return_value=[event] * (sf_notify_v2.MAX_EVENTS + 1)):
            self.assertIsNone(sf_notify_v2.prepare_stored_events([], [event]))
            self.assertFalse(sf_notify_v2.append_events([event]))

    def test_unreadable_or_non_list_record_is_not_delivered(self):
        with mock.patch.object(sf_config, "config_unavailable", return_value=True):
            with self.assertRaises(sf_config.ConfigUnreadableError):
                sf_notify_v2.list_events()
        path = Path(sf_config.CONFIG_PATH)
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw[sf_notify_v2.V2_KEY] = {"not": "a list"}
        path.write_text(json.dumps(raw), encoding="utf-8")
        loaded = sf_notify_v2.list_events()
        self.assertEqual(loaded[0]["isolation_reason"], "not_list")

    def test_claim_and_mutate_ignore_the_wrong_record(self):
        event = _event(state="leased", call_phase="not_started")
        path = Path(sf_config.CONFIG_PATH)
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw[sf_notify_v2.V2_KEY] = ["skip-me", event]
        path.write_text(json.dumps(raw), encoding="utf-8")
        self.assertIsNone(sf_notify_v2.claim_for_delivery(event["dedupe_key"], {"owner": "window"}))
        changed = sf_notify_v2.mutate(event["dedupe_key"], "lease_expired")
        self.assertEqual(changed["state"], "pending")
        self.assertIsNone(sf_notify_v2.mutate("missing-key", "cancel"))

    def test_sync_rejects_empty_or_different_events(self):
        self.assertFalse(sf_notify_v2.sync_persisted_events([]))
        self.assertFalse(sf_notify_v2.sync_persisted_events([_event()]))

    def test_render_uses_symbol_and_survives_decimal_lookup_failure(self):
        context = sf_i18n.source_context()
        event = _event()
        event["parameters"] = dict(event["parameters"], name="  ", code="")
        title, _body = sf_notify_v2.render_notification(context, event)
        self.assertIn(sf_i18n.message(context, "menu.symbol"), title)
        with mock.patch.object(sf_quote, "price_decimals", side_effect=RuntimeError("decimals")):
            again, _body = sf_notify_v2.render_notification(context, _event())
        self.assertTrue(again)

    def test_log_fields_and_diagnostics_omit_the_record(self):
        fields = sf_notify_v2.log_fields({})
        self.assertEqual(fields["error_code"], "")
        self.assertEqual(len(fields["dedupe_sha256"]), 64)
        sentinel = ["leave-me"]
        self.assertIs(sf_notify_v2.omit_from_diagnostics(sentinel), sentinel)
        exported = sf_notify_v2.omit_from_diagnostics({
            sf_notify_v2.V2_KEY: [_event()], "version": 1})
        self.assertNotIn(sf_notify_v2.V2_KEY, exported)
        self.assertEqual(exported["version"], 1)


if __name__ == "__main__":
    unittest.main()
