# -*- coding: utf-8 -*-
"""新版目标价提醒 outbox。

独立键 target_notification_outbox_v2。不读取、不投递、不迁移旧键
target_notification_outbox。非法事件留在这份记录里标成 isolated，不另建文件。
最多 1024 条，不设天数。成功或过期在结果写入后删除。结果不明的审计留到卸载，
诊断导出会整段去掉这一键。
"""
from __future__ import annotations

import hashlib
import math
import uuid
from copy import deepcopy

V2_KEY = "target_notification_outbox_v2"
OLD_KEY = "target_notification_outbox"
MAX_EVENTS = 1024
LEASE_SECONDS = 45
EVENT_TYPE = "target_price_hit"
MESSAGE_KEYS = frozenset({
    "notification.price_alert_title",
    "notification.crossed_with_last",
    "notification.crossed_while_closed",
})
REQUIRED_PARAMETERS = ("name", "code", "price", "direction", "effective_date")
OPTIONAL_PARAMETERS = frozenset({"last_price"})
CALL_PHASES = frozenset({"not_started", "started", "provider_result_recorded"})
CHANNELS = frozenset({"un", "osascript"})
TERMINAL_STATES = frozenset({
    "provider_accepted", "provider_rejected", "delivery_unknown", "isolated", "cancelled",
})
_FIELDS = (
    "schema", "event_type", "message_key", "parameters", "dedupe_key", "created_at",
    "state", "call_phase", "provider_channel", "audit_record_committed", "lease",
    "attempts", "isolation_reason", "operator",
)


def dedupe_for(code, direction, price, effective_date, precision):
    rendered = ("%." + str(int(precision)) + "f") % float(price)
    return "target_price_hit:%s:%s:%s:%s" % (code, direction, rendered, effective_date)


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _isolated(raw, reason):
    event = {
        "schema": 2,
        "event_type": EVENT_TYPE,
        "message_key": "notification.price_alert_title",
        "parameters": {"name": "", "code": "", "price": 0.0,
                       "direction": "above", "effective_date": ""},
        "dedupe_key": "isolated:" + uuid.uuid4().hex,
        "created_at": "",
        "state": "isolated",
        "call_phase": "not_started",
        "provider_channel": "un",
        "audit_record_committed": False,
        "lease": None,
        "attempts": 0,
        "isolation_reason": reason,
    }
    if isinstance(raw, dict):
        for key in ("created_at", "dedupe_key", "message_key", "provider_channel"):
            if isinstance(raw.get(key), str):
                event[key] = raw[key]
    event["state"] = "isolated"
    event["isolation_reason"] = reason
    return event


def normalize_event(raw, *, precision=2):
    """合法事件原样规范化。非法事件变成同一记录里的 isolated，不另存文件。"""
    if not isinstance(raw, dict):
        return _isolated(raw, "not_object")
    unknown = set(raw) - set(_FIELDS)
    if unknown:
        return _isolated(raw, "unknown_field")
    parameters = raw.get("parameters")
    if not isinstance(parameters, dict):
        return _isolated(raw, "parameters")
    if set(REQUIRED_PARAMETERS) - set(parameters) or set(parameters) - (set(REQUIRED_PARAMETERS) | OPTIONAL_PARAMETERS):
        return _isolated(raw, "parameters")
    if raw.get("schema") != 2 or raw.get("event_type") != EVENT_TYPE:
        return _isolated(raw, "schema")
    if raw.get("message_key") not in MESSAGE_KEYS:
        return _isolated(raw, "message_key")
    if raw.get("provider_channel") not in CHANNELS or raw.get("call_phase") not in CALL_PHASES:
        return _isolated(raw, "channel")
    direction = parameters.get("direction")
    if direction not in ("above", "below") or not _finite(parameters.get("price")):
        return _isolated(raw, "parameters")
    if "last_price" in parameters and not _finite(parameters.get("last_price")):
        return _isolated(raw, "parameters")
    if not isinstance(parameters.get("code"), str) or not isinstance(parameters.get("effective_date"), str):
        return _isolated(raw, "parameters")
    if not isinstance(parameters.get("name"), str):
        return _isolated(raw, "parameters")
    expected = dedupe_for(parameters["code"], direction, parameters["price"],
                          parameters["effective_date"], precision)
    if raw.get("dedupe_key") != expected:
        return _isolated(raw, "dedupe_key")
    state = raw.get("state")
    if state not in {"pending", "leased", "provider_submitted", *TERMINAL_STATES}:
        return _isolated(raw, "state")
    event = {
        "schema": 2,
        "event_type": EVENT_TYPE,
        "message_key": raw["message_key"],
        "parameters": {
            "name": parameters["name"],
            "code": parameters["code"],
            "price": float(parameters["price"]),
            "direction": direction,
            "effective_date": parameters["effective_date"],
        },
        "dedupe_key": expected,
        "created_at": raw.get("created_at") if isinstance(raw.get("created_at"), str) else "",
        "state": state,
        "call_phase": raw["call_phase"],
        "provider_channel": raw["provider_channel"],
        "audit_record_committed": raw.get("audit_record_committed") is True,
        "lease": raw.get("lease"),
        "attempts": raw.get("attempts") if type(raw.get("attempts")) is int else 0,
    }
    if "last_price" in parameters:
        event["parameters"]["last_price"] = float(parameters["last_price"])
    if state == "isolated":
        event["isolation_reason"] = raw.get("isolation_reason") or "isolated"
    return event


