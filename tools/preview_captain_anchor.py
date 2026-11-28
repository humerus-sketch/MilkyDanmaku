"""舰长锚 · B 站原图还原对照预览（开发自检用）。

用法：python tools/preview_captain_anchor.py
产出：docs/images/captain_anchor_zoom.png（新版锚大特写）
      docs/images/captain_ref_compare.png（原图截图 vs 新版渲染并排对照）

直接调用 badge 里的真实绘制函数，保证所见即程序所画。
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 不强制 offscreen：中文在 offscreen 平台会变方块。

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from PIL import Image, ImageDraw  # noqa: E402

from app.ui import badge as badge_mod  # noqa: E402
from app.ui.badge import (  # noqa: E402
    CAPTAIN_ANCHOR_COLOR,
    GUARD_SKINS,
)

BG = "#15171C"
ZOOM = 360


def render_anchor_zoom() -> QPixmap:
    """把舰长锚画在真实圆盘上并放大，便于看爪形与渐变。"""
    size = ZOOM
    canvas = QPixmap(size, size)
    canvas.fill(QColor(BG))
    painter = QPainter(canvas)
    painter.setRenderHints(
        QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing
    )

    skin = GUARD_SKINS[3]
    disc = QRectF(10, 10, size - 20, size - 20)
    badge_mod.draw_guard_disc(painter, disc, size, 3, skin)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(skin["ring"]), 3.0))
    painter.drawEllipse(disc)

    anchor_rect = QRectF(size * 0.16, size * 0.09, size * 0.68, size * 0.80)
    badge_mod.draw_anchor(painter, anchor_rect, QColor(CAPTAIN_ANCHOR_COLOR), 3)
    painter.end()
    return canvas


def main() -> int:
    app = QApplication([])  # noqa: F841

    out_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images"
    )
    os.makedirs(out_dir, exist_ok=True)

    zoom = render_anchor_zoom()
    zoom_path = os.path.join(out_dir, "captain_anchor_zoom.png")
    zoom.save(zoom_path, "PNG")

    # B 站原图截图放大（项目内保留的放大参考）
    ref_path = os.path.join(out_dir, "_ref_captain_zoom.png")
    compare_path = os.path.join(out_dir, "captain_ref_compare.png")
    if os.path.exists(ref_path):
        ref = Image.open(ref_path).convert("RGBA").resize((360, 360), Image.Resampling.LANCZOS)
        cur = Image.open(zoom_path).convert("RGBA").resize((360, 360), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (760, 420), (21, 23, 28, 255))
        canvas.paste(ref, (10, 46))
        canvas.paste(cur, (390, 46))
        d = ImageDraw.Draw(canvas)
        d.text((12, 16), "B站直播间原图 (参考)", fill=(232, 237, 246, 255))
        d.text((392, 16), "新版渲染 (当前代码)", fill=(232, 237, 246, 255))
        canvas.convert("RGB").save(compare_path, "PNG")
        print("saved:", compare_path)

    print("saved:", zoom_path, zoom.width(), "x", zoom.height())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
