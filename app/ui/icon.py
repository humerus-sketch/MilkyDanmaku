"""应用图标：优先使用 assets/icon.png（角色立绘），缺失时程序化生成。"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

from ..config import resource_dir

_ICON_CACHE: dict[int, QPixmap] = {}


def render_icon(size: int) -> QPixmap:
    """兜底图标：渐变圆角 + 气泡。"""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)

    radius = size * 0.24
    rect = QRectF(0, 0, size, size).adjusted(size * 0.03, size * 0.03, -size * 0.03, -size * 0.03)
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0.0, QColor("#FF7EB3"))
    gradient.setColorAt(0.55, QColor("#7C5CFF"))
    gradient.setColorAt(1.0, QColor("#31C8FF"))
    painter.fillPath(path, QBrush(gradient))

    bubble = QPainterPath()
    bubble_rect = QRectF(size * 0.18, size * 0.22, size * 0.64, size * 0.44)
    bubble.addRoundedRect(bubble_rect, size * 0.13, size * 0.13)
    tail = QPainterPath()
    tail.moveTo(size * 0.34, bubble_rect.bottom() - size * 0.04)
    tail.lineTo(size * 0.30, size * 0.78)
    tail.lineTo(size * 0.48, bubble_rect.bottom() - size * 0.04)
    tail.closeSubpath()
    bubble = bubble.united(tail)
    painter.fillPath(bubble, QColor(255, 255, 255, 240))

    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#5B4BE0"))
    dot = max(1.6, size * 0.06)
    cy = bubble_rect.center().y()
    for index in (-1, 0, 1):
        painter.drawEllipse(
            QPointF(bubble_rect.center().x() + index * dot * 2.4, cy), dot, dot
        )

    painter.setPen(QPen(QColor(255, 255, 255, 90), max(1.0, size * 0.012)))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(path)
    painter.end()
    return pixmap


def logo_pixmap(size: int = 128) -> QPixmap:
    """角色图标（带圆角）；优先读取打包/源码目录下的 assets/icon.png。"""
    size = max(8, int(size))
    cached = _ICON_CACHE.get(size)
    if cached is not None:
        return cached
    source = resource_dir() / "assets" / "icon.png"
    pixmap = QPixmap(str(source)) if source.exists() else QPixmap()
    if pixmap.isNull():
        result = render_icon(size)
    else:
        scaled = pixmap.scaled(
            size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )
        result = QPixmap(size, size)
        result.fill(Qt.transparent)
        painter = QPainter(result)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, size, size), size * 0.2, size * 0.2)
        painter.setClipPath(clip)
        painter.drawPixmap(
            int((size - scaled.width()) / 2), int((size - scaled.height()) / 2), scaled
        )
        painter.end()
    _ICON_CACHE[size] = result
    return result


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(logo_pixmap(size))
    return icon
