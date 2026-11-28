"""自检：新版礼物 protobuf 的舰长等级解析 + 本房间牌子过滤。

用真实抓包确认过的字段布局手工构造 pb：
  顶层 1=uid 2=uname 3=face 5=guard_level 8=粉丝牌 10=礼物
  粉丝牌 1=主播uid 4=房间号 5=等级 6=名称
  礼物 2=名称 3=数量 5=单价 8=货币 10=时间戳
"""
from __future__ import annotations

import sys
import base64
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.bilibili.parser import parse_command  # noqa: E402


def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def field(num: int, value: int | bytes | str) -> bytes:
    if isinstance(value, int):
        return varint((num << 3) | 0) + varint(value)
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return varint((num << 3) | 2) + varint(len(raw)) + raw


def gift_pb(guard: int, medal_uid: int, medal_room: int, num: int = 1) -> str:
    medal = (
        field(1, medal_uid) + field(4, medal_room) +
        field(5, 21) + field(6, "ASAKI")
    )
    gift = (
        field(2, "粉丝团灯牌") + field(3, num) + field(5, 100) +
        field(8, "gold") + field(10, 1795083431)
    )
    top = (
        field(1, 123456) + field(2, "测试舰长") + field(3, "http://face") +
        (field(5, guard) if guard else b"") +
        field(8, medal) + field(10, gift)
    )
    return base64.b64encode(top).decode("ascii")


def parse(guard, medal_uid=194484313, medal_room=6154037, num=1, anchor=194484313, room=6154037):
    data = {"cmd": "SEND_GIFT_V2", "data": {"pb": gift_pb(guard, medal_uid, medal_room, num)}}
    msgs, _ = parse_command(data, anchor_uid=anchor, room_id=room)
    return msgs[0] if msgs else None


def main() -> bool:
    ok = True

    # 本房间舰长送礼 -> guard_level 必须是 3，牌子保留
    m = parse(3)
    if not m or m.guard_level != 3 or not m.medal_name:
        print(f"FAIL 本房间舰长: guard={getattr(m,'guard_level',None)} medal={getattr(m,'medal_name',None)}")
        ok = False
    else:
        print(f"OK   本房间舰长送礼: guard_level={m.guard_level} medal={m.medal_name}:{m.medal_level}")

    # 本房间普通用户送礼 -> guard_level=0，牌子保留（普通牌）
    m = parse(0)
    if not m or m.guard_level != 0 or not m.medal_name:
        print(f"FAIL 本房间普通: guard={getattr(m,'guard_level',None)} medal={getattr(m,'medal_name',None)}")
        ok = False
    else:
        print(f"OK   本房间普通送礼: guard_level={m.guard_level} medal={m.medal_name}:{m.medal_level}")

    # 外房间舰长戴外房间牌子送礼 -> 牌子+舰长标识都要被清掉
    m = parse(3, medal_uid=67141, medal_room=999999)
    if not m or m.guard_level != 0 or m.medal_name:
        print(f"FAIL 外房间舰长: guard={getattr(m,'guard_level',None)} medal={getattr(m,'medal_name',None)!r}")
        ok = False
    else:
        print("OK   外房间牌子被过滤: 牌子与舰长标识都已清除")

    # 数量字段 3 生效
    m = parse(0, num=10)
    if not m or m.gift_count != 10:
        print(f"FAIL 数量: {getattr(m,'gift_count',None)}")
        ok = False
    else:
        print(f"OK   礼物数量字段: {m.gift_count} 个")

    print("ALL_OK" if ok else "HAS_FAIL")
    return ok


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
