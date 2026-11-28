"""离屏渲染粉丝勋章 / 用户等级 / 舰长锚的对照图（开发自检用）。

用法：python tools/preview_badges.py
产出：docs/images/badge_preview.png
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 不强制 offscreen：无头平台上字体库为空，中文会全部渲染成方块。
# 这里只创建 QPixmap 不显示窗口，用系统默认平台即可拿到真实字体。

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.models import KIND_DANMAKU, DanmakuMessage  # noqa: E402
from app.ui.renderer import render_item  # noqa: E402

FIXED = "#5C94FC"


def build_messages() -> list[DanmakuMessage]:
    return [
        DanmakuMessage(
            kind=KIND_DANMAKU, uid=102, username="彩莫1234", content="舰长牌：圆锚 + 深蓝胶囊",
            medal_name="Milu喵", medal_level=33, medal_color=FIXED, user_level=15,
            guard_level=3,
        ),
        DanmakuMessage(
            kind=KIND_DANMAKU, uid=104, username="提督样本", content="提督牌",
            medal_name="Milu喵", medal_level=40, medal_color=FIXED, user_level=32,
            guard_level=2,
        ),
        DanmakuMessage(
            kind=KIND_DANMAKU, uid=106, username="总督样本", content="总督牌",
            medal_name="Milu喵", medal_level=50, medal_color=FIXED, user_level=45,
            guard_level=1,
        ),
        DanmakuMessage(
            kind=KIND_DANMAKU, uid=101, username="KSilver", content="普通牌（固定色）",
            medal_name="Milu喵", medal_level=31, medal_color=FIXED, user_level=14,
        ),
        DanmakuMessage(
            kind=KIND_DANMAKU, uid=103, username="茫茫的莽莽", content="另一个观众，牌色不变",
            medal_name="Milu喵", medal_level=17, user_level=6,
        ),
        DanmakuMessage(
            kind=KIND_DANMAKU, uid=105, username="没有牌子的观众", content="没有勋章时的样子",
            user_level=3,
        ),
    ]


def main() -> int:
    app = QApplication([])  # noqa: F841
    cfg = AppConfig()
    cfg.appearance.show_avatar = False
    cfg.appearance.show_time = False

    max_width = 860
    rendered = [render_item(msg, cfg, max_width) for msg in build_messages()]
    rendered = [item for item in rendered if item is not None]

    gap = 14
    height = 40 + sum(item.height + gap for item in rendered)
    canvas = QPixmap(max_width + 40, int(height))
    canvas.fill(QColor("#23262C"))

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    y = 20.0
    for item in rendered:
        painter.drawPixmap(QPointF(20, y), item.pixmap)
        y += item.height + gap
    painter.end()

    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "badge_preview.png")
    canvas.save(out, "PNG")
    print("saved:", out, canvas.width(), "x", canvas.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
