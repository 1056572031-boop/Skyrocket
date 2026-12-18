# -*- coding: utf-8 -*-
"""新版通知状态机。使用临时配置，不读旧 outbox，也不碰用户目录。"""
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SF_CONFIG_PATH", str(Path(tempfile.mkdtemp(prefix="sf-i18n-notify-")) / "config.json"))

import sf_config  # noqa: E402
import sf_notify_v2  # noqa: E402
import sf_i18n  # noqa: E402
from tests._base import SFCase  # noqa: E402


def _event():
    return sf_notify_v2.build_event(
        name="Example Security", code="TEST-0001", price=1500.0, direction="above",
        effective_date="2026-12-11", precision=2,
        message_key="notification.price_alert_title", created_at="2026-12-11T09:30:00Z")


class NotifyV2Tests(SFCase):
    def setUp(self):
        super().setUp()
        path = Path(sf_config.CONFIG_PATH)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "version": 1,
            "target_notification_outbox": [{"id": "old", "title": "保留", "body": "不读"}],
        }), encoding="utf-8")

    def test_sample_shape_and_illegal_event_stays_in_the_same_record(self):
        event = _event()
        self.assertEqual(event["dedupe_key"], "target_price_hit:TEST-0001:above:1500.00:2026-12-11")
        self.assertEqual(event["state"], "pending")
        illegal = sf_notify_v2.normalize_event({"schema": 2, "provider_channel": "sms"})
        self.assertEqual(illegal["state"], "isolated")
        self.assertTrue(sf_notify_v2.append_events([event, illegal]))
        stored = sf_notify_v2.list_events()
        self.assertEqual(len(stored), 2)
        self.assertTrue(any(item["state"] == "isolated" for item in stored))
        raw = json.loads(Path(sf_config.CONFIG_PATH).read_text(encoding="utf-8"))
        self.assertEqual(raw["target_notification_outbox"][0]["title"], "保留")
        self.assertNotIn("sms", json.dumps(raw["target_notification_outbox"]))

    def test_state_machine_and_rollback_gate(self):
        event = _event()
        leased = sf_notify_v2.transition(event, "lease", lease={"token": "abc"})
        self.assertEqual(leased["state"], "leased")
        blocked = sf_notify_v2.transition(leased, "delivery_unknown")
        self.assertEqual(blocked["state"], "isolated")
        started = sf_notify_v2.transition(leased, "start_call")
        self.assertEqual(started["state"], "provider_submitted")
        self.assertEqual(started["call_phase"], "started")
        unknown = sf_notify_v2.transition(started, "delivery_unknown")
        self.assertEqual(unknown["state"], "delivery_unknown")
        self.assertTrue(unknown["audit_record_committed"])
        self.assertFalse(sf_notify_v2.rollback_blocked([unknown]))
        self.assertTrue(sf_notify_v2.rollback_blocked([started]))
        accepted = sf_notify_v2.transition(started, "provider_accepted",
                                           accepted=True, dedupe_key=started["dedupe_key"])
        self.assertEqual(accepted["state"], "provider_accepted")
        cancelled = sf_notify_v2.transition(event, "cancel")
        self.assertEqual(cancelled["operator"], "local_user_action")
        self.assertNotIn("Apple", json.dumps(cancelled))

    def test_success_is_removed_and_unknown_audit_is_kept_out_of_diagnostics(self):
        event = _event()
        sf_notify_v2.append_events([event])
        leased = sf_notify_v2.mutate(event["dedupe_key"], "lease", lease={"token": "abc"})
        sf_notify_v2.mutate(leased["dedupe_key"], "start_call")
        sf_notify_v2.mutate(leased["dedupe_key"], "delivery_unknown")
        self.assertEqual(len(sf_notify_v2.list_events()), 1)
        exported = sf_config.redact_config(json.loads(Path(sf_config.CONFIG_PATH).read_text(encoding="utf-8")))
        self.assertNotIn(sf_notify_v2.V2_KEY, exported)
        self.assertIn("target_notification_outbox", exported)
        rendered_title, _body = sf_notify_v2.render_notification(sf_i18n.source_context(), event)
        self.assertIn("Price Alert", rendered_title)
        self.assertNotIn("目标价", rendered_title)

    def test_old_loader_is_not_used_by_append(self):
        def fail_if_called(*_args, **_kwargs):
            raise AssertionError("new outbox must not read the old key")
        original = sf_config.load_target_notification_outbox
        sf_config.load_target_notification_outbox = fail_if_called
        try:
            self.assertTrue(sf_notify_v2.append_events([_event()]))
        finally:
            sf_config.load_target_notification_outbox = original


if __name__ == "__main__":
    unittest.main()
