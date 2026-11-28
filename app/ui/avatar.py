"""头像下载与缓存（圆形裁剪在渲染阶段完成）。"""

from __future__ import annotations

import ssl
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, urlunsplit

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtGui import QPixmap

from ..utils.logger import get_logger

log = get_logger("ui.avatar")

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Referer": "https://live.bilibili.com/",
}

_NATIVE_EMOTE_HOSTS = frozenset(("i0.hdslb.com", "i1.hdslb.com", "i2.hdslb.com"))
_IMAGE_LIMIT = 2 * 1024 * 1024


def _native_emote_url(url: str, *, allow_http: bool = True) -> str | None:
    if not url or len(url) > 2048 or "\\" in url:
        return None
    if any(ch.isspace() or ord(ch) < 0x21 or ord(ch) == 0x7F for ch in url):
        return None
    if url.startswith("//"):
        url = "https:" + url
    try:
        parts = urlsplit(url)
        hostname = parts.hostname
        port = parts.port
    except ValueError:
        return None
    if (
        hostname not in _NATIVE_EMOTE_HOSTS
        or parts.username is not None
        or parts.password is not None
        or not parts.path
    ):
        return None
    if parts.scheme == "https" and port in (None, 443):
        return urlunsplit(("https", hostname, parts.path, parts.query, ""))
    if allow_http and parts.scheme == "http" and port in (None, 80):
        return urlunsplit(("https", hostname, parts.path, parts.query, ""))
    return None


class _NativeEmoteRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        destination = _native_emote_url(newurl, allow_http=False)
        if destination is None:
            return None
        return super().redirect_request(req, fp, code, msg, headers, destination)


class AvatarLoader(QObject):
    """异步下载头像。下载在子线程，解码与缓存都在 GUI 线程完成。"""

    loaded = Signal(str, QPixmap)
    _raw_ready = Signal(str, bytes)

    def __init__(self, capacity: int = 400, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._pending: set[str] = set()
        self._failed: set[str] = set()
        self._capacity = capacity
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="avatar")
        self._closed = False
        self._raw_ready.connect(self._on_raw_ready)

    # ------------------------------------------------------------------
    def get(self, url: str) -> QPixmap | None:
        if not url:
            return None
        pixmap = self._cache.get(url)
        if pixmap is not None:
            self._cache.move_to_end(url)
            return pixmap
        if url not in self._pending and url not in self._failed and not self._closed:
            self._pending.add(url)
            self._pool.submit(self._download, url)
        return None

    def put(self, url: str, pixmap: QPixmap) -> None:
        self._cache[url] = pixmap
        self._cache.move_to_end(url)
        while len(self._cache) > self._capacity:
            self._cache.popitem(last=False)

    def clear(self) -> None:
        self._cache.clear()
        self._failed.clear()

    def close(self) -> None:
        self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------------
    def _download(self, url: str) -> None:
        data = b""
        try:
            data = self._read_image(url)
        except Exception as exc:  # noqa: BLE001
            log.debug("头像下载失败 %s: %s", url, exc)
        self._raw_ready.emit(url, data)

    def _read_image(self, url: str) -> bytes:
        url_norm = url
        if url_norm.startswith("//"):
            url_norm = "https:" + url_norm
        if url_norm.startswith("http://"):
            url_norm = "https://" + url_norm[7:]
        request = urllib.request.Request(url_norm, headers=_HEADERS)
        context = ssl.create_default_context()
        with urllib.request.urlopen(request, timeout=8, context=context) as response:
            return response.read(_IMAGE_LIMIT)

    @Slot(str, bytes)
    def _on_raw_ready(self, url: str, data: bytes) -> None:
        """在 GUI 线程解码（QPixmap 不能在子线程创建）。"""
        self._pending.discard(url)
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self.put(url, pixmap)
            self.loaded.emit(url, pixmap)
        else:
            if len(self._failed) > 500:
                self._failed.clear()
            self._failed.add(url)
            self.loaded.emit(url, QPixmap())


class NativeEmoteLoader(AvatarLoader):
    """Fetch Bilibili native emotes over verified HTTPS."""

    def __init__(self, capacity: int = 400, parent: QObject | None = None) -> None:
        super().__init__(capacity, parent)
        https = urllib.request.HTTPSHandler(context=ssl.create_default_context())
        self._opener = urllib.request.build_opener(https, _NativeEmoteRedirect())

    def get(self, url: str) -> QPixmap | None:
        if _native_emote_url(url) is None:
            return None
        return super().get(url)

    def _read_image(self, url: str) -> bytes:
        destination = _native_emote_url(url)
        if destination is None:
            return b""
        request = urllib.request.Request(destination, headers=_HEADERS)
        with self._opener.open(request, timeout=8) as response:
            data = response.read(_IMAGE_LIMIT + 1)
        return data if len(data) <= _IMAGE_LIMIT else b""
