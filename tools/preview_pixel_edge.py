"""开发工具：像素风气泡的极端内容检查（单字 / 短句 / 长句 / 表情）。

用法：
    python tools/preview_pixel_edge.py [输出文件]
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
from app.models import DanmakuMessage  # noqa: E402
from app.ui.renderer import PIXEL_BUBBLE_STYLES, render_item  # noqa: E402

TEXTS = [
    ("草", None),
    ("好耶！", "太棒了！"),
    ("このゲームのグラフィック、美しすぎる！", "这个游戏的画面也太好看了吧！"),
    ("这首歌我从 2019 年听到现在，每次前奏一起还是会起鸡皮疙瘩，真的太喜欢了。", None),
]


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_tmp_ref" / "pixel_edge.png"
    app = QApplication(sys.argv)
    cfg = AppConfig()
    ap = cfg.appearance
    ap.show_avatar = True
    ap.avatar_size = 40
    ap.font_size = 20
    ap.bubble_opacity = 100

    avatar = QPixmap(40, 40)
    avatar.fill(QColor("#4C7BD9"))

    cell_w, cell_h = 1430, 220
    width = cell_w
    height = cell_h * len(PIXEL_BUBBLE_STYLES)
    canvas = QPixmap(width, height)
    canvas.fill(QColor("#F2F2F0"))
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)

    for i, style in enumerate(PIXEL_BUBBLE_STYLES):
        row = i
        origin = QPoint(0, row * cell_h)
        ap.bubble_style = style
        painter.setFont(QFont("Microsoft YaHei UI", 11, QFont.Bold))
        painter.setPen(QColor("#333333"))
        painter.drawText(origin + QPoint(16, 20), style)
        painter.setPen(QColor(0, 0, 0, 30))
        painter.drawLine(0, origin.y() + cell_h - 1, width, origin.y() + cell_h - 1)

        x = 16
        for text, trans in TEXTS:
            msg = DanmakuMessage(
                uid=1,
                username="小禾苗",
                content=text,
                translated=trans or "",
                translate_state=2 if trans else 0,
            )
            item = render_item(msg, cfg, 330, dpr=2.0, avatar=avatar)
            if item is None:
                continue
            painter.drawPixmap(origin + QPoint(x, 30), item.pixmap)
            x += 340

    painter.end()
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out))
    print("saved", out, canvas.width(), canvas.height())
    app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
