"""导出「设置页右侧预览 + 缩放」对比图，检查放大后是否清晰、排版是否一致。

用法：python tools/preview_zoom_shot.py [out_dir]
产出：docs/images/bubble_preview_zoom.png（100% / 200% / 300% 三栏）
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.i18n import set_language  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.preview import PreviewPane  # noqa: E402
from app.ui.style import app_stylesheet  # noqa: E402

PANEL_W = 420
PANEL_H = 720
ZOOMS = (0.75, 1.5, 3.0)


def spin(seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "images"
    out_dir.mkdir(parents=True, exist_ok=True)

    app = QApplication(sys.argv)
    app.setStyleSheet(app_stylesheet())
    set_language("zh")

    cfg = AppConfig()
    cfg.translation.target_lang = "zh"

    shots: list[tuple[str, QPixmap]] = []
    for zoom in ZOOMS:
        pane = PreviewPane(cfg, AvatarLoader())
        pane.resize(PANEL_W, PANEL_H)
        pane.show()
        spin(0.9)
        pane.set_zoom(zoom)
        spin(1.1)
        # 弹幕是自下而上堆的，滚到底部 = 三栏看的是同一段（最新几条）
        pane.scroll.horizontalScrollBar().setValue(0)
        pane.scroll.verticalScrollBar().setValue(pane.scroll.verticalScrollBar().maximum())
        spin(0.2)
        shots.append((f"{int(round(zoom * 100))}%", pane.grab()))
        print(
            f"{int(round(zoom * 100))}%: canvas={pane.canvas.width()}x{pane.canvas.height()} "
            f"viewport={pane.scroll.viewport().width()}x{pane.scroll.viewport().height()} "
            f"vmax={pane.scroll.verticalScrollBar().maximum()}"
        )
        pane.close()

    gap = 24
    label_h = 34
    width = sum(pic.width() for _, pic in shots) + gap * (len(shots) + 1)
    height = max(pic.height() for _, pic in shots) + label_h + gap * 2
    canvas = QPixmap(width, height)
    canvas.fill(QColor("#F5F7FA"))

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    font = QFont()
    font.setPixelSize(20)
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor("#2C3A52"))

    x = gap
    for label, pic in shots:
        painter.drawText(x, gap + 22, f"预览缩放 {label}")
        painter.drawPixmap(x, gap + label_h, pic)
        painter.setPen(QColor("#C9D2E0"))
        painter.drawRect(x, gap + label_h, pic.width(), pic.height())
        painter.setPen(QColor("#2C3A52"))
        x += pic.width() + gap
    painter.end()

    path = out_dir / "bubble_preview_zoom.png"
    canvas.save(str(path))
    print("saved", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
