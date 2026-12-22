"""股价碰到目标价时，判定和保存不依赖窗口；窗口只负责随后的动画和提醒。"""

from contextlib import contextmanager
from unittest import mock

from tests._base import SFCase


class _Session:
    def __init__(self, alerts):
        self.code = "sh600519"
        self._alerts = list(alerts)
        self._target_notification_uncertain = []
        self._target_expected_revision = None
        self._target_batch_rolls = {}
        self._target_received_time = None
        self._target_retry_revision = None
        self.persisted = None
        self.ui_called = False

    def _targets_enabled(self):
        return True

    def _safe_alerts(self):
        return list(self._alerts)

    def _persist_alerts(self, alerts, expected=None, outbox_events=None, v2_events=None, code=None):
        self.persisted = (alerts, expected, outbox_events)
        self.v2_events = v2_events
        return True

    def _after_save_config(self, ok):
        self.saved = ok

    def _target_notification_events(self, fired):
        self.fired = list(fired)
        return [{"id": "event-1", "code": self.code}]

    def _sync_target_panel(self):
        self.ui_called = True


class TargetTickCommitTests(SFCase):
    def test_disabled_targets_do_not_save(self):
        from sf_target_lifecycle import commit_target_tick

        class Off(_Session):
            def _targets_enabled(self):
                return False

        session = Off([{"direction": "above", "target": 10.0, "state": "pending",
                        "session_date": "2026-12-17"}])

        @contextmanager
        def transaction(timeout=0):
            yield

        with mock.patch("sf_config.config_transaction", transaction):
            outcome = commit_target_tick(
                session, 11.0,
                load_alerts=lambda code: [],
                roll_alerts_to_trading_day=lambda stored: (list(stored), False),
                drop_expired=lambda items, now: list(items),
                evaluate_tick=lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("不应判定")),
                price_decimals=lambda code: 2,
                beijing_now=lambda: None,
                log_line=lambda *args: None,
            )
        self.assertIsNone(outcome)
        self.assertIsNone(session.persisted)

    def test_empty_alerts_do_not_save(self):
        from sf_target_lifecycle import commit_target_tick

        session = _Session([])

        @contextmanager
        def transaction(timeout=0):
            yield

        with mock.patch("sf_config.config_transaction", transaction):
            outcome = commit_target_tick(
                session, 11.0,
                load_alerts=lambda code: [],
                roll_alerts_to_trading_day=lambda stored: (list(stored), False),
                drop_expired=lambda items, now: list(items),
                evaluate_tick=lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("不应判定")),
                price_decimals=lambda code: 2,
                beijing_now=lambda: None,
                log_line=lambda *args: None,
            )
        self.assertIsNone(outcome)
        self.assertIsNone(session.persisted)

    def test_revision_mismatch_does_not_save_or_draw(self):
        from sf_target_lifecycle import commit_target_tick

        alerts = [{"direction": "above", "target": 10.0, "state": "pending",
                   "session_date": "2026-12-17"}]
        session = _Session(alerts)
        session._target_expected_revision = (False, "rev-old")  # discipline-ok(R5): 提交入口只读这个预期版本，没有公开设置口。

        @contextmanager
        def transaction(timeout=0):
            yield

        with mock.patch("sf_config.alerts_revision", return_value="rev-new"), \
                mock.patch("sf_config.config_transaction", transaction):
            outcome = commit_target_tick(
                session, 11.0,
                load_alerts=lambda code: alerts,
                roll_alerts_to_trading_day=lambda stored: (stored, False),
                drop_expired=lambda items, now: items,
                evaluate_tick=lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("不应判定")),
                price_decimals=lambda code: 2,
                beijing_now=lambda: None,
                log_line=lambda *args: None,
            )
        self.assertIsNone(outcome)
        self.assertIsNone(session.persisted)
        self.assertFalse(session.ui_called)

    def test_crossing_saves_and_reports_fired_without_drawing(self):
        from sf_target_lifecycle import commit_target_tick

        alerts = [{"direction": "above", "target": 10.0, "state": "pending",
                   "session_date": "2026-12-17"}]
        updated = [{"direction": "above", "target": 10.0, "state": "hit",
                    "session_date": "2026-12-17"}]
        fired = [{"direction": "above", "target": 10.0, "session_date": "2026-12-17",
                  "price": 11.0}]
        session = _Session(alerts)

        @contextmanager
        def transaction(timeout=0):
            yield

        def evaluate(items, price, decimals=2, **kwargs):
            return updated, fired

        with mock.patch("sf_config.alerts_revision", return_value="rev-1"), \
                mock.patch("sf_config.config_unavailable", return_value=False), \
                mock.patch("sf_config.config_transaction", transaction), \
                mock.patch("sf_notify_v2.append_events", return_value=True) as append:
            outcome = commit_target_tick(
                session, 11.0,
                load_alerts=lambda code: list(alerts),
                roll_alerts_to_trading_day=lambda stored: (list(stored), False),
                drop_expired=lambda items, now: list(items),
                evaluate_tick=evaluate,
                price_decimals=lambda code: 2,
                beijing_now=lambda: None,
                log_line=lambda *args: None,
            )
        self.assertEqual(outcome, "fired")
        self.assertEqual(session.persisted[0], updated)
        self.assertEqual(session.v2_events[0]["id"], "event-1")
        append.assert_not_called()
        self.assertEqual(session._alerts, updated)  # discipline-ok(R5): 命中后的内存列表只有这个字段。  # discipline-ok(R5): 命中后的内存列表只有这个字段。
        self.assertFalse(session.ui_called)

    def test_overseas_commit_passes_market_code_to_lifecycle_hooks(self):
        from sf_target_lifecycle import commit_target_tick

        session = _Session([{"direction": "above", "target": 10.0, "state": "pending",
                             "session_date": "2026-12-22"}])
        session.code = "hk00700"
        seen = []

        @contextmanager
        def transaction(timeout=0):
            yield

        def roll(items, code=""):
            seen.append(("roll", code))
            return list(items), False

        def expire(items, now, code=""):
            seen.append(("expire", code))
            return list(items)

        def evaluate(items, price, decimals=2, code="", **kwargs):
            seen.append(("evaluate", code))
            return [{**items[0], "state": "hit"}], [{"direction": "above", "target": 10.0,
                                                         "session_date": "2026-12-22", "price": price}]

        with mock.patch("sf_config.alerts_revision", return_value="rev-1"), \
                mock.patch("sf_config.config_unavailable", return_value=False), \
                mock.patch("sf_config.config_transaction", transaction), \
                mock.patch("sf_notify_v2.append_events", return_value=True):
            outcome = commit_target_tick(
                session, 11.0, code="hk00700",
                load_alerts=lambda code: list(session._alerts),  # discipline-ok(R5): 测试夹具只读内部告警列表。
                roll_alerts_to_trading_day=roll,
                drop_expired=expire,
                evaluate_tick=evaluate,
                price_decimals=lambda code: 2,
                beijing_now=lambda: None,
                log_line=lambda *args: None,
            )
        self.assertEqual(outcome, "fired")
        self.assertEqual(seen, [("roll", "hk00700"), ("expire", "hk00700"), ("evaluate", "hk00700")])
