# -*- coding: utf-8 -*-
"""只读检查：非英语目录里不得出现英文功能词。命中则打印键名并返回 1。"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "resources" / "i18n"
SKIP = {"en-US", "en-GB"}
# 用户点名的功能词，以及同样会把整句变成英文夹杂的同类词。
# 不含 in/on/a/an/so/as/do/can：它们在德、法、葡、土等语言里是本词。
WORDS = (
    "couldn't", "couldnt", "doesn't", "doesnt", "didn't", "didnt", "isn't", "isnt",
    "aren't", "arent", "wasn't", "wasnt", "weren't", "werent", "won't", "wont",
    "cannot", "don't", "dont", "searching", "loading", "exporting", "exported",
    "export", "already", "notice", "without", "please", "would", "should", "could",
    "these", "those", "their", "there", "about", "being", "using", "uses", "used",
    "have", "into", "your", "from", "that", "this", "with", "they", "them", "than",
    "then", "been", "were", "was", "are", "has", "had", "its", "our", "you", "the",
    "not", "now", "off", "use", "and", "for", "is",
)
PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(word) for word in sorted(WORDS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)


def hits(text: str) -> list[str]:
    visible = re.sub(r"\{[^}]+\}", " ", text)
    visible = visible.replace("Skyrocket", " ")
    return sorted({match.group(0) for match in PATTERN.finditer(visible)})


def main() -> int:
    failed = 0
    for path in sorted(CATALOG.glob("*.json")):
        if path.stem in SKIP:
            continue
        messages = json.loads(path.read_text(encoding="utf-8"))["messages"]
        for key, value in messages.items():
            found = hits(value)
            if not found:
                continue
            failed += 1
            print(f"{path.stem}\t{key}\t{', '.join(found)}")
    if failed:
        print(f"failed {failed}", file=sys.stderr)
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
