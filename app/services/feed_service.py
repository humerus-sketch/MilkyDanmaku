"""在后台接收 DMJ 事件，并把当前连接的事件交给 Qt 主线程。"""

from __future__ import annotations

import asyncio
import threading
import time
from collections import OrderedDict, deque
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal, Slot

from ..config import ExternalFeedConfig
from ..feeds.dmj_feed import DmjFeedClient
from ..feeds.dmj_history import ChatHistoryCursor, sequence_number
from ..models import KIND_SUPER_CHAT, ChatBackfill, DanmakuMessage, DmjPageEvent, SuperChatDeletion
from ..utils.logger import get_logger

log = get_logger("service.feed")

FeedEvent = DanmakuMessage | SuperChatDeletion | ChatBackfill | DmjPageEvent | dict[str, Any]
_GUI_MESSAGE_LIMIT = 120
_GUI_SPECIAL_LIMIT = 120
_GUI_BATCH = 48
_RECALL_LIMIT = 4096


class FeedService(QObject):
    frame_received = Signal(object)  # DMJ v1 信封，附加 history 布尔值
    message_received = Signal(object)  # DanmakuMessage
    sc_deleted = Signal(object)  # SuperChatDeletion
    history_received = Signal(object)  # ChatBackfill
    status_changed = Signal(str, dict)
    _worker_ready = Signal(int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._lock = threading.Lock()
        self._generation = 0
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._history_config: tuple[str, str] | None = None
        self._history_cursor = ChatHistoryCursor()
        self._backfill_state: tuple[int, float | None] = (0, None)
        self._pending_events: OrderedDict[int, tuple[str, FeedEvent]] = OrderedDict()
        self._pending_messages: deque[int] = deque()
        self._pending_special: deque[int] = deque()
        self._last_event_number = 0
        self._page_instance = ""
        self._recalled_sc: OrderedDict[str, None] = OrderedDict()
        self.frames = 0
        self.messages = 0
        self.last_error = ""
        self._worker_ready.connect(self._deliver_pending, Qt.ConnectionType.QueuedConnection)

    @property
    def running(self) -> bool:
        with self._lock:
            return bool(self._thread and self._thread.is_alive())

    def start(self, cfg: ExternalFeedConfig) -> None:
        self.stop()
        with self._lock:
            generation = self._generation
            history_config = (cfg.url.strip(), cfg.token.strip())
            if history_config != self._history_config:
                self._history_config = history_config
                self._history_cursor = ChatHistoryCursor()
                self._page_instance = ""
                self._recalled_sc.clear()
            history_cursor = self._history_cursor.copy()
            self.frames = 0
            self.messages = 0
            self.last_error = ""
            self._thread = threading.Thread(
                target=self._run,
                args=(generation, cfg.url, cfg.token, cfg.max_delay, history_cursor),
                name="dmj-feed",
                daemon=True,
            )
            self._thread.start()

    def stop(self, *, reset_history: bool = False) -> None:
        with self._lock:
            # 旧线程已入 Qt 队列的唤醒信号也不能影响新连接。
            self._generation += 1
            self._pending_events.clear()
            self._pending_messages.clear()
            self._pending_special.clear()
            self._last_event_number = 0
            if reset_history:
                self._history_config = None
                self._history_cursor = ChatHistoryCursor()
                self._page_instance = ""
                self._recalled_sc.clear()
            loop, task = self._loop, self._task
            self._loop = None
            self._task = None
            self._thread = None
        if loop is not None and task is not None:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass  # 该线程已结束并关闭了事件循环。

    def discard_backfill(self) -> None:
        """清屏后，旧历史请求即使拿到响应也不再交付。"""
        with self._lock:
            self._backfill_state = (self._backfill_state[0] + 1, time.monotonic())
            self._history_cursor.anchor = None

    def _get_backfill_state(self) -> tuple[int, float | None]:
        with self._lock:
            return self._backfill_state

    def _run(
        self, generation: int, url: str, token: str, max_delay: int, history_cursor: ChatHistoryCursor
    ) -> None:
        client: DmjFeedClient | None = None
        try:
            client = DmjFeedClient(
                url,
                token,
                on_event=lambda event: self._queue_event(generation, "", event),
                on_status=lambda state, detail: self._queue_event(generation, state, detail),
                include_page_events=True,
                max_delay=max_delay,
                history_cursor=history_cursor,
                backfill_state=self._get_backfill_state,
            )
            asyncio.run(self._run_client(generation, client))
        except asyncio.CancelledError:
            pass
        except Exception:  # 避免把请求地址或凭据带入日志。
            self._queue_event(
                generation,
                "error",
                {"message": "DMJ 接收线程异常退出", "reason": "transport", "retryable": False},
            )
        finally:
            with self._lock:
                if generation == self._generation:
                    if client is not None:
                        self.frames = client.frames
                        self.messages = client.messages
                    self._loop = None
                    self._task = None
                    self._thread = None

    async def _run_client(self, generation: int, client: DmjFeedClient) -> None:
        with self._lock:
            if generation != self._generation:
                return
            self._loop = asyncio.get_running_loop()
            self._task = asyncio.current_task()
        await client.run()

    def _message_queue(self, event: FeedEvent) -> tuple[deque[int], int] | None:
        if isinstance(event, DanmakuMessage):
            special = event.is_special()
        elif isinstance(event, DmjPageEvent):
            event_type = event.frame["type"]
            if event_type in ("live-start", "live-end", "interaction-end", "sc-delete"):
                return None
            special = event_type in ("gift", "guard", "sc")
        else:
            return None
        if special:
            return self._pending_special, _GUI_SPECIAL_LIMIT
        return self._pending_messages, _GUI_MESSAGE_LIMIT

    def _queue_event(self, generation: int, state: str, event: FeedEvent) -> None:
        with self._lock:
            if generation != self._generation:
                return
            if isinstance(event, ChatBackfill) and event.request_revision != self._backfill_state[0]:
                return
            wake = not self._pending_events
            self._last_event_number += 1
            number = self._last_event_number
            queue = self._message_queue(event)
            if queue is not None:
                pending, limit = queue
                if len(pending) >= limit:
                    self._pending_events.pop(pending.popleft())
                pending.append(number)
            elif isinstance(event, SuperChatDeletion):
                self._discard_recalled_pending(event)
            # 保留接收顺序。状态、回补和撤回事件不参与消息淘汰。
            self._pending_events[number] = (state, event)
        if wake:
            self._worker_ready.emit(generation)

    def _discard_recalled_pending(self, event: SuperChatDeletion) -> None:
        # 撤回比待交付的同一条醒目留言更新，避免先把它交给界面。
        recalled = set(event.sc_ids)
        kept: deque[int] = deque()
        for number in self._pending_special:
            _, message = self._pending_events[number]
            if isinstance(message, DanmakuMessage):
                matches = (message.kind == KIND_SUPER_CHAT and message.instance_id == event.instance_id
                           and message.sc_id in recalled)
            elif isinstance(message, DmjPageEvent):
                frame = message.frame
                matches = (frame["type"] == "sc" and frame["instanceId"] == event.instance_id
                           and str(frame["data"].get("scId", "")).strip() in recalled)
            else:
                matches = False
            if matches:
                self._pending_events.pop(number)
            else:
                kept.append(number)
        self._pending_special = kept

    @Slot(int)
    def _deliver_pending(self, generation: int) -> None:
        with self._lock:
            if generation != self._generation:
                return
            batch: list[tuple[str, FeedEvent]] = []
            for _ in range(min(_GUI_BATCH, len(self._pending_events))):
                _, (state, event) = self._pending_events.popitem(last=False)
                queue = self._message_queue(event)
                if queue is not None:
                    queue[0].popleft()
                batch.append((state, event))
            more = bool(self._pending_events)
        try:
            for state, event in batch:
                self._deliver_event(generation, state, event)
        finally:
            if more:
                self._worker_ready.emit(generation)

    def _deliver_event(self, generation: int, state: str, event: FeedEvent) -> None:
        with self._lock:
            if generation != self._generation:
                return
            if isinstance(event, ChatBackfill) and event.request_revision != self._backfill_state[0]:
                return
            self._remember_delivered(state, event)
        if isinstance(event, DanmakuMessage):
            self.message_received.emit(event)
            self._emit_page_frame(event.raw)
        elif isinstance(event, DmjPageEvent):
            self._emit_page_frame(event.frame)
        elif isinstance(event, SuperChatDeletion):
            self.sc_deleted.emit(event)
            self._emit_page_frame(event.frame)
        elif isinstance(event, ChatBackfill):
            if event.messages or event.truncated:
                self.history_received.emit(event)
            for message in event.messages:
                self._emit_page_frame(message.raw, history=True)
        else:
            if state == "error":
                self.last_error = str(event.get("message") or "")
                log.warning("DMJ 事件流：%s", self.last_error)
            elif state == "ready":
                self.last_error = ""
            self.status_changed.emit(state, event)
            if state in ("ready", "status"):
                self._emit_page_frame({"version": 1, "type": state, **event})

    def _emit_page_frame(self, frame: dict[str, Any], *, history: bool = False) -> None:
        instance, event_type = frame.get("instanceId"), frame.get("type")
        if not instance:
            return
        if event_type in ("ready", "status"):
            if self._page_instance != instance:
                self._page_instance = instance
                self._recalled_sc.clear()
        elif instance != self._page_instance:
            return
        elif event_type == "sc-delete":
            ids = frame["data"].get("scIds")
            if isinstance(ids, list):
                for value in ids:
                    if type(value) not in (int, str):
                        continue
                    key = str(value).strip()
                    if key:
                        self._recalled_sc[key] = None
                        self._recalled_sc.move_to_end(key)
                while len(self._recalled_sc) > _RECALL_LIMIT:
                    self._recalled_sc.popitem(last=False)
        elif event_type == "sc" and str(frame["data"].get("scId", "")).strip() in self._recalled_sc:
            return
        self.frame_received.emit({**frame, "history": history})

    def _remember_delivered(self, state: str, event: FeedEvent) -> None:
        if isinstance(event, dict) and state in ("ready", "status"):
            self._history_cursor.apply_status(state, event["instanceId"], event["serverTime"])
        elif isinstance(event, DanmakuMessage) and event.instance_id == self._history_cursor.instance_id:
            self._history_cursor.claim(event.sequence)
        elif isinstance(event, DmjPageEvent):
            frame = event.frame
            if frame["instanceId"] == self._history_cursor.instance_id and frame["type"] in ("chat", "chat-mirror"):
                self._history_cursor.claim(sequence_number(frame["data"].get("sequence")))
        elif isinstance(event, ChatBackfill) and event.instance_id == self._history_cursor.instance_id:
            for message in event.messages:
                self._history_cursor.claim(message.sequence, live=False)
            self._history_cursor.anchor = None
