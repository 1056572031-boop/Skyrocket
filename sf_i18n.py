# -*- coding: utf-8 -*-
"""无 Qt 的语言选择、资源契约和展示格式。

当前语言、地区和资源目录只放在只读上下文里。本模块不保存可写的模块级语言状态。
源码运行默认 en-US。测试必须传入语言列表。只有冻结包才读取 P-05 已经用系统头文件
证明过的那一组 macOS API。
"""
from __future__ import annotations

import errno
import hashlib
import json
import math
import os
import re
import stat
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

RESOURCE_IDS = (
    "en-US", "en-GB", "zh-Hans", "zh-Hant", "ja", "ko", "es",
    "pt-BR", "pt-PT", "fr", "de", "it", "ru", "tr", "id", "vi",
)
RESOURCE_ID_SET = frozenset(RESOURCE_IDS)
# 候选 macOS localization ID 与内部资源 ID 同名。P-04-B 之前不得另做一份正式表。
MACOS_IDS = RESOURCE_IDS
SAFE_MESSAGES = MappingProxyType({
    "bootstrap.starting": "Starting",
    "bootstrap.resource_error": "The language resources could not be loaded.",
    "bootstrap.exit": "Quit",
    "error.safe_generic": "Something went wrong.",
})
SAFE_DICTIONARY_VERSION = hashlib.sha256(
    json.dumps(dict(SAFE_MESSAGES), ensure_ascii=False, sort_keys=True,
               separators=(",", ":")).encode("utf-8")).hexdigest()
MULTILINE_KEYS = frozenset({
    "bootstrap.temp_copy_message",
    "feedback.github_received_detail",
})
MESSAGE_KEY_RE = re.compile(r"[a-z0-9]+(?:[._][a-z0-9]+)*")
# 空译文和非法字符只作废这一条。键非法、超长、非字符串仍是整份文件错误。
MESSAGE_ONLY_CODES = frozenset({"empty_message", "illegal_control_char"})
PLACEHOLDER_RE = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
BAD_PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")
MAX_RESOURCE_BYTES = 256 * 1024
MAX_MESSAGE_KEYS = 2000
MAX_MESSAGE_CODEPOINTS = 512
MAX_TAG_CODEPOINTS = 64
MAX_PREFERENCE_ITEMS = 32
DASH_CHARS = ("\u2212", "\u2010", "\u2011", "\u2012", "\u2013",
              "\u2014", "\u2015", "\u2043", "\ufe63", "\uff0d")
_BIDI_OR_INVISIBLE = frozenset(
    "\u200b\u200c\u200d\u2060\ufeff\u2066\u2067\u2068\u2069"
    "\u202a\u202b\u202c\u202d\u202e\u2028\u2029")
_LANGUAGE_IDS = frozenset(
    {"en", "zh", "ja", "ko", "es", "pt", "fr", "de", "it", "ru", "tr", "id", "vi"})
_COMMA_DECIMAL_LANGUAGES = frozenset(
    {"de", "fr", "es", "pt", "it", "ru", "tr", "vi", "id"})
_UF_DATALESS = 0x40000000


class ResourceError(ValueError):
    def __init__(self, code, *, message_key="", fallback_target=""):
        super().__init__(code)
        self.code = code
        self.message_key = message_key
        self.fallback_target = fallback_target


@dataclass(frozen=True)
class Selection:
    language_id: str
    decision_code: str
    app_decision_code: str
    read_system: bool
    input_truncated: bool
    raw_count: int
    valid_count: int


@dataclass(frozen=True)
class ParsedTarget:
    kind: str
    number: float
    price: float | None


@dataclass(frozen=True)
class ParseError:
    code: str


@dataclass(frozen=True)
class I18nContext:
    language_id: str
    region_id: str
    resource_sha256: str
    safe_dictionary_version: str
    messages: MappingProxyType
    fallback_messages: MappingProxyType

    def diagnostics(self):
        return {
            "language_id": self.language_id,
            "region_id": self.region_id,
            "resource_sha256": self.resource_sha256,
            "safe_dictionary_version": self.safe_dictionary_version,
            "message_count": len(self.messages),
        }


def _ascii_lower(text):
    return "".join(chr(ord(ch) + 32) if "A" <= ch <= "Z" else ch for ch in text)


def _ascii_upper(text):
    return "".join(chr(ord(ch) - 32) if "a" <= ch <= "z" else ch for ch in text)


def _ascii_title_token(text):
    if not text:
        return text
    return _ascii_upper(text[:1]) + _ascii_lower(text[1:])


