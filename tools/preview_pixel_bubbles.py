"""开发工具：把像素风气泡渲染成对比图，用于和参考素材逐款核对。

用法：
    python tools/preview_pixel_bubbles.py [输出目录]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.i18n import set_language  # noqa: E402
from app.models import DanmakuMessage  # noqa: E402
from app.ui.theme import load_bundled_font  # noqa: E402
from app.ui.renderer import (  # noqa: E402
    BUBBLE_STYLE_PX_BLUE,
    BUBBLE_STYLE_PX_BLUE_TAG,
    BUBBLE_STYLE_PX_CAPSULE,
    BUBBLE_STYLE_PX_DARK,
    BUBBLE_STYLE_PX_DOTTED,
    BUBBLE_STYLE_PX_FRAME,
    BUBBLE_STYLE_PX_TAG,
    BUBBLE_STYLE_PX_TITLE,
    render_item,
)

STYLES = [
    (BUBBLE_STYLE_PX_FRAME, "1 双框 px_frame", "外黑—白—内黑三道线 + 四角小方块"),
    (BUBBLE_STYLE_PX_DOTTED, "2 点线 px_dotted", "点状边框 + 四角十字"),
    (BUBBLE_STYLE_PX_CAPSULE, "3 胶囊 px_capsule", "像素圆角双线"),
    (BUBBLE_STYLE_PX_TITLE, "4 标题栏 px_title", "顶部灰条 + 白底"),
    (BUBBLE_STYLE_PX_DARK, "5 暗框 px_dark", "黑底白字 + 阶梯尾巴"),
    (BUBBLE_STYLE_PX_TAG, "6 标签 px_tag", "黑底 + 左上突出小标签"),
    (BUBBLE_STYLE_PX_BLUE, "7 蓝框 px_blue", "深蓝底 + 淡蓝字"),
    (BUBBLE_STYLE_PX_BLUE_TAG, "8 蓝标签 px_blue_tag", "深蓝底 + 小标签 + 阶梯尾"),
]

CELL_W = 500
CELL_H = 185
PAD = 16
COLS = 2


def make_avatar(color: str) -> QPixmap:
    size = 80
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(0, 0, size, size)
    painter.setPen(QColor(255, 255, 255, 235))
    painter.setFont(QFont("Microsoft YaHei UI", 30, QFont.Bold))
    painter.drawText(QRect(0, 0, size, size), Qt.AlignCenter, "粉")
    painter.end()
    return pix


def make_backdrop(width: int, height: int, light: bool) -> QPixmap:
    pix = QPixmap(width, height)
    pix.fill(QColor("#F2F2F0") if light else QColor("#101018"))
    return pix


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_tmp_ref"
    app = QApplication(sys.argv)
    set_language("zh")
    load_bundled_font(ROOT / "assets" / "fonts" / "zpix.ttf")

    cfg = AppConfig()
    ap = cfg.appearance
    ap.show_avatar = True
    ap.avatar_size = 40
    ap.font_size = 20
    ap.name_font_scale = 82
    ap.bubble_enabled = True
    ap.bubble_opacity = 100
    ap.bubble_tail = True
    ap.outline_enabled = True
    ap.outline_width = 3

    avatar = make_avatar("#4C7BD9")
    message = DanmakuMessage(
        uid=2026,
        username="小禾苗",
        content="サンプルモジがあらわれた！",
        translated="示例文字出现了！",
        translate_state=2,
        user_level=45,
        medal_name="Milu喵",
        medal_level=52,
        medal_color="#FFB62E",
        guard_level=3,
    )

    width = COLS * CELL_W
    rows = (len(STYLES) + COLS - 1) // COLS
    height = rows * CELL_H

    for light, pixel_font in ((False, False), (True, False), (False, True)):
        ap.pixel_font = pixel_font
        canvas = make_backdrop(width, height, light)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)

        for index, (style, name, note) in enumerate(STYLES):
            col, row = index % COLS, index // COLS
            origin = QPoint(col * CELL_W, row * CELL_H)
            ap.bubble_style = style

            painter.setFont(QFont("Microsoft YaHei UI", 12, QFont.Bold))
            painter.setPen(QColor("#222222") if light else QColor(255, 255, 255, 235))
            painter.drawText(origin + QPoint(PAD, 24), name)
            name_w = painter.fontMetrics().horizontalAdvance(name)
            painter.setFont(QFont("Microsoft YaHei UI", 9))
            painter.setPen(QColor("#777777") if light else QColor(255, 255, 255, 130))
            painter.drawText(origin + QPoint(PAD + name_w + 10, 24), note)

            item = render_item(message, cfg, CELL_W - PAD * 2, dpr=2.0, avatar=avatar)
            if item is not None:
                painter.drawPixmap(origin + QPoint(PAD, 34), item.pixmap)

            if col == 0:
                painter.setPen(QColor(0, 0, 0, 26) if light else QColor(255, 255, 255, 22))
                painter.drawLine(0, origin.y() + CELL_H - 1, width, origin.y() + CELL_H - 1)

        painter.end()
        out_dir.mkdir(parents=True, exist_ok=True)
        if pixel_font:
            name_out = "pixel_bubbles_pxfont.png"
        elif light:
            name_out = "pixel_bubbles_light.png"
        else:
            name_out = "pixel_bubbles_dark.png"
        path = out_dir / name_out
        canvas.save(str(path))
        print("saved", path, canvas.width(), canvas.height())

    app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
