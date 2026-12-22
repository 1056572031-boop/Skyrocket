# -*- coding: utf-8 -*-
"""目标价生命周期协调器：只处理状态转换与持久化事务，不依赖 Qt。"""

from targets import drop_expired, merge_alerts


class TargetLifecycleCoordinator:
    """将目标价保存和清空从主窗口的 Qt 编排中分离。"""

    def __init__(self, save_alerts, now):
        self._save_alerts = save_alerts
        self._now = now

    def save(self, desired, live, code=""):
        """合并并清理目标价；仅在内容变化时落盘。

        返回 ``(ok, alerts, changed)``。保存失败时 alerts 保持 live，确保内存与磁盘一致。
        """
        # 过滤非 dict 项：merge_alerts/drop_expired 均假设元素是 dict，
        # 历史配置或外部写入可能混入脏数据。
        live = [a for a in (live or []) if isinstance(a, dict)]
        desired = [a for a in (desired or []) if isinstance(a, dict)]
        merged = drop_expired(merge_alerts(desired, live, now=self._now(), code=code), self._now(), code=code)
        # 早返回：内容没变就不写盘，省掉无谓磁盘 IO，也不依赖配置文件当前可写。
        if merged == live:
            return True, live, False
        if not self._save_alerts(merged):
            return False, live, False
        return True, merged, True

    def clear(self, live):
        """清空已有目标价；空状态不写盘，避免无谓依赖配置文件可写。"""
        live = [a for a in (live or []) if isinstance(a, dict)]
        if not live:
            return True, [], False
        if not self._save_alerts([]):
            return False, live, False
        return True, [], True


def commit_target_tick(session, price, *, load_alerts, roll_alerts_to_trading_day,
                       drop_expired, evaluate_tick, price_decimals, beijing_now,
                       log_line, code=""):
    """判定并保存一次目标价越线。

    返回 "fired" 表示已经保存并需要窗口去画动画、发提醒。
    返回 False 表示这次没做成，调用方不要当成成功。
    返回 None 表示没有新的触发。这里不弹窗、不重绘。
    """
    if not session._targets_enabled():
        return
    alerts = session._safe_alerts()
    if not alerts:
        return
    try:
        import sf_config
        with sf_config.config_transaction(timeout=0):
            uncertain = getattr(session, "_target_notification_uncertain", [])
            pending_uncertain = []
            if uncertain:
                import sf_notify_v2
                stored_keys = {event.get("dedupe_key") for event in sf_notify_v2.list_events()}
                wanted = [event.get("dedupe_key") for event in uncertain if isinstance(event, dict)]
                recorded = [key for key in wanted if key in stored_keys]
                # 只落了一部分：不重发，也不当成这批已经结束。
                if recorded and len(recorded) != len(wanted):
                    return False
                if len(recorded) != len(wanted):
                    # 跟这次命中写在一起。单独先写会多一次盘，重试时还会再补出同一条。
                    pending_uncertain = [event for event in uncertain if isinstance(event, dict)]
                else:
                    session._target_notification_uncertain = []
                    session._alerts = load_alerts(session.code)
                    session._target_notification_initial_timer.start(0)
            revision = sf_config.alerts_revision(session.code)
            expected_revision = getattr(session, "_target_expected_revision", None)
            expected = expected_revision[1] if expected_revision else None
            rolls = getattr(session, "_target_batch_rolls", {})
            while expected in rolls:
                expected = rolls[expected]
            if expected_revision and revision != expected:
                return
            stored = load_alerts(session.code)
            if sf_config.config_unavailable():
                return False
            market_code = code if str(code).lower().startswith(("hk", "us")) else ""
            if market_code:
                alerts, rolled = roll_alerts_to_trading_day(stored, code=market_code)
                evaluation_time = getattr(session, "_target_received_time", None)
                alerts = drop_expired(alerts, evaluation_time or beijing_now(), code=market_code)
            else:
                alerts, rolled = roll_alerts_to_trading_day(stored)
                evaluation_time = getattr(session, "_target_received_time", None)
                alerts = drop_expired(alerts, evaluation_time or beijing_now())
            if rolled or alerts != stored:
                ok = session._persist_alerts(alerts, expected=stored)
                session._after_save_config(ok)
                if not ok:
                    return False
                session._alerts = alerts
                stored = alerts
                new_revision = sf_config.alerts_revision(session.code)
                if new_revision != revision:
                    rolls[revision] = new_revision
                session._target_retry_revision = new_revision
            try:
                kwargs = {"now": evaluation_time} if evaluation_time is not None else {}
                kwargs["context"] = getattr(session, "i18n", None)
                if market_code:
                    kwargs["code"] = market_code
                out, fired = evaluate_tick(
                    alerts, price, decimals=price_decimals(session.code), **kwargs)
            except Exception as exc:
                log_line("target tick evaluation failed: %r" % (exc,), "WARNING")
                return False
            if fired:
                events = session._target_notification_events(fired)
                combined = list(pending_uncertain)
                seen = {event.get("dedupe_key") for event in combined}
                for event in events:
                    key = event.get("dedupe_key") if isinstance(event, dict) else None
                    if key not in seen:
                        combined.append(event)
                        seen.add(key)
                ok = session._persist_alerts(out, expected=stored, v2_events=combined or None)
                session._after_save_config(ok)
                if not ok:
                    session._target_notification_uncertain = events
                    return False
                session._target_notification_uncertain = []
            elif pending_uncertain:
                import sf_notify_v2
                if not sf_notify_v2.append_events(
                        pending_uncertain, precision=price_decimals(session.code)):
                    return False
                session._target_notification_uncertain = []
                session._alerts = load_alerts(session.code)
                session._target_notification_initial_timer.start(0)
            session._alerts = out
        if not fired:
            return
        return "fired"
    except TimeoutError:
        return False
    except OSError as exc:
        log_line("evaluate targets error: %r" % (exc,), "WARNING")
        return False
    except Exception as exc:
        log_line("evaluate targets error: %r" % (exc,), "WARNING")
        return False
