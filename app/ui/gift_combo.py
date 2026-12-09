"""Build presentation-only gift totals from distinct live DMJ receipts."""

from collections import OrderedDict
from dataclasses import dataclass


_WINDOW = 5.0
_JS_MAX = (1 << 53) - 1


def _uint(value) -> int | None:
    if isinstance(value, str) and 0 < len(value) <= 40 and value.isascii() and value.isdecimal():
        return int(value)
    if type(value) is int and 0 <= value < 10**40:
        return value
    return None


def _id(value) -> str:
    if isinstance(value, str) and 0 < len(value) <= 512:
        value = value.strip()
        return value if value and not all(c == "0" for c in value) else ""
    return str(value) if type(value) is int and value > 0 else ""


def _profile_actor(data: dict):
    if not isinstance(data.get("name"), str) or not isinstance(data.get("avatar"), str):
        return None
    name, avatar = _id(data["name"]), _id(data["avatar"])
    if (not name or not avatar or "*" in name or "＊" in name or "noface" in avatar.lower()
            or name.lower() in {"匿名", "匿名用户", "匿名觀眾", "匿名观众", "匿名ユーザー", "anonymous"}):
        return None
    return ("profile", name, avatar)


def _gift_parts(frame: dict):
    d = frame["data"]
    platform = frame.get("platform")
    platform = platform if isinstance(platform, dict) else {}
    raw = platform.get("data")
    raw = raw if isinstance(raw, dict) else {}
    source = _id(d.get("source")) or ("OFFICIAL" if platform.get("cmd") else "")
    sender = _id(raw.get("open_id")) or _id(d.get("openId"))
    if sender:
        actor = ("open", sender)
    else:
        uid = _id(raw.get("uid")) or _id(d.get("uid"))
        if uid:
            actor = ("uid", uid)
        elif source == "BLIVECHAT":
            actor = _profile_actor(d)
            if actor is None:
                return None
        else:
            return None
    gift_id = _id(raw.get("gift_id")) or _id(d.get("giftId"))
    gift = ("id", gift_id) if gift_id else ("name", _id(d.get("giftName")) or _id(raw.get("gift_name")))
    if not source or not gift[1]:
        return None

    delta = _uint(d.get("count", raw.get("gift_num")))
    info = raw.get("combo_info")
    info = info if isinstance(info, dict) else {}
    combo_id = _id(d.get("comboId")) or _id(info.get("combo_id"))
    total = _uint(d.get("comboCount"))
    if total is None:
        batches, unit = _uint(info.get("combo_count")), _uint(info.get("combo_base_num"))
        if batches and unit and batches < 10**19 and unit < 10**19:
            total = batches * unit
    explicit = bool(combo_id and total)
    if not delta and not explicit:
        return None
    paid = d.get("paid", raw.get("paid"))
    total_coin = _uint(d.get("totalCoin"))
    if paid in (True, 1, "1", "true") or (paid is None and source == "BLIVECHAT" and total_coin):
        currency = "paid"
    elif paid in (False, 0, "0", "false") or (source == "BLIVECHAT" and total_coin == 0):
        currency = "free"
    else:
        currency = "unknown"
    blind = d.get("blindGift", raw.get("blind_gift"))
    if isinstance(blind, dict):
        blind = blind.get("status", True)
    is_blind = blind not in (None, False, 0, "0", "false")
    coins = None
    if currency == "paid" and not is_blind:
        coins = total_coin
        if coins is None and delta:
            unit = _uint(d.get("rPrice", raw.get("r_price")))
            if unit is None:
                unit = _uint(d.get("price", raw.get("price")))
            if unit is not None:
                coins = unit * delta
        if coins is not None and coins > _JS_MAX:
            coins = None
    room = _id(raw.get("room_id")) or _id(d.get("roomId"))
    group = (source, room, actor, gift, currency, is_blind, combo_id)
    return group, delta, total if explicit else None, coins


@dataclass
class _Chain:
    token: str
    count: int
    hits: int
    coins: int | None
    explicit: bool
    tier: int
    last: float
    server_ms: int


class GiftCombos:
    def __init__(self):
        self._active: OrderedDict[tuple, _Chain] = OrderedDict()
        self._seen: OrderedDict[str, None] = OrderedDict()

    def interrupt(self):
        self._active.clear()

    def clear(self):
        self.interrupt()
        self._seen.clear()

    def seen(self, receipt: str) -> bool:
        return receipt in self._seen

    def accept(self, frame: dict, token: str, now: float) -> dict | None:
        """Return the presentation snapshot, None for an ungrouped gift, or {} for stale input."""
        receipt = _id(frame["data"].get("id"))
        if not receipt:
            return None
        if receipt in self._seen:
            return {}
        self._seen[receipt] = None
        if len(self._seen) > 4096:
            self._seen.popitem(last=False)
        parts = _gift_parts(frame)
        if parts is None:
            return None
        group, delta, explicit, event_coins = parts
        server_ms = _uint(frame.get("serverTime")) or 0
        # The insertion order follows the most recent accepted receipt for each group.
        while self._active and now - next(iter(self._active.values())).last > _WINDOW:
            self._active.popitem(last=False)
        previous = self._active.get(group)
        if previous is None:
            # A first gift may not yet have its platform combo ID. Bridge the two
            # representations only when there is exactly one compatible open chain.
            candidates = [(k, chain) for k, chain in self._active.items()
                          if k[:-1] == group[:-1] and (not server_ms or not chain.server_ms
                              or abs(server_ms - chain.server_ms) <= int(_WINDOW * 1000))]
            if len(candidates) == 1:
                other, chain = candidates[0]
                if not group[-1]:
                    group, previous = other, chain
                elif not other[-1] and delta and explicit == chain.count + delta:
                    previous = self._active.pop(other)
        if previous and previous.server_ms and server_ms:
            elapsed = server_ms - previous.server_ms
            if elapsed < -int(_WINDOW * 1000):
                return None  # A late receipt must not close the newer burst.
            if elapsed > int(_WINDOW * 1000):
                previous = None
        before = previous.count if previous else 0
        if explicit is not None and explicit <= before:
            return {}
        count = explicit if explicit is not None else before + delta
        hits = previous.hits + 1 if previous else 1
        coins = previous.coins if previous else 0
        if coins is None or event_coins is None or not delta or count - before != delta:
            coins = None  # Missing receipts or unit prices cannot establish the full value.
        else:
            coins += event_coins
            if coins > _JS_MAX:
                coins = None
        known = coins if coins is not None else (event_coins or 0)
        tier = 2 if known >= 1_000_000 else 1 if known >= 50_000 else 0
        upgrade = previous is not None and tier > previous.tier
        token = previous.token if previous else token
        verified = explicit is not None or bool(previous and previous.explicit)
        self._active[group] = _Chain(token, count, hits, coins, verified, max(previous.tier if previous else 0, tier),
                                     now, max(server_ms, previous.server_ms if previous else 0))
        self._active.move_to_end(group)
        if len(self._active) > 256:
            self._active.popitem(last=False)
        return {"key": token, "count": str(count), "hits": hits,
                "amount": coins / 1000 if coins is not None else None,
                "explicit": verified, "upgrade": upgrade}
