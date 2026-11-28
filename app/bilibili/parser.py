"""B 站直播弹幕协议解析：数据包解压 + 各 CMD 归一化为 DanmakuMessage。"""

from __future__ import annotations

import base64
import json
import struct
import time
import zlib
from typing import Any

from ..i18n import tr
from ..models import (
    KIND_DANMAKU,
    KIND_ENTER,
    KIND_GIFT,
    KIND_GUARD,
    KIND_SUPER_CHAT,
    KIND_SYSTEM,
    DanmakuMessage,
    Emote,
)
from ..utils.logger import get_logger

log = get_logger("bili.parser")

HEADER = struct.Struct(">IHHII")  # 总长度 头长度 协议版本 操作码 序列号
HEADER_LEN = 16

OP_HEARTBEAT = 2
OP_HEARTBEAT_REPLY = 3
OP_MESSAGE = 5
OP_AUTH = 7
OP_AUTH_REPLY = 8

PROTO_PLAIN = 0
PROTO_POPULARITY = 1
PROTO_ZLIB = 2
PROTO_BROTLI = 3

GUARD_NAMES = {1: "总督", 2: "提督", 3: "舰长"}
GUARD_NAMES_JA = {1: "総督", 2: "提督", 3: "艦長"}


def pack_packet(op: int, body: bytes, protover: int = 1) -> bytes:
    return HEADER.pack(HEADER_LEN + len(body), HEADER_LEN, protover, op, 1) + body


def unpack_packets(buffer: bytes) -> list[tuple[int, int, bytes]]:
    """把一段 buffer 拆解为 (op, protover, body) 列表，自动递归解压。"""
    result: list[tuple[int, int, bytes]] = []
    offset = 0
    total = len(buffer)
    while offset + HEADER_LEN <= total:
        packet_len, header_len, protover, op, _seq = HEADER.unpack_from(buffer, offset)
        if packet_len < HEADER_LEN or offset + packet_len > total:
            break
        body = buffer[offset + header_len : offset + packet_len]
        offset += packet_len
        if protover == PROTO_ZLIB:
            try:
                result.extend(unpack_packets(zlib.decompress(body)))
            except zlib.error:
                log.debug("zlib 解压失败")
        elif protover == PROTO_BROTLI:
            try:
                import brotli

                result.extend(unpack_packets(brotli.decompress(body)))
            except Exception:  # noqa: BLE001
                log.debug("brotli 解压失败（可 pip install brotli）")
        else:
            result.append((op, protover, body))
    return result


# ----------------------------------------------------------------------
# CMD 解析
# ----------------------------------------------------------------------
def _dig(data: Any, *path: str | int, default: Any = None) -> Any:
    cur = data
    for key in path:
        try:
            if isinstance(cur, dict):
                cur = cur.get(key)
            elif isinstance(cur, (list, tuple)):
                cur = cur[int(key)]
            else:
                return default
        except (IndexError, KeyError, TypeError, ValueError):
            return default
        if cur is None:
            return default
    return cur if cur is not None else default


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _price_to_yuan(value: Any) -> float:
    try:
        return round(float(value) / 1000.0, 2)
    except (TypeError, ValueError):
        return 0.0


