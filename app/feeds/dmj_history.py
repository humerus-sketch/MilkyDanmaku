"""DMJ 同场弹幕回补的游标和有界分页。"""

from __future__ import annotations

import asyncio
import json
import random
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import aiohttp

_HISTORY_PATH = "/dmj/v1/history"
_PAGE_SIZE = 50
_MAX_PAGES = 5
_MAX_PAGE_BYTES = 3 * 1024 * 1024
_RECOVERY_TIMEOUT = 30
_PAGE_TIMEOUT = 6
_PAGE_RETRY_DELAYS = (0.25, 0.5, None)
_OVERLAP = 128
_SEEN_LIMIT = 4096
_MAX_SEQUENCE = (1 << 53) - 1


def sequence_number(value: Any) -> int:
    return value if type(value) is int and 0 < value <= _MAX_SEQUENCE else 0


def retry_after_seconds(value: str) -> float:
    value = value.strip()
    if value.isascii() and value.isdecimal():
        try:
            return min(float(value), float(2**31 - 1))
        except (OverflowError, ValueError):
            return 0
    try:
        when = parsedate_to_datetime(value)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0, (when - datetime.now(timezone.utc)).total_seconds())
    except (OverflowError, TypeError, ValueError):
        return 0


@dataclass(frozen=True)
class HistoryAnchor:
    sequence: int
    server_time: int


@dataclass(frozen=True)
class HistoryResult:
    rows: dict[int, dict[str, Any]]
    truncated: bool


class ChatHistoryCursor:
    """按场次保存近期已见序号，并在回补完成前固定起点。"""

    def __init__(self) -> None:
        self.instance_id = ""
        self.server_time = 0
        self.high_water = 0
        self.anchor: HistoryAnchor | None = None
        self._seen: OrderedDict[int, bool] = OrderedDict()

    def copy(self) -> ChatHistoryCursor:
        cursor = ChatHistoryCursor()
        cursor.instance_id = self.instance_id
        cursor.server_time = self.server_time
        cursor.high_water = self.high_water
        cursor.anchor = self.anchor
        cursor._seen = self._seen.copy()
        return cursor

    def apply_status(self, state: str, instance_id: str, server_time: int) -> None:
        if instance_id != self.instance_id:
            self.instance_id = instance_id
            self.server_time = server_time
            self.high_water = 0
            self.anchor = None
            self._seen.clear()
            return
        if state == "ready" and self.anchor is None and (self.high_water or self.server_time):
            self.anchor = HistoryAnchor(self.high_water, self.server_time)
        if not self.server_time:
            self.server_time = server_time

    def claim(self, sequence: int, *, live: bool = True) -> bool:
        if not sequence:
            return live
        was_live = self._seen.get(sequence)
        if was_live is not None and (was_live or not live):
            return False
        # 历史先到时，允许带完整资料的实时同条消息覆盖一次。
        self._seen[sequence] = live
        self._seen.move_to_end(sequence)
        self.high_water = max(self.high_water, sequence)
        if len(self._seen) > _SEEN_LIMIT:
            self._seen.popitem(last=False)
        return True


async def _request_page(
    session: aiohttp.ClientSession, url: str, before: int | None, timeout: float
) -> tuple[dict[str, Any] | None, float | None]:
    params = {"before": str(before)} if before is not None else None
    try:
        async with session.get(
            url, params=params, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=timeout)
        ) as response:
            if response.status in (408, 429) or 500 <= response.status <= 599:
                return None, retry_after_seconds(response.headers.get("Retry-After", ""))
            if response.status != 200 or (response.content_length or 0) > _MAX_PAGE_BYTES:
                return None, None
            raw = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                if len(raw) + len(chunk) > _MAX_PAGE_BYTES:
                    return None, None
                raw.extend(chunk)
            page = json.loads(raw)
    except (aiohttp.ClientSSLError, aiohttp.InvalidURL, ValueError, RecursionError):
        return None, None
    except (aiohttp.ClientError, OSError, asyncio.TimeoutError):
        return None, 0
    if not isinstance(page, dict) or type(page.get("version")) is not int or page["version"] != 1:
        return None, None
    return page, None


