"""圆盘渐变：保留 C 的上下分区感，改为上深下浅，并柔化过渡（选型用）。

C 原版是「上亮下暗 + 中线硬切」。本方案把方向反成「上深下浅」，
并把那条硬边按不同宽度柔化，中间经过中蓝，过渡更和谐但仍看得出上下分区。

用法：python tools/preview_disc_c_soft.py
产出：docs/images/disc_c_soft_options.png 及各档大特写 disc_c_soft_<key>.png
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication  # noqa: E402

import app.ui.badge as badge  # noqa: E402
from app.models import KIND_DANMAKU, DanmakuMessage  # noqa: E402

LIGHT = "#33539E"
MID = "#1F3672"
DARK = "#0D1B44"

# (key, 名称, 过渡说明)
SCHEMES = [
    ("hard", "硬切基准", "上深下浅的 C 原版硬边（对比用）"),
    ("slight", "微柔", "窄过渡，仍很接近硬切"),
    ("soft", "和谐", "中等过渡，分区感与柔和兼顾（推荐）"),
    ("smooth", "顺滑", "宽过渡，分区感变弱、更自然"),
    ("full", "完全平滑", "无平台，纯平滑渐变（接近 D）"),
]


def gradient_for(key: str, disc: QRectF, height: float) -> QBrush:
    cx, cy = disc.center().x(), disc.center().y()
    top = QColor(DARK)
    mid = QColor(MID)
    bottom = QColor(LIGHT).lighter(150)
    g = QLinearGradient(QPointF(cx, disc.top()), QPointF(cx, disc.bottom()))
    if key == "hard":
        g.setColorAt(0.000, top)
        g.setColorAt(0.485, top)
        g.setColorAt(0.515, bottom)
        g.setColorAt(1.000, bottom)
    elif key == "slight":
        g.setColorAt(0.00, top)
        g.setColorAt(0.40, top)
        g.setColorAt(0.50, mid)
        g.setColorAt(0.60, bottom)
        g.setColorAt(1.00, bottom)
    elif key == "soft":
        g.setColorAt(0.00, top)
        g.setColorAt(0.32, top)
        g.setColorAt(0.50, mid)
        g.setColorAt(0.68, bottom)
        g.setColorAt(1.00, bottom)
    elif key == "smooth":
        g.setColorAt(0.00, top)
        g.setColorAt(0.22, top)
        g.setColorAt(0.50, mid)
        g.setColorAt(0.78, bottom)
        g.setColorAt(1.00, bottom)
    elif key == "full":
        g.setColorAt(0.0, top)
        g.setColorAt(0.5, mid)
        g.setColorAt(1.0, bottom)
    return QBrush(g)


def render_disc(key: str, size: int = 280) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(QColor("#1B1E24"))
    p = QPainter(pm)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    disc = QRectF(6, 6, size - 12, size - 12)
    p.setPen(Qt.NoPen)
    p.setBrush(gradient_for(key, disc, size))
    p.drawEllipse(disc)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor("#7C9BD0"), max(2.0, size * 0.014)))
    p.drawEllipse(disc.adjusted(1, 1, -1, -1))
    cx, cy = disc.center().x(), disc.center().y()
    icon = QRectF(cx - size * 0.35, cy - size * 0.39, size * 0.70, size * 0.78)
    badge.draw_anchor(p, icon, QColor(badge.CAPTAIN_ANCHOR_COLOR), 3)
    p.end()
    return pm


def _msg() -> DanmakuMessage:
    return DanmakuMessage(
        kind=KIND_DANMAKU, uid=102, username="", content="",
        medal_name="Milu喵", medal_level=33, medal_color="#5C94FC",
        user_level=15, guard_level=3,
    )


def render_pill(key: str, height: int = 64) -> QPixmap:
    original = badge.draw_guard_disc

    def patched(painter, disc, h, guard_level, skin=None):
        painter.setPen(Qt.NoPen)
        painter.setBrush(gradient_for(key, disc, h))
        painter.drawEllipse(disc)

    badge.draw_guard_disc = patched
    try:
        family = QFont().family()
        width = badge.measure_medal(_msg(), family, height)
        pm = QPixmap(int(width + 16), height + 12)
        pm.fill(QColor("#1B1E24"))
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        badge.draw_medal(p, 8, 6, height, _msg(), family)
        p.end()
        return pm
    finally:
        badge.draw_guard_disc = original


def main() -> int:
    app = QApplication([])  # noqa: F841
    out_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images"
    )
    os.makedirs(out_dir, exist_ok=True)

    for key, name, desc in SCHEMES:
        render_disc(key).save(os.path.join(out_dir, f"disc_c_soft_{key}.png"), "PNG")

    cols = 3
    tile_w, tile_h = 340, 470
    margin, top = 30, 112
    rows = (len(SCHEMES) + cols - 1) // cols
    W = margin * 2 + cols * tile_w
    H = top + rows * tile_h + margin
    canvas = QPixmap(W, H)
    canvas.fill(QColor("#23262C"))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

    title = QFont(); title.setPointSize(20); title.setBold(True)
    p.setFont(title); p.setPen(QColor("#FFFFFF"))
    p.drawText(QRectF(margin, 18, W - 2 * margin, 34), "圆盘渐变：上深下浅 · 过渡柔和度分档")
    note = QFont(); note.setPointSize(11)
    p.setFont(note); p.setPen(QColor("#AAB3C0"))
    p.drawText(
        QRectF(margin, 56, W - 2 * margin, 46),
        "保留 C 的上下分区层次，方向反成上深下浅，中间经过中蓝过渡　·　锚与胶囊保持定稿",
    )

    for i, (key, name, desc) in enumerate(SCHEMES):
        col, row = i % cols, i // cols
        ox = margin + col * tile_w
        oy = top + row * tile_h

        p.setPen(Qt.NoPen); p.setBrush(QColor("#2B2F37"))
        p.drawRoundedRect(QRectF(ox + 6, oy + 6, tile_w - 12, tile_h - 12), 12, 12)
        p.setBrush(QColor("#5FC8E8"))
        p.drawRoundedRect(QRectF(ox + 18, oy + 18, tile_w - 36, 5), 3, 3)

        f = QFont(); f.setPointSize(15); f.setBold(True)
        p.setFont(f); p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(ox + 18, oy + 30, tile_w - 36, 26), f"{key} · {name}")

        disc = render_disc(key, 250)
        p.drawPixmap(QPointF(ox + (tile_w - 250) / 2, oy + 66), disc)

        pill = render_pill(key, 64)
        p.drawPixmap(QPointF(ox + (tile_w - pill.width()) / 2, oy + 66 + 250 + 8), pill)

        df = QFont(); df.setPointSize(11)
        p.setFont(df); p.setPen(QColor("#9AA4B2"))
        p.drawText(QRectF(ox + 18, oy + 66 + 250 + 8 + 76, tile_w - 36, 40), desc)

    p.end()
    out = os.path.join(out_dir, "disc_c_soft_options.png")
    canvas.save(out, "PNG")
    print("saved:", out, canvas.width(), "x", canvas.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