_TAG_BIDI = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def _ignored_tag(value):
    """换行、NUL、双向控制符或超长标签必须丢掉。日志不能带原文。"""
    if not isinstance(value, str):
        return False
    if len(value) > MAX_TAG_CODEPOINTS or any(ch in value for ch in ("\n", "\x00", *_TAG_BIDI)):
        return True
    return False


def _log_ignored_tag():
    try:
        from sf_logging import log_line
        log_line("已忽略", "INFO")
    except Exception:
        return None


def _rejected_tag(value):
    if _ignored_tag(value):
        _log_ignored_tag()
        return True
    if not isinstance(value, str) or not value or len(value) > MAX_TAG_CODEPOINTS:
        return True
    for ch in value:
        code = ord(ch)
        if code < 32 or 127 <= code <= 159:
            return True
    return False


def normalize_language_tag(value):
    """把系统标签收成稳定的 ASCII 标签。非法输入返回 None，不保留原文。"""
    if _rejected_tag(value):
        return None
    text = value.strip()
    if not text or _rejected_tag(text):
        return None
    dot = text.find(".")
    if dot != -1:
        text = text[:dot]
    text = text.replace("_", "-")
    lowered = _ascii_lower(text)
    for marker in ("-u-", "-t-", "-x-"):
        index = lowered.find(marker)
        if index != -1:
            text = text[:index]
            lowered = lowered[:index]
            break
    if not text:
        return None
    parts = text.split("-")
    normalized = []
    for index, part in enumerate(parts):
        if not part or not part.isascii() or not part.isalnum():
            return None
        if index == 0:
            normalized.append(_ascii_lower(part))
        elif len(part) == 4 and part.isalpha():
            normalized.append(_ascii_title_token(part))
        elif len(part) in (2, 3) and part.isalpha():
            normalized.append(_ascii_upper(part))
        elif len(part) == 3 and part.isdigit():
            normalized.append(part)
        else:
            normalized.append(_ascii_lower(part))
    if normalized[0] not in _LANGUAGE_IDS and normalized[0] not in {
            "yue", "cmn", "eng", "zho", "und", "in", "iw", "ji", "mo", "no", "ar"}:
        # 仍返回规范化结果，交给匹配表决定不猜测。三字母和其他语言不能在这里丢弃，
        # 否则“有标签但不支持”和“非法项”会混成同一种。
        return "-".join(normalized)
    return "-".join(normalized)


def normalize_region_tag(value):
    tag = normalize_language_tag(value)
    return tag or "en-US"


def match_resource_id(tag):
    """规范化之后的标签映射到 16 个资源 ID 之一。不能匹配就返回 None。"""
    if not tag:
        return None
    parts = tag.split("-")
    language = parts[0]
    script = next((part for part in parts[1:] if len(part) == 4 and part.isalpha()), None)
    region = next((part for part in parts[1:]
                   if (len(part) == 2 and part.isalpha()) or (len(part) == 3 and part.isdigit())),
                  None)
    if language == "zh":
        if script == "Latn":
            return None
        if script == "Hans":
            return "zh-Hans"
        if script == "Hant":
            return "zh-Hant"
        if script is not None:
            return None
        if region in (None, "CN", "SG"):
            return "zh-Hans"
        if region in ("TW", "HK", "MO"):
            return "zh-Hant"
        return None
    if language == "en":
        if region == "GB":
            return "en-GB"
        return "en-US"
    if language == "pt":
        if region == "PT":
            return "pt-PT"
        return "pt-BR"
    if language in {"es", "fr", "de", "it", "ru", "tr", "id", "vi", "ja", "ko"}:
        return language
    return None


def _classify_tags(values):
    raw = list(values or [])
    truncated = len(raw) > MAX_PREFERENCE_ITEMS
    chosen = []
    saw_illegal = False
    saw_unsupported = False
    saw_mappable_input = False
    for item in raw[:MAX_PREFERENCE_ITEMS]:
        if isinstance(item, str):
            tag = normalize_language_tag(item)
        else:
            tag = None
            saw_illegal = True
            continue
        if tag is None:
            saw_illegal = True
            continue
        saw_mappable_input = True
        resource_id = match_resource_id(tag)
        if resource_id is None:
            saw_unsupported = True
            continue
        if resource_id not in chosen:
            chosen.append(resource_id)
    return {
        "chosen": chosen,
        "saw_illegal": saw_illegal,
        "saw_unsupported": saw_unsupported,
        "saw_tag": saw_mappable_input,
        "truncated": truncated,
        "raw_count": len(raw),
        "valid_count": len(chosen),
    }


