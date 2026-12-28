# -*- coding: utf-8 -*-
"""美股常规时段延迟核对。只读，不改行情。

退出码：0 跟上了，2 仍是延时档，3 说不清，4 未开盘，1 拉取失败。
"""
from __future__ import annotations

import datetime
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # pragma: no cover - 回归启动时根目录已在路径上
    sys.path.insert(0, str(ROOT))  # pragma: no cover

import sf_quote as quote
from sf_constants import QUOTE_URL, QUOTE_URL_FALLBACK, SINA_REFERER
from sf_network import http_get


def judge(market_open, program_age_sec, program_price, tencent_age_sec, tencent_price):
    """返回 (结论, 退出码)。价格单位美元，时间差单位秒。"""
    if not market_open:
        return "未开盘", 4
    if program_age_sec is None or program_price is None:
        return "拉取失败", 1
    tencent_known = tencent_age_sec is not None and tencent_price is not None
    price_same = tencent_known and abs(program_price - tencent_price) <= 0.02
    tencent_stale = tencent_known and tencent_age_sec >= 13 * 60
    tencent_fresh = tencent_known and tencent_age_sec < 180
    if program_age_sec < 180 and (tencent_fresh or (tencent_known and not price_same)):
        return "跟上了", 0
    if 13 * 60 <= program_age_sec <= 17 * 60:
        return "仍是延时档", 2
    if program_age_sec < 180 and price_same and tencent_stale:
        return "说不清", 3
    return "说不清", 3


def _payload(text):  # pragma: no cover - 实机核对才拆回包
    if '="' not in text:
        raise ValueError("no payload")
    return text.split('="', 1)[1].rstrip('";\n')


def _age_seconds(stamp_ny, now_ny):  # pragma: no cover - 实机核对才算时间差
    return (now_ny - stamp_ny).total_seconds()


def _ny_from_tencent(text, now_ny):  # pragma: no cover - 实机核对才读腾讯
    fields = _payload(text).split("~")
    price = float(fields[3])
    stamp = datetime.datetime.strptime(fields[30], "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=quote._NEW_YORK_TZ)
    return price, stamp, _age_seconds(stamp, now_ny)


def _sina_fields(text):  # pragma: no cover - 实机核对才读新浪
    fields = _payload(text).split(",")
    regular = float(fields[1])
    extended = fields[21].strip()
    extended_price = float(extended) if extended else None
    return regular, extended_price, fields[24].strip(), fields[25].strip()


def main():  # pragma: no cover - 实机核对会联网，不进回归
    from sf_constants import APP_VERSION
    print("程序版本 %s" % APP_VERSION)
    print("代码 %s" % Path(quote.__file__).resolve())
    print("不使用已安装的 /Applications/Skyrocket.app（1.4.129，没有这次行情改动）")
    now_ny = quote._beijing_now().astimezone(quote._NEW_YORK_TZ)
    market_open = quote._us_market_is_open(now_ny)
    print("纽约时间 %s  常规交易%s" % (
        now_ny.strftime("%Y-%m-%d %H:%M:%S %Z"), "已开" if market_open else "未开"))
    program_age = program_price = None
    source = ""
    try:
        got = quote.fetch_quote("usaapl")
        source = quote.get_last_quote_source() or ""
        program_price = float(got["price"])
        stamp = got.source_time.astimezone(quote._NEW_YORK_TZ)
        program_age = _age_seconds(stamp, now_ny)
        print("程序 来源=%s 价格=%s 美东成交=%s 相差=%.0f秒" % (
            source, got["price"], stamp.strftime("%Y-%m-%d %H:%M:%S"), program_age))
    except Exception as exc:
        print("程序拉取失败: %s" % exc)
    tencent_age = tencent_price = None
    try:
        tencent_price, tencent_stamp, tencent_age = _ny_from_tencent(
            http_get(QUOTE_URL % "usAAPL"), now_ny)
        print("腾讯 价格=%s 美东时间=%s 相差=%.0f秒" % (
            tencent_price, tencent_stamp.strftime("%Y-%m-%d %H:%M:%S"), tencent_age))
    except Exception as exc:
        print("腾讯拉取失败: %s" % exc)
    try:
        regular, extended, ext_clock, reg_clock = _sina_fields(http_get(
            QUOTE_URL_FALLBACK % "gb_aapl",
            headers={"User-Agent": "Mozilla/5.0", "Referer": SINA_REFERER}))
        print("新浪 常规价=%s 时间=%s  更新价=%s 时间=%s" % (
            regular, reg_clock, extended, ext_clock))
        if program_price is not None:
            if extended is not None and abs(program_price - extended) <= 0.02:
                print("程序价格对齐新浪更新价")
            elif abs(program_price - regular) <= 0.02:
                print("程序价格对齐新浪常规价")
    except Exception as exc:
        print("新浪原始回包失败: %s" % exc)
    verdict, code = judge(market_open, program_age, program_price, tencent_age, tencent_price)
    print("结论: %s" % verdict)
    if verdict == "仍是延时档":
        print("预案: 不改代码。常规时段免费价仍慢约 15 分钟，夜盘那一笔没有快过它。")
    elif verdict == "说不清":
        print("预案: 不改代码。时间新但价格和延时档相同，或腾讯没对上，不能当成已经加快。")
    elif verdict == "跟上了":
        print("预案: 保持现在的选择，不用再换源。")
    return code


if __name__ == "__main__":  # pragma: no cover - 只在直接运行时联网
    sys.exit(main())  # pragma: no cover
