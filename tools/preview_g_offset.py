"""G 锚 · 整体图标上下位移对比（尖刺伸出圆盘后找视觉平衡，不改主程序）。

用法：python tools/preview_g_offset.py
产出：docs/images/captain_g_offset_compare.png（5 档整体位移对比）
      docs/images/captain_g_offset.png（选定参考版大特写）
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 不强制 offscreen：中文在 offscreen 平台会变方块。

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.ui.badge import CAPTAIN_ANCHOR_COLOR, GUARD_SKINS, draw_guard_disc  # noqa: E402

BG = "#15171C"
CARD = "#20242C"
LABEL = "#E8EDF6"
MUTED = "#8B93A7"
ACCENT = "#8FC0FF"

TILE = 240
EXTRA_TOP = 16
EXTRA_BOTTOM = 78      # 底部留足空间：下移档尖刺会伸得更低
PAD = 16
HEAD = 96
MARGIN = 24
GAP = 18
FOOT = 92

ANCHOR_COLOR = CAPTAIN_ANCHOR_COLOR


def _brush() -> QLinearGradient:
    g = QLinearGradient(0, 0, 0, 100)
    g.setColorAt(0.0, QColor(ANCHOR_COLOR).lighter(120))
    g.setColorAt(0.55, QColor(ANCHOR_COLOR))
    g.setColorAt(1.0, QColor("#C6DAF6"))
    return g


def _ring(cx, cy, ro, ri):
    p = QPainterPath()
    p.addEllipse(QRectF(cx - ro, cy - ro, ro * 2, ro * 2))
    p.addEllipse(QRectF(cx - ri, cy - ri, ri * 2, ri * 2))
    return p


def _bar(x, y, w, h):
    p = QPainterPath()
    p.addRoundedRect(QRectF(x, y, w, h), h * 0.45, h * 0.45)
    return p


def _arm(right: bool, tip, inner):
    def X(v):
        return v if right else 100 - v
    p = QPainterPath()
    p.moveTo(X(50), 74)
    p.cubicTo(X(64), 80, X(77), 74, X(inner[0] + 8), inner[1] + 8)
    p.lineTo(X(tip[0]), tip[1])
    p.lineTo(X(inner[0]), inner[1])
    p.cubicTo(X(67), 69, X(58), 71, X(50), 68)
    p.closeSubpath()
    return p


def draw_anchor(p: QPainter) -> None:
    """固定中伸版几何（尖刺伸出圆盘），整体位移由调用方 translate 控制。"""
    parts = [
        _ring(50, 15, 11.6, 5.8),
        _bar(46.5, 24, 7, 50),
        _bar(50 - 56 / 2, 33, 56, 6.8),
        _arm(True, (90, 42), (73, 58)),
        _arm(False, (90, 42), (73, 58)),
    ]
    spike = QPainterPath()
    spike.moveTo(46.8, 66)
    spike.cubicTo(47.6, 78, 49.0, 90, 50, 112)
    spike.cubicTo(51.0, 90, 52.4, 78, 53.2, 66)
    spike.closeSubpath()
    parts.append(spike)

    p.setPen(Qt.NoPen)
    brush = QBrush(_brush())
    for part in parts:
        p.fillPath(part, brush)


def render_tile(offset_y: float, size: int = TILE, small: bool = False) -> QPixmap:
    top_pad = EXTRA_TOP if not small else 4
    bot_pad = EXTRA_BOTTOM if not small else int(EXTRA_BOTTOM * size / TILE)
    canvas = QPixmap(size, size + top_pad + bot_pad)
    canvas.fill(QColor(BG))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

    skin = GUARD_SKINS[3]
    dpad = PAD if not small else 4
    disc = QRectF(dpad, top_pad + dpad, size - dpad * 2, size - dpad * 2)
    draw_guard_disc(p, disc, size, 3, skin)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(skin["ring"]), 2.4 if not small else 1.2))
    p.drawEllipse(disc)

    scale = disc.width() / 100.0
    p.save()
    p.translate(disc.left(), disc.top())
    p.translate(0, offset_y * scale)   # 整体上下位移（正=下移）
    p.scale(scale, scale)
    draw_anchor(p)
    p.restore()
    p.end()
    return canvas


def main() -> int:
    app = QApplication([])  # noqa: F841
    out_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images"
    )
    os.makedirs(out_dir, exist_ok=True)

    # 负=上移，正=下移；0 为上一版中伸不作位移
    versions = [
        ("上移 -8", "整体上提，尖刺伸出变短", -8),
        ("上移 -4", "轻微上提", -4),
        ("当前 0", "上一版中伸基准", 0),
        ("下移 +6", "轻微下沉", 6),
        ("下移 +12", "整体下移，尖刺伸得更长", 12),
    ]
    tiles = [render_tile(off) for _, _, off in versions]
    tiles[2].save(os.path.join(out_dir, "captain_g_offset.png"), "PNG")

    cw = TILE
    ch = TILE + EXTRA_TOP + EXTRA_BOTTOM
    width = MARGIN * 2 + cw * len(versions) + GAP * (len(versions) - 1)
    height = HEAD + ch + 96 + FOOT
    canvas = QPixmap(width, height)
    canvas.fill(QColor(BG))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

    p.setPen(QColor(LABEL))
    p.setFont(QFont("Microsoft YaHei UI", 19, QFont.Bold))
    p.drawText(QRectF(MARGIN, 14, width - MARGIN * 2, 34),
               int(Qt.AlignLeft | Qt.AlignVCenter), "G · 图标整体上下位移（尖刺伸出后找平衡）")
    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, 52, width - MARGIN * 2, 34),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "尖刺伸出圆盘后视觉重心变了：把整个锚（含尖刺）上下平移，看主体在圆盘里哪个位置最协调。")

    label_y = HEAD + ch + 8
    for i, ((name, desc, _), tile) in enumerate(zip(versions, tiles)):
        x = MARGIN + i * (cw + GAP)
        p.fillRect(QRectF(x - 6, HEAD - 6, cw + 12, ch + 116), QColor(CARD))
        p.drawPixmap(QPointF(x, HEAD), tile)
        p.setPen(QColor(ACCENT if i == 2 else LABEL))
        p.setFont(QFont("Microsoft YaHei UI", 14, QFont.Bold))
        p.drawText(QRectF(x, label_y, cw, 28),
                   int(Qt.AlignHCenter | Qt.AlignVCenter), name)
        p.setPen(QColor(MUTED))
        p.setFont(QFont("Microsoft YaHei UI", 10))
        p.drawText(QRectF(x - 4, label_y + 30, cw + 8, 28),
                   int(Qt.AlignHCenter | Qt.AlignTop), desc)
        small = render_tile(versions[i][2], 52, True)
        p.drawPixmap(QPointF(x + (cw - small.width()) / 2, label_y + 62), small)

    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, height - FOOT + 20, width - MARGIN * 2, 40),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "下方小图是粉丝牌真实尺寸效果。告诉我移到哪一档（或具体数值），我再替换进主程序。")
    p.end()

    out = os.path.join(out_dir, "captain_g_offset_compare.png")
    canvas.save(out, "PNG")
    print("saved:", out, canvas.width(), "x", canvas.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