def _system_selection(system_tags):
    if not isinstance(system_tags, (list, tuple)):
        return Selection("en-US", "system_domain_missing_or_invalid", "",
                         True, False, 0, 0)
    classified = _classify_tags(system_tags)
    if not classified["saw_tag"] and not classified["chosen"]:
        code = "system_domain_missing_or_invalid"
        language_id = "en-US"
    elif classified["chosen"]:
        code = "system_domain_match"
        language_id = classified["chosen"][0]
    else:
        code = "fallback_en_us"
        language_id = "en-US"
    return Selection(language_id, code, "", True, classified["truncated"],
                     classified["raw_count"], classified["valid_count"])


def choose_language(app_value, system_tags, *, app_domain_present):
    """按 P-05 判定表选择资源 ID。app_domain_present 区分“域不存在”和“值是 null”。"""
    if not app_domain_present:
        system = _system_selection(system_tags)
        return Selection(system.language_id, system.decision_code, "app_domain_missing",
                         True, system.input_truncated, system.raw_count, system.valid_count)
    if isinstance(app_value, (list, tuple)) or _array_like(app_value):
        classified = _classify_tags(app_value)
        app_truncated = classified["truncated"]
        if classified["chosen"] and (classified["saw_illegal"] or classified["saw_unsupported"]):
            return Selection(classified["chosen"][0], "app_domain_partial_match",
                             "app_domain_partial_match", False, app_truncated,
                             classified["raw_count"], classified["valid_count"])
        if classified["chosen"]:
            return Selection(classified["chosen"][0], "app_domain_match",
                             "app_domain_match", False, app_truncated,
                             classified["raw_count"], classified["valid_count"])
        if classified["saw_tag"]:
            return Selection("en-US", "app_domain_explicit_unsupported",
                             "app_domain_explicit_unsupported", False, app_truncated,
                             classified["raw_count"], 0)
        system = _system_selection(system_tags)
        return Selection(system.language_id, system.decision_code,
                         "app_domain_invalid_or_empty", True, system.input_truncated,
                         system.raw_count, system.valid_count)
    system = _system_selection(system_tags)
    return Selection(system.language_id, system.decision_code,
                     "app_domain_invalid_or_empty", True, system.input_truncated,
                     system.raw_count, system.valid_count)


def _array_like(value):
    if isinstance(value, (str, bytes, dict, int, float, bool)) or value is None:
        return False
    return hasattr(value, "__iter__")


def select_language(preferred_tags, app_tags=None):
    """preferred_tags 是系统偏好。app_tags 为 None 表示 App 域不存在。"""
    if app_tags is None:
        return choose_language(None, preferred_tags, app_domain_present=False).language_id
    return choose_language(app_tags, preferred_tags, app_domain_present=True).language_id


def explicit_language_list(environ=None):
    """只认启动命令显式写入的 SF_I18N_LANGUAGES，不读 LANG 或 APPLE_LANGUAGES。"""
    source = os.environ if environ is None else environ
    raw = source.get("SF_I18N_LANGUAGES")
    if raw is None or raw == "":
        return None
    return [part.strip() for part in raw.split(",") if part.strip()]


def read_macos_preferences():
    """冻结包使用的读取器。头文件依据见 P-05。失败时不记录原始偏好。"""
    bundle_id = ""
    try:
        import CoreFoundation
        bundle = CoreFoundation.CFBundleGetMainBundle()
        identifier = CoreFoundation.CFBundleGetIdentifier(bundle) if bundle else None
        bundle_id = str(identifier) if identifier else ""
    except Exception:
        bundle_id = ""
    app_present = False
    app_value = None
    system_tags = []
    try:
        from Foundation import NSUserDefaults
        defaults = NSUserDefaults.alloc().init()
        if bundle_id:
            domain = defaults.persistentDomainForName_(bundle_id)
            if domain is None:
                app_present = False
            else:
                app_present = True
                app_value = domain.objectForKey_("AppleLanguages")
        else:
            app_present = False
        global_domain = defaults.persistentDomainForName_("NSGlobalDomain")
        if global_domain is not None:
            system_value = global_domain.objectForKey_("AppleLanguages")
            if _array_like(system_value) or isinstance(system_value, (list, tuple)):
                system_tags = list(system_value)
    except Exception:
        if bundle_id:
            app_present = True
            app_value = ""
        system_tags = []
    region = ""
    try:
        import CoreFoundation
        locale = CoreFoundation.CFLocaleCopyCurrent()
        if locale is not None:
            region = str(CoreFoundation.CFLocaleGetIdentifier(locale) or "")
    except Exception:
        region = ""
    return app_present, app_value, system_tags, region


