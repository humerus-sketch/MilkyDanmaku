"""原始帧留档：把外部事件流收到的每一帧按行写进 JSONL。

只做一件事——**留证据**。对端给来字段对照表之后，可以拿真实帧离线复跑映射，
不用靠猜，也不用请对方重发一遍。联调最怕的就是"我这边没收到"，有文件就能对峙。

容量有上限（默认 8MB，保留一份旧的），直播跑一整天也不会把磁盘塞满。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
FLUSH_EVERY = 12  # 每 N 行落一次盘，避免每条都 fsync


class RawRecorder:
    """按行追加的帧记录器。线程内使用，不需要加锁。"""

    def __init__(self, path: Path | str, max_bytes: int = MAX_BYTES) -> None:
        self.path = Path(path)
        self.max_bytes = max(64 * 1024, int(max_bytes))
        self.lines = 0
        self.error = ""
        self._fh = None
        self._pending = 0

    # ------------------------------------------------------------------
    @property
    def available(self) -> bool:
        return self._fh is not None

    def open(self) -> bool:
        if self._fh is not None:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._fh = open(self.path, "a", encoding="utf-8")
            return True
        except OSError as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            self._fh = None
            return False

    def write(self, text: str, direction: str = "in") -> None:
        """记一帧。`direction`：in=对端推来，out=我方发出。"""
        if not text or not self.open():
            return
        try:
            line = json.dumps(
                {"ts": round(time.time(), 3), "dir": direction, "raw": text},
                ensure_ascii=False,
            )
            self._fh.write(line + "\n")
            self.lines += 1
            self._pending += 1
            if self._pending >= FLUSH_EVERY:
                self._fh.flush()
                self._pending = 0
            if self._fh.tell() > self.max_bytes:
                self._rotate()
        except OSError as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            self.close()

    # ------------------------------------------------------------------
    def _rotate(self) -> None:
        """满了就滚一份：当前文件挪成 .1，原来的 .1 直接丢掉。"""
        self.close()
        backup = self._backup_path()
        try:
            backup.unlink(missing_ok=True)
            self.path.replace(backup)
        except OSError:
            pass
        self.open()

    def _backup_path(self) -> Path:
        return self.path.with_name(f"{self.path.name}.1")

    def close(self) -> None:
        if self._fh is None:
            return
        try:
            self._fh.flush()
            self._fh.close()
        except OSError:
            pass
        finally:
            self._fh = None
            self._pending = 0
