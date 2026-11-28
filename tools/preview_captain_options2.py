"""舰长锚 · 5 个新方案选型预览（第二批 F–J，开发探索用，不改主程序）。

用法：python tools/preview_captain_options2.py
产出：docs/images/captain_anchor_options2.png（对比总图）
      docs/images/captain_anchor_option_{F..G}.png（单方案大特写）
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
PAD = 12
SMALL = 52
MARGIN = 24
GAP = 18
HEAD = 96
FOOT = 92

SCHEMES = [
    ("F", "链环锚", "顶部链条 · 航海感"),
    ("G", "三叉戟锚", "三尖并发 · 霸气"),
    ("H", "抓钩锚", "钩爪内卷 · 锋利"),
    ("I", "徽章锚", "圆环徽章 · 缎带"),
    ("J", "极简V锚", "极简几何 · 干净"),
]

ANCHOR_COLOR = CAPTAIN_ANCHOR_COLOR


def _brush() -> QLinearGradient:
    g = QLinearGradient(0, 0, 0, 100)
    g.setColorAt(0.0, QColor(ANCHOR_COLOR).lighter(120))
    g.setColorAt(0.55, QColor(ANCHOR_COLOR))
    g.setColorAt(1.0, QColor("#C6DAF6"))
    return g


def _ring(cx, cy, ro, ri):
    path = QPainterPath()
    path.addEllipse(QRectF(cx - ro, cy - ro, ro * 2, ro * 2))
    path.addEllipse(QRectF(cx - ri, cy - ri, ri * 2, ri * 2))
    return path


def _ellipse_ring(cx, cy, rx, ry, irx, iry):
    path = QPainterPath()
    path.addEllipse(QRectF(cx - rx, cy - ry, rx * 2, ry * 2))
    path.addEllipse(QRectF(cx - irx, cy - iry, irx * 2, iry * 2))
    return path


def _bar(x, y, w, h):
    path = QPainterPath()
    path.addRoundedRect(QRectF(x, y, w, h), h * 0.45, h * 0.45)
    return path


def _mirror(path: QPainterPath) -> QPainterPath:
    """把路径沿 x=50 镜像（逐元素重建，支持直线与三次贝塞尔）。"""
    out = QPainterPath()
    # 通过遍历 subpath 的 elements 重建
    el = path.toFillPolygon()
    poly = QPainterPath()
    for i, pt in enumerate(el):
        x, y = 100 - pt.x(), pt.y()
        if i == 0:
            poly.moveTo(x, y)
        else:
            poly.lineTo(x, y)
    poly.closeSubpath()
    out.addPath(poly)
    return out


def _classic_arm(right=True, tip=(88, 43), inner=(72, 59)):
    """经典外张锚爪（带三角锚尖）。"""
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


def draw_scheme(p: QPainter, scheme: str) -> None:
    brush = QBrush(_brush())

    if scheme == "J":
        # 极简 V：小环 + 竖杆 + 两条粗斜爪，无横杆
        col = QColor(ANCHOR_COLOR).lighter(110)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(col, 5.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawEllipse(QRectF(43, 12, 14, 14))                 # 环（描边）
        p.drawLine(QPointF(50, 26), QPointF(50, 74))          # 竖杆
        p.setPen(QPen(col, 7.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(QPointF(50, 73), QPointF(87, 47))          # 右爪
        p.drawLine(QPointF(50, 73), QPointF(13, 47))          # 左爪
        p.setPen(Qt.NoPen)
        for sgn in (1, -1):
            tip = QPainterPath()
            tx, ty = 50 + sgn * 39, 44
            tip.moveTo(tx - sgn * 8, ty + 6)
            tip.lineTo(tx + sgn * 3, ty - 2)
            tip.lineTo(tx + sgn * 2, ty + 9)
            tip.closeSubpath()
            p.fillPath(tip, brush)
        return

    if scheme == "H":
        # 抓钩锚：锚臂向外上方张开，末端带锐利倒钩（像军用抓钩）
        parts = [
            _ring(50, 15, 10, 5),
            _bar(47, 23, 6, 48),
            _bar(28, 32, 44, 6),
        ]

        def hook(right: bool):
            def X(v):
                return v if right else 100 - v
            hp = QPainterPath()
            hp.moveTo(X(50), 70)
            hp.cubicTo(X(64), 78, X(80), 74, X(86), 62)   # 外缘向外上
            hp.lineTo(X(90), 40)                          # 倒钩外尖
            hp.lineTo(X(79), 50)                          # 倒钩内凹
            hp.lineTo(X(74), 58)                          # 爪尖根部
            hp.cubicTo(X(68), 68, X(58), 70, X(50), 66)   # 内缘回到竖杆
            hp.closeSubpath()
            return hp

        parts.append(hook(True))
        parts.append(hook(False))
        p.setPen(Qt.NoPen)
        for part in parts:
            p.fillPath(part, brush)
        return

    if scheme == "I":
        # 徽章锚：完整外圆环 + 内部经典锚（无独立缎带，避免与锚爪/圆环打架）
        parts = [
            _ring(50, 50, 45, 40.5),         # 徽章外环（略粗，完整一圈）
            _ring(50, 29, 7.5, 3.8),         # 锚环
            _bar(47.4, 37, 5.2, 30),         # 竖杆
            _bar(31, 43, 38, 5),             # 横杆
        ]
        parts.append(_classic_arm(True, (77, 55), (66, 66)))
        parts.append(_classic_arm(False, (77, 55), (66, 66)))
        p.setPen(Qt.NoPen)
        for part in parts:
            p.fillPath(part, brush)
        return

    if scheme == "F":
        # 链环锚：顶部两节链环 + 主环 + 经典锚身
        parts = [
            _ellipse_ring(50, 9, 5, 7, 2.4, 4.2),    # 链节 1（竖）
            _ellipse_ring(50, 18, 7, 5, 4.2, 2.4),   # 链节 2（横）
            _ring(50, 29, 10, 5),                    # 主环
            _bar(46.5, 37, 7, 41),                   # 竖杆
            _bar(22, 45, 56, 6.5),                   # 横杆（上移）
        ]
        parts.append(_classic_arm(True))
        parts.append(_classic_arm(False))
        p.setPen(Qt.NoPen)
        for part in parts:
            p.fillPath(part, brush)
        return

    # G 三叉戟锚：经典双臂 + 中央下尖
    parts = [
        _ring(50, 15, 11, 5.5),
        _bar(46.5, 24, 7, 50),
        _bar(20, 33, 60, 6.8),
    ]
    parts.append(_classic_arm(True, (90, 42), (73, 58)))
    parts.append(_classic_arm(False, (90, 42), (73, 58)))
    mid = QPainterPath()
    mid.moveTo(44, 72)
    mid.lineTo(50, 94)
    mid.lineTo(56, 72)
    mid.closeSubpath()
    parts.append(mid)
    p.setPen(Qt.NoPen)
    for part in parts:
        p.fillPath(part, brush)


def render_tile(scheme: str, size: int = TILE) -> QPixmap:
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

    side = disc.width() * 0.84
    box = QRectF(disc.center().x() - side / 2, disc.top() + disc.height() * 0.05,
                 side, side)
    p.save()
    p.translate(box.left(), box.top())
    p.scale(box.width() / 100.0, box.height() / 100.0)
    draw_scheme(p, scheme)
    p.restore()
    p.end()
    return canvas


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
               int(Qt.AlignLeft | Qt.AlignVCenter), "舰长锚 · 新 5 方案（F–J）")
    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, 52, width - MARGIN * 2, 34),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "第二批：链环 / 三叉戟 / 抓钩 / 徽章 / 极简 V，风格差异更大，都没有坟头的十字+平 U 弧问题。")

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

        small = render_tile(key, SMALL)
        p.drawPixmap(QPointF(x + (cell_w - SMALL) / 2, HEAD + TILE + 88), small)

    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, height - FOOT + 20, width - MARGIN * 2, 40),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "下方小图是粉丝牌真实尺寸效果。可与第一批 A–E 混搭，告诉我字母即可定稿。")
    p.end()

    out = os.path.join(out_dir, "captain_anchor_options2.png")
    canvas.save(out, "PNG")
    print("saved:", out, canvas.width(), "x", canvas.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
