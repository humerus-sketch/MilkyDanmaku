"""自检：只显示本房间主播的粉丝牌 / 舰长。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.bilibili.parser import parse_command  # noqa: E402

# 实测报文：ASAKI 房间 6154037，主播 uid 194484313；弹幕发送者戴着该房间粉丝牌
MEDAL = [28, "ASAKI", "Asaki大人", 6154037, 398668, "", 0, 398668, 398668, 6850801, 0, 1, 194484313]


def danmu(medal=MEDAL, guard=0, anchor_uid=194484313, medal_uid=None):
    medal_uid = anchor_uid if medal_uid is None else medal_uid
    user15 = {"user": {"medal": {"ruid": medal_uid, "name": "ASAKI", "level": 28}}}
    info = [
        [0] * 15 + [user15],
        "测试弹幕内容",
        [12345, "测试用户"],
        medal,
        [21],
        None,
        None,
        guard,
    ]
    return {"cmd": "DANMU_MSG", "info": info}


def check(name, got, expected):
    print(("PASS " if got == expected else "FAIL ") + name + f" -> {got!r}")
    return got == expected


def main() -> int:
    ok = True
    anchor, room = 194484313, 6154037

    msgs, _ = parse_command(danmu(), anchor_uid=anchor, room_id=room)
    m = msgs[0]
    ok &= check("本房间粉丝牌保留", (m.medal_name, m.medal_level), ("ASAKI", 28))
    ok &= check("本房间 target_uid", m.medal_target_uid, anchor)

    # 主播换成别人：同一条弹幕的粉丝牌应被抹掉
    msgs, _ = parse_command(danmu(), anchor_uid=999, room_id=456)
    m = msgs[0]
    ok &= check("外房间粉丝牌清空", (m.medal_name, m.medal_level, m.medal_color), ("", 0, ""))

    # 戴着外房间牌子 + 舰长等级：舰长标识也必须一起清掉
    foreign = list(MEDAL)
    foreign[10] = 3  # 实测 medal[10] 是舰长等级
    foreign[12] = 67141  # 别的直播间主播 uid
    msgs, _ = parse_command(danmu(medal=foreign, guard=3, medal_uid=67141), anchor_uid=anchor, room_id=room)
    m = msgs[0]
    ok &= check("外房间舰长标识清空", (m.medal_name, m.guard_level), ("", 0))

    # 没戴牌子但在本房间是舰长：info[7]=3 应保留
    msgs, _ = parse_command(danmu(medal=[], guard=3), anchor_uid=anchor, room_id=room)
    m = msgs[0]
    ok &= check("无牌本房间舰长保留", m.guard_level, 3)

    # 不带房间上下文（老调用方式）：完全保持原样
    msgs, _ = parse_command(danmu(medal=foreign, guard=3))
    m = msgs[0]
    ok &= check("无上下文时原样保留", (m.medal_name, m.guard_level), ("ASAKI", 3))

    # 只有 room_id 对得上、uid 没拿到时也要保留
    msgs, _ = parse_command(danmu(), anchor_uid=0, room_id=room)
    ok &= check("仅房间号匹配时保留", msgs[0].medal_name, "ASAKI")

    print("结果：", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
