"""弹幕连接服务：把异步客户端封装为 Qt 信号，供界面线程安全使用。"""

from __future__ import annotations

import asyncio
import threading
from typing import Any

from PySide6.QtCore import QObject, Signal

from ..bilibili.client import LiveClient
from ..models import DanmakuMessage
from ..utils.logger import get_logger

log = get_logger("service.danmaku")


class DanmakuService(QObject):
    """后台线程运行 asyncio 事件循环，向外抛出信号。"""

    message_received = Signal(object)  # DanmakuMessage
    status_changed = Signal(str, dict)  # state, detail
    stats_changed = Signal(dict)  # 人气 / 在线 / 粉丝等
    room_resolved = Signal(dict)  # 房间信息

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: LiveClient | None = None
        self._task: asyncio.Task | None = None
        self._lock = threading.Lock()
        self.room_id = 0
        self.room_info: dict[str, Any] = {}

    # ------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(
        self,
        room_id: int,
        cookie: str = "",
        auto_reconnect: bool = True,
        max_delay: int = 30,
    ) -> None:
        self.stop()
        self.room_id = int(room_id)
        self._thread = threading.Thread(
            target=self._run,
            args=(int(room_id), cookie, auto_reconnect, max_delay),
            name="danmaku-client",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        loop = self._loop
        with self._lock:
            client = self._client
        if client is not None:
            try:
                if loop is not None and loop.is_running():
                    loop.call_soon_threadsafe(client.stop)
            except RuntimeError:
                pass
        if loop is not None and loop.is_running():
            try:
                loop.call_soon_threadsafe(self._cancel_task)
            except RuntimeError:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=4)
        self._thread = None
        self._loop = None
        self._client = None
        self._task = None

    def _cancel_task(self) -> None:
        task = self._task
        if task is not None and not task.done():
            task.cancel()

    # ------------------------------------------------------------------
    def _run(self, room_id: int, cookie: str, auto_reconnect: bool, max_delay: int) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        with self._lock:
            self._loop = loop
        client = LiveClient(
            room_id,
            cookie=cookie,
            on_message=self._on_message,
            on_status=self._on_status,
            on_stats=self._on_stats,
            auto_reconnect=auto_reconnect,
            max_delay=max_delay,
        )
        with self._lock:
            self._client = client
        try:
            self._task = loop.create_task(client.run())
            loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # noqa: BLE001
            log.warning("弹幕线程异常退出: %s", exc)
            from ..bilibili.auth import describe_error

            self.status_changed.emit("error", {"message": describe_error(exc)})
        finally:
            try:
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except Exception:  # noqa: BLE001
                pass
            loop.close()

    # ------------------------------------------------------------------
    # 回调（在工作线程执行，Signal 自动排队到 GUI 线程）
    def _on_message(self, msg: DanmakuMessage) -> None:
        self.message_received.emit(msg)

    def _on_status(self, state: str, detail: dict[str, Any]) -> None:
        if state == "connected":
            info = detail.get("room_info") or {}
            if info:
                self.room_info = info
                self.room_resolved.emit(info)
        self.status_changed.emit(state, detail)

    def _on_stats(self, stats: dict[str, Any]) -> None:
        self.stats_changed.emit(stats)


class RoomTester(QObject):
    """一次性房间探测（用于设置里的「连接测试」）。"""

    finished = Signal(bool, str, dict)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: threading.Thread | None = None

    def test(self, room_id: int, cookie: str = "") -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self._run, args=(int(room_id), cookie), daemon=True, name="room-test"
        )
        self._thread.start()

    def _run(self, room_id: int, cookie: str) -> None:
        async def probe() -> dict[str, Any]:
            import aiohttp

            from ..bilibili.auth import base_headers, fetch_danmu_info, resolve_room

            connector = aiohttp.TCPConnector(limit=4)
            async with aiohttp.ClientSession(
                headers=base_headers(cookie), connector=connector
            ) as session:
                info = await resolve_room(session, room_id, cookie)
                await fetch_danmu_info(session, int(info["room_id"]), cookie)
                return info

        try:
            data = asyncio.run(probe())
            self.finished.emit(True, "", data)
        except Exception as exc:  # noqa: BLE001
            from ..bilibili.auth import describe_error

            self.finished.emit(False, describe_error(exc), {})
