"""Per-preset display preferences shared by the overlay and capture window."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from PySide6.QtCore import QIODevice, QObject, QSaveFile, QTimer, Signal


_LIMIT = 16 * 1024
_log = logging.getLogger(__name__)


class PagePreferences(QObject):
    changed = Signal(str, object)

    def __init__(self, home: Path, parent: QObject) -> None:
        super().__init__(parent)
        self._root = home / "page_preferences"
        self._cache: dict[str, dict] = {}
        self._dirty: dict[str, bytes] = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.flush)

    def get(self, preset_id: str) -> dict:
        # The caller supplies an ID already validated by the preset registry.
        if preset_id not in self._cache:
            value = {}
            try:
                with (self._root / (preset_id + ".json")).open("rb") as src:
                    data = src.read(_LIMIT + 1)
                if len(data) <= _LIMIT:
                    parsed = json.loads(data)
                    if isinstance(parsed, dict):
                        json.dumps(parsed, allow_nan=False)
                        value = parsed
            except (OSError, ValueError, RecursionError):
                pass
            self._cache[preset_id] = value
        return self._cache[preset_id]

    def replace(self, preset_id: str, message: str) -> None:
        if len(message) > _LIMIT:
            return
        try:
            parsed = json.loads(message)
            if not isinstance(parsed, dict):
                return
            data = json.dumps(parsed, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
            if len(data) > _LIMIT or self.get(preset_id) == parsed:
                return
        except (ValueError, TypeError, RecursionError):
            return
        self._cache[preset_id] = parsed
        self._dirty[preset_id] = data
        if not self._timer.isActive():
            self._timer.start(250)
        self.changed.emit(preset_id, parsed)

    def flush(self) -> None:
        self._timer.stop()
        if not self._dirty:
            return
        try:
            self._root.mkdir(parents=True, exist_ok=True)
        except OSError:
            _log.warning("无法保存页面外观设置")
            return
        for preset_id, data in tuple(self._dirty.items()):
            dest = QSaveFile(str(self._root / (preset_id + ".json")))
            if (dest.open(QIODevice.OpenModeFlag.WriteOnly)
                    and dest.write(data) == len(data) and dest.commit()):
                del self._dirty[preset_id]
            else:
                _log.warning("无法保存预设 %s 的外观设置", preset_id)
