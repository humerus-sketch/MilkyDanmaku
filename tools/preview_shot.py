"""开发工具：生成界面截图，用于检查渲染效果 / 文档配图。

用法：
    python tools/preview_shot.py [输出目录]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig, ConfigStore  # noqa: E402
from app.i18n import set_language, tr  # noqa: E402
from app.models import DanmakuMessage  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.overlay import OverlayWindow  # noqa: E402
from app.ui.preview import build_sample_messages  # noqa: E402
from app.ui.settings_dialog import SettingsDialog  # noqa: E402
from app.ui.style import app_stylesheet  # noqa: E402


def sample_messages(lang: str) -> list[DanmakuMessage]:
    """截图用的样例弹幕，与设置面板预览保持同一套文案。"""
    return build_sample_messages("zh" if lang == "zh" else "ja")


def _temp_dir() -> Path:
    import tempfile

    return Path(tempfile.gettempdir()) / "milky_preview_cfg"


def make_backdrop(width: int, height: int) -> QPixmap:
    """模拟直播画面，用于检查弹幕可读性。"""
    pixmap = QPixmap(width, height)
    painter = QPainter(pixmap)
    gradient = QLinearGradient(0, 0, width, height)
    gradient.setColorAt(0.0, QColor("#1B1140"))
    gradient.setColorAt(0.5, QColor("#4A5FA8"))
    gradient.setColorAt(1.0, QColor("#C86FA8"))
    painter.fillRect(0, 0, width, height, gradient)
    painter.setPen(QColor(255, 255, 255, 30))
    painter.setBrush(QColor(255, 255, 255, 18))
    painter.drawEllipse(int(width * 0.45), int(height * 0.1), int(width * 0.6), int(width * 0.6))
    painter.end()
    return pixmap


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "images"
    lang = sys.argv[2] if len(sys.argv) > 2 else "zh"
    suffix = "" if lang == "zh" else f"_{lang}"
    out_dir.mkdir(parents=True, exist_ok=True)

    app = QApplication(sys.argv)
    app.setStyleSheet(app_stylesheet())
    set_language(lang)
    cfg = AppConfig()
    cfg.window.x, cfg.window.y = 60, 60
    cfg.window.width, cfg.window.height = 540, 940
    cfg.window.click_through = False
    cfg.translation.target_lang = "zh" if lang == "zh" else "ja"

    loader = AvatarLoader()
    overlay = OverlayWindow(cfg, loader)
    overlay.show()
    status_text = (
        f"{tr('status.connected')} · {tr('status.room', room=21452505)}"
        f" · {tr('status.popularity', value='1.2万')}"
    )
    overlay.set_status(status_text)

    for index, message in enumerate(sample_messages(lang)):
        QTimer.singleShot(360 * index, lambda m=message: overlay.add_message(m))

    def shoot() -> None:
        overlay.set_click_through(True)
        overlay.set_status("")
        QApplication.processEvents()
        save_overlay(out_dir / f"overlay_preview{suffix}.png")

        status_text = (
            f"{tr('status.connected')} · {tr('status.room', room=21452505)}"
            f" · {tr('status.popularity', value='1.2万')}"
        )
        overlay.set_status(status_text)
        overlay.set_click_through(False)
        QApplication.processEvents()
        save_overlay(out_dir / f"overlay_edit_mode{suffix}.png")

        dialog = SettingsDialog(cfg, ConfigStore(_temp_dir()), loader)
        dialog.show()
        dialog.resize(1120, 760)
        QApplication.processEvents()
        QTimer.singleShot(900, lambda: finish(dialog))

    def save_overlay(path: Path) -> None:
        backdrop = make_backdrop(overlay.width(), overlay.height())
        painter = QPainter(backdrop)
        overlay.render(painter, overlay.rect().topLeft())
        painter.end()
        backdrop.save(str(path))
        print("saved", path)

    def finish(dialog: SettingsDialog) -> None:
        path = out_dir / f"settings_preview{suffix}.png"
        dialog.grab().save(str(path))
        print("saved", path)

        dialog.tabs.setCurrentIndex(dialog.tabs.count() - 1)  # 关于页
        QApplication.processEvents()
        about_path = out_dir / f"settings_about{suffix}.png"
        dialog.grab().save(str(about_path))
        print("saved", about_path)
        dialog.close()
        overlay.close()
        app.quit()

    QTimer.singleShot(3800, shoot)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
