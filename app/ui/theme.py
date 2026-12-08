"""原生设置控件的颜色转换。"""

from __future__ import annotations

from PySide6.QtGui import QColor


def qcolor(value: str, alpha: int | None = None) -> QColor:
    """字符串 -> QColor，支持 #RRGGBB / #AARRGGBB / 颜色名。"""
    color = QColor(value) if value else QColor("#FFFFFF")
    if not color.isValid():
        color = QColor("#FFFFFF")
    if alpha is not None:
        color.setAlpha(max(0, min(255, int(alpha))))
    return color