async def _read_page(
    session: aiohttp.ClientSession, url: str, before: int | None, deadline: float,
    current: Callable[[], bool],
) -> dict[str, Any] | None:
    loop = asyncio.get_running_loop()
    for backoff in _PAGE_RETRY_DELAYS:
        timeout = min(_PAGE_TIMEOUT, deadline - loop.time())
        if timeout <= 0 or not current():
            return None
        page, retry_after = await _request_page(session, url, before, timeout)
        if retry_after is None or backoff is None:
            return page
        delay = max(backoff, retry_after) + random.uniform(0, 0.15)
        if loop.time() + delay >= deadline:
            return None
        await asyncio.sleep(delay)
    return None


async def history_lines(
    session: aiohttp.ClientSession,
    events_url: str,
    instance_id: str,
    anchor: HistoryAnchor,
    reconnect_time: int,
    current: Callable[[], bool],
) -> HistoryResult | None:
    """读取同场次历史，区分成功、范围截断和可重试的失败。"""
    parts = urlsplit(events_url)
    scheme = "https" if parts.scheme == "wss" else "http"
    url = urlunsplit((scheme, parts.netloc, _HISTORY_PATH, "", ""))
    overlap_floor = max(1, anchor.sequence - _OVERLAP)
    gap_start = anchor.sequence + 1 if anchor.sequence else 0
    reached_gap_start = False
    saw_completed_at = False
    history_floor = 0
    before = None
    deadline = asyncio.get_running_loop().time() + _RECOVERY_TIMEOUT
    collected: dict[int, dict[str, Any]] = {}
    for _ in range(_MAX_PAGES):
        page = await _read_page(session, url, before, deadline, current)
        if not current() or page is None or page.get("instanceId") != instance_id:
            return None
        rows = page.get("lines")
        if not isinstance(rows, list) or len(rows) > _PAGE_SIZE:
            return None
        history_floor = max(history_floor, sequence_number(page.get("historyFloor")))
        for row in rows:
            if not isinstance(row, dict):
                continue
            sequence = sequence_number(row.get("sequence"))
            if not sequence or (before is not None and sequence >= before):
                continue
            completed_at = sequence_number(row.get("completedAt"))
            if gap_start:
                reached_gap_start |= sequence <= gap_start
            elif completed_at:
                saw_completed_at = True
                reached_gap_start |= completed_at <= anchor.server_time
            if sequence < overlap_floor:
                continue
            if reconnect_time and completed_at > reconnect_time:
                continue  # 握手后生成的消息从实时连接处理。
            if anchor.server_time and completed_at <= anchor.server_time:
                # 更旧版本没有完成时间时，仍可恢复大于断线前最高序号的行。
                if completed_at or not anchor.sequence or sequence <= anchor.sequence:
                    continue
            collected.setdefault(sequence, row)
        cursor = page.get("nextBefore")
        if cursor is None:
            break
        next_before = sequence_number(cursor)
        if not next_before or (before is not None and next_before >= before):
            return None
        if gap_start and next_before <= gap_start:
            reached_gap_start = True
        if next_before <= overlap_floor or page.get("hasMore") is False:
            break
        before = next_before
    else:
        # 页数已用完，仍有下一页。只缺序号重叠区不算截断。
        can_locate_gap = bool(gap_start or (anchor.server_time and saw_completed_at))
        return HistoryResult(collected, can_locate_gap and not reached_gap_start)

    # historyFloor 指向最近一次淘汰的序号之后。
    # 没有断线前的序号时，不能用它判断是否丢失了断线期间的弹幕。
    retention_truncated = bool(gap_start and history_floor > gap_start and not reached_gap_start)
    return HistoryResult(collected, retention_truncated)
