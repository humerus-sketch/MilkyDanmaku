"""Apply the local display rules to DMJ v1 frames before either window sees them."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .config import BehaviorConfig


def _terms(value: str) -> tuple[str, ...]:
    return tuple(term for part in re.split("[,，;；]", value) if (term := part.strip()))


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _record(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _level(value: object) -> int:
    if type(value) is int:
        return max(0, value)
    if isinstance(value, str) and len(value) <= 8 and value.isascii() and value.isdigit():
        return int(value)
    return 0


@dataclass(frozen=True)
class MessageFilter:
    hidden_types: frozenset[str]
    keywords: tuple[str, ...]
    users: tuple[str, ...]
    min_level: int
    max_length: int

    @classmethod
    def from_behavior(cls, cfg: BehaviorConfig) -> MessageFilter:
        switches = {"gift": cfg.show_gifts, "sc": cfg.show_super_chat,
                    "guard": cfg.show_guard, "room-enter": cfg.show_enter}
        return cls(frozenset(kind for kind, show in switches.items() if not show),
                   _terms(cfg.block_keywords), _terms(cfg.block_users),
                   cfg.min_user_level, cfg.max_length)

    def apply(self, frame: dict) -> dict | None:
        kind = frame.get("type")
        if kind in self.hidden_types:
            return None

        data = _record(frame.get("data"))
        platform = _record(frame.get("platform"))
        raw = _record(platform.get("data"))
        profile = _record(raw.get("user_info"))
        # A mirrored chat intentionally has no identifiable author. A history row may also be anonymous.
        name = "" if kind == "chat-mirror" else (
            _text(data.get("name")) or _text(raw.get("uname")) or _text(profile.get("uname")))
        if any(term in name for term in self.users):
            return None
        if self.min_level > 0 and kind != "chat-mirror":
            level = (_level(data.get("userLevel")) or _level(raw.get("user_level"))
                     or _level(profile.get("user_level")))
            if 0 < level < self.min_level:
                return None

        body = _text(data.get("text"))
        gift = _text(data.get("giftName")) if kind == "gift" else ""
        display = body or gift
        if not display and kind == "room-enter":
            display = "进入直播间"
        if not display and kind == "guard":
            guard = _level(data.get("level")) or _level(raw.get("guard_level"))
            display = {1: "总督", 2: "提督", 3: "舰长"}.get(guard, "大航海")
        if any(term in display or term in gift or term in name for term in self.keywords):
            return None

        # Leave the transport frame intact for history replacement and reapplying edited settings.
        limit = self.max_length
        if limit > 0 and (len(body) > limit or len(gift) > limit):
            shown = dict(data)
            if len(body) > limit:
                shown["text"] = body[:limit] + "…"
            if len(gift) > limit:
                shown["giftName"] = gift[:limit] + "…"
            return {**frame, "data": shown}
        return frame
