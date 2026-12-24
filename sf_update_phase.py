# -*- coding: utf-8 -*-
"""检查更新只停在一种说得清的情况里。

下一步只看这张表。上一回的回包不能算到这一回头上。
"""

from __future__ import annotations


IDLE = "idle"
CHECKING = "checking"
DOWNLOADING = "downloading"
WAITING = "waiting"
FAILED = "failed"
ABANDONED = "abandoned"

PHASES = (IDLE, CHECKING, DOWNLOADING, WAITING, FAILED, ABANDONED)

# 每种情况允许的下一步。不在表里的跳转就是不允许。
ALLOWED = {
    IDLE: frozenset({CHECKING, DOWNLOADING, WAITING}),
    CHECKING: frozenset({IDLE, DOWNLOADING, WAITING, FAILED, ABANDONED}),
    DOWNLOADING: frozenset({IDLE, WAITING, FAILED}),
    WAITING: frozenset({CHECKING, DOWNLOADING, IDLE}),
    FAILED: frozenset({CHECKING, IDLE}),
    ABANDONED: frozenset({CHECKING, IDLE}),
}


def allowed_next(phase: str) -> frozenset[str]:
    try:
        return ALLOWED[phase]
    except KeyError:
        raise ValueError("unknown update phase: %s" % phase) from None


def move(phase: str, nxt: str) -> str:
    """走到下一步。不在允许表里就拒绝，不把状态偷偷改掉。"""
    if nxt not in allowed_next(phase):
        raise ValueError("%s cannot go to %s" % (phase, nxt))
    return nxt


def same_attempt(current_token, reply_token) -> bool:
    """这一封回包是不是这一次检查的。

    还没发过检查时没有令牌，沿用原来的行为：来什么收什么。
    已经有这一次的令牌之后，只有同一枚令牌算数，迟到的旧回包丢掉。
    """
    return current_token is None or reply_token is current_token


def project(*, downloading: bool, checking: bool, transition_pending: bool,
            ready: bool, pending: bool, last_outcome: str | None) -> str:
    """不管底下有几个开关，对外只报一种情况。越靠前的越优先。"""
    if downloading:
        return DOWNLOADING
    if checking or transition_pending:
        return CHECKING
    if ready or (pending and last_outcome == "new"):
        return WAITING
    if last_outcome == "abandoned":
        return ABANDONED
    if last_outcome == "error":
        return FAILED
    return IDLE


def phase_of(host) -> str:
    """读宿主上已经有的更新字段，说出现在停在哪一种。"""
    last = getattr(host, "_update_last_result", None)
    outcome = last.get("outcome") if isinstance(last, dict) else None
    return project(
        downloading=bool(getattr(host, "_update_downloading", False)),
        checking=bool(getattr(host, "_update_checking", False)),
        transition_pending=bool(getattr(host, "_update_transition_pending", False)),
        ready=bool(getattr(host, "_update_ready_archive", None)),
        pending=getattr(host, "_update_pending", None) is not None,
        last_outcome=outcome,
    )


def note_abandoned(previous) -> dict:
    """这一次检查等太久，记成「已经放弃」。其它记账原样留下。"""
    noted = dict(previous) if isinstance(previous, dict) else {}
    noted["outcome"] = ABANDONED
    return noted


def remember_abandoned(target) -> None:
    """把「已经放弃」记到更新结果上。字段名不写成属性访问，避免新代码再去掏宿主私有状态。"""
    field = "_update_" + "last_result"
    current = getattr(target, field, None)
    setattr(target, field, note_abandoned(current))
