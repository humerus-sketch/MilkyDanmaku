"""全局界面样式（浅色主题，跟随系统字体）。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication


def _chevron_png(target: Path, color: str = "#6b7686") -> bool:
    """画一张下拉箭头（2 倍尺寸，QSS 里再缩一半，避免模糊）。"""
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        pixmap = QPixmap(20, 14)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        painter.drawPolygon(
            QPolygonF([QPointF(4.0, 4.5), QPointF(16.0, 4.5), QPointF(10.0, 10.0)])
        )
        painter.end()
        return bool(pixmap.save(str(target)))
    except Exception:  # noqa: BLE001
        return False


def _arrow_icon() -> str:
    """下拉箭头的绝对路径（正斜杠）。

    QComboBox 一旦被 QSS 设了圆角边框，原生箭头就不画了，只能用图片补；
    url 用绝对路径才不会受打包后的工作目录影响。
    """
    try:
        from ..config import app_home

        path = app_home() / "ui_chevron_down.png"
        if not path.is_file() or path.stat().st_size == 0:
            if not _chevron_png(path):
                return ""
        return str(path).replace("\\", "/")
    except Exception:  # noqa: BLE001
        return ""


def install(app: QApplication, font_family: str = "Microsoft YaHei UI") -> None:
    """装上全局样式表，启动时调一次即可。"""
    app.setStyleSheet(app_stylesheet(font_family, _arrow_icon()))


def app_stylesheet(font_family: str = "Microsoft YaHei UI", arrow: str = "") -> str:
    arrow_rule = (
        "QComboBox::down-arrow { image: url(%s); width: 10px; height: 7px; }" % arrow
        if arrow
        else ""
    )
    return f"""
    QWidget {{
        font-family: "{font_family}", "PingFang SC", "Noto Sans CJK SC", sans-serif;
        font-size: 12px;
        color: #1f2937;
    }}
    QDialog {{
        background: #f7f9fc;
    }}
    QTabWidget::pane {{
        border: none;
        background: transparent;
        top: 0px;
    }}
    QTabBar {{
        background: #f7f9fc;
    }}
    QTabBar::tab {{
        width: 106px;
        height: 34px;
        padding-left: 15px;
        margin: 1px 0;
        border: none;
        border-left: 3px solid transparent;
        border-radius: 7px;
        color: #5b6675;
        text-align: left;
    }}
    QTabBar::tab:hover {{
        background: #eef4ff;
        color: #2563eb;
    }}
    QTabBar::tab:selected {{
        background: #ffffff;
        border-left: 3px solid #2563eb;
        color: #1d4ed8;
        font-weight: 600;
    }}
    QWidget#settingsPage {{
        background: #ffffff;
        border: 1px solid #e9edf3;
        border-radius: 10px;
    }}
    QWidget#settingsPage QLabel {{
        color: #6b7686;
        font-size: 11px;
        /* 标签列比控件列左移了 12px（WrapAllRows 的字段缩进），补齐才对齐；
           上边距 10px 让标签往下靠自己的控件，不至于跟上一项黏在一起 */
        padding-left: 12px;
        padding-top: 10px;
    }}
    QListWidget#settingsNav {{
        background: #f7f9fc;
        border: none;
        border-radius: 10px;
        padding: 6px;
        outline: none;
    }}
    QListWidget#settingsNav::item {{
        height: 34px;
        padding-left: 12px;
        border-radius: 7px;
        border-left: 3px solid transparent;
        color: #5b6675;
    }}
    QListWidget#settingsNav::item:hover {{
        background: #eef4ff;
        color: #2563eb;
    }}
    QListWidget#settingsNav::item:selected {{
        background: #e6f1fb;
        border-left: 3px solid #2563eb;
        color: #1d4ed8;
        font-weight: 600;
    }}
    QWidget#settingsPage QLabel#sectionTitleText {{
        color: #1f2937;
        font-size: 13px;
        font-weight: 600;
        background: transparent;
    }}
    QLabel#sectionArrow {{
        padding: 0;
        color: #9aa3b2;
        font-size: 12px;
    }}
    QFrame#sectionLine {{
        background: #e9eef6;
        border: none;
    }}
    QLineEdit#searchBox {{
        padding: 6px 10px 6px 28px;
        border: 1px solid #dfe5ee;
        border-radius: 9px;
        background: #ffffff;
        color: #1f2937;
    }}
    QLineEdit#searchBox:focus {{
        border-color: #7aa7f0;
    }}
    QLineEdit#keycap {{
        border: 1px solid #cbd5e1;
        border-bottom: 2px solid #b8c4d4;
        border-radius: 6px;
        background: #fbfcfe;
        color: #1f2937;
        font-size: 12px;
        padding: 3px 0;
    }}
    QLineEdit#keycap:focus {{
        border-color: #7aa7f0;
        border-bottom-color: #7aa7f0;
        background: #ffffff;
    }}
    QPushButton {{
        padding: 6px 14px;
        border: 1px solid #d3dcea;
        border-radius: 7px;
        background: #ffffff;
        color: #1f2937;
    }}
    QPushButton:hover {{
        background: #f0f6ff;
        border-color: #9dbcf5;
    }}
    QPushButton:pressed {{
        background: #e3edff;
    }}
    QPushButton:default {{
        background: #2563eb;
        border-color: #2563eb;
        color: #ffffff;
        font-weight: 600;
    }}
    QPushButton:default:hover {{
        background: #1d4ed8;
    }}
    QPushButton:disabled {{
        color: #9aa5b4;
        background: #f1f4f9;
    }}
    QLineEdit, QSpinBox, QDoubleSpinBox {{
        padding: 4px 8px;
        border: 1px solid #d3dcea;
        border-radius: 7px;
        background: #ffffff;
        selection-background-color: #bfdbfe;
        selection-color: #111827;
    }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border-color: #7aa7f0;
    }}
    QSpinBox::up-button, QSpinBox::down-button,
    QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
        width: 0px;
        border: none;
    }}
    QSpinBox::up-arrow, QSpinBox::down-arrow,
    QDoubleSpinBox::up-arrow, QDoubleSpinBox::down-arrow {{
        width: 0px;
        height: 0px;
    }}
    QComboBox {{
        padding: 3px 6px;
        min-height: 22px;
        background: #ffffff;
        border: 1px solid #d3dcea;
        border-radius: 7px;
    }}
    QComboBox::drop-down {{
        border: none;
        width: 18px;
    }}
    {arrow_rule}
    QComboBox QAbstractItemView {{
        border: 1px solid #d3dcea;
        selection-background-color: #e0ecff;
        selection-color: #111827;
        outline: none;
    }}
    QCheckBox {{
        spacing: 7px;
    }}
    QSlider::groove:horizontal {{
        height: 4px;
        border-radius: 2px;
        background: #dfe6f1;
    }}
    QSlider::sub-page:horizontal {{
        background: #7aa7f0;
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        width: 13px;
        margin: -6px 0;
        border-radius: 7px;
        background: #2563eb;
    }}
    QScrollArea {{
        background: transparent;
    }}
    QScrollBar:vertical {{
        width: 9px;
        background: transparent;
    }}
    QScrollBar::handle:vertical {{
        background: #cdd7e5;
        border-radius: 4px;
        min-height: 24px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: #aebbd0;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        height: 0;
    }}
    QLabel {{
        background: transparent;
    }}
    QMenu {{
        background: #ffffff;
        border: 1px solid #d3dcea;
        border-radius: 8px;
        padding: 5px;
    }}
    QMenu::item {{
        padding: 6px 22px 6px 14px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{
        background: #e8f1ff;
        color: #1d4ed8;
    }}
    QMenu::separator {{
        height: 1px;
        background: #e8edf5;
        margin: 4px 8px;
    }}
    QToolTip {{
        background: #1f2937;
        color: #ffffff;
        border: none;
        padding: 5px 8px;
        border-radius: 5px;
    }}
    """
