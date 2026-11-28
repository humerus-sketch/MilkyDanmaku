"""舰长图标圆盘背景的渐变方案预览（选型用，不改主程序）。

两类方案：
- 突然渐变（硬边 / 色阶跳变）：亮核突变、同心色环、上下硬切
- 逐渐的明显渐变（平滑但对比大）：上深下浅、强径向、斜向对角

锚与胶囊保持当前定稿效果，只替换圆盘底色。通过临时替换 badge.draw_guard_disc
让真实尺寸粉丝牌也用上各方案渐变，保证所见即所得。

用法：python tools/preview_disc_gradient.py
产出：docs/images/disc_gradient_options.png 及每方案大特写 disc_gradient_<key>.png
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
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication  # noqa: E402

import app.ui.badge as badge  # noqa: E402
from app.models import KIND_DANMAKU, DanmakuMessage  # noqa: E402

LIGHT = "#33539E"
MID = "#1F3672"
DARK = "#0D1B44"

# (key, 名称, 类别, 说明)
SCHEMES = [
    ("current", "当前基准", "基准", "柔和径向 · 偏左上高光（现状）"),
    ("A", "亮核突变", "突然渐变", "径向亮核 + 清晰暗环分界"),
    ("B", "同心色环", "突然渐变", "三层硬色阶 · 像靶环"),
    ("C", "上下硬切", "突然渐变", "上亮下暗 · 中线硬分界"),
    ("D", "上深下浅", "逐渐明显", "顶暗到底亮的大跨度平滑过渡"),
    ("E", "强径向", "逐渐明显", "中心提亮 · 边缘压暗 · 跨度拉满"),
    ("F", "斜向对角", "逐渐明显", "左上亮 → 右下暗的斜向渐变"),
]

CATEGORY_COLOR = {
    "基准": "#9AA4B2",
    "突然渐变": "#F0A35E",
    "逐渐明显": "#5FC8E8",
}


def gradient_for(key: str, disc: QRectF, height: float) -> QBrush:
    cx, cy = disc.center().x(), disc.center().y()
    light, mid, dark = QColor(LIGHT), QColor(MID), QColor(DARK)

    if key == "current":
        g = QRadialGradient(QPointF(cx - height * 0.06, cy - height * 0.12), height * 0.58)
        g.setColorAt(0.0, light.lighter(110))
        g.setColorAt(0.50, mid)
        g.setColorAt(1.0, dark)
    elif key == "A":  # 亮核突变：亮核到 38%，窄过渡后跳到中色，再入暗
        g = QRadialGradient(QPointF(cx, cy), height * 0.56)
        g.setColorAt(0.00, light.lighter(155))
        g.setColorAt(0.37, light.lighter(118))
        g.setColorAt(0.40, mid)
        g.setColorAt(1.00, dark)
    elif key == "B":  # 同心硬色环：三层近乎硬边
        g = QRadialGradient(QPointF(cx, cy), height * 0.58)
        g.setColorAt(0.00, light.lighter(140))
        g.setColorAt(0.31, light.lighter(140))
        g.setColorAt(0.33, mid.lighter(118))
        g.setColorAt(0.61, mid.lighter(118))
        g.setColorAt(0.63, dark)
        g.setColorAt(1.00, dark)
    elif key == "C":  # 上下硬切：中线窄过渡
        g = QLinearGradient(QPointF(cx, disc.top()), QPointF(cx, disc.bottom()))
        g.setColorAt(0.000, light.lighter(145))
        g.setColorAt(0.485, light)
        g.setColorAt(0.515, mid)
        g.setColorAt(1.000, dark)
    elif key == "D":  # 上深下浅：平滑大跨度
        g = QLinearGradient(QPointF(cx, disc.top()), QPointF(cx, disc.bottom()))
        g.setColorAt(0.0, dark)
        g.setColorAt(0.5, mid)
        g.setColorAt(1.0, light.lighter(145))
    elif key == "E":  # 强径向：中心提亮蓝、边缘压暗，跨度拉满但平滑
        g = QRadialGradient(QPointF(cx - height * 0.04, cy - height * 0.08), height * 0.62)
        g.setColorAt(0.00, QColor("#6FA8F0"))
        g.setColorAt(0.34, light.lighter(128))
        g.setColorAt(0.72, mid)
        g.setColorAt(1.00, dark.darker(112))
    elif key == "F":  # 斜向对角：左上亮 → 右下暗
        g = QLinearGradient(
            QPointF(disc.left(), disc.top()), QPointF(disc.right(), disc.bottom())
        )
        g.setColorAt(0.0, light.lighter(150))
        g.setColorAt(0.5, mid)
        g.setColorAt(1.0, dark)
    else:
        g = QBrush(light)
        return g
    return QBrush(g)


def render_disc(key: str, size: int = 280) -> QPixmap:
    """大特写圆盘 + 锚（锚复用主程序定稿实现）。"""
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
        kind=KIND_DANMAKU,
        uid=102,
        username="",
        content="",
        medal_name="Milu喵",
        medal_level=33,
        medal_color="#5C94FC",
        user_level=15,
        guard_level=3,
    )


def render_pill(key: str, height: int = 64) -> QPixmap:
    """真实尺寸粉丝牌（放大绘制便于观察），圆盘用当前方案渐变。"""
    original = badge.draw_guard_disc

    def patched(painter, disc, h, guard_level, skin=None):
        nonlocal original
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

    # 单方案大特写
    for key, name, cat, desc in SCHEMES:
        render_disc(key).save(os.path.join(out_dir, f"disc_gradient_{key}.png"), "PNG")

    # 对比总图：3 列布局
    cols = 3
    tile_w, tile_h = 340, 470
    margin, top = 30, 118
    rows = (len(SCHEMES) + cols - 1) // cols
    W = margin * 2 + cols * tile_w
    H = top + rows * tile_h + margin
    canvas = QPixmap(W, H)
    canvas.fill(QColor("#23262C"))
    p = QPainter(canvas)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

    title = QFont()
    title.setPointSize(20)
    title.setBold(True)
    p.setFont(title)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(QRectF(margin, 20, W - 2 * margin, 34), "舰长图标圆盘背景 · 渐变方案")
    note = QFont()
    note.setPointSize(11)
    p.setFont(note)
    p.setPen(QColor("#AAB3C0"))
    p.drawText(
        QRectF(margin, 58, W - 2 * margin, 48),
        "锚与胶囊保持定稿效果，仅替换圆盘底色　·　突然渐变＝硬边/色阶跳变，逐渐明显＝平滑但对比大",
    )

    for i, (key, name, cat, desc) in enumerate(SCHEMES):
        col, row = i % cols, i // cols
        ox = margin + col * tile_w
        oy = top + row * tile_h

        # 卡片底
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#2B2F37"))
        p.drawRoundedRect(QRectF(ox + 6, oy + 6, tile_w - 12, tile_h - 12), 12, 12)

        # 分类色条
        p.setBrush(QColor(CATEGORY_COLOR[cat]))
        p.drawRoundedRect(QRectF(ox + 18, oy + 18, tile_w - 36, 5), 3, 3)

        # 标题
        f = QFont()
        f.setPointSize(15)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(
            QRectF(ox + 18, oy + 30, tile_w - 36, 26),
            f"{key} · {name}",
        )
        sf = QFont()
        sf.setPointSize(10)
        p.setFont(sf)
        p.setPen(QColor(CATEGORY_COLOR[cat]))
        p.drawText(QRectF(ox + 18, oy + 57, tile_w - 36, 20), cat)

        # 大特写圆盘
        disc = render_disc(key, 250)
        p.drawPixmap(QPointF(ox + (tile_w - 250) / 2, oy + 84), disc)

        # 真实尺寸粉丝牌
        pill = render_pill(key, 64)
        px = ox + (tile_w - pill.width()) / 2
        p.drawPixmap(QPointF(px, oy + 84 + 250 + 8), pill)

        # 说明
        df = QFont()
        df.setPointSize(11)
        p.setFont(df)
        p.setPen(QColor("#9AA4B2"))
        p.drawText(
            QRectF(ox + 18, oy + 84 + 250 + 8 + 76, tile_w - 36, 34),
            desc,
        )

    p.end()
    out = os.path.join(out_dir, "disc_gradient_options.png")
    canvas.save(out, "PNG")
    print("saved:", out, canvas.width(), "x", canvas.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
