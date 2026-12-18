#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 P-01 和 P-02 生成 16 份界面资源草案。

zh-Hans 与 en-US 来自登记表。其余语言只做术语替换，未完成人工语言审校。
正式资源不放入测试加长文案。本脚本不改开工台账。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sf_i18n import (  # noqa: E402
    MULTILINE_KEYS,
    RESOURCE_IDS,
    placeholder_names,
    validate_resource_bytes,
    validate_safe_dictionary,
)

P01 = ROOT / "docs/i18n/start-gate/P-01-copy-registry.md"
P02 = ROOT / "docs/i18n/start-gate/P-02-glossary.md"
OUT = ROOT / "resources" / "i18n"
MACOS = ROOT / "resources" / "macos"
KEY_RE = re.compile(r"[a-z0-9]+(?:[._][a-z0-9]+)*")
SPEC_RE = re.compile(r"%(?:\d+\$)?[-+0 #]*\d*(?:\.\d+)?[sdifgr]")
NAMED_RE = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
TRADITIONAL_CAMERA = (
    "檢查畫面裡是否出現第二個人（看到臉或上半身），出現時自動把行情視窗收起到 Dock。"
    "影片影格只在本機記憶體中短暫處理，不儲存、不上傳、不做身分識別。"
)


def _rows():
    found = []
    for line in P01.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| "):
            continue
        parts = [part.strip() for part in line.strip().strip("|").split("|")]
        if len(parts) < 12 or KEY_RE.fullmatch(parts[0]) is None:
            continue
        if parts[11] != "已登记":
            continue
        found.append(parts)
    return found


def _named_chinese(key, chinese, english):
    if set(NAMED_RE.findall(chinese)) == set(NAMED_RE.findall(english)) and (
            NAMED_RE.findall(english) or "%" not in chinese):
        return chinese
    if key == "update.confirm_app_opens" and "{app_name}" not in chinese:
        return chinese.replace("「Skyrocket」", "「{app_name}」").replace("Skyrocket", "{app_name}")
    if "%%.%df" in chinese:
        names = NAMED_RE.findall(english)
        if len(names) == 1:
            chinese = chinese.replace("%%.%df", "{" + names[0] + "}")
        return chinese
    protected = chinese.replace("%%", "\uE000")
    specs = list(SPEC_RE.finditer(protected))
    names = NAMED_RE.findall(english)
    if len(specs) > len(names):
        # 登记表里英文没有的 %r / 多余 %s 不进入用户文案，细节留在日志。
        removable = [match for match in specs if protected[match.start():match.end()].endswith("r")
                     or len(names) == 0]
        for match in reversed(removable):
            protected = protected[:match.start()] + protected[match.end():]
        specs = list(SPEC_RE.finditer(protected))
    if len(specs) != len(names):
        raise SystemExit("placeholder mismatch for %s: %s vs %s" % (key, specs, names))
    for match, name in zip(reversed(specs), reversed(names)):
        protected = protected[:match.start()] + "{" + name + "}" + protected[match.end():]
    return protected.replace("\uE000", "%")


def _base_messages():
    chinese = {}
    english = {}
    for parts in _rows():
        key, zh, en = parts[0], parts[1], parts[2]
        zh = _named_chinese(key, zh, en)
        if key in MULTILINE_KEYS:
            zh = zh.replace("\\n", "\n")
            en = en.replace("\\n", "\n")
        chinese[key] = zh
        english[key] = en
    for key in chinese:
        if set(placeholder_names(chinese[key])) != set(placeholder_names(english[key])):
            raise SystemExit("variable mismatch: %s | %s | %s" % (
                key, chinese[key], english[key]))
    return chinese, english


def _glossary():
    lines = P02.read_text(encoding="utf-8").splitlines()
    header = None
    table = {}
    for line in lines:
        if not line.startswith("| "):
            continue
        parts = [part.strip() for part in line.strip().strip("|").split("|")]
        if parts[0] == "语言":
            header = parts[1:]
            continue
        if header and parts[0] in RESOURCE_IDS:
            table[parts[0]] = dict(zip(header, parts[1:]))
    return header, table


def _replace_terms(text, source_terms, target_terms, concepts):
    rendered = text
    pairs = sorted(concepts, key=lambda concept: len(source_terms[concept]), reverse=True)
    for concept in pairs:
        source = source_terms[concept]
        target = target_terms[concept]
        if source and source != target:
            rendered = rendered.replace(source, target)
    return rendered


def _documents():
    chinese, english = _base_messages()
    concepts, table = _glossary()
    documents = {"zh-Hans": chinese, "en-US": english, "en-GB": dict(english)}
    for resource_id in RESOURCE_IDS:
        if resource_id in documents:
            continue
        if resource_id == "zh-Hant":
            documents[resource_id] = {
                key: _replace_terms(value, table["zh-Hans"], table["zh-Hant"], concepts)
                for key, value in chinese.items()
            }
            documents[resource_id]["privacy.camera_usage"] = TRADITIONAL_CAMERA
            continue
        documents[resource_id] = {
            key: _replace_terms(value, table["en-US"], table[resource_id], concepts)
            for key, value in english.items()
        }
    for resource_id, messages in documents.items():
        messages["app.display_name"] = "Skyrocket"
        if "privacy.camera_usage" not in messages:
            raise SystemExit("missing camera copy: " + resource_id)
    return documents


def _strings_escape(value):
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _write_strings(resource_id, camera):
    folder = MACOS / f"{resource_id}.lproj"
    folder.mkdir(parents=True, exist_ok=True)
    body = "\n".join([
        '"CFBundleName" = "Skyrocket";',
        '"CFBundleDisplayName" = "Skyrocket";',
        '"NSCameraUsageDescription" = "%s";' % _strings_escape(camera),
        "",
    ])
    (folder / "InfoPlist.strings").write_text(body, encoding="utf-8")


def main():
    validate_safe_dictionary()
    documents = _documents()
    OUT.mkdir(parents=True, exist_ok=True)
    for resource_id in RESOURCE_IDS:
        payload = {
            "schema": 1,
            "locale": resource_id,
            "direction": "ltr",
            "messages": documents[resource_id],
        }
        raw = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"
        validate_resource_bytes(raw, resource_id)
        (OUT / f"{resource_id}.json").write_bytes(raw)
        _write_strings(resource_id, documents[resource_id]["privacy.camera_usage"])
    print("wrote %d catalogs to %s" % (len(RESOURCE_IDS), OUT))


if __name__ == "__main__":
    main()
