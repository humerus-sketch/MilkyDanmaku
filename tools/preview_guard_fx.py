"""把三档大航海牌的图标与分级特效按时间切片拼成一张对照图（开发自检用）。

用法：python tools/preview_guard_fx.py
产出：docs/images/guard_fx_frames.png
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 不强制 offscreen：无头平台上字体库为空，中文会全部渲染成方块。

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.models import KIND_DANMAKU, DanmakuMessage  # noqa: E402
from app.ui.badge import draw_guard_fx  # noqa: E402
from app.ui.renderer import render_item  # noqa: E402

FIXED = "#5C94FC"
SCALE = 2.6
PAD = 6.0
BG = "#1B1D22"
CARD = "#23262C"

# 等级、档位名、价格、特效特性（价格来源：B 站大航海官方 1:10:100 档位）
LEVELS = [
    (3, "舰长", "¥198 / 月", "单锚 · 1 道冷白流光 · 单光环", 0.70),
    (2, "提督", "¥1,998 / 月", "八芒宝石星 + 白锚 · 2 道银紫流光 · 10 拖尾星点", 1.05),
    (1, "总督", "¥19,998 / 月", "皇冠 · 3 道鎏金流光 · 18 星点 + 双环 + 细金芒", 1.45),
]
PHASES = [0.0, 0.65, 1.35, 2.10]


def sample(level: int) -> DanmakuMessage:
    return DanmakuMessage(
        kind=KIND_DANMAKU,
        uid=100 + level,
        username="Milu喵",
        content="大航海牌特效对照",
        medal_name="Milu喵",
        medal_level=33,
        medal_color=FIXED,
        user_level=15,
        guard_level=level,
    )


def render_frame(item, phase: float, age: float = 99.0) -> QPixmap:
    """按给定动画时刻画一张放大后的胶囊特写。"""
    rect = item.fx_rect
    src = rect.adjusted(-PAD, -PAD, PAD, PAD)
    w = int(round(src.width() * SCALE))
    h = int(round(src.height() * SCALE))
    canvas = QPixmap(max(1, w), max(1, h))
    canvas.fill(QColor(CARD))

    painter = QPainter(canvas)
    painter.setRenderHints(
        QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing
    )
    painter.drawPixmap(QRectF(0, 0, w, h), item.pixmap, src)
    # 换到「弹幕局部坐标 × SCALE」，让特效线条保持锐利
    painter.translate(-src.left() * SCALE, -src.top() * SCALE)
    painter.scale(SCALE, SCALE)
    draw_guard_fx(painter, rect, item.msg.guard_level, phase, age)
    painter.end()
    return canvas


def main() -> int:
    app = QApplication([])  # noqa: F841
    cfg = AppConfig()
    cfg.appearance.show_avatar = False
    cfg.appearance.show_time = False
    cfg.appearance.show_user_level = False

    rows: list[tuple[str, str, str, list[tuple[float, QPixmap]]]] = []
    for level, _title, _price, _trait, _enter in LEVELS:
        item = render_item(sample(level), cfg, 620)
        if item is None or item.fx_rect is None:
            print(f"render failed: level {level} item / fx_rect is None")
            return 1
        frames: list[tuple[float, QPixmap]] = []
        for index, phase in enumerate(PHASES):
            # 第一帧带入场点亮（各档时长不同，0.18s 都还在点亮窗口内）
            age = 0.18 if index == 0 else 99.0
            frames.append((phase, render_frame(item, phase, age)))
        rows.append((_title, _price, _trait, frames))

    fw = rows[0][3][0][1].width()
    fh = rows[0][3][0][1].height()
    label_w = 400
    gap = 12
    label_h = 22
    head_h = 46
    row_head = 36
    cols = len(PHASES)
    width = label_w + cols * fw + (cols + 2) * gap
    height = head_h + len(rows) * (row_head + fh + label_h + gap) + gap

    canvas = QPixmap(width, height)
    canvas.fill(QColor(BG))
    painter = QPainter(canvas)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

    painter.setPen(QColor("#E6EAF2"))
    painter.setFont(QFont("Microsoft YaHei UI", 15, QFont.Bold))
    painter.drawText(
        QRectF(gap, 10, width - gap * 2, 28),
        int(Qt.AlignLeft | Qt.AlignVCenter),
        "大航海三档图标与分级特效 · 一个扫光周期内的时间切片",
    )

    for row_index, (title, price, trait, frames) in enumerate(rows):
        row_y = head_h + row_index * (row_head + fh + label_h + gap)

        painter.setPen(QColor("#F3F6FA"))
        painter.setFont(QFont("Microsoft YaHei UI", 14, QFont.Bold))
        painter.drawText(
            QRectF(gap, row_y, label_w - gap, 22),
            int(Qt.AlignLeft | Qt.AlignVCenter),
            f"{title}    {price}",
        )
        painter.setPen(QColor("#8B93A7"))
        painter.setFont(QFont("Microsoft YaHei UI", 10))
        painter.drawText(
            QRectF(gap, row_y + 22, label_w - gap, row_head - 22),
            int(Qt.AlignLeft | Qt.AlignVCenter),
            trait,
        )

        for col_index, (phase, pixmap) in enumerate(frames):
            x = label_w + col_index * (fw + gap)
            y = row_y + row_head
            painter.drawPixmap(QPointF(x, y), pixmap)
            painter.setPen(QColor("#8B93A7"))
            painter.setFont(QFont("Microsoft YaHei UI", 9))
            caption = f"t = {phase:0.2f}s" + ("（入场点亮）" if col_index == 0 else "")
            painter.drawText(
                QRectF(x, y + fh + 3, fw, label_h),
                int(Qt.AlignLeft | Qt.AlignVCenter),
                caption,
            )
    painter.end()

    out_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images"
    )
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "guard_fx_frames.png")
    canvas.save(out, "PNG")
    print("saved:", out, canvas.width(), "x", canvas.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
