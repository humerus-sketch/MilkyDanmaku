"""开发工具：贴肩款（tuck）按不同圆角大小的对比图。

用法：
    python tools/preview_bubble_tuck.py [输出文件]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.i18n import set_language  # noqa: E402
from app.models import DanmakuMessage  # noqa: E402
from app.ui import renderer as R  # noqa: E402
from app.ui.renderer import BUBBLE_STYLE_TUCK, render_item  # noqa: E402

# (钻进头像的深度, 圆角半径)
RADII = [(0, 8), (0, 12), (0, 14), (0, 18)]

CELL_W = 620
CELL_H = 260
PAD = 26
COLS = 2
SCALE = 2.0


def make_avatar(color: str) -> QPixmap:
    size = 160
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(0, 0, size, size)
    painter.setPen(QColor(255, 255, 255, 235))
    painter.setFont(QFont("Microsoft YaHei UI", 60, QFont.Bold))
    painter.drawText(pix.rect(), Qt.AlignCenter, "粉")
    painter.end()
    pix.setDevicePixelRatio(2.0)
    return pix


def make_backdrop(width: int, height: int) -> QPixmap:
    pix = QPixmap(width, height)
    painter = QPainter(pix)
    grad = QLinearGradient(0, 0, width, height)
    grad.setColorAt(0.0, QColor("#131729"))
    grad.setColorAt(0.55, QColor("#243257"))
    grad.setColorAt(1.0, QColor("#3A2B58"))
    painter.fillRect(0, 0, width, height, grad)
    painter.end()
    return pix


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_bubble_tuck_options.png"
    app = QApplication(sys.argv)
    set_language("zh")

    cfg = AppConfig()
    cfg.appearance.show_avatar = True
    cfg.appearance.avatar_size = 40
    cfg.appearance.font_size = 20
    cfg.appearance.name_font_scale = 82
    cfg.appearance.bubble_enabled = True
    cfg.appearance.bubble_opacity = 92
    cfg.appearance.bubble_style = BUBBLE_STYLE_TUCK

    avatar = make_avatar("#4C7BD9")
    message = DanmakuMessage(
        uid=2026,
        username="小禾苗",
        content="このゲームのグラフィック、美しすぎる！",
        translated="这个游戏的画面也太好看了吧！",
        translate_state=2,
        user_level=45,
        medal_name="Milu喵",
        medal_level=52,
        medal_color="#FFB62E",
        guard_level=3,
    )

    width = COLS * CELL_W
    rows = (len(RADII) + COLS - 1) // COLS
    height = rows * CELL_H
    canvas = make_backdrop(width, height)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)

    for index, (inset, radius) in enumerate(RADII):
        col, row = index % COLS, index // COLS
        origin = QPoint(col * CELL_W, row * CELL_H)
        cfg.appearance.bubble_radius = radius
        R._BUBBLE_INSET[BUBBLE_STYLE_TUCK] = float(inset)

        painter.setFont(QFont("Microsoft YaHei UI", 13, QFont.Bold))
        painter.setPen(QColor(255, 255, 255, 240))
        painter.drawText(origin + QPoint(PAD, 30), f"圆角 {radius} px（自动藏进头像）")

        item = render_item(message, cfg, CELL_W - PAD * 2, dpr=SCALE, avatar=avatar)
        if item is not None:
            painter.drawPixmap(origin + QPoint(PAD, 44), item.pixmap)

        if row < rows - 1:
            painter.setPen(QColor(255, 255, 255, 16))
            painter.drawLine(0, origin.y() + CELL_H - 1, width, origin.y() + CELL_H - 1)

    painter.end()
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out))
    print("saved", out, canvas.width(), canvas.height())
    app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