def startup_context(*, frozen=None, injected_languages=None, injected_region=None,
                    reader=None, resource_root=None):
    """创建本次启动的只读上下文。非冻结运行不调用 reader。"""
    if frozen is None:
        frozen = bool(getattr(sys, "frozen", False))
    if injected_languages is None:
        injected_languages = explicit_language_list()
    root = resource_root or default_resource_root()
    if injected_languages is not None:
        language_id = select_language(injected_languages)
        region_id = normalize_region_tag(injected_region or "en-US")
        selection = Selection(language_id, "injected", "injected", False, False,
                              len(injected_languages), 1)
    elif not frozen:
        language_id = "en-US"
        region_id = normalize_region_tag(injected_region or "en-US")
        selection = Selection("en-US", "source_default", "source_default", False, False, 0, 0)
    else:
        if reader is None:
            reader = read_macos_preferences
        app_present, app_value, system_tags, region_raw = reader()
        selection = choose_language(app_value, system_tags, app_domain_present=app_present)
        language_id = selection.language_id
        region_id = normalize_region_tag(region_raw)
    context = create_i18n_context(language_id, region_id, root)
    return context, selection


def default_resource_root():
    if getattr(sys, "frozen", False):
        executable = getattr(sys, "executable", "")
        resources = Path(executable).resolve().parent.parent / "Resources" / "resources" / "i18n"
        if resources.is_dir():
            return resources
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass:
            return Path(meipass) / "resources" / "i18n"
    return Path(__file__).resolve().parent / "resources" / "i18n"


_CatalogPart = tuple[str, None] | tuple[str, int, int] | tuple[str, str]
_CatalogKey = tuple[_CatalogPart, ...]
_CATALOG_CACHE: dict[_CatalogKey, tuple[dict[str, dict[str, object]], str, list[tuple[str, ResourceError]]]] = {}
_SOURCE_CONTEXT_CACHE: dict[Path, tuple[_CatalogKey, I18nContext]] = {}


def _catalog_signature(root_path):
    """文件时间和大小变了才重新读。缺文件也算一种签名，不能把旧缓存当成还在。

    签名必须带上目录本身。两个都缺文件的目录不能共用同一条缓存。
    """
    resolved = Path(root_path).resolve()
    parts: list[_CatalogPart] = [("root", str(resolved))]
    for resource_id in RESOURCE_IDS:
        path = root_path / f"{resource_id}.json"
        try:
            stat_result = path.stat()
        except OSError:
            parts.append((resource_id, None))
        else:
            parts.append((resource_id, int(stat_result.st_mtime_ns), int(stat_result.st_size)))
    return tuple(parts)


def source_context(resource_root=None):
    """源码和未注入的测试使用 en-US。语言选择不写入模块全局；只缓存未改过的目录。"""
    root = resource_root or default_resource_root()
    root_path = Path(root).resolve()
    signature = _catalog_signature(root_path)
    cached = _SOURCE_CONTEXT_CACHE.get(root_path)
    if cached is not None and cached[0] == signature:
        return cached[1]
    context = create_i18n_context("en-US", "en-US", root)
    _SOURCE_CONTEXT_CACHE[root_path] = (signature, context)
    return context


def _reject_duplicate_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ResourceError("duplicate_key")
        result[key] = value
    return result


