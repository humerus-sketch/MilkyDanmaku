"""开发工具：付费消息（礼物 / 上舰 / SC）款式方案对比图。

用法：
    python tools/preview_message_styles.py [输出路径]

直接用 renderer 的真实实现，只切换 appearance.paid_style，
所以图上看到的就是软件里跑出来的效果。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.models import KIND_GIFT, KIND_GUARD, KIND_SUPER_CHAT  # noqa: E402
from app.ui import renderer  # noqa: E402
from app.ui.preview import build_sample_messages  # noqa: E402
from app.ui.renderer import (  # noqa: E402
    PAID_STYLE_BAR,
    PAID_STYLE_CARD,
    PAID_STYLE_GLASS,
    PAID_STYLE_GLOW,
)
from app.ui.theme import make_font  # noqa: E402

PLANS = [
    (PAID_STYLE_GLOW, "A", "色晕渐变", "左浓右淡的同色晕染＋细竖条，最轻，几乎不压画面"),
    (PAID_STYLE_CARD, "B", "原生色卡", "深色彩底＋顶部渐变光带＋同色描边，三类消息一眼分色"),
    (PAID_STYLE_GLASS, "C", "玻璃卡片", "半透明玻璃底＋白色高光边缘，现代感强，适合复杂画面"),
    (PAID_STYLE_BAR, "D", "极简侧带", "只留一条贯穿的粗色带，底色极淡，最少干扰"),
]


def pick_messages():
    samples = build_sample_messages("zh")
    gift = next(m for m in samples if m.kind == KIND_GIFT)
    guard = next(m for m in samples if m.kind == KIND_GUARD)
    sc = next(m for m in samples if m.kind == KIND_SUPER_CHAT)
    return [gift, guard, sc]


def render_plan(style: str, messages, cfg: AppConfig, width: int = 470):
    cfg.appearance.paid_style = style
    items = [renderer.render_item(m, cfg, width) for m in messages]
    return [item for item in items if item is not None]


def compose(cells, out_path: Path) -> None:
    margin = 34
    gap = 30
    cell_w = 500
    cols = 2

    rows = [cells[i:i + cols] for i in range(0, len(cells), cols)]
    heights = []
    for row in rows:
        row_h = 0
        for cell in row:
            content_h = 62 + sum(item.height + 14 for item in cell["items"]) + 18
            row_h = max(row_h, content_h)
        heights.append(row_h)

    total_w = margin * 2 + cell_w * cols + gap * (cols - 1)
    total_h = margin * 2 + sum(heights) + gap * (len(rows) - 1)

    canvas = QPixmap(total_w, total_h)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.TextAntialiasing, True)

    bg = QLinearGradient(0, 0, total_w, total_h)
    bg.setColorAt(0.0, QColor("#241A3F"))
    bg.setColorAt(0.5, QColor("#3D4C82"))
    bg.setColorAt(1.0, QColor("#7A3E6B"))
    painter.fillRect(0, 0, total_w, total_h, bg)

    family = "Microsoft YaHei UI"
    title_font = make_font(family, 16, bold=True)
    desc_font = make_font(family, 11)
    tag_font = make_font(family, 13, bold=True)

    y = margin
    for row_index, row in enumerate(rows):
        x = margin
        for cell in row:
            tag_rect = QRectF(x, y + 2, 24, 24)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#5C94FC"))
            painter.drawRoundedRect(tag_rect, 7, 7)
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(tag_font)
            painter.drawText(tag_rect, int(Qt.AlignCenter), cell["tag"])

            painter.setFont(title_font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(QRectF(x + 34, y, cell_w - 34, 24),
                             int(Qt.AlignLeft | Qt.AlignVCenter), cell["name"])

            painter.setFont(desc_font)
            painter.setPen(QColor(255, 255, 255, 165))
            painter.drawText(QRectF(x + 34, y + 24, cell_w - 34, 20),
                             int(Qt.AlignLeft | Qt.AlignVCenter), cell["desc"])

            iy = y + 62
            for item in cell["items"]:
                painter.drawPixmap(int(x), int(iy), item.pixmap)
                iy += item.height + 14
            x += cell_w + gap
        y += heights[row_index] + gap

    painter.end()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out_path))
    print("saved", out_path, f"{total_w}x{total_h}")


def main() -> int:
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else (
        ROOT / "docs" / "images" / "message_style_options.png"
    )
    app = QApplication(sys.argv)
    cfg = AppConfig()
    messages = pick_messages()

    cells = []
    for style, tag, name, desc in PLANS:
        items = render_plan(style, messages, cfg)
        cells.append({"tag": tag, "name": name, "desc": desc, "items": items})

    compose(cells, out_path)
    app.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
