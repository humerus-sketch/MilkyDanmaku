"""头像和原生表情下载与缓存。"""

from __future__ import annotations

import socket
import ssl
import time
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QPixmap

from ..utils.bilibili_images import bilibili_image_url
from ..utils.logger import get_logger

log = get_logger("ui.avatar")

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Referer": "https://live.bilibili.com/",
}

_IMAGE_LIMIT = 2 * 1024 * 1024
_RETRY_DELAY_SECONDS = 30.0
_FIRST_RETRY_MS = 1500
_MAX_WAITING_RETRIES = 32


class _ImageRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        destination = bilibili_image_url(newurl, allow_http=False)
        if not destination:
            return None
        return super().redirect_request(req, fp, code, msg, headers, destination)


def _is_transient(exc: Exception) -> bool:
    if isinstance(exc, HTTPError):
        return exc.code == 408 or 500 <= exc.code < 600
    reason = exc.reason if isinstance(exc, URLError) else exc
    return isinstance(reason, (TimeoutError, ConnectionError, socket.gaierror, IncompleteRead))


class AvatarLoader(QObject):
    """在子线程下载图片，回到 GUI 线程解码并缓存。"""

    loaded = Signal(str, QPixmap)
    _raw_ready = Signal(str, bytes, bool)

    def __init__(
        self, capacity: int = 400, parent: QObject | None = None, *, retry_transient: bool = False
    ) -> None:
        super().__init__(parent)
        self._cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._pending: set[str] = set()
        self._retry_after: OrderedDict[str, float] = OrderedDict()
        self._capacity = capacity
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="bili-image")
        self._closed = False
        self._ssl_context = ssl.create_default_context()
        self._retry_transient = retry_transient
        self._waiting_retries: dict[str, str] = {}
        self._retry_timer = QTimer(self)
        self._retry_timer.setInterval(_FIRST_RETRY_MS)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._submit_retries)
        self._raw_ready.connect(self._on_raw_ready)

    def get(self, url: str) -> QPixmap | None:
        if not url:
            return None
        pixmap = self._cache.get(url)
        if pixmap is not None:
            self._cache.move_to_end(url)
            return pixmap
        if url in self._pending or self._closed or time.monotonic() < self._retry_after.get(url, 0.0):
            return None
        destination = bilibili_image_url(url)
        if destination:
            self._retry_after.pop(url, None)
            self._pending.add(url)
            self._pool.submit(self._download, url, destination, self._retry_transient)
        return None

    def put(self, url: str, pixmap: QPixmap) -> None:
        self._cache[url] = pixmap
        self._cache.move_to_end(url)
        while len(self._cache) > self._capacity:
            self._cache.popitem(last=False)

    def clear(self) -> None:
        self._cache.clear()
        self._retry_after.clear()
        self._cancel_waiting_retries()

    def close(self) -> None:
        self._closed = True
        self._cancel_waiting_retries()
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _cancel_waiting_retries(self) -> None:
        self._retry_timer.stop()
        self._pending.difference_update(self._waiting_retries)
        self._waiting_retries.clear()

    def _submit_retries(self) -> None:
        if self._closed:
            return
        requests, self._waiting_retries = self._waiting_retries, {}
        for url, destination in requests.items():
            self._pool.submit(self._download, url, destination, False)

    def _download(self, url: str, destination: str, can_retry: bool) -> None:
        data = b""
        retry = False
        try:
            # 每次请求独立记录重定向状态，HTTPS 上下文由加载器复用。
            https = urllib.request.HTTPSHandler(context=self._ssl_context)
            opener = urllib.request.build_opener(https, _ImageRedirect())
            request = urllib.request.Request(destination, headers=_HEADERS)
            with opener.open(request, timeout=8) as response:
                payload = response.read(_IMAGE_LIMIT + 1)
            if len(payload) <= _IMAGE_LIMIT:
                data = payload
        except Exception as exc:  # noqa: BLE001
            retry = can_retry and _is_transient(exc)
            if isinstance(exc, HTTPError):
                exc.close()
            log.debug("B 站图片下载失败：%s", type(exc).__name__)
        self._raw_ready.emit(url, data, retry)

    @Slot(str, bytes, bool)
    def _on_raw_ready(self, url: str, data: bytes, retry: bool) -> None:
        if self._closed:
            return
        if retry and len(self._waiting_retries) < _MAX_WAITING_RETRIES:
            destination = bilibili_image_url(url)
            if destination:
                # 保留 pending，等待补图时同头像的新消息不会重复下载。
                self._waiting_retries[url] = destination
                if not self._retry_timer.isActive():
                    self._retry_timer.start()
                return
        self._pending.discard(url)
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self.put(url, pixmap)
            self.loaded.emit(url, pixmap)
            return
        self._retry_after[url] = time.monotonic() + _RETRY_DELAY_SECONDS
        while len(self._retry_after) > self._capacity:
            self._retry_after.popitem(last=False)
        self.loaded.emit(url, QPixmap())
