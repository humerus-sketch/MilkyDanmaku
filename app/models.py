"""数据模型：弹幕消息统一结构。"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any


# 消息类型
KIND_DANMAKU = "danmaku"
KIND_GIFT = "gift"
KIND_SUPER_CHAT = "super_chat"
KIND_GUARD = "guard"
KIND_ENTER = "enter"
KIND_SYSTEM = "system"


@dataclass
class Emote:
    """弹幕里的表情：正文占位符 → 图片地址与原始尺寸。

    B 站把表情写在正文里当普通文字（`[鬼魂]` / `[比心]`），真实图片地址在
    `info[0][15].extra.emots` 里以同一个占位符为键。渲染时按 key 替换成图。
    """

    key: str = ""      # 正文里的占位符，如 "[鬼魂]"
    url: str = ""
    width: int = 0
    height: int = 0
    unique: str = ""   # emoticon_unique，如 emoji_283 / room_xxx / official_332

    def is_big(self) -> bool:
        """大表情（表情包 / 房间专属 / 收藏集）尺寸远大于 20px 的小表情。"""
        return max(self.width, self.height) > 40


@dataclass(frozen=True)
class DmjPageEvent:
    """未转换成旧界面消息的 DMJ 业务帧。"""

    frame: dict[str, Any]


@dataclass(frozen=True)
class SuperChatDeletion:
    instance_id: str
    sc_ids: tuple[str, ...]
    frame: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)


@dataclass
class DanmakuMessage:
    """一条待展示的弹幕（普通弹幕 / 礼物 / SC / 上舰 / 进场 / 系统提示）。"""

    kind: str = KIND_DANMAKU
    uid: int = 0
    username: str = ""
    face: str = ""
    content: str = ""
    timestamp: float = field(default_factory=time.time)

    # 勋章： (等级, 名称, 主播名, 颜色)
    medal_level: int = 0
    medal_name: str = ""
    medal_color: str = ""
    # 粉丝牌归属的主播 uid / 房间号。B 站会把别的直播间戴牌用户的弹幕
    # 一起推过来，靠这两个字段才能把外房间的牌子和舰长标识过滤掉。
    medal_target_uid: int = 0
    source_room_id: int = 0
    user_level: int = 0

    # 礼物
    gift_name: str = ""
    gift_count: int = 0
    gift_price: float = 0.0  # 单位：元

    # SC
    sc_price: float = 0.0
    sc_time: int = 0

    # 舰长等级 1=总督 2=提督 3=舰长
    guard_level: int = 0

    # 弹幕表情：正文占位符 → 图片（普通小表情 / 房间专属 / 表情包）
    emotes: dict[str, Emote] = field(default_factory=dict)

    # 附加样式覆盖（如 SC 使用自己的背景色）
    accent: str = ""

    msg_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    translated: str = ""
    translate_state: int = 0  # 0 未翻译 1 翻译中 2 已完成 3 失败
    # 译文语言。译文按语言分窗口显示：中文译文给推流窗（观众端看），
    # 日文译文给本地主窗（主播端看）。空表示还没确定方向。
    trans_lang: str = ""

    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    translations: dict[str, str] = field(default_factory=dict)
    emoji_img_url: str = ""
    instance_id: str = ""
    sc_id: str = ""
    sequence: int = 0
    sc_deadline: float | None = None  # 本机单调时钟上的 SC 到期时刻
    gift_icon_url: str = ""

    # ------------------------------------------------------------------
    def display_name(self) -> str:
        """只用作用户名文本；粉丝勋章由 badge 模块单独绘制。"""
        return self.username or "匿名"

    def has_medal(self) -> bool:
        return bool(self.medal_name and self.medal_level > 0)

    def has_emotes(self) -> bool:
        return bool(self.emotes or self.emoji_img_url)

    def time_text(self) -> str:
        return time.strftime("%H:%M:%S", time.localtime(self.timestamp))

    def is_special(self) -> bool:
        return self.kind in (KIND_GIFT, KIND_SUPER_CHAT, KIND_GUARD)

@dataclass(frozen=True)
class ChatBackfill:
    instance_id: str
    messages: tuple[DanmakuMessage, ...]
    truncated: bool = False
    request_revision: int = 0