def _loads_strict(raw):
    if raw.startswith(b"\xef\xbb\xbf") or raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        raise ResourceError("utf8_decode")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ResourceError("utf8_decode") from exc
    if "\x00" in text:
        raise ResourceError("utf8_decode")
    try:
        return json.loads(text, object_pairs_hook=_reject_duplicate_pairs)
    except ResourceError:
        raise
    except (UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise ResourceError("utf8_decode") from exc


def _placeholder_names(template):
    names = PLACEHOLDER_RE.findall(template)
    for match in BAD_PLACEHOLDER_RE.finditer(template):
        body = match.group(0)[1:-1]
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", body):
            raise ResourceError("message_key_invalid", message_key=template)
    if template.count("{") != len(names) or template.count("}") != len(names):
        raise ResourceError("message_key_invalid")
    return names


def _message_is_blank(value):
    kept = []
    for ch in value:
        if ch.isspace() or ch in _BIDI_OR_INVISIBLE or unicodedata.category(ch) == "Cf":
            continue
        kept.append(ch)
    return not kept


def _validate_message(key, value):
    if not isinstance(key, str) or MESSAGE_KEY_RE.fullmatch(key) is None:
        raise ResourceError("message_key_invalid", message_key=str(key)[:80])
    if not isinstance(value, str):
        raise ResourceError("messages_not_object", message_key=key)
    if len(value) > MAX_MESSAGE_CODEPOINTS:
        raise ResourceError("message_too_long", message_key=key)
    if _message_is_blank(value):
        raise ResourceError("empty_message", message_key=key)
    for ch in value:
        code = ord(ch)
        if ch == "\n":
            if key not in MULTILINE_KEYS:
                raise ResourceError("illegal_control_char", message_key=key)
            continue
        if code < 32 or 127 <= code <= 159 or ch in _BIDI_OR_INVISIBLE:
            raise ResourceError("illegal_control_char", message_key=key)
    try:
        _placeholder_names(value)
    except ResourceError as exc:
        raise ResourceError(exc.code, message_key=key) from exc
    return True


def _inspect_file(path, root):
    try:
        resolved_root = Path(root).resolve()
        candidate = Path(path)
        if candidate.is_symlink():
            raise ResourceError("symlink_or_special_file")
        stat_result = candidate.lstat()
    except OSError as exc:
        raise ResourceError("symlink_or_special_file") from exc
    if not stat.S_ISREG(stat_result.st_mode):
        raise ResourceError("symlink_or_special_file")
    if stat_result.st_nlink != 1:
        raise ResourceError("symlink_or_special_file")
    if getattr(stat_result, "st_flags", 0) & _UF_DATALESS:
        raise ResourceError("symlink_or_special_file")
    getxattr = getattr(os, "getxattr", None)
    if getxattr is not None:
        try:
            info = getxattr(candidate, "com.apple.FinderInfo")
            if info[:4] == b"alis":
                raise ResourceError("symlink_or_special_file")
        except OSError as exc:
            # 没有 Finder 信息是普通文件的常态，不是静默吞掉故障。
            if exc.errno not in (getattr(errno, "ENOATTR", None), getattr(errno, "ENODATA", None), errno.ENOENT):
                raise ResourceError("symlink_or_special_file") from exc
    fork = os.fspath(candidate) + "/..namedfork/rsrc"
    try:
        if os.path.getsize(fork) > 0:
            raise ResourceError("symlink_or_special_file")
    except OSError as exc:
        if exc.errno != errno.ENOENT:
            raise ResourceError("symlink_or_special_file") from exc
    try:
        candidate.resolve().relative_to(resolved_root)
    except (OSError, ValueError) as exc:
        raise ResourceError("path_escape") from exc
    if stat_result.st_size > MAX_RESOURCE_BYTES:
        raise ResourceError("file_too_large")
    return candidate.read_bytes()


def validate_resource_bytes(raw, resource_id, *, expected_keys=None):
    if not isinstance(raw, (bytes, bytearray)):
        raise ResourceError("utf8_decode")
    if len(raw) > MAX_RESOURCE_BYTES:
        raise ResourceError("file_too_large")
    payload = _loads_strict(bytes(raw))
    if not isinstance(payload, dict):
        raise ResourceError("top_level_field")
    allowed = {"schema", "locale", "direction", "messages"}
    if set(payload) != allowed:
        raise ResourceError("top_level_field")
    if type(payload.get("schema")) is not int or payload.get("schema") != 1:
        raise ResourceError("top_level_field")
    if payload.get("locale") != resource_id or resource_id not in RESOURCE_ID_SET:
        raise ResourceError("locale_mismatch")
    if payload.get("direction") != "ltr":
        raise ResourceError("direction_rejected")
    messages = payload.get("messages")
    if not isinstance(messages, dict):
        raise ResourceError("messages_not_object")
    if len(messages) > MAX_MESSAGE_KEYS:
        raise ResourceError("file_too_large")
    kept = {}
    message_errors = []
    for key, value in messages.items():
        if isinstance(value, (dict, list, bool, int, float)) or value is None:
            raise ResourceError("messages_not_object", message_key=str(key))
        try:
            _validate_message(key, value)
        except ResourceError as exc:
            if exc.code in MESSAGE_ONLY_CODES:
                message_errors.append(ResourceError(exc.code, message_key=str(key)))
                continue
            raise
        kept[key] = value
    # 键集合看文件里声明过的键。空译文不算缺键，只在运行时回退这一条。
    if expected_keys is not None and set(messages) != set(expected_keys):
        raise ResourceError("keyset_incomplete")
    checked = dict(payload)
    checked["messages"] = kept
    checked["_message_errors"] = message_errors
    checked["_declared_keys"] = set(messages)
    return checked


def validate_safe_dictionary(mapping=None):
    source = SAFE_MESSAGES if mapping is None else mapping
    if set(source) != set(SAFE_MESSAGES):
        raise ResourceError("safe_dictionary_missing")
    for key, value in source.items():
        if key not in SAFE_MESSAGES or value != SAFE_MESSAGES[key]:
            raise ResourceError("safe_dictionary_missing", message_key=key)
        if PLACEHOLDER_RE.search(value):
            raise ResourceError("safe_dictionary_missing", message_key=key)
    return True


def _case_collision(root):
    folded: dict[str, str] = {}
    try:
        names = os.listdir(root)
    except OSError as exc:
        raise ResourceError("path_escape") from exc
    for name in names:
        key = name.casefold()
        if key in folded and folded[key] != name:
            raise ResourceError("path_escape")
        folded[key] = name


def load_message_catalog(root):
    """读取 16 份资源。返回 (catalog, sha256, file_errors)。目录未改时复用上次结果。"""
    root_path = Path(root)
    try:
        signature = _catalog_signature(root_path.resolve())
    except OSError:
        signature = None
    if signature is not None:
        cached = _CATALOG_CACHE.get(signature)
        if cached is not None:
            return cached
    validate_safe_dictionary()
    _case_collision(root_path)
    catalog = {}
    errors = []
    digest = hashlib.sha256()
    for resource_id in RESOURCE_IDS:
        path = root_path / f"{resource_id}.json"
        if path.name != f"{resource_id}.json":
            raise ResourceError("path_escape")
        try:
            raw = _inspect_file(path, root_path)
            digest.update(resource_id.encode("utf-8"))
            digest.update(b"\0")
            digest.update(hashlib.sha256(raw).digest())
            payload = validate_resource_bytes(raw, resource_id)
            payload.pop("_message_errors", None)
            declared = payload.pop("_declared_keys", set(payload.get("messages", {})))
            payload["_declared_keys"] = declared
            catalog[resource_id] = payload
        except ResourceError as exc:
            errors.append((resource_id, exc))
    if "en-US" in catalog and "zh-Hans" in catalog:
        english = catalog["en-US"]["messages"]
        chinese = catalog["zh-Hans"]["messages"]
        english_keys = catalog["en-US"].get("_declared_keys", set(english))
        chinese_keys = catalog["zh-Hans"].get("_declared_keys", set(chinese))
        if english_keys != chinese_keys:
            errors.append(("zh-Hans", ResourceError("keyset_incomplete")))
        else:
            for key in english_keys:
                if key not in english or key not in chinese:
                    continue
                if set(_placeholder_names(english[key])) != set(_placeholder_names(chinese[key])):
                    errors.append(("en-US", ResourceError("keyset_incomplete", message_key=key)))
                    errors.append(("zh-Hans", ResourceError("keyset_incomplete", message_key=key)))
        expected = set(english_keys)
        for resource_id, payload in catalog.items():
            declared = payload.get("_declared_keys", set(payload.get("messages", {})))
            if set(declared) != expected:
                errors.append((resource_id, ResourceError("keyset_incomplete")))
    for payload in catalog.values():
        payload.pop("_declared_keys", None)
    result = (catalog, digest.hexdigest(), errors)
    if signature is not None:
        _CATALOG_CACHE[signature] = result
    return result


def create_i18n_context(language, region, resources):
    language_id = language if language in RESOURCE_ID_SET else "en-US"
    region_id = normalize_region_tag(region)
    catalog = {}
    digest = SAFE_DICTIONARY_VERSION
    if isinstance(resources, MappingProxyType):
        catalog = {"en-US": {"messages": dict(resources)}}
    elif isinstance(resources, dict) and "messages" not in resources:
        catalog = resources
        digest = hashlib.sha256(repr(sorted(catalog)).encode("utf-8")).hexdigest()
    elif resources is not None:
        try:
            loaded, digest, errors = load_message_catalog(resources)
            file_errors = {resource_id for resource_id, exc in errors
                           if exc.code not in MESSAGE_ONLY_CODES}
            if "en-US" in file_errors or "en-US" not in loaded:
                catalog = {}
            else:
                # 单条错误已经从该语言的 messages 里拿掉，这里不能把整份语言换成 en-US。
                if language_id in file_errors:
                    language_id = "en-US"
                catalog = loaded
        except ResourceError:
            catalog = {}
    english = {}
    selected = {}
    if catalog.get("en-US"):
        english = dict(catalog["en-US"]["messages"])
    if catalog.get(language_id):
        selected = dict(catalog[language_id]["messages"])
    else:
        language_id = "en-US"
        selected = dict(english)
    return I18nContext(
        language_id=language_id,
        region_id=region_id,
        resource_sha256=digest,
        safe_dictionary_version=SAFE_DICTIONARY_VERSION,
        messages=MappingProxyType(selected),
        fallback_messages=MappingProxyType(english),
    )


def _log_i18n(context, code, message_key, fallback_target):
    resource_id = getattr(context, "language_id", "missing")
    digest = getattr(context, "resource_sha256", "missing") or "missing"
    try:
        from sf_logging import log_line
        log_line(
            "event=i18n_resource_error resource_id=%s resource_sha256=%s "
            "error_code=%s message_key=%s fallback_target=%s"
            % (resource_id, digest, code, message_key, fallback_target),
            "WARNING")
    except Exception:
        return None


def message(context, key, **variables):
    """取文案。缺键、变量不匹配或值非法时返回安全句，不返回空串。"""
    if not isinstance(getattr(context, "messages", None), MappingProxyType):
        _log_i18n(context, "safe_dictionary_missing", str(key), "safe")
        return SAFE_MESSAGES["error.safe_generic"]
    template = context.messages.get(key)
    if template is None and context.language_id != "en-US":
        template = context.fallback_messages.get(key)
    if template is None:
        template = SAFE_MESSAGES.get(key)
    if template is None:
        _log_i18n(context, "keyset_incomplete", str(key), "safe")
        return SAFE_MESSAGES["error.safe_generic"]
    try:
        names = _placeholder_names(template)
    except ResourceError as exc:
        _log_i18n(context, exc.code, str(key), "safe")
        return SAFE_MESSAGES["error.safe_generic"]
    if set(variables) != set(names):
        _log_i18n(context, "variable_mismatch", str(key), "safe")
        return SAFE_MESSAGES["error.safe_generic"]
    rendered = []
    cursor = 0
    for match in PLACEHOLDER_RE.finditer(template):
        rendered.append(template[cursor:match.start()])
        value = variables[match.group(1)]
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            _log_i18n(context, "variable_value_invalid", str(key), "safe")
            return SAFE_MESSAGES["error.safe_generic"]
        if isinstance(value, float) and not math.isfinite(value):
            _log_i18n(context, "variable_value_invalid", str(key), "safe")
            return SAFE_MESSAGES["error.safe_generic"]
        rendered.append(str(value))
        cursor = match.end()
    rendered.append(template[cursor:])
    return "".join(rendered)


def i18n_text(owner, key, **variables):
    """从窗口或已有上下文取文案。没有上下文时新建一份 en-US，不写入模块全局。"""
    context = owner if isinstance(owner, I18nContext) else None
    if context is None and owner is not None:
        candidate = getattr(type(owner), "i18n", None)
        # 只接受真正的只读上下文。测试替身上的自动属性不能冒充语言快照。
        if isinstance(candidate, I18nContext):
            context = candidate
        else:
            try:
                candidate = getattr(owner, "i18n", None)
            except RuntimeError:
                # 还没调用过 QWidget.__init__ 的替身没有属性槽，不能当成语言上下文。
                candidate = None
            if isinstance(candidate, I18nContext):
                context = candidate
    if context is None:
        context = source_context()
    return message(context, key, **variables)


def _finite_decimal(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _decimal_mark(region_id):
    language = (region_id or "en-US").split("-", 1)[0]
    if language in _COMMA_DECIMAL_LANGUAGES:
        return ","
    return "."


def format_number(context, value):
    number = _finite_decimal(value)
    if number is None:
        return message(context, "error.safe_generic")
    if isinstance(value, int):
        text = str(value)
    else:
        text = format(number, ".6f").rstrip("0").rstrip(".")
    if text in {"-0", ""}:
        text = "0"
    mark = _decimal_mark(getattr(context, "region_id", "en-US"))
    text = text.replace(".", mark)
    if re.search(r"[^0-9.,-]", text):
        return message(context, "error.safe_generic")
    return text


def format_percent(context, value):
    """涨跌幅只看原始比值，不用地区小数点、会计括号或前置百分号。"""
    number = _finite_decimal(value)
    if number is None:
        return message(context, "error.safe_generic")
    percent = number * 100.0
    if percent == 0:
        percent = 0.0
    text = format(percent, ".2f").rstrip("0").rstrip(".")
    if text.startswith("-"):
        body = text
    else:
        body = text
    rendered = body + "%"
    if not re.fullmatch(r"-?[0-9]+(\.[0-9]+)?%", rendered):
        return message(context, "error.safe_generic")
    return rendered


def format_date(context, iso_value):
    """说明性日期固定成不能对调的 YYYY-MM-DD。不改持久化值。"""
    if not isinstance(iso_value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso_value):
        return message(context, "error.safe_generic")
    return iso_value


def format_time(context, instant):
    """说明性时间使用 24 小时制和 0-9。调用方传入的时区不被改成用户夏令时。"""
    if not isinstance(instant, str) or not re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", instant):
        return message(context, "error.safe_generic")
    return instant


def format_quote_value(context, value, precision, currency=None, exchange_timezone=None):
    """行情按品种精度保留尾随零，不加减货币符号，也不改用地区小数点。"""
    del currency, exchange_timezone
    number = _finite_decimal(value)
    if number is None or isinstance(precision, bool) or not isinstance(precision, int) or precision < 0:
        return message(context, "error.safe_generic")
    text = ("%." + str(precision) + "f") % number
    if len(text) > 20:
        text = "%.3g" % number
    if not re.fullmatch(r"-?[0-9]+(\.[0-9]+)?(e[+-][0-9]+)?", text):
        return message(context, "error.safe_generic")
    return text


def parse_target_input(text, direction, current_price):
    """与 target_panel._resolve_target 的数值分类一致。逗号不是小数点。"""
    del direction
    normalized = unicodedata.normalize("NFKC", text or "")
    for dash in DASH_CHARS:
        normalized = normalized.replace(dash, "-")
    normalized = normalized.strip()
    if not normalized:
        return ParseError("empty")
    from targets import _positive_finite_number, _valid_price
    if normalized.endswith("%"):
        body = normalized[:-1].strip()
        try:
            percent = float(body)
        except (TypeError, ValueError):
            return ParseError("bad_percent")
        if not _valid_price(current_price):
            return ParseError("no_current_price")
        price = round(float(current_price) * (1.0 + percent / 100.0), 10)
        if _positive_finite_number(price) is None:
            return ParseError("invalid_price")
        return ParsedTarget("percent", percent, price)
    if normalized[0] in "+-":
        try:
            percent = float(normalized)
        except (TypeError, ValueError):
            return _absolute_target(normalized)
        if not _valid_price(current_price):
            return ParseError("no_current_price")
        price = round(float(current_price) * (1.0 + percent / 100.0), 10)
        if _positive_finite_number(price) is None:
            return ParseError("invalid_price")
        return ParsedTarget("percent", percent, price)
    return _absolute_target(normalized)


def _absolute_target(text):
    from targets import _positive_finite_number
    try:
        number = float(text)
    except (TypeError, ValueError):
        return ParseError("invalid_number")
    if _positive_finite_number(number) is None:
        return ParseError("invalid_price")
    return ParsedTarget("absolute", number, number)


def placeholder_names(template):
    return _placeholder_names(template)


def resource_bundle_fingerprint(root):
    """P-08：每个文件先做 SHA-256，按路径排序拼成清单，再对清单做 SHA-256。"""
    base = Path(root)
    paths: list[Path] = []
    for folder, pattern in (
            (base / "resources" / "i18n", "*.json"),
            (base / "resources" / "macos", "*.lproj/InfoPlist.strings")):
        paths.extend(folder.glob(pattern) if folder.exists() else [])
    for relative in (
            "docs/i18n/start-gate/P-02-glossary.md",
            "docs/i18n/start-gate/P-03-resource-schema.md",
            "sf_i18n.py",
            "sf_notify_v2.py",
            "tools/build_i18n_resources.py"):
        candidate = base / relative
        if candidate.is_file():
            paths.append(candidate)
    lines = []
    for path in sorted(paths, key=lambda item: item.relative_to(base).as_posix()):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(path.relative_to(base).as_posix() + " " + digest)
    manifest = ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")
    return hashlib.sha256(manifest).hexdigest()


_NOTES_LINE_RE = re.compile(r"^(\d+)\. \S.*$")
NOTES_LOCALES = RESOURCE_IDS


def notes_whitespace_count(text):
    return len(re.sub(r"\s+", "", text or ""))


def numbered_notes_ok(notes):
    if not isinstance(notes, str) or not notes.strip():
        return False
    lines = [line.strip() for line in notes.splitlines() if line.strip()]
    if not lines:
        return False
    for number, line in enumerate(lines, 1):
        match = _NOTES_LINE_RE.fullmatch(line)
        if match is None or int(match.group(1)) != number:
            return False
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", line):
            return False
    return True


def validate_notes_by_locale(notes, notes_by_locale, *, max_chars=4000, tool_limit=None):
    """新版清单的说明字段。200 字只在 tool_limit 非空时由发布工具使用。"""
    if not isinstance(notes_by_locale, dict):
        raise ResourceError("top_level_field")
    if set(notes_by_locale) != set(NOTES_LOCALES):
        raise ResourceError("keyset_incomplete")
    if not isinstance(notes, str) or notes != notes_by_locale.get("en-US"):
        raise ResourceError("locale_mismatch")
    for key in NOTES_LOCALES:
        value = notes_by_locale[key]
        if not isinstance(value, str) or value == "":
            raise ResourceError("empty_message", message_key=key)
        if len(value) > max_chars:
            raise ResourceError("file_too_large", message_key=key)
        if not numbered_notes_ok(value):
            raise ResourceError("message_key_invalid", message_key=key)
        if tool_limit is not None and notes_whitespace_count(value) > tool_limit:
            raise ResourceError("file_too_large", message_key=key)
    return True
