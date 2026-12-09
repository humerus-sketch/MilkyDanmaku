"""Snapshot and incremental delivery of one native DMJ connection to page windows."""

from __future__ import annotations

import json
import math
import time
from collections import OrderedDict
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from ..config import BehaviorConfig
from ..feeds.dmj_history import sequence_number
from ..message_filter import MessageFilter
from .gift_combo import GiftCombos


_COMMENT_TYPES = ("chat", "chat-mirror", "sc")


@dataclass
class _Entry:
    frame: dict
    size: int
    sequence: int
    expires: float | None


def _identifier(value: object) -> str:
    if isinstance(value, (int, str)) and not isinstance(value, bool):
        return str(value)
    return ""


def _millis(value: object) -> int:
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 16:
        value = int(value)
    if type(value) in (int, float) and 0 <= value <= 9_007_199_254_740_991:
        return max(0, int(value))
    return 0


class PageScene(QObject):
    """Keep the display snapshot bounded even when both renderers are hidden."""

    changed = Signal(object)   # list of incremental frames
    refreshed = Signal()      # clear the page and read a fresh snapshot
    pin_changed = Signal()
    live_chat = Signal(object, object)  # stable scene key and locally filtered frame
    live_chat_removed = Signal(object)
    live_interrupted = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.instance_id = ""
        self.generation = 0
        self.status: dict = {}
        self._filter = MessageFilter.from_behavior(BehaviorConfig())
        self._entries: OrderedDict[tuple[str, str], _Entry] = OrderedDict()
        self._recalled: OrderedDict[str, None] = OrderedDict()
        self._order = 0
        self._gift_combos = GiftCombos()
        self._pin_key: tuple[str, str] | None = None
        self._pin_frame: dict | None = None
        self._gift_key: tuple[str, str] | None = None
        self._max_sequence = 0
        self._bytes = 0
        self._expiry = QTimer(self)
        self._expiry.setSingleShot(True)
        self._expiry.timeout.connect(self._expire)
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.timeout.connect(self.refreshed.emit)

    def clear(self, *, new_instance: str | None = None) -> None:
        self.generation += 1
        self.live_interrupted.emit()
        self.set_pin("")
        self._entries.clear()
        self._gift_combos.clear()
        self._gift_key = None
        self._max_sequence = 0
        self._bytes = 0
        self._expiry.stop()
        self._refresh.stop()
        if new_instance is not None:
            self.instance_id = new_instance
            self.status = {}
            self._recalled.clear()
        self.refreshed.emit()

    def set_behavior(self, behavior: BehaviorConfig) -> None:
        rules = MessageFilter.from_behavior(behavior)
        if rules == self._filter:
            return
        self._filter = rules
        self._gift_combos.interrupt()
        self.live_interrupted.emit()
        if self._pin_frame is not None and self.pinned_frame() is None:
            self.set_pin("")
        for key, entry in list(self._entries.items()):
            if rules.apply(entry.frame) is None:
                self._bytes -= self._entries.pop(key).size
                if key == self._gift_key:
                    self._gift_key = None
        self._schedule_expiry()
        self.refreshed.emit()

    def set_pin(self, token: str) -> None:
        if token:
            for key, entry in self._entries.items():
                if entry.frame.get("type") in ("chat", "chat-mirror") and entry.frame.get("pinToken") == token:
                    self._pin_key, self._pin_frame = key, entry.frame
                    self.pin_changed.emit()
                    return
        elif self._pin_frame is not None:
            self._pin_key = self._pin_frame = None
            self.pin_changed.emit()

    def chat_for_token(self, token: str) -> dict | None:
        if self._pin_frame is not None and self._pin_frame.get("pinToken") == token:
            return self.pinned_frame()
        for entry in self._entries.values():
            if entry.frame.get("type") in ("chat", "chat-mirror") and entry.frame.get("pinToken") == token:
                return self._filter.apply(entry.frame)
        return None

    def retained_chat_tokens(self) -> set[str]:
        tokens = {entry.frame["pinToken"] for entry in self._entries.values() if "pinToken" in entry.frame}
        if self._pin_frame is not None:
            tokens.add(self._pin_frame["pinToken"])
        return tokens

    def pinned_frame(self) -> dict | None:
        return self._filter.apply(self._pin_frame) if self._pin_frame is not None else None

    def transport(self, state: str) -> None:
        self._gift_combos.interrupt()
        if self.status.get("transport") == state and self.status.get("online") is False:
            return
        self.live_interrupted.emit()
        self.status = {"version": 1, "type": "status", "instanceId": self.instance_id,
                       "serverTime": int(time.time() * 1000), "online": False,
                       "history": False, "transport": state}
        self.changed.emit([self.status])

    def snapshot(self) -> list[dict]:
        now = time.monotonic()
        frames = [dict(self.status, replay=True)] if self.status else []
        for key, entry in self._entries.items():
            if entry.expires is not None and entry.expires <= now:
                continue
            shown = self._filter.apply(entry.frame)
            if shown is None:
                continue
            restored = dict(shown, replay=True)
            if key != self._gift_key and restored.get("type") in ("gift", "guard"):
                restored.pop("noticeEndsAt", None)
            frames.append(restored)
        return frames

    def accept(self, frame: dict) -> None:
        kind = frame.get("type")
        instance = frame.get("instanceId")
        if not isinstance(instance, str) or not instance:
            return
        if kind in ("ready", "status"):
            if instance != self.instance_id:
                self.clear(new_instance=instance)
            if kind == "ready" or frame.get("online") is False:
                self._gift_combos.interrupt()
            since = self.status.get("connectedSince")
            if kind == "ready" or since is None:
                since = int(time.time() * 1000)
            if frame.get("online") is False and self.status.get("online") is not False:
                self.live_interrupted.emit()
            self.status = dict(frame, connectedSince=since)
            self.changed.emit([self.status])
            return
        if instance != self.instance_id:
            return
        data = frame.get("data")
        if not isinstance(data, dict):
            return
        if kind in ("live-start", "live-end", "interaction-end") and not frame.get("history"):
            self._gift_combos.interrupt()
        if kind == "interaction-end" and not frame.get("history"):
            self.live_interrupted.emit()
        if kind == "sc-delete":
            ids = data.get("scIds")
            if isinstance(ids, list):
                self._remove_scs({_identifier(value) for value in ids} - {""})
            self.changed.emit([frame])
            return

        event_id = _identifier(data.get("id"))
        if kind == "gift" and self._gift_combos.seen(event_id):
            return
        self._order += 1
        key = (kind, event_id) if event_id else ("arrival", str(self._order))
        seq = sequence_number(data.get("sequence")) if kind in ("chat", "chat-mirror") else 0
        if seq:
            key = ("sequence", str(seq))
        expires = None
        if kind == "sc":
            platform = frame.get("platform")
            raw = platform.get("data") if isinstance(platform, dict) else None
            raw = raw if isinstance(raw, dict) else {}
            sc_id = _identifier(data.get("scId")) or _identifier(raw.get("message_id"))
            if sc_id:
                if sc_id in self._recalled:
                    return
                key = ("sc", sc_id)
            end = _millis(data.get("endsAt")) or _millis(raw.get("end_time")) * 1000
            if end:
                received_at = int(time.time() * 1000)
                remaining = end - (_millis(frame.get("serverTime")) or received_at)
                if remaining <= 0:
                    return
                expires = time.monotonic() + remaining / 1000
                frame = dict(frame, displayEndsAt=received_at + remaining)

        old = self._entries.get(key)
        if old and (not old.frame.get("history") or frame.get("history")):
            return
        received = old.frame["receivedAt"] if old else int(time.time() * 1000)
        frame = dict(frame, receivedAt=received)
        if kind in ("chat", "chat-mirror"):
            prior = old.frame if old else None
            if prior is None and key == self._pin_key:
                prior = self._pin_frame
            token = prior["pinToken"] if prior else str(self._order)
            frame = dict(frame, pinToken=token)
        live_gift = kind in ("gift", "guard") and not frame.get("history") and not frame.get("replay")
        if live_gift:
            frame = dict(frame, noticeEndsAt=received + 5000)
        shown = self._filter.apply(frame)
        if shown is None:
            # A live replacement can identify the author of an already displayed anonymous history row.
            if key == self._pin_key:
                self.set_pin("")
            if old:
                self._bytes -= self._entries.pop(key).size
                self.refreshed.emit()
            return
        if kind == "gift":
            combo = None
            if live_gift and old is None:
                combo = self._gift_combos.accept(frame, f"{self.generation}/{self._order}", time.monotonic())
                if combo == {}:
                    return
                if combo:
                    key = ("gift-combo", combo["key"])
            frame = dict(frame, giftCombo=combo)
            shown = dict(shown, giftCombo=combo)
        if live_gift:
            self._gift_key = key
        if key == self._pin_key:
            self._pin_frame = frame
            self.pin_changed.emit()
        replaced = self._entries.get(key)
        size = len(json.dumps(frame, ensure_ascii=True, separators=(",", ":")))
        entry = _Entry(frame, size, seq, expires)
        history = bool(frame.get("history"))
        reordered = not old and bool(seq and seq < self._max_sequence)
        if not old and (history or reordered):
            rows = list(self._entries.items())
            if history:
                # Place by time between the sequence's neighbors. An inaccurate history clock
                # must not move a newer live chat across a gift or a live-start event.
                lower, upper = 0, len(rows)
                if seq:
                    for i, (_, other) in enumerate(rows):
                        if other.sequence > seq:
                            upper = i
                            break
                        if other.sequence:
                            lower = i + 1
                when = _millis(frame.get("serverTime"))
                pos = upper
                if when:
                    pos = next((i for i in range(lower, upper)
                                if _millis(rows[i][1].frame.get("serverTime")) > when), upper)
                rows.insert(pos, (key, entry))
                self._entries = OrderedDict(rows)
            else:
                rows.append((key, entry))
                # Only rearrange sequenced chat slots. Gifts and other live events keep their positions.
                chats = iter(sorted((r for r in rows if r[1].sequence), key=lambda r: r[1].sequence))
                self._entries = OrderedDict(next(chats) if r[1].sequence else r for r in rows)
        else:
            self._entries[key] = entry
        self._max_sequence = max(self._max_sequence, seq)
        self._bytes += size - (replaced.size if replaced else 0)
        byte_limit_hit = False
        removed_existing = False
        while len(self._entries) > 200 or self._bytes > 4 * 1024 * 1024:
            byte_limit_hit |= self._bytes > 4 * 1024 * 1024
            # Busy ordinary chat must not scroll an active paid notice out of OBS.
            now = time.monotonic()
            local_ms = time.time() * 1000
            eligible = (k for k, v in self._entries.items() if k != key
                        and (v.expires is None or v.expires <= now)
                        and (k != self._gift_key or v.frame.get("noticeEndsAt", 0) <= local_ms))
            first = next(eligible, next(iter(self._entries)))
            if history:
                first = next((k for k, v in self._entries.items() if v.frame.get("history")), first)
            removed = self._entries.pop(first)
            self._bytes -= removed.size
            if removed.frame.get("type") in _COMMENT_TYPES:
                self.live_chat_removed.emit((instance, *first))
            removed_existing |= first != key
        if key not in self._entries and not removed_existing:
            return
        if not history and not reordered and key in self._entries:
            self.changed.emit([shown])
        # A late live translation can be painted by snapshot only. A history replacement is silent.
        new_chat = kind in _COMMENT_TYPES and old is None and not history and not frame.get("replay")
        if new_chat and key in self._entries:
            self.live_chat.emit((instance, *key), shown)
        if history or old or reordered or byte_limit_hit:
            if not self._refresh.isActive():
                self._refresh.start(16)
        if expires is not None:
            self._schedule_expiry()

    def _remove_scs(self, ids: set[str]) -> None:
        for sc_id in ids:
            old = self._entries.pop(("sc", sc_id), None)
            self._recalled[sc_id] = None
            self._recalled.move_to_end(sc_id)
            if old:
                self._bytes -= old.size
                self.live_chat_removed.emit((self.instance_id, "sc", sc_id))
        while len(self._recalled) > 4096:
            self._recalled.popitem(last=False)
        self._schedule_expiry()

    def _schedule_expiry(self) -> None:
        earliest = min((e.expires for e in self._entries.values() if e.expires is not None), default=None)
        if earliest is None:
            self._expiry.stop()
        else:
            delay = math.ceil((earliest - time.monotonic()) * 1000)
            self._expiry.start(max(1, min(delay, 2_000_000_000)))

    def _expire(self) -> None:
        now = time.monotonic()
        expired = [k for k, e in self._entries.items() if e.expires is not None and e.expires <= now]
        ids = []
        for key in expired:
            entry = self._entries.pop(key)
            self._bytes -= entry.size
            self.live_chat_removed.emit((self.instance_id, *key))
            if key[0] == "sc":
                ids.append(key[1])
        if ids:
            self._remove_scs(set(ids))
            self.changed.emit([{"version": 1, "type": "sc-delete", "instanceId": self.instance_id,
                                "serverTime": int(time.time() * 1000), "data": {"scIds": ids},
                                "history": False, "reason": "expired"}])
        if len(expired) != len(ids):
            self.refreshed.emit()
        self._schedule_expiry()