# ----------------------------------------------------------------------
# protobuf：新版礼物报文（SEND_GIFT_V2）只给 `data.pb` 一段 protobuf
# ----------------------------------------------------------------------
def _pb_varint(buf: bytes, index: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if index >= len(buf):
            raise ValueError("varint 越界")
        byte = buf[index]
        index += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, index
        shift += 7
        if shift > 63:
            raise ValueError("varint 过长")


def _pb_fields(buf: bytes) -> dict[int, list[Any]]:
    """只按 wire format 拆字段，不依赖具体 schema：{字段号: [值, ...]}。

    对端字段增删、报文尾部截断都不应该让整条礼物消失，所以这里遇到
    解析不了的位置就停下，把已经读出来的字段照常返回。
    """
    result: dict[int, list[Any]] = {}
    index = 0
    size = len(buf)
    while index < size:
        try:
            key, index = _pb_varint(buf, index)
            field_no, wire = key >> 3, key & 7
            if field_no <= 0:
                break
            if wire == 0:
                value, index = _pb_varint(buf, index)
            elif wire == 1:
                value, index = buf[index:index + 8], index + 8
            elif wire == 2:
                length, index = _pb_varint(buf, index)
                value, index = buf[index:index + length], index + length
            elif wire == 5:
                value, index = buf[index:index + 4], index + 4
            else:
                break
        except (ValueError, IndexError):
            break
        result.setdefault(field_no, []).append(value)
    return result


def _pb_first(fields: dict[int, list[Any]], field_no: int) -> Any:
    values = fields.get(field_no)
    return values[0] if values else None


def _pb_int(fields: dict[int, list[Any]], field_no: int, default: int = 0) -> int:
    value = _pb_first(fields, field_no)
    return value if isinstance(value, int) else default


def _pb_text(fields: dict[int, list[Any]], field_no: int) -> str:
    value = _pb_first(fields, field_no)
    if isinstance(value, (bytes, bytearray)):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return ""
    return ""


def _pb_message(fields: dict[int, list[Any]], field_no: int) -> dict[int, list[Any]]:
    value = _pb_first(fields, field_no)
    if isinstance(value, (bytes, bytearray)):
        try:
            return _pb_fields(bytes(value))
        except ValueError:
            return {}
    return {}


def _localize_badges(
    msg: DanmakuMessage, anchor_uid: int = 0, room_id: int = 0
) -> DanmakuMessage:
    """只保留当前直播间主播的粉丝牌与舰长标识。

    B 站会把戴着其他直播间粉丝牌的用户弹幕也推过来，连粉丝牌里带的
    guard_level（舰长/提督/总督）一起显示，看着像是本房间的舰长。
    这里按牌子归属过滤：外房间的牌子连同它的舰长标识一起清掉；
    没有戴牌子的弹幕，info[7] 里的舰长等级就是本房间的，照常保留。
    """
    if not anchor_uid and not room_id:
        return msg
    foreign_medal = bool(
        msg.medal_target_uid
        and anchor_uid
        and msg.medal_target_uid != anchor_uid
    )
    foreign_room = bool(
        msg.source_room_id
        and room_id
        and msg.source_room_id != room_id
    )
    if foreign_medal or foreign_room:
        msg.medal_name = ""
        msg.medal_level = 0
        msg.medal_color = ""
        # 舰长标识是挂在粉丝牌上的，牌子不属于本主播就不该显示
        msg.guard_level = 0
        msg.medal_target_uid = 0
    return msg


def parse_command(
    data: dict[str, Any], anchor_uid: int = 0, room_id: int = 0
) -> tuple[list[DanmakuMessage], dict[str, Any]]:
    """单条命令 -> 消息列表 + 统计数据。"""
    cmd = str(data.get("cmd", ""))
    base_cmd = cmd.split(":")[0]
    stats: dict[str, Any] = {}
    messages: list[DanmakuMessage] = []

    if base_cmd == "DANMU_MSG":
        msg = _parse_danmaku(data)
        if msg:
            messages.append(msg)
    elif base_cmd.startswith("SEND_GIFT"):
        # 新版协议把礼物改成了 SEND_GIFT_V2，字段结构基本一致；
        # 只认 SEND_GIFT 会让礼物彻底不显示，所以按前缀匹配
        msg = _parse_gift(data)
        if msg:
            messages.append(msg)
    elif base_cmd == "SUPER_CHAT_MESSAGE":
        msg = _parse_super_chat(data)
        if msg:
            messages.append(msg)
    elif base_cmd.startswith(("GUARD_BUY", "USER_TOAST_MSG")):
        msg = _parse_guard(data)
        if msg:
            messages.append(msg)
    elif base_cmd in ("INTERACT_WORD", "INTERACT_WORD_V2"):
        msg = _parse_interact(data)
        if msg:
            messages.append(msg)
    elif base_cmd == "WATCHED_CHANGE":
        stats["watched"] = _dig(data, "data", "num", default=0)
        stats["watched_text"] = _dig(data, "data", "text_small", default="")
    elif base_cmd == "ONLINE_RANK_COUNT":
        stats["online"] = _dig(data, "data", "count", default=0)
    elif base_cmd == "ROOM_REAL_TIME_MESSAGE_UPDATE":
        stats["fans"] = _dig(data, "data", "fans", default=0)
        stats["fans_club"] = _dig(data, "data", "fans_club", default=0)
    elif base_cmd in ("LIVE", "PREPARING", "ROOM_CHANGE"):
        stats["live_status"] = 1 if base_cmd == "LIVE" else 0
    elif base_cmd == "LOG_IN_NOTICE":
        # 服务器在访客连接里明说：「为保护用户隐私，未登录无法查看他人昵称」
        stats["guest"] = True
    elif base_cmd == "NOTICE_MSG":
        text = str(_dig(data, "msg_common", default="") or "")
        if text:
            messages.append(
                DanmakuMessage(kind=KIND_SYSTEM, username="", content=_clean_notice(text))
            )
    if messages and (anchor_uid or room_id):
        messages = [_localize_badges(msg, anchor_uid, room_id) for msg in messages]
    return messages, stats


def _parse_danmaku(data: dict[str, Any]) -> DanmakuMessage | None:
    info = data.get("info")
    if not isinstance(info, list) or len(info) < 3:
        return None

    content = str(info[1]) if len(info) > 1 else ""
    user = info[2] if isinstance(info[2], list) else []
    uid = int(user[0]) if user else 0
    uname = str(user[1]) if len(user) > 1 else ""

    # 新版协议在 info[0][15]["user"] 中携带更完整的用户信息
    user_obj = _dig(info, 0, 15, "user", default={}) or {}
    if not uname:
        uname = str(_dig(user_obj, "base", "name", default=""))
    face = str(_dig(user_obj, "base", "face", default="") or "")

    # 粉丝勋章
    medal_level = 0
    medal_name = ""
    medal_color = ""
    medal_target_uid = 0
    source_room_id = 0
    medal = info[3] if len(info) > 3 and isinstance(info[3], list) else []
    if medal:
        medal_level = int(medal[0] or 0)
        medal_name = str(medal[1] or "")
        medal_color = _int_to_color(medal[4] if len(medal) > 4 else 0)
        # 实测：medal[3]=牌子所属房间号，medal[12]=牌子所属主播 uid；
        # 新协议里同样的 uid 在 info[0][15].user.medal.ruid。
        source_room_id = _as_int(_dig(medal, 3))
        medal_target_uid = _as_int(_dig(user_obj, "medal", "ruid")) or _as_int(
            _dig(user_obj, "medal", "target_id")
        ) or _as_int(_dig(medal, 12))

    user_level = 0
    if len(info) > 4 and isinstance(info[4], list) and info[4]:
        user_level = int(info[4][0] or 0)

    # 大航海等级：1=总督 2=提督 3=舰长。勋章左侧的船锚靠它判断
    # 注意：真实协议里 info[7] 既可能是 int（0 / 3），也可能是 [3, 0, 0, ...] 列表，
    # 只判 list 会让所有舰长都被当成普通观众，牌面退化成普通样式。
    guard_level = 0
    if len(info) > 7:
        raw_guard = info[7]
        if isinstance(raw_guard, list):
            raw_guard = raw_guard[0] if raw_guard else 0
        elif raw_guard is None:
            raw_guard = 0
        try:
            guard_level = int(raw_guard or 0)
        except (TypeError, ValueError):
            guard_level = 0
    if not guard_level:
        try:
            guard_level = int(_dig(user_obj, "base", "guard_level", default=0) or 0)
        except (TypeError, ValueError):
            guard_level = 0
    if guard_level not in (1, 2, 3):
        guard_level = 0

    emotes, content = _parse_emotes(info, content)

    return DanmakuMessage(
        kind=KIND_DANMAKU,
        uid=uid,
        username=uname,
        face=face,
        content=content,
        timestamp=_dig(info, 0, 4, default=0) or time.time(),
        medal_level=medal_level,
        medal_name=medal_name,
        medal_color=medal_color,
        medal_target_uid=medal_target_uid,
        source_room_id=source_room_id,
        user_level=user_level,
        guard_level=guard_level,
        emotes=emotes,
        raw=data,
    )


def _parse_emotes(info: list, content: str) -> tuple[dict[str, Any], str]:
    """解析弹幕表情，返回（占位符 → Emote, 规范化后的正文）。

    两个来源：
    1. `info[0][15].extra.emots`：以正文占位符 `[鬼魂]` 为键的字典，带 url 与原始尺寸。
       老式小表情、表情包、房间专属表情都走这里，**不需要登录、不需要额外接口**。
    2. `info[0][13]`：整条弹幕是一个表情时是对象（带 url / text / width / height），
       没有表情时是字符串 `"{}"`。这类表情的正文往往是不带中括号的纯词（如「生气」），
       这里统一改写成 `[生气]`，渲染层就只需要认 emots 一种形式。
    """
    emotes: dict[str, Any] = {}

    raw_extra = _dig(info, 0, 15, "extra", default="")
    extra: dict[str, Any] = {}
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            parsed = json.loads(raw_extra)
            if isinstance(parsed, dict):
                extra = parsed
        except (ValueError, TypeError):
            extra = {}
    elif isinstance(raw_extra, dict):
        extra = raw_extra

    for key, val in (extra.get("emots") or {}).items():
        if not isinstance(val, dict):
            continue
        url = str(val.get("url") or "")
        if not url or not key:
            continue
        emotes[str(key)] = Emote(
            key=str(key),
            url=url,
            width=int(val.get("width") or 0),
            height=int(val.get("height") or 0),
            unique=str(val.get("emoticon_unique") or ""),
        )

    meta = _dig(info, 0, 13, default=None)
    if isinstance(meta, dict):
        url = str(meta.get("url") or "")
        if url:
            label = str(meta.get("text") or "").strip().strip("[]")
            if not label:
                label = content.strip().strip("[]")
            if label:
                key = f"[{label}]"
                emotes.setdefault(
                    key,
                    Emote(
                        key=key,
                        url=url,
                        width=int(meta.get("width") or 0),
                        height=int(meta.get("height") or 0),
                        unique=str(meta.get("emoticon_unique") or ""),
                    ),
                )
                # 纯词正文（无中括号）统一成占位符形式，渲染层只按 emots 匹配
                if content.strip() and "[" not in content:
                    content = key

    return emotes, content


def _parse_gift(data: dict[str, Any]) -> DanmakuMessage | None:
    d = data.get("data") or {}
    if not d:
        return None
    if d.get("pb"):
        return _parse_gift_v2(d)
    num = int(d.get("num") or 1)
    coin_type = str(d.get("coin_type") or "gold")
    price = _price_to_yuan(d.get("price")) * num if coin_type == "gold" else 0.0
    return DanmakuMessage(
        kind=KIND_GIFT,
        uid=int(d.get("uid") or 0),
        username=str(d.get("uname") or ""),
        face=str(d.get("face") or ""),
        content=str(d.get("giftName") or d.get("gift_name") or tr("gift.default")),
        timestamp=float(d.get("timestamp") or time.time()),
        gift_name=str(d.get("giftName") or tr("gift.default")),
        gift_count=num,
        gift_price=price,
        guard_level=int(d.get("guard_level") or 0),
        medal_level=int(_dig(d, "medal_info", "medal_level", default=0) or 0),
        medal_name=str(_dig(d, "medal_info", "medal_name", default="") or ""),
        medal_target_uid=_as_int(
            _dig(d, "medal_info", "ruid")
            or _dig(d, "medal_info", "target_id")
            or _dig(d, "medal_info", "anchor_uid")
        ),
        source_room_id=_as_int(_dig(d, "medal_info", "room_id") or d.get("room_id")),
        raw=data,
    )


def _parse_gift_v2(d: dict[str, Any]) -> DanmakuMessage | None:
    """解析 protobuf 版礼物报文。

    字段（对照 tiny-bilibili-ws 的 send-gift-v2 定义 + 真实抓包）：
      顶层 1=uid 2=uname 3=face 5=guard_level 8=粉丝牌 10=礼物本体
      粉丝牌 1=主播 uid(target_id) 4=房间号(anchor_roomid) 5=等级 6=名称
      礼物   1=礼物id 2=名称 3=数量 4=礼物类型 5=单价(金瓜子)
             8=货币类型 10=时间戳 18=动作

    guard_level 在顶层字段 5：舰长(3)/提督(2)/总督(1)。之前漏解析，
    导致舰长送礼时粉丝牌被渲染成普通牌（大航海牌要靠 guard_level 触发）。
    """
    try:
        raw = base64.b64decode(str(d.get("pb")))
        top = _pb_fields(raw)
    except Exception as exc:  # noqa: BLE001 - 报文异常时退回旧结构，不要丢消息
        log.debug("SEND_GIFT_V2 protobuf 解析失败：%s", exc)
        d.pop("pb", None)
        return _parse_gift({"data": d})

    if not top:
        return None

    gift = _pb_message(top, 10)
    medal = _pb_message(top, 8)
    name = _pb_text(gift, 2) or tr("gift.default")
    # 数量是礼物子字段 3（4 是 gift_type）。旧版误取了 4，送多个礼物时会只显示 ×1；
    # 保留 4 作兜底，兼容极个别字段位置不同的报文。
    count = max(1, _pb_int(gift, 3, 0) or _pb_int(gift, 4, 1))
    coin_type = _pb_text(gift, 8) or "gold"
    unit_price = _pb_int(gift, 5, 0)
    price = _price_to_yuan(unit_price) * count if coin_type == "gold" else 0.0
    timestamp = _pb_int(gift, 10, 0) or int(time.time())

    # 顶层字段 5 = 送礼者在当前房间的舰长等级（1 总督 / 2 提督 / 3 舰长）。
    # 这是大航海牌（锚图标胶囊）的触发条件，之前漏解析导致舰长送礼显示成普通粉丝牌。
    guard_level = _pb_int(top, 5, 0)
    if guard_level not in (1, 2, 3):
        guard_level = 0

    return DanmakuMessage(
        kind=KIND_GIFT,
        uid=_pb_int(top, 1, 0),
        username=_pb_text(top, 2),
        face=_pb_text(top, 3),
        content=name,
        timestamp=float(timestamp),
        gift_name=name,
        gift_count=count,
        gift_price=price,
        guard_level=guard_level,
        medal_level=max(0, min(60, _pb_int(medal, 5, 0))),
        medal_name=_pb_text(medal, 6),
        # 粉丝牌字段 1=target_id（牌子所属主播 uid），4=anchor_roomid（所属房间）
        medal_target_uid=_pb_int(medal, 1, 0),
        source_room_id=_as_int(d.get("room_id") or _pb_int(medal, 4, 0)),
        raw=d,
    )


def _parse_super_chat(data: dict[str, Any]) -> DanmakuMessage | None:
    d = data.get("data") or {}
    if not d:
        return None
    user = d.get("user_info") or {}
    return DanmakuMessage(
        kind=KIND_SUPER_CHAT,
        uid=int(d.get("uid") or 0),
        username=str(user.get("uname") or ""),
        face=str(user.get("face") or ""),
        content=str(d.get("message") or ""),
        timestamp=float(d.get("start_time") or time.time()),
        sc_price=float(d.get("price") or 0),
        sc_time=int(d.get("time") or 0),
        medal_level=int(user.get("medal_level") or 0),
        medal_name=str(user.get("medal_name") or ""),
        medal_target_uid=_as_int(
            _dig(user, "medal_info", "ruid")
            or _dig(user, "medal_info", "target_id")
            or user.get("medal_ruid")
        ),
        source_room_id=_as_int(_dig(user, "medal_info", "room_id") or d.get("room_id")),
        guard_level=int(user.get("guard_level") or 0),
        raw=data,
    )


def _parse_guard(data: dict[str, Any]) -> DanmakuMessage | None:
    d = data.get("data") or {}
    if not d:
        return None
    guard_level = int(d.get("guard_level") or 0)
    if data.get("cmd", "").startswith("GUARD_BUY"):
        username = str(d.get("username") or d.get("uname") or "")
        uid = int(d.get("uid") or 0)
        face = str(d.get("face") or "")
        num = int(d.get("num") or 1)
        price = _price_to_yuan(d.get("price")) * num
        name = str(d.get("gift_name") or GUARD_NAMES.get(guard_level, tr("guard.default")))
    else:  # USER_TOAST_MSG
        username = str(_dig(d, "sender_uinfo", "uname", default="") or d.get("uname") or "")
        uid = int(d.get("uid") or 0)
        face = str(_dig(d, "sender_uinfo", "base", "face", default="") or "")
        num = int(d.get("num") or 1)
        price = 0.0
        name = str(d.get("role_name") or GUARD_NAMES.get(guard_level, tr("guard.default")))
    return DanmakuMessage(
        kind=KIND_GUARD,
        uid=uid,
        username=username,
        face=face,
        content=name,
        timestamp=time.time(),
        gift_name=name,
        gift_count=num,
        gift_price=price,
        guard_level=guard_level,
        source_room_id=_as_int(d.get("room_id") or d.get("roomid")),
        raw=data,
    )


def _parse_interact(data: dict[str, Any]) -> DanmakuMessage | None:
    d = data.get("data") or {}
    msg_type = int(d.get("msg_type") or 0)
    if msg_type != 1:  # 仅进场
        return None
    uname = str(d.get("uname") or "")
    if not uname:
        return None
    return DanmakuMessage(
        kind=KIND_ENTER,
        uid=int(d.get("uid") or 0),
        username=uname,
        face=str(d.get("face") or ""),
        content=uname,
        timestamp=float(d.get("timestamp") or time.time()),
        medal_level=int(_dig(d, "fans_medal", "medal_level", default=0) or 0),
        medal_target_uid=_as_int(
            _dig(d, "fans_medal", "target_id") or _dig(d, "fans_medal", "ruid")
        ),
        source_room_id=_as_int(d.get("room_id") or d.get("roomid")),
        guard_level=int(d.get("privilege_type") or 0),
        raw=data,
    )


def _clean_notice(text: str) -> str:
    """去掉系统播报里的 <%用户名%> 模板标记。"""
    import re

    text = re.sub(r"<%([^%]*)%>", r"\1", text)
    return " ".join(text.split())


def _int_to_color(value: Any) -> str:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return ""
    if number <= 0:
        return ""
    return f"#{number & 0xFFFFFF:06X}"


def decode_message(body: bytes) -> dict[str, Any] | None:
    try:
        return json.loads(body.decode("utf-8", errors="ignore"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
