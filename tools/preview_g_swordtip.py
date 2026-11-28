"""G 锚 · 大剑剑尖造型对比（把针状尖刺改成宽厚剑尖，不改主程序）。

用法：python tools/preview_g_swordtip.py
产出：docs/images/captain_g_swordtip_compare.png（现状 + 4 种剑尖对比）
      docs/images/captain_g_swordtip.png（主推版大特写）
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

TILE = 250
EXTRA_BOTTOM = 48
PAD = 16
HEAD = 100
MARGIN = 26
GAP = 20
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


def _tip_path(style: str) -> QPainterPath:
    """设计坐标 0~100（圆盘下沿 = 100），尖端 y=112 即伸出圆外。"""
    t = QPainterPath()
    if style == "needle":  # 现状：细长内凹针状
        t.moveTo(46.8, 62)
        t.cubicTo(47.6, 76, 49.0, 92, 50, 112)
        t.cubicTo(51.0, 92, 52.4, 76, 53.2, 62)
        t.closeSubpath()
    elif style == "straight":  # A 标准剑尖：等宽剑身 + 直线收尖
        t.moveTo(46.5, 60)
        t.lineTo(44, 66)
        t.lineTo(44, 94)
        t.lineTo(50, 112)
        t.lineTo(56, 94)
        t.lineTo(56, 66)
        t.lineTo(53.5, 60)
        t.closeSubpath()
    elif style == "broad":  # B 阔剑尖：更宽更厚 + 短收尖
        t.moveTo(46.5, 60)
        t.lineTo(41, 66)
        t.lineTo(41, 97)
        t.lineTo(50, 111)
        t.lineTo(59, 97)
        t.lineTo(59, 66)
        t.lineTo(53.5, 60)
        t.closeSubpath()
    elif style == "ridge":  # C 带脊剑尖：几何同标准，另叠中脊高光（见 draw_anchor）
        t.moveTo(46.5, 60)
        t.lineTo(44, 66)
        t.lineTo(44, 94)
        t.lineTo(50, 112)
        t.lineTo(56, 94)
        t.lineTo(56, 66)
        t.lineTo(53.5, 60)
        t.closeSubpath()
    elif style == "curved":  # D 弧刃剑尖：刃身微外凸，军刀感
        t.moveTo(46.5, 60)
        t.lineTo(43.5, 66)
        t.cubicTo(43, 80, 44, 92, 46, 99)
        t.lineTo(50, 112)
        t.cubicTo(54, 92, 56, 80, 56.5, 66)
        t.lineTo(53.5, 60)
        t.closeSubpath()
    return t


def draw_anchor(p: QPainter, style: str) -> None:
    parts = [
        _ring(50, 15, 11.6, 5.8),
        _bar(46.5, 24, 7, 50),
        _bar(50 - 56 / 2, 33, 56, 6.8),
        _arm(True, (90, 42), (73, 58)),
        _arm(False, (90, 42), (73, 58)),
    ]
    p.setPen(Qt.NoPen)
    brush = QBrush(_brush())
    for part in parts:
        p.fillPath(part, brush)
    p.fillPath(_tip_path(style), brush)

    # C 带脊：剑身左半压暗、右半提亮，中间 x=50 形成一条中脊，刃面立体
    if style == "ridge":
        left_face = QPainterPath()
        left_face.moveTo(50, 60)
        left_face.lineTo(44, 66)
        left_face.lineTo(44, 94)
        left_face.lineTo(50, 112)
        left_face.closeSubpath()
        dark = QColor(ANCHOR_COLOR).darker(135)
        dark.setAlpha(150)
        p.fillPath(left_face, QBrush(dark))
        ridge = QPainterPath()
        ridge.moveTo(49.3, 65)
        ridge.lineTo(50, 110)
        ridge.lineTo(50.7, 65)
        ridge.closeSubpath()
        hl = QColor(ANCHOR_COLOR).lighter(190)
        hl.setAlpha(230)
        p.fillPath(ridge, QBrush(hl))


def render_tile(style: str, size: int = TILE, small: bool = False) -> QPixmap:
    canvas = QPixmap(size, size + (EXTRA_BOTTOM if not small else int(EXTRA_BOTTOM * size / TILE)))
    canvas.fill(QColor(BG))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

    skin = GUARD_SKINS[3]
    dpad = PAD if not small else 4
    disc = QRectF(dpad, dpad, size - dpad * 2, size - dpad * 2)
    draw_guard_disc(p, disc, size, 3, skin)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(skin["ring"]), 2.4 if not small else 1.2))
    p.drawEllipse(disc)

    p.save()
    p.translate(disc.left(), disc.top())
    p.scale(disc.width() / 100.0, disc.height() / 100.0)
    draw_anchor(p, style)
    p.restore()
    p.end()
    return canvas


def main() -> int:
    app = QApplication([])  # noqa: F841
    out_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images"
    )
    os.makedirs(out_dir, exist_ok=True)

    versions = [
        ("当前针状", "细长内凹 · 现状", "needle"),
        ("A 标准剑尖", "等宽剑身 + 直线收尖", "straight"),
        ("B 阔剑尖", "宽厚剑身 + 短收尖", "broad"),
        ("C 带脊剑尖", "中脊高光 · 立体刃感", "ridge"),
        ("D 弧刃剑尖", "刃身微外凸 · 军刀感", "curved"),
    ]
    tiles = [render_tile(style) for _, _, style in versions]
    tiles[2].save(os.path.join(out_dir, "captain_g_swordtip.png"), "PNG")

    cw = TILE
    ch = TILE + EXTRA_BOTTOM
    width = MARGIN * 2 + cw * len(versions) + GAP * (len(versions) - 1)
    height = HEAD + ch + 96 + FOOT
    canvas = QPixmap(width, height)
    canvas.fill(QColor(BG))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

    p.setPen(QColor(LABEL))
    p.setFont(QFont("Microsoft YaHei UI", 19, QFont.Bold))
    p.drawText(QRectF(MARGIN, 14, width - MARGIN * 2, 34),
               int(Qt.AlignLeft | Qt.AlignVCenter), "G · 大剑剑尖造型对比")
    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, 52, width - MARGIN * 2, 34),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "把细长针状尖刺改成宽厚剑尖：剑身保持宽度、末端短收尖，尖端仍伸出圆盘。")

    label_y = HEAD + ch + 8
    for i, ((name, desc, style), tile) in enumerate(zip(versions, tiles)):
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
        small = render_tile(style, 54, True)
        p.drawPixmap(QPointF(x + (cw - small.width()) / 2, label_y + 62), small)

    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, height - FOOT + 20, width - MARGIN * 2, 40),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "下方小图是粉丝牌真实尺寸效果。告诉我哪一档（或要更宽/更钝/更利），我再替换进主程序。")
    p.end()

    out = os.path.join(out_dir, "captain_g_swordtip_compare.png")
    canvas.save(out, "PNG")
    print("saved:", out, canvas.width(), "x", canvas.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
