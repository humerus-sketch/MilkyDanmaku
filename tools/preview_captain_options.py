"""舰长锚 · 5 方案选型预览（开发探索用，不改主程序）。

用法：python tools/preview_captain_options.py
产出：docs/images/captain_anchor_options.png（5 方案对比总图）
      docs/images/captain_anchor_option_{A..E}.png（单方案大特写）

每个方案都在舰长圆盘上绘制，圆盘直接调用主程序的 draw_guard_disc，
锚的几何在 0-100 设计坐标里定义后整体缩放到画布。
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

TILE = 240       # 每方案圆盘特写边长
PAD = 12         # 圆盘在格子里的内边距
SMALL = 52       # 真实尺寸模拟的小圆盘
MARGIN = 24
GAP = 18
HEAD = 96
FOOT = 92

SCHEMES = [
    ("A", "经典海军锚", "横杆上移 · 锐角锚爪外张"),
    ("B", "线描轻锚", "纯描边 · 纤细流畅"),
    ("C", "倒钩军锚", "宽大倒钩锚尖 · 粗壮有力"),
    ("D", "大环锚", "超大锚环 · 简洁把手"),
    ("E", "现代几何锚", "实心几何 · 犀利紧凑"),
]

ANCHOR_COLOR = CAPTAIN_ANCHOR_COLOR  # #E9F1FF 冷白


def _brush(size: float) -> QLinearGradient:
    """锚身冷白渐变：顶近纯白 → 本色 → 底淡蓝，聚焦形状但保留立体。"""
    g = QLinearGradient(0, 0, 0, size)
    g.setColorAt(0.0, QColor(ANCHOR_COLOR).lighter(120))
    g.setColorAt(0.55, QColor(ANCHOR_COLOR))
    g.setColorAt(1.0, QColor("#C6DAF6"))
    return g


def _ring(cx: float, cy: float, ro: float, ri: float) -> QPainterPath:
    """圆环：外圆 + 内圆，OddEven 填充挖空中心。"""
    path = QPainterPath()
    path.addEllipse(QRectF(cx - ro, cy - ro, ro * 2, ro * 2))
    path.addEllipse(QRectF(cx - ri, cy - ri, ri * 2, ri * 2))
    return path


def _rounded_bar(x: float, y: float, w: float, h: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), h * 0.45, h * 0.45)
    return path


def _arm(right: bool, tip_x: float, tip_y: float, inner_x: float, inner_y: float,
         ctrl_out1: tuple[float, float], ctrl_out2: tuple[float, float],
         ctrl_in1: tuple[float, float], ctrl_in2: tuple[float, float]) -> QPainterPath:
    """一条锚臂（含末端三角锚尖）。给右臂坐标，left 时按 x=50 镜像。"""
    def X(v: float) -> float:
        return 100 - v if not right else v

    path = QPainterPath()
    path.moveTo(X(50), 74)
    path.cubicTo(X(ctrl_out1[0]), ctrl_out1[1], X(ctrl_out2[0]), ctrl_out2[1], X(inner_x + 8), inner_y + 8)
    path.lineTo(X(tip_x), tip_y)          # 锚尖尖端
    path.lineTo(X(inner_x), inner_y)      # 锚尖内底
    path.cubicTo(X(ctrl_in1[0]), ctrl_in1[1], X(ctrl_in2[0]), ctrl_in2[1], X(50), 68)
    path.closeSubpath()
    return path


def draw_scheme(p: QPainter, scheme: str) -> None:
    """在 100×100 设计坐标里画锚。调用方已 translate+scale。"""
    brush = QBrush(_brush(100))
    p.setBrush(Qt.NoBrush)

    if scheme == "B":
        # ---- 线描轻锚：纯描边 ----
        col = QColor(ANCHOR_COLOR).lighter(110)
        p.setPen(QPen(col, 3.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(41, 8, 18, 18))                 # 环
        p.drawLine(QPointF(50, 26), QPointF(50, 78))          # 竖杆
        p.drawLine(QPointF(24, 36), QPointF(76, 36))          # 横杆（靠上）
        for sgn in (1, -1):
            arm = QPainterPath()
            arm.moveTo(50, 78)
            arm.cubicTo(50 + sgn * 22, 82, 50 + sgn * 36, 72, 50 + sgn * 40, 60)
            arm.lineTo(50 + sgn * 44, 46)                     # 尖端
            p.drawPath(arm)
            inner = QPainterPath()
            inner.moveTo(50 + sgn * 44, 46)
            inner.lineTo(50 + sgn * 34, 58)
            p.drawPath(inner)
        return

    # ---- 实心系的通用部件 ----
    if scheme == "A":       # 经典海军锚
        ring = _ring(50, 15, 11, 5.6)
        shank = _rounded_bar(46.6, 24, 6.8, 55)
        stock = _rounded_bar(19, 33, 62, 6.6)
        arms = [
            _arm(True, 88, 43, 72, 59, (64, 80), (77, 74), (67, 69), (58, 71)),
            _arm(False, 88, 43, 72, 59, (64, 80), (77, 74), (67, 69), (58, 71)),
        ]
    elif scheme == "C":     # 倒钩军锚
        ring = _ring(50, 15, 11, 5.2)
        shank = _rounded_bar(46, 24, 8, 55)
        stock = _rounded_bar(17, 34, 66, 7)
        arms = [
            _arm(True, 92, 39, 74, 56, (66, 81), (80, 77), (68, 70), (58, 72)),
            _arm(False, 92, 39, 74, 56, (66, 81), (80, 77), (68, 70), (58, 72)),
        ]
    elif scheme == "D":     # 大环锚
        ring = _ring(50, 17, 15, 7.5)
        shank = _rounded_bar(46.8, 31, 6.4, 46)
        stock = _rounded_bar(24, 40, 52, 6)
        arms = [
            _arm(True, 90, 50, 74, 64, (64, 80), (78, 76), (67, 71), (58, 73)),
            _arm(False, 90, 50, 74, 64, (64, 80), (78, 76), (67, 71), (58, 73)),
        ]
    else:                   # E 现代几何锚
        ring = _ring(50, 15, 9.5, 4.8)
        shank = _rounded_bar(46, 23, 8, 55)
        stock = _rounded_bar(22, 32, 56, 7)
        arms = [
            _arm(True, 90, 45, 73, 59, (65, 80), (79, 75), (68, 69), (58, 71)),
            _arm(False, 90, 45, 73, 59, (65, 80), (79, 75), (68, 69), (58, 71)),
        ]

    p.setPen(Qt.NoPen)
    for part in [ring, shank, stock, *arms]:
        p.fillPath(part, brush)


def render_tile(scheme: str, size: int = TILE) -> QPixmap:
    """舰长圆盘 + 该方案锚的大特写。"""
    canvas = QPixmap(size, size)
    canvas.fill(QColor(BG))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

    skin = GUARD_SKINS[3]
    disc = QRectF(PAD, PAD, size - PAD * 2, size - PAD * 2)
    draw_guard_disc(p, disc, size, 3, skin)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(skin["ring"]), 2.4))
    p.drawEllipse(disc)

    # 锚：在圆盘内留白后按 100×100 设计坐标缩放
    box = QRectF(disc.left() + size * 0.10, disc.top() + size * 0.06,
                 disc.width() * 0.80, disc.height() * 0.88)
    p.save()
    p.translate(box.left(), box.top())
    p.scale(box.width() / 100.0, box.height() / 100.0)
    draw_scheme(p, scheme)
    p.restore()
    p.end()
    return canvas


def render_small(scheme: str, size: int = SMALL) -> QPixmap:
    """模拟粉丝牌真实尺寸下的样子。"""
    return render_tile(scheme, size)


def main() -> int:
    app = QApplication([])  # noqa: F841
    out_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images"
    )
    os.makedirs(out_dir, exist_ok=True)

    tiles = {k: render_tile(k) for k, _, _ in SCHEMES}
    for key, _, _ in SCHEMES:
        tiles[key].save(os.path.join(out_dir, f"captain_anchor_option_{key}.png"), "PNG")

    cell_w = TILE
    width = MARGIN * 2 + cell_w * len(SCHEMES) + GAP * (len(SCHEMES) - 1)
    height = HEAD + TILE + 92 + FOOT
    canvas = QPixmap(width, height)
    canvas.fill(QColor(BG))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)

    p.setPen(QColor(LABEL))
    p.setFont(QFont("Microsoft YaHei UI", 19, QFont.Bold))
    p.drawText(QRectF(MARGIN, 14, width - MARGIN * 2, 34),
               int(Qt.AlignLeft | Qt.AlignVCenter), "舰长锚 · 5 个改版方案")
    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, 52, width - MARGIN * 2, 34),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "当前锚横杆居中像十字架、底部平缓 U 弧像坟头；以下方案把横杆上移、锚爪改成外张锐角，更像真正船锚。")

    for i, (key, name, desc) in enumerate(SCHEMES):
        x = MARGIN + i * (cell_w + GAP)
        p.fillRect(QRectF(x - 6, HEAD - 6, cell_w + 12, TILE + 116), QColor(CARD))
        p.drawPixmap(QPointF(x, HEAD), tiles[key])

        p.setPen(QColor(ACCENT))
        p.setFont(QFont("Microsoft YaHei UI", 16, QFont.Bold))
        p.drawText(QRectF(x, HEAD + TILE + 8, cell_w, 30),
                   int(Qt.AlignHCenter | Qt.AlignVCenter), f"{key} · {name}")
        p.setPen(QColor(MUTED))
        p.setFont(QFont("Microsoft YaHei UI", 10))
        p.drawText(QRectF(x - 4, HEAD + TILE + 40, cell_w + 8, 46),
                   int(Qt.AlignHCenter | Qt.AlignTop), desc)

        # 真实尺寸小圆盘
        small = render_small(key)
        p.drawPixmap(QPointF(x + (cell_w - SMALL) / 2, HEAD + TILE + 88), small)

    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, height - FOOT + 20, width - MARGIN * 2, 40),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "下方小图是粉丝牌真实尺寸效果。告诉我方案字母（A–E）即可定稿，我再替换主程序里的舰长锚。")
    p.end()

    out = os.path.join(out_dir, "captain_anchor_options.png")
    canvas.save(out, "PNG")
    print("saved:", out, canvas.width(), "x", canvas.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
