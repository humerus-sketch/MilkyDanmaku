"""G 三叉戟锚 · 占满圆盘效果对比（开发探索用，不改主程序）。

用法：python tools/preview_g_fill.py
产出：docs/images/captain_g_fill_compare.png（当前 / 单纯放大 / 重构撑满 三版对比）
      docs/images/captain_g_fill.png（撑满版大特写）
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
TILE = 260
SMALL = 54
MARGIN = 26
GAP = 22
HEAD = 96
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


def _classic_arm(right=True, tip=(90, 42), inner=(73, 58)):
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


def draw_g_current(p: QPainter) -> None:
    """当前 G 的几何（内容约占设计框的 x[10,90] y[4,94]）。"""
    parts = [
        _ring(50, 15, 11, 5.5),
        _bar(46.5, 24, 7, 50),
        _bar(20, 33, 60, 6.8),
        _classic_arm(True, (90, 42), (73, 58)),
        _classic_arm(False, (90, 42), (73, 58)),
    ]
    mid = QPainterPath()
    mid.moveTo(44, 72); mid.lineTo(50, 94); mid.lineTo(56, 72); mid.closeSubpath()
    parts.append(mid)
    p.setPen(Qt.NoPen)
    brush = QBrush(_brush())
    for part in parts:
        p.fillPath(part, brush)


def draw_g_full(p: QPainter) -> None:
    """重构 G：几何本身撑到设计框边缘（x[1,99] y[1.5,98]），闭合锚环更饱满。"""
    parts = [
        _ring(50, 13, 11.5, 5.8),       # 锚环上移加大
        _bar(46, 24, 8, 53),            # 竖杆加粗加长
        _bar(7, 33, 86, 7),             # 横杆大幅加宽
    ]

    def arm(right: bool):
        def X(v):
            return v if right else 100 - v
        ap = QPainterPath()
        ap.moveTo(X(50), 73)
        ap.cubicTo(X(70), 83, X(90), 79, X(96), 67)   # 外缘向外上撑开
        ap.lineTo(X(99), 41)                          # 锚尖尖端
        ap.lineTo(X(82), 55)                          # 倒钩内凹
        ap.lineTo(X(77), 63)
        ap.cubicTo(X(69), 73, X(59), 73, X(50), 69)
        ap.closeSubpath()
        return ap

    parts.append(arm(True))
    parts.append(arm(False))
    mid = QPainterPath()
    mid.moveTo(43, 71); mid.lineTo(50, 98); mid.lineTo(57, 71); mid.closeSubpath()
    parts.append(mid)
    p.setPen(Qt.NoPen)
    brush = QBrush(_brush())
    for part in parts:
        p.fillPath(part, brush)


def render_tile(draw_func, side_ratio: float, size: int = TILE) -> QPixmap:
    canvas = QPixmap(size, size)
    canvas.fill(QColor(BG))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

    skin = GUARD_SKINS[3]
    pad = 10
    disc = QRectF(pad, pad, size - pad * 2, size - pad * 2)
    draw_guard_disc(p, disc, size, 3, skin)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(skin["ring"]), 2.4))
    p.drawEllipse(disc)

    side = disc.width() * side_ratio
    box = QRectF(disc.center().x() - side / 2, disc.center().y() - side / 2, side, side)
    p.save()
    p.translate(box.left(), box.top())
    p.scale(box.width() / 100.0, box.height() / 100.0)
    draw_func(p)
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
        ("当前 G", "原几何 · 占比保守", draw_g_current, 0.84),
        ("单纯放大", "原几何放大到贴边", draw_g_current, 1.00),
        ("重构撑满", "几何撑满 · 微留边", draw_g_full, 0.94),
    ]
    tiles = [render_tile(fn, ratio) for _, _, fn, ratio in versions]
    tiles[2].save(os.path.join(out_dir, "captain_g_fill.png"), "PNG")

    cell_w = TILE
    width = MARGIN * 2 + cell_w * len(versions) + GAP * (len(versions) - 1)
    height = HEAD + TILE + 92 + FOOT
    canvas = QPixmap(width, height)
    canvas.fill(QColor(BG))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

    p.setPen(QColor(LABEL))
    p.setFont(QFont("Microsoft YaHei UI", 19, QFont.Bold))
    p.drawText(QRectF(MARGIN, 14, width - MARGIN * 2, 34),
               int(Qt.AlignLeft | Qt.AlignVCenter), "G 三叉戟锚 · 占满圆盘对比")
    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, 52, width - MARGIN * 2, 34),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "让锚尽量撑满整个圆盘：对比「原样 / 原几何单纯放大 / 重构几何撑满」三种做法。")

    for i, ((name, desc, _, _), tile) in enumerate(zip(versions, tiles)):
        x = MARGIN + i * (cell_w + GAP)
        p.fillRect(QRectF(x - 6, HEAD - 6, cell_w + 12, TILE + 116), QColor(CARD))
        p.drawPixmap(QPointF(x, HEAD), tile)
        p.setPen(QColor(ACCENT if i == 2 else LABEL))
        p.setFont(QFont("Microsoft YaHei UI", 16, QFont.Bold))
        p.drawText(QRectF(x, HEAD + TILE + 8, cell_w, 30),
                   int(Qt.AlignHCenter | Qt.AlignVCenter), name)
        p.setPen(QColor(MUTED))
        p.setFont(QFont("Microsoft YaHei UI", 10))
        p.drawText(QRectF(x - 4, HEAD + TILE + 40, cell_w + 8, 30),
                   int(Qt.AlignHCenter | Qt.AlignTop), desc)
        small = render_tile(versions[i][2], versions[i][3], SMALL)
        p.drawPixmap(QPointF(x + (cell_w - SMALL) / 2, HEAD + TILE + 84), small)

    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, height - FOOT + 20, width - MARGIN * 2, 40),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "下方小图是粉丝牌真实尺寸效果。看中哪版告诉我，我把对应几何替换进主程序。")
    p.end()

    out = os.path.join(out_dir, "captain_g_fill_compare.png")
    canvas.save(out, "PNG")
    print("saved:", out, canvas.width(), "x", canvas.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