def build_event(*, name, code, price, direction, effective_date, precision,
                message_key, last_price=None, created_at, channel="un"):
    parameters = {
        "name": name,
        "code": code,
        "price": float(price),
        "direction": direction,
        "effective_date": effective_date,
    }
    if last_price is not None:
        parameters["last_price"] = float(last_price)
    raw = {
        "schema": 2,
        "event_type": EVENT_TYPE,
        "message_key": message_key,
        "parameters": parameters,
        "dedupe_key": dedupe_for(code, direction, price, effective_date, precision),
        "created_at": created_at,
        "state": "pending",
        "call_phase": "not_started",
        "provider_channel": channel,
        "audit_record_committed": False,
        "lease": None,
        "attempts": 0,
    }
    return normalize_event(raw, precision=precision)


def transition(event, action, **payload):
    """纯状态迁移。不允许的迁移把事件标成 isolated，不发送。"""
    current = deepcopy(event)
    state = current.get("state")
    phase = current.get("call_phase")
    if action == "lease" and state == "pending" and phase == "not_started":
        current["state"] = "leased"
        current["lease"] = payload.get("lease")
        return current
    if action == "lease_expired" and (
            (state == "leased" and phase == "not_started")
            or (state == "provider_submitted" and phase == "started")):
        current["state"] = "pending"
        current["call_phase"] = "not_started"
        current["lease"] = None
        return current
    if action == "start_call" and state == "leased" and phase == "not_started":
        current["state"] = "provider_submitted"
        current["call_phase"] = "started"
        current["attempts"] = int(current.get("attempts") or 0) + 1
        return current
    if action == "provider_accepted" and state == "provider_submitted":
        lease = current.get("lease") if isinstance(current.get("lease"), dict) else {}
        owner = payload.get("owner")
        # 另一个窗口已经接走这条租约。迟到回包不能删，也不能标成非法迁移。
        if owner is not None and owner != lease.get("owner"):
            return event
        if payload.get("dedupe_key") != current.get("dedupe_key") or payload.get("accepted") is not True:
            current["state"] = "isolated"
            current["isolation_reason"] = "provider_result"
            return current
        current["state"] = "provider_accepted"
        current["call_phase"] = "provider_result_recorded"
        return current
    if action == "provider_rejected" and state == "provider_submitted":
        current["state"] = "provider_rejected"
        current["call_phase"] = "provider_result_recorded"
        return current
    if action == "retry_later" and state == "provider_submitted" and phase == "started":
        current["state"] = "pending"
        current["call_phase"] = "not_started"
        current["lease"] = None
        return current
    if action == "delivery_unknown" and (state == "provider_submitted" or phase == "started"):
        if state == "pending" or (state == "leased" and phase == "not_started"):
            current["state"] = "isolated"
            current["isolation_reason"] = "delivery_unknown_forbidden"
            return current
        current["state"] = "delivery_unknown"
        current["call_phase"] = "provider_result_recorded"
        current["audit_record_committed"] = True
        current["isolation_reason"] = "may_be_undelivered"
        return current
    if action == "cancel" and phase == "not_started" and state in ("pending", "leased"):
        current["state"] = "cancelled"
        current["operator"] = "local_user_action"
        return current
    current["state"] = "isolated"
    current["isolation_reason"] = "illegal_transition"
    return current


def rollback_blocked(events):
    for event in events:
        state = event.get("state")
        phase = event.get("call_phase")
        if state == "pending":
            return True
        if state == "leased" and phase == "not_started":
            return True
        if state == "provider_submitted":
            return True
    return False


def _trim(events):
    kept = list(events)
    while len(kept) > MAX_EVENTS:
        index = next((pos for pos, event in enumerate(kept)
                      if event.get("state") != "delivery_unknown"), None)
        if index is None:
            break
        kept.pop(index)
    return kept[-MAX_EVENTS:]


def _load_config():
    import sf_config
    if sf_config.config_unavailable() or __import__("os").path.islink(sf_config.CONFIG_PATH):
        raise sf_config.ConfigUnreadableError("configuration unavailable")
    base = sf_config._outbox_base()
    value = base.get(V2_KEY, [])
    if not isinstance(value, list):
        value = [_isolated(value, "not_list")]
    return base, value


def _write(base, events):
    import sf_config
    updated = dict(base)
    updated[V2_KEY] = events
    # 旧键如果本来就在配置里，dict 复制会原样留着；这里不读取它的内容。
    sf_config._atomic_write_json(sf_config._config_write_path(), updated)


def list_events():
    _base, events = _load_config()
    return [deepcopy(event) for event in events if isinstance(event, dict)]


