"""G 单纯放大版 · 尖刺伸出圆盘 + 整体观感微调（开发探索用，不改主程序）。

用法：python tools/preview_g_spike.py
产出：docs/images/captain_g_spike_compare.png（基准 + 3 档伸出量对比）
      docs/images/captain_g_spike.png（主推版大特写）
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

TILE = 260          # 圆盘直径基准
EXTRA_BOTTOM = 40   # canvas 底部额外空间，供尖刺伸出
PAD = 16
HEAD = 96
MARGIN = 26
GAP = 22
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
    """外张锚臂 + 三角锚尖。"""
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


def draw_spike(p: QPainter, spike_tip: float, ring_r: float, stock_w: float) -> None:
    """单纯放大几何 + 可配置尖刺伸出量；ring/stock 微调以协调观感。

    spike_tip: 尖刺尖端的设计 y 坐标，>100 即伸出圆盘下沿。
    """
    parts = [
        _ring(50, 15, ring_r, ring_r * 0.5),        # 锚环
        _bar(46.5, 24, 7, 50),                      # 竖杆
        _bar(50 - stock_w / 2, 33, stock_w, 6.8),   # 横杆
        _arm(True, (90, 42), (73, 58)),             # 右锚爪
        _arm(False, (90, 42), (73, 58)),            # 左锚爪
    ]
    # 尖刺：肩部从竖杆两侧平滑收窄，与锚爪重叠后向下拉出锋利尖，尖端伸出圆盘
    spike = QPainterPath()
    spike.moveTo(46.8, 66)                       # 上与竖杆同宽，衔接无台阶
    spike.cubicTo(47.6, 78, 49.0, 90, 50, spike_tip)
    spike.cubicTo(51.0, 90, 52.4, 78, 53.2, 66)
    spike.closeSubpath()
    parts.append(spike)

    p.setPen(Qt.NoPen)
    brush = QBrush(_brush())
    for part in parts:
        p.fillPath(part, brush)


def render_tile(spike_tip: float, ring_r: float, stock_w: float,
                size: int = TILE, small: bool = False) -> QPixmap:
    disc_d = size
    canvas = QPixmap(size, size + (EXTRA_BOTTOM if not small else int(EXTRA_BOTTOM * size / TILE)))
    canvas.fill(QColor(BG))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

    skin = GUARD_SKINS[3]
    disc = QRectF(PAD if not small else 4, PAD if not small else 4,
                  disc_d - (PAD * 2 if not small else 8),
                  disc_d - (PAD * 2 if not small else 8))
    draw_guard_disc(p, disc, disc_d, 3, skin)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(skin["ring"]), 2.4 if not small else 1.2))
    p.drawEllipse(disc)

    # 设计坐标 100 = 圆盘下沿；box 与圆盘等大 → 尖刺 y>100 自然伸出圆外
    box = QRectF(disc.left(), disc.top(), disc.width(), disc.height())
    p.save()
    p.translate(box.left(), box.top())
    p.scale(box.width() / 100.0, box.height() / 100.0)
    draw_spike(p, spike_tip, ring_r, stock_w)
    p.restore()
    p.end()
    return canvas


def main() -> int:
    app = QApplication([])  # noqa: F841
    out_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images"
    )
    os.makedirs(out_dir, exist_ok=True)

    # 基准是无伸出（尖刺止于 94）；后三档逐渐伸出并微调环/横杆
    versions = [
        ("原单纯放大", "尖刺不外伸 · 基准", 94, 11.0, 60),
        ("微伸", "尖刺刚出圆沿 + 微调", 103, 11.3, 58),
        ("中伸（主推）", "尖刺明显伸出 · 整体协调", 112, 11.6, 56),
        ("长伸", "尖刺更凌厉 · 气势足", 122, 12.0, 54),
    ]
    tiles = [render_tile(st, rr, sw) for _, _, st, rr, sw in versions]
    # 主推版（中伸）单独大特写
    tiles[2].save(os.path.join(out_dir, "captain_g_spike.png"), "PNG")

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
               int(Qt.AlignLeft | Qt.AlignVCenter), "G · 尖刺伸出圆盘 + 整体微调")
    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, 52, width - MARGIN * 2, 34),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "以「单纯放大」为底，让底部尖刺伸出圆盘；锚环略放大、横杆略收窄，让整体比例更协调。")

    label_y = HEAD + ch + 8
    for i, ((name, desc, _, _, _), tile) in enumerate(zip(versions, tiles)):
        x = MARGIN + i * (cw + GAP)
        p.fillRect(QRectF(x - 6, HEAD - 6, cw + 12, ch + 116), QColor(CARD))
        p.drawPixmap(QPointF(x, HEAD), tile)
        p.setPen(QColor(ACCENT if i == 2 else LABEL))
        p.setFont(QFont("Microsoft YaHei UI", 15, QFont.Bold))
        p.drawText(QRectF(x, label_y, cw, 28),
                   int(Qt.AlignHCenter | Qt.AlignVCenter), name)
        p.setPen(QColor(MUTED))
        p.setFont(QFont("Microsoft YaHei UI", 10))
        p.drawText(QRectF(x - 4, label_y + 30, cw + 8, 28),
                   int(Qt.AlignHCenter | Qt.AlignTop), desc)
        small = render_tile(versions[i][2], versions[i][3], versions[i][4], 54, True)
        p.drawPixmap(QPointF(x + (cw - small.width()) / 2, label_y + 62), small)

    p.setPen(QColor(MUTED))
    p.setFont(QFont("Microsoft YaHei UI", 11))
    p.drawText(QRectF(MARGIN, height - FOOT + 20, width - MARGIN * 2, 40),
               int(Qt.AlignLeft | Qt.AlignVCenter),
               "下方小图是粉丝牌真实尺寸效果（尖刺会伸出胶囊下沿）。看中哪档告诉我，我再替换进主程序。")
    p.end()

    out = os.path.join(out_dir, "captain_g_spike_compare.png")
    canvas.save(out, "PNG")
    print("saved:", out, canvas.width(), "x", canvas.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
