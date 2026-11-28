"""开发工具：把当前保留的十二款气泡渲成一张对比图。

用法：
    python tools/preview_bubble_styles.py [输出文件]

默认输出 docs/images/bubble_style_options.png，README 里用的就是这张。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPixmap,
)
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.i18n import set_language  # noqa: E402
from app.models import DanmakuMessage  # noqa: E402
from app.ui.renderer import (  # noqa: E402
    BUBBLE_STYLE_NEKO,
    BUBBLE_STYLE_PX_BLUE,
    BUBBLE_STYLE_PX_BLUE_TAG,
    BUBBLE_STYLE_PX_CAPSULE,
    BUBBLE_STYLE_PX_DARK,
    BUBBLE_STYLE_PX_DOTTED,
    BUBBLE_STYLE_PX_FRAME,
    BUBBLE_STYLE_PX_TAG,
    BUBBLE_STYLE_PX_TITLE,
    BUBBLE_STYLE_STICKER,
    BUBBLE_STYLE_SWOOSH,
    BUBBLE_STYLE_TUCK,
    render_item,
)

STYLES = [
    (BUBBLE_STYLE_PX_FRAME, "双框 · px_frame", "默认款：白底黑字，四角小方块"),
    (BUBBLE_STYLE_PX_DOTTED, "点线 · px_dotted", "白底黑字，点状边 + 四角十字"),
    (BUBBLE_STYLE_PX_CAPSULE, "像素胶囊 · px_capsule", "白底黑字，像素圆角双线"),
    (BUBBLE_STYLE_PX_TITLE, "标题栏 · px_title", "顶部灰色标题条 + 白底"),
    (BUBBLE_STYLE_PX_DARK, "暗框 · px_dark", "黑底白字，浅灰双框 + 阶梯尾"),
    (BUBBLE_STYLE_PX_TAG, "标签 · px_tag", "黑底 + 左上突出小标签"),
    (BUBBLE_STYLE_PX_BLUE, "蓝框 · px_blue", "深蓝底淡蓝字"),
    (BUBBLE_STYLE_PX_BLUE_TAG, "蓝标签 · px_blue_tag", "深蓝底 + 小标签 + 阶梯尾"),
    (BUBBLE_STYLE_SWOOSH, "弧形尾巴 · swoosh", "顶边斜切到尖角，尖角贴头像右下角"),
    (BUBBLE_STYLE_TUCK, "贴肩 · tuck", "四角统一小圆角，角被头像挡住"),
    (BUBBLE_STYLE_NEKO, "猫耳 · neko", "弧形尾 + 顶部两只耳朵"),
    (BUBBLE_STYLE_STICKER, "贴纸 · sticker", "白描边 + 顶部柔光"),
]

CELL_W = 520
CELL_H = 200
PAD = 18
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
    font = QFont("Microsoft YaHei UI", 30, QFont.Bold)
    painter.setFont(font)
    painter.drawText(QRect(0, 0, size, size), Qt.AlignCenter, "禾")
    painter.end()
    return pix


def make_backdrop(width: int, height: int) -> QPixmap:
    pix = QPixmap(width, height)
    painter = QPainter(pix)
    grad = QLinearGradient(0, 0, width, height)
    grad.setColorAt(0.0, QColor("#12162A"))
    grad.setColorAt(0.55, QColor("#233055"))
    grad.setColorAt(1.0, QColor("#3A2B58"))
    painter.fillRect(0, 0, width, height, grad)
    painter.setPen(QColor(255, 255, 255, 18))
    painter.setBrush(QColor(255, 255, 255, 12))
    painter.drawEllipse(int(width * 0.5), int(height * 0.05), int(width * 0.7), int(width * 0.7))
    painter.end()
    return pix


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "images" / "bubble_style_options.png"
    app = QApplication(sys.argv)
    set_language("zh")

    cfg = AppConfig()
    cfg.appearance.show_avatar = True
    cfg.appearance.avatar_size = 40
    cfg.appearance.font_size = 20
    cfg.appearance.name_font_scale = 82
    cfg.appearance.bubble_enabled = True
    cfg.appearance.bubble_opacity = 92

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
    rows = (len(STYLES) + COLS - 1) // COLS
    height = rows * CELL_H
    canvas = make_backdrop(width, height)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)

    for index, (style, name, note) in enumerate(STYLES):
        col, row = index % COLS, index // COLS
        origin = QPoint(col * CELL_W, row * CELL_H)
        cfg.appearance.bubble_style = style

        label = QFont("Microsoft YaHei UI", 12, QFont.Bold)
        painter.setFont(label)
        painter.setPen(QColor(255, 255, 255, 235))
        painter.drawText(origin + QPoint(PAD, 26), name)
        name_w = painter.fontMetrics().horizontalAdvance(name)
        painter.setFont(QFont("Microsoft YaHei UI", 9))
        painter.setPen(QColor(255, 255, 255, 140))
        painter.drawText(origin + QPoint(PAD + name_w + 12, 26), note)

        item = render_item(message, cfg, CELL_W - PAD * 2, dpr=2.0, avatar=avatar)
        if item is not None:
            painter.drawPixmap(origin + QPoint(PAD, 36), item.pixmap)

        if col == 0:
            painter.setPen(QColor(255, 255, 255, 18))
            painter.drawLine(0, origin.y() + CELL_H - 1, width, origin.y() + CELL_H - 1)

    painter.end()
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out))
    print("saved", out, canvas.width(), canvas.height())
    app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
