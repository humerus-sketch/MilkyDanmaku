"""全局快捷键（直播全屏时依然可用）。"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from ..utils.logger import get_logger

log = get_logger("ui.hotkey")

_NAMED = {
    "ctrl": "<ctrl>", "control": "<ctrl>", "shift": "<shift>", "alt": "<alt>",
    "meta": "<cmd>", "win": "<cmd>", "cmd": "<cmd>",
    "esc": "<esc>", "escape": "<esc>", "space": "<space>", "tab": "<tab>",
    "backspace": "<backspace>", "del": "<delete>", "delete": "<delete>",
    "ins": "<insert>", "insert": "<insert>", "home": "<home>", "end": "<end>",
    "pgup": "<page_up>", "pgdown": "<page_down>", "pageup": "<page_up>",
    "pagedown": "<page_down>", "up": "<up>", "down": "<down>",
    "left": "<left>", "right": "<right>", "enter": "<enter>", "return": "<enter>",
    "pause": "<pause>", "scrolllock": "<scroll_lock>", "print": "<print_screen>",
    "capslock": "<caps_lock>", "numlock": "<num_lock>",
}


def to_pynput(sequence: str) -> str | None:
    """Qt 风格快捷键字符串 -> pynput 格式。"""
    if not sequence:
        return None
    parts = [p.strip() for p in sequence.split("+") if p.strip()]
    if not parts:
        return None
    converted: list[str] = []
    for part in parts:
        key = part.lower().replace(" ", "")
        if key in _NAMED:
            converted.append(_NAMED[key])
        elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
            converted.append(f"<{key}>")
        elif len(key) == 1:
            converted.append(key)
        elif key in ("plus", "+"):
            converted.append("+")
        else:
            return None
    return "+".join(converted)


class HotkeyManager(QObject):
    """注册/更新全局快捷键。triggered 携带动作名。"""

    triggered = Signal(str)
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._listener = None
        self._mapping: dict[str, str] = {}
        self._available = True
        try:
            import pynput  # noqa: F401
        except Exception:  # noqa: BLE001
            self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def apply(self, mapping: dict[str, str]) -> None:
        """mapping: 动作名 -> Qt 快捷键字符串。"""
        self.stop()
        if not self._available:
            self.failed.emit("pynput")
            return
        if not mapping:
            return
        try:
            from pynput import keyboard
        except Exception:  # noqa: BLE001
            self._available = False
            self.failed.emit("pynput")
            return

        hotkeys: dict[str, object] = {}
        for action, sequence in mapping.items():
            combo = to_pynput(sequence)
            if not combo or combo in hotkeys:
                continue
            hotkeys[combo] = self._make_callback(action)
        if not hotkeys:
            return
        try:
            self._listener = keyboard.GlobalHotKeys(hotkeys)
            self._listener.daemon = True
            self._listener.start()
            self._mapping = mapping
            log.info("已注册全局快捷键: %s", ", ".join(hotkeys.keys()))
        except Exception as exc:  # noqa: BLE001
            log.warning("注册快捷键失败: %s", exc)
            self.failed.emit(str(exc))
            self._listener = None

    def _make_callback(self, action: str):
        def callback() -> None:
            self.triggered.emit(action)

        return callback

    def stop(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:  # noqa: BLE001
                pass
            self._listener = None
        self._mapping = {}

    @staticmethod
    def default_mapping(cfg) -> dict[str, str]:
        return {
            "click_through": cfg.behavior.hotkey_click_through,
            "visible": cfg.behavior.hotkey_visible,
            "settings": cfg.behavior.hotkey_settings,
            "clear": cfg.behavior.hotkey_clear,
            "stream": cfg.behavior.hotkey_stream,
        }