def prepare_stored_events(current, incoming, *, precision=2):
    """把新事件并进现有 v2 记录。超限返回 None，不写盘。"""
    if not isinstance(current, list):
        current = [_isolated(current, "not_list")]
    stored = []
    for item in current:
        if isinstance(item, dict) and item.get("state") == "isolated":
            stored.append(item)
        else:
            stored.append(normalize_event(item, precision=precision))
    seen = {event.get("dedupe_key") for event in stored
            if event.get("state") not in {"isolated"}}
    for item in incoming or []:
        event = normalize_event(item, precision=precision)
        key = event.get("dedupe_key")
        if event.get("state") != "isolated" and key in seen:
            continue
        stored.append(event)
        if event.get("state") != "isolated":
            seen.add(key)
    stored = [event for event in stored
              if event.get("state") not in {"provider_accepted"}]
    stored = _trim(stored)
    if len(stored) > MAX_EVENTS:
        return None
    return stored


def claim_for_delivery(event_id, lease):
    """认领并开始投递，只写一次盘。"""
    import sf_config
    with sf_config.config_transaction():
        base, current = _load_config()
        changed = None
        updated = []
        for event in current:
            if not isinstance(event, dict) or event.get("dedupe_key") != event_id:
                updated.append(event)
                continue
            if event.get("state") == "pending" and event.get("call_phase") == "not_started":
                stepped = transition(event, "lease", lease=lease)
                stepped = transition(stepped, "start_call")
                changed = stepped
                updated.append(stepped)
            else:
                updated.append(event)
        if changed is None:
            return None
        _write(base, _trim(updated))
        return changed


def sync_persisted_events(expected_events):
    """确认 v2 事件已经在主配置里，并同步目录。不读取、不写入旧键。"""
    import os
    import sf_config
    try:
        if not expected_events:
            return False
        if list_events() != list(expected_events):
            return False
        with open(sf_config._config_write_path(), "rb") as current_file:
            os.fsync(current_file.fileno())
        directory = os.path.dirname(sf_config.CONFIG_PATH) or "."
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return True
    except Exception as exc:
        from sf_logging import log_line
        log_line("sync persisted notification events failed: %r" % (exc,), "WARNING")
        return False


def append_events(events, *, precision=2):
    import sf_config
    with sf_config.config_transaction():
        base, current = _load_config()
        stored = prepare_stored_events(current, events, precision=precision)
        if stored is None:
            return False
        _write(base, stored)
        return True


def mutate(event_id, action, **payload):
    """按 dedupe_key 迁移。成功、过期和已确认的拒绝在结果确定后从记录中删除。"""
    import sf_config
    with sf_config.config_transaction():
        base, current = _load_config()
        changed = None
        updated = []
        for event in current:
            if not isinstance(event, dict) or event.get("dedupe_key") != event_id:
                updated.append(event)
                continue
            changed = transition(event, action, **payload)
            # 成功、过期、以及已经确认的用户拒绝都不再重试，从记录里删除。
            if action == "expire" or changed.get("state") in {"provider_accepted", "provider_rejected"}:
                continue
            updated.append(changed)
        if changed is None:
            return None
        _write(base, _trim(updated))
        return changed


def render_notification(context, event):
    """投递时按当前上下文重新生成标题和正文，不使用旧的中文 title/body。"""
    from sf_i18n import message
    from targets import _fmt_target
    parameters = event.get("parameters") or {}
    label = str(parameters.get("name") or "").strip() or str(parameters.get("code") or "").strip()
    if not label:
        label = message(context, "menu.symbol")
    title = message(context, "notification.price_alert_title", name=_isolate(label))
    direction = parameters.get("direction")
    direction_text = message(
        context,
        "target_price.rises_to" if direction == "above" else "target_price.falls_to")
    precision = 2
    try:
        from sf_quote import price_decimals
        precision = price_decimals(parameters.get("code"))
    except Exception:
        precision = 2
    target_text = _fmt_target(parameters.get("price"), precision)
    key = event.get("message_key")
    if key == "notification.crossed_with_last":
        last_text = _fmt_target(parameters.get("last_price", parameters.get("price")), precision)
        body = message(context, key, direction=direction_text, target=_isolate(target_text),
                       last_price=_isolate(last_text))
    elif key == "notification.crossed_while_closed":
        body = message(context, key, direction=direction_text, target=_isolate(target_text))
    else:
        body = title
    return title, body


def _isolate(value):
    return "\u2068" + str(value) + "\u2069"


def log_fields(event):
    """日志只留事件身份摘要，不留股票名称、价格或正文。"""
    dedupe = str(event.get("dedupe_key") or "")
    return {
        "event_id": hashlib.sha256(dedupe.encode("utf-8")).hexdigest()[:16],
        "dedupe_sha256": hashlib.sha256(dedupe.encode("utf-8")).hexdigest(),
        "state": event.get("state"),
        "channel": event.get("provider_channel"),
        "error_code": event.get("isolation_reason") or "",
    }


def omit_from_diagnostics(config):
    """诊断副本去掉整段 v2 记录，包括结果不明的审计。不改用户配置本身。"""
    if not isinstance(config, dict):
        return config
    copied = dict(config)
    copied.pop(V2_KEY, None)
    return copied
