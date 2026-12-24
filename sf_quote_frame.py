# -*- coding: utf-8 -*-
"""这一刷行情只许有一种说法。

标题、价格颜色都读这一份结果。没有网、行情过时的时候，价格不能再画成刚更新的样子。
"""

from __future__ import annotations

from dataclasses import dataclass


WAITING = "waiting"
LIVE = "live"
STALE = "stale"
OFFLINE = "offline"


@dataclass(frozen=True)
class QuoteFrame:
    kind: str
    price_looks_live: bool
    headline_key: str | None
    detail_key: str | None


def quote_frame(*, net_ok: bool, quote_stale: bool, has_quote: bool) -> QuoteFrame:
    """一次刷新只返回一种说法。没有网优先于过时，过时优先于还在等第一口价。"""
    if not net_ok:
        return QuoteFrame(OFFLINE, False, "error.network", "error.network_detail")
    if quote_stale:
        return QuoteFrame(STALE, False, "error.quote_stale", "error.quote_stale_detail")
    if not has_quote:
        return QuoteFrame(WAITING, False, "quote.loading", None)
    return QuoteFrame(LIVE, True, None, None)


def frame_for(host) -> QuoteFrame:
    """从主窗口当前展示字段读出这一刷的唯一说法。"""
    quote = getattr(host, "quote", None)
    return quote_frame(
        net_ok=bool(getattr(host, "_net_ok", True)),
        quote_stale=bool(getattr(host, "_quote_stale", False)),
        has_quote=bool(quote),
    )
