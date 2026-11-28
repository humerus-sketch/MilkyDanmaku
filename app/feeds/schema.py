"""外部事件流的字段对照表（schema）。

`external_feed` 里那套「从候选名里挑一个」的猜法只适合没文档的联调开局。
对端一旦给出正式对照表，就该换成这里：**字段路径写死、类型写死、
映射不上就判为无效帧**，而不是猜错之后静默变成空文本。

schema 用一个 JSON 描述，放在 `userdata/feed_schema.json`，程序启动时自动读。
对端改协议时只改这个文件，不用重新打包。

示例（见 docs/feed_schema.example.json）：

    {
      "name": "chelly-v1",
      "unwrap": "data",
      "kind": "type",
      "kind_map": {"danmaku": "danmaku", "gift": "gift"},
      "text": "content",
      "username": "user.name",
      "uid": "user.uid",
      "face": "user.avatar",
      "event_id": "id",
      "timestamp": "ts",
      "time_unit": "ms"
    }

两个约定值得记住：

- `kind_map` 的某个值写成空字符串，表示「这类帧明确不要」，比如连接通知
  `ready` / `status`、心跳、`sc-delete`。这样它们不会挤进「映射失败」的日志，
  也不会被兜底匹配误判成别的事件。
- `translation` 指向对端已经翻好的译文。填了它，译文就直接上屏，本机不再翻译。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..models import (
    KIND_DANMAKU,
    KIND_ENTER,
    KIND_GIFT,
    KIND_GUARD,
    KIND_SUPER_CHAT,
)

VALID_KINDS = (KIND_DANMAKU, KIND_GIFT, KIND_SUPER_CHAT, KIND_GUARD, KIND_ENTER)

# 对照表里 kind_map 的默认值：线上字段值 → 程序内部种类
DEFAULT_KIND_MAP: dict[str, str] = {
    "danmaku": KIND_DANMAKU,
    "chat": KIND_DANMAKU,
    "comment": KIND_DANMAKU,
    "message": KIND_DANMAKU,
    "gift": KIND_GIFT,
    "present": KIND_GIFT,
    "super_chat": KIND_SUPER_CHAT,
    "superchat": KIND_SUPER_CHAT,
    "sc": KIND_SUPER_CHAT,
    "guard": KIND_GUARD,
    "membership": KIND_GUARD,
    "enter": KIND_ENTER,
    "join": KIND_ENTER,
}

# 对照表允许出现的键；写错一个字母就报错，别让它悄悄不生效
_ALLOWED_KEYS = {
    "name",
    "unwrap",
    "kind",
    "kind_map",
    "text",
    "translation",
    "username",
    "uid",
    "face",
    "event_id",
    "timestamp",
    "time_unit",
    "gift_name",
    "gift_count",
    "gift_price",
    "gift_price_unit",
    "sc_price",
    "sc_price_unit",
    "guard_level",
    "guard_count",
    "guard_unit",
    "guard_names",
    "default_kind",
}

# 金额单位 → 换算成「元」的系数。B 站礼物给的是千分之一元，SC 给的是元。
_PRICE_SCALE = {
    "yuan": 1.0,
    "元": 1.0,
    "milli": 0.001,
    "milli_yuan": 0.001,
    "千分之一元": 0.001,
    "cent": 0.01,
    "fen": 0.01,
    "分": 0.01,
}


class SchemaError(ValueError):
    """对照表本身有问题（键写错 / 类型不对 / 路径取不到）。"""


@dataclass
class FeedEvent:
    """按对照表解析出来的一条事件。字段全是「已确认」，没有猜测成分。"""

    kind: str = KIND_DANMAKU
    text: str = ""
    username: str = ""
    uid: int = 0
    face: str = ""
    event_id: str = ""
    timestamp: float = 0.0
    gift_name: str = ""
    gift_count: int = 0
    gift_price: float = 0.0
    sc_price: float = 0.0
    guard_level: int = 0
    guard_unit: str = ""
    translated: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


def walk(node: Any, path: str) -> Any:
    """按 `a.b[0].c` 取值，取不到返回 None（不抛异常）。"""
    if not path:
        return None
    current = node
    for part in str(path).split("."):
        if not part:
            continue
        name = part
        index = -1
        if "[" in part and part.endswith("]"):
            head, _, tail = part.partition("[")
            name = head
            try:
                index = int(tail[:-1])
            except ValueError:
                return None
        if name:
            if not isinstance(current, dict):
                return None
            current = current.get(name)
        if index >= 0:
            if not isinstance(current, (list, tuple)) or index >= len(current):
                return None
            current = current[index]
        if current is None:
            return None
    return current


def _as_text(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, (str, int, float)):
        return str(value).strip()
    return ""


def _as_int(value: Any) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return 0


def _as_float(value: Any) -> float:
    if isinstance(value, bool) or value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


@dataclass
class FeedSchema:
    """一条事件流的字段对照表。"""

    name: str = ""
    unwrap: str = ""
    kind: str = ""
    kind_map: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_KIND_MAP))
    text: str = ""
    translation: str = ""
    username: str = ""
    uid: str = ""
    face: str = ""
    event_id: str = ""
    timestamp: str = ""
    time_unit: str = "s"
    gift_name: str = ""
    gift_count: str = ""
    gift_price: str = ""
    gift_price_unit: str = "milli"
    sc_price: str = ""
    sc_price_unit: str = ""
    guard_level: str = ""
    guard_count: str = ""
    guard_unit: str = ""
    guard_names: dict[str, str] = field(default_factory=dict)
    default_kind: str = KIND_DANMAKU
    source: str = ""  # 从哪个文件读来的，出问题时好定位

    # ------------------------------------------------------------------
    def parse(self, item: Any) -> FeedEvent | None:
        """严格解析：对不上对照表就返回 None，绝不退回猜测。"""
        if not isinstance(item, dict):
            return None
        node = self._root(item)

        kind = self._kind_of(node)
        if kind is None:
            return None  # 明确划掉的类型 / 心跳 / 未知事件：本来就不该上屏

        event = FeedEvent(kind=kind, raw=node)
        event.username = _as_text(walk(node, self.username))
        event.uid = _as_int(walk(node, self.uid))
        event.face = _as_text(walk(node, self.face))
        event.event_id = _as_text(walk(node, self.event_id))
        event.timestamp = self._time_of(node)
        if self.translation:
            # 对端已经翻好了：原样带上来，本机不再翻一遍
            event.translated = _as_text(walk(node, self.translation))

        text = _as_text(walk(node, self.text)) if self.text else ""

        if kind == KIND_GIFT:
            event.gift_name = _as_text(walk(node, self.gift_name)) if self.gift_name else ""
            event.gift_name = event.gift_name or text
            event.gift_count = (_as_int(walk(node, self.gift_count)) if self.gift_count else 0) or 1
            event.gift_price = self._money(walk(node, self.gift_price), self.gift_price_unit)
            text = text or event.gift_name
        elif kind == KIND_SUPER_CHAT:
            event.sc_price = self._money(
                walk(node, self.sc_price), self.sc_price_unit, guess=self._price
            )
        elif kind == KIND_GUARD:
            event.guard_level = _as_int(walk(node, self.guard_level)) or 3
            event.gift_count = _as_int(walk(node, self.guard_count)) if self.guard_count else 0
            event.guard_unit = _as_text(walk(node, self.guard_unit)) if self.guard_unit else ""
            # 等级名（舰长/提督/总督）对端不给，由对照表补
            event.gift_name = self.guard_names.get(str(event.guard_level), "")
            text = event.gift_name or text
        elif kind == KIND_ENTER:
            text = text or "进入直播间"

        if not text:
            return None
        event.text = text
        return event

    # ------------------------------------------------------------------
    def _root(self, item: dict[str, Any]) -> dict[str, Any]:
        if not self.unwrap:
            return item
        inner = walk(item, self.unwrap)
        if isinstance(inner, dict):
            # 信封上的字段（如 type）常常在外层，合并进来让路径都能取到
            merged = dict(item)
            merged.update(inner)
            return merged
        return item

    def _kind_of(self, node: dict[str, Any]) -> str | None:
        if not self.kind:
            return self.default_kind
        word = _as_text(walk(node, self.kind)).lower()
        if not word:
            return None
        if word in self.kind_map:
            mapped = self.kind_map[word]
            return mapped if mapped in VALID_KINDS else None
        # "danmaku.new" / "gift_combo" 这类带后缀的，按包含关系兜一层。
        # 长名字优先：否则 sc-delete 会被 sc 抢走，撤回消息就当成 SC 上屏了。
        for needle in sorted(self.kind_map, key=len, reverse=True):
            if needle and needle in word:
                mapped = self.kind_map[needle]
                return mapped if mapped in VALID_KINDS else None
        return None

    def ignores(self, item: Any) -> bool:
        """这一帧的类型被对照表明确划掉（ready / status / 心跳 / sc-delete）。

        有对照表时，解析不出消息的帧默认记一笔「映射失败」；但这些帧本来
        就不该上屏，算进去只会让失败数永远归不了零。
        """
        if not self.kind or not isinstance(item, dict):
            return False
        word = _as_text(walk(self._root(item), self.kind)).lower()
        return bool(word) and word in self.kind_map and not self.kind_map[word]

    def _time_of(self, node: dict[str, Any]) -> float:
        raw = walk(node, self.timestamp) if self.timestamp else None
        value = _as_float(raw)
        if value <= 0:
            return 0.0
        unit = (self.time_unit or "s").strip().lower()
        if unit in ("ms", "millisecond", "milliseconds"):
            return value / 1000.0
        if unit in ("us", "microsecond", "microseconds"):
            return value / 1_000_000.0
        return value

    @staticmethod
    def _money(raw: Any, unit: str, guess=None) -> float:
        """按对照表声明的单位换算成「元」。没声明就交给 guess（旧行为）。"""
        value = _as_float(raw)
        if value <= 0:
            return 0.0
        scale = _PRICE_SCALE.get((unit or "").strip().lower())
        if scale is not None:
            return value * scale
        return guess(value) if guess is not None else value

    @staticmethod
    def _price(value: float) -> float:
        """SC 价格：有的站给「分」，有的给「元」。"""
        return value / 1000.0 if value > 1000 else value

    # ------------------------------------------------------------------
    @classmethod
    def from_dict(cls, data: Any, source: str = "") -> FeedSchema:
        if not isinstance(data, dict):
            raise SchemaError("对照表必须是一个 JSON 对象")
        unknown = sorted(set(data) - _ALLOWED_KEYS)
        if unknown:
            raise SchemaError(f"对照表里有不认识的键：{', '.join(unknown)}")

        kind_map = dict(DEFAULT_KIND_MAP)
        raw_map = data.get("kind_map")
        if raw_map is not None:
            if not isinstance(raw_map, dict):
                raise SchemaError("kind_map 必须是 {线上值: 内部种类} 的对象")
            for wire, internal in raw_map.items():
                key = str(wire).strip().lower()
                if internal in (None, "", "ignore"):
                    # 明确划掉：连接通知、心跳、撤回这类帧不该上屏
                    kind_map[key] = ""
                    continue
                if internal not in VALID_KINDS:
                    raise SchemaError(
                        f"kind_map 里 {wire!r} 映射到了未知种类 {internal!r}，"
                        f"可选：{', '.join(VALID_KINDS)}，或留空表示不要"
                    )
                kind_map[key] = str(internal).strip()

        unit = str(data.get("time_unit") or "s").strip().lower()
        if unit not in ("s", "ms", "us", "second", "seconds", "millisecond", "milliseconds",
                        "microsecond", "microseconds"):
            raise SchemaError(f"time_unit 只能是 s / ms / us，收到 {unit!r}")

        def price_unit(key: str, default: str) -> str:
            raw = str(data.get(key) or default).strip().lower()
            if raw and raw not in _PRICE_SCALE:
                raise SchemaError(
                    f"{key} 只能是 yuan / milli / fen，收到 {raw!r}（milli 指千分之一元）"
                )
            return raw

        guard_names: dict[str, str] = {}
        raw_names = data.get("guard_names")
        if raw_names is not None:
            if not isinstance(raw_names, dict):
                raise SchemaError("guard_names 必须是 {等级: 名称} 的对象")
            guard_names = {str(k).strip(): str(v).strip() for k, v in raw_names.items()}

        default_kind = str(data.get("default_kind") or KIND_DANMAKU).strip()
        if default_kind not in VALID_KINDS:
            raise SchemaError(f"default_kind 未知：{default_kind!r}")

        def opt(key: str) -> str:
            return str(data.get(key) or "").strip()

        return cls(
            name=opt("name"),
            unwrap=opt("unwrap"),
            kind=opt("kind"),
            kind_map=kind_map,
            text=opt("text"),
            translation=opt("translation"),
            username=opt("username"),
            uid=opt("uid"),
            face=opt("face"),
            event_id=opt("event_id"),
            timestamp=opt("timestamp"),
            time_unit=unit,
            gift_name=opt("gift_name"),
            gift_count=opt("gift_count"),
            gift_price=opt("gift_price"),
            gift_price_unit=price_unit("gift_price_unit", "milli"),
            sc_price=opt("sc_price"),
            sc_price_unit=price_unit("sc_price_unit", ""),
            guard_level=opt("guard_level"),
            guard_count=opt("guard_count"),
            guard_unit=opt("guard_unit"),
            guard_names=guard_names,
            default_kind=default_kind,
            source=source,
        )


def load_schema(path: Path | str) -> FeedSchema | None:
    """读对照表；文件不存在返回 None（继续用宽容解析）。"""
    file = Path(path)
    if not file.is_file():
        return None
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SchemaError(f"{file.name} 不是合法 JSON：{exc}") from exc
    return FeedSchema.from_dict(data, source=str(file))


def dump_schema(schema: FeedSchema) -> dict[str, Any]:
    """导出成 JSON（给文档 / 测试用）。"""
    data: dict[str, Any] = {
        "name": schema.name,
        "unwrap": schema.unwrap,
        "kind": schema.kind,
        "text": schema.text,
        "translation": schema.translation,
        "username": schema.username,
        "uid": schema.uid,
        "face": schema.face,
        "event_id": schema.event_id,
        "timestamp": schema.timestamp,
        "time_unit": schema.time_unit,
        "gift_name": schema.gift_name,
        "gift_count": schema.gift_count,
        "gift_price": schema.gift_price,
        "gift_price_unit": schema.gift_price_unit,
        "sc_price": schema.sc_price,
        "sc_price_unit": schema.sc_price_unit,
        "guard_level": schema.guard_level,
        "guard_count": schema.guard_count,
        "guard_unit": schema.guard_unit,
        "guard_names": schema.guard_names,
        "default_kind": schema.default_kind,
    }
    return {key: value for key, value in data.items() if value}
