"""Lightweight bilingual localization (Simplified Chinese default + English) for Lumina Control."""

from __future__ import annotations

from typing import Callable, List, Tuple

LANG_ZH = "zh_CN"
LANG_EN = "en_US"

SUPPORTED_LANGUAGES: Tuple[Tuple[str, str], ...] = (
    (LANG_ZH, "简体中文"),
    (LANG_EN, "English"),
)

_current_lang: str = LANG_ZH
_listeners: List[Callable[[str], None]] = []


def normalize_language(lang: str | None) -> str:
    """Normalize language code to supported 'zh_CN' or 'en_US' (default 'zh_CN')."""
    if not lang:
        return LANG_ZH
    low = str(lang).strip().lower()
    if low.startswith("en"):
        return LANG_EN
    return LANG_ZH


def get_language() -> str:
    """Return active UI language code ('zh_CN' or 'en_US')."""
    return _current_lang


def is_english() -> bool:
    """Return True when active UI language is English."""
    return _current_lang == LANG_EN


def set_language(lang: str) -> str:
    """Switch active UI language and notify registered listeners."""
    global _current_lang
    norm = normalize_language(lang)
    changed = norm != _current_lang
    _current_lang = norm
    if changed:
        for fn in list(_listeners):
            try:
                fn(norm)
            except Exception:
                pass
    return norm


def add_language_listener(callback: Callable[[str], None]) -> None:
    if callback not in _listeners:
        _listeners.append(callback)


def L(zh: str, en: str) -> str:
    """Select localized string for the active language (default Simplified Chinese)."""
    return en if _current_lang == LANG_EN else zh
