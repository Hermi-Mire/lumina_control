"""Direct key-capture widget and validation helpers for global shortcut configuration."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QLineEdit

from ..i18n import L
from ..input.hotkey_win import parse_hotkey_string

_QT_KEY_TO_NAME: Dict[int, str] = {
    int(Qt.Key.Key_Up): "Up",
    int(Qt.Key.Key_Down): "Down",
    int(Qt.Key.Key_Left): "Left",
    int(Qt.Key.Key_Right): "Right",
    int(Qt.Key.Key_PageUp): "PageUp",
    int(Qt.Key.Key_PageDown): "PageDown",
    int(Qt.Key.Key_Home): "Home",
    int(Qt.Key.Key_End): "End",
    int(Qt.Key.Key_Space): "Space",
    int(Qt.Key.Key_Tab): "Tab",
    int(Qt.Key.Key_Return): "Enter",
    int(Qt.Key.Key_Enter): "Enter",
    int(Qt.Key.Key_Plus): "Plus",
    int(Qt.Key.Key_Equal): "Plus",
    int(Qt.Key.Key_Minus): "Minus",
    int(Qt.Key.Key_BracketLeft): "[",
    int(Qt.Key.Key_BracketRight): "]",
}
for _i in range(1, 13):
    _QT_KEY_TO_NAME[int(getattr(Qt.Key, f"Key_F{_i}"))] = f"F{_i}"
for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
    _QT_KEY_TO_NAME[ord(_ch)] = _ch

_MODIFIER_KEYS = {
    int(Qt.Key.Key_Control),
    int(Qt.Key.Key_Shift),
    int(Qt.Key.Key_Alt),
    int(Qt.Key.Key_Meta),
    int(Qt.Key.Key_AltGr),
}


def format_qt_key_event(key: int, modifiers: Qt.KeyboardModifier) -> Optional[str]:
    """Convert a Qt key press + modifiers into a canonical hotkey string like 'Ctrl+Alt+Up'."""
    if key in _MODIFIER_KEYS:
        return None
    key_name = _QT_KEY_TO_NAME.get(key)
    if key_name is None:
        return None

    parts: List[str] = []
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        parts.append("Ctrl")
    if modifiers & Qt.KeyboardModifier.AltModifier:
        parts.append("Alt")
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        parts.append("Shift")
    if modifiers & Qt.KeyboardModifier.MetaModifier:
        parts.append("Win")
    parts.append(key_name)
    return "+".join(parts)


def validate_hotkey_string(hotkey: str) -> Tuple[bool, str]:
    """Validate legality of a hotkey string (empty is valid and means disabled)."""
    text = hotkey.strip()
    if not text:
        return True, ""

    parsed = parse_hotkey_string(text)
    if parsed is None:
        return False, L("包含不支持的按键或格式无效", "Unsupported key or invalid shortcut format")

    mods, vk = parsed
    is_function_key = 0x70 <= vk <= 0x7B  # F1..F12
    if mods == 0 and not is_function_key:
        return False, L(
            "需要至少包含 Ctrl / Alt / Shift / Win 之一（F1-F12 除外）",
            "Must include at least one modifier: Ctrl / Alt / Shift / Win (except F1–F12)",
        )

    # Reject Shift+single letter/digit (breaks normal typing)
    if mods == 0x0004 and not is_function_key:  # MOD_SHIFT only
        return False, L(
            "仅 Shift 加普通键会影响日常输入，请配合 Ctrl 或 Alt",
            "Shift alone with a typing key interferes with typing; combine with Ctrl or Alt",
        )

    return True, ""


def find_hotkey_conflicts(bindings: Dict[str, str]) -> Dict[str, str]:
    """Detect duplicate/invalid hotkey assignments across named slots.

    Returns a dict mapping slot_label -> error message.
    """
    errors: Dict[str, str] = {}
    seen_norm: Dict[Tuple[int, int], str] = {}

    for label, text in bindings.items():
        ok, err = validate_hotkey_string(text)
        if not ok:
            errors[label] = err
            continue
        if not text.strip():
            continue
        parsed = parse_hotkey_string(text)
        if parsed is None:
            continue
        if parsed in seen_norm:
            other = seen_norm[parsed]
            msg = L(f"与「{other}」快捷键冲突", f"Conflicts with '{other}'")
            errors[label] = msg
            errors.setdefault(other, L(f"与「{label}」快捷键冲突", f"Conflicts with '{label}'"))
        else:
            seen_norm[parsed] = label

    return errors


class HotkeyCaptureEdit(QLineEdit):
    """Click and press a key combination directly to record a global hotkey."""

    hotkey_changed = Signal(str)

    def __init__(self, initial_hotkey: str = "", parent=None) -> None:
        super().__init__(parent)
        self._value = initial_hotkey.strip()
        self._recording = False
        self.setReadOnly(True)
        self.setPlaceholderText(
            L(
                "点击后直接按下快捷键（Backspace 清空）",
                "Click and press shortcut (Backspace to clear)",
            )
        )
        self.setText(self._value)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def hotkey(self) -> str:
        return self._value

    def set_hotkey(self, value: str) -> None:
        self._value = value.strip()
        self._recording = False
        self.setText(self._value)
        self.setProperty("invalid", False)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_invalid(self, invalid: bool) -> None:
        self.setProperty("invalid", invalid)
        self.style().unpolish(self)
        self.style().polish(self)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self._recording = True
        self.setText(
            L(
                "请按下组合键...（Backspace 清空，Esc 取消）",
                "Press key combination... (Backspace clears, Esc cancels)",
            )
        )

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._recording = False
        self.setText(self._value)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers()

        if key == Qt.Key.Key_Escape:
            self._recording = False
            self.setText(self._value)
            self.clearFocus()
            event.accept()
            return

        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and mods == Qt.KeyboardModifier.NoModifier:
            self._value = ""
            self._recording = False
            self.setText("")
            self.hotkey_changed.emit("")
            self.clearFocus()
            event.accept()
            return

        if key in _MODIFIER_KEYS:
            # Show live modifier preview while holding Ctrl/Alt/Shift
            preview = []
            if mods & Qt.KeyboardModifier.ControlModifier:
                preview.append("Ctrl")
            if mods & Qt.KeyboardModifier.AltModifier:
                preview.append("Alt")
            if mods & Qt.KeyboardModifier.ShiftModifier:
                preview.append("Shift")
            if mods & Qt.KeyboardModifier.MetaModifier:
                preview.append("Win")
            if preview:
                self.setText(" + ".join(preview) + " + ...")
            event.accept()
            return

        combo = format_qt_key_event(key, mods)
        if combo is None:
            event.accept()
            return

        self._value = combo
        self._recording = False
        self.setText(combo)
        self.hotkey_changed.emit(combo)
        self.clearFocus()
        event.accept()
