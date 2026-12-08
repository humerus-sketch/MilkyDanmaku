"""观众侧 OBS 画面的边角和分区标记，所有坐标使用弹幕视图的逻辑像素。"""

from __future__ import annotations

from PySide6.QtCore import QLineF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen


def _accent(primary: str, key: QColor) -> QColor:
    """标记色接近自定义抠像色时换用高反差的中性色。"""
    color = QColor(primary)
    distance = max(abs(a - b) for a, b in zip(color.getRgb()[:3], key.getRgb()[:3]))
    if distance >= 90:
        return color
    return QColor("#F6F4FF" if key.lightness() < 150 else "#28344D")


def paint_stream_hud(
    painter: QPainter, width: float, height: float, *,
    chat_top: float = 0.0, key_color: str = "#000000",
) -> None:
    """上方角标随互动分区出现，下方角标标出实时弹幕进入的位置。"""
    if width < 80 or height < 70:
        return
    key = QColor(key_color)
    if not key.isValid():
        key = QColor("#000000")
    chat_color = _accent("#7AD9F6", key)
    event_color = _accent("#F8BD76", key)
    left, right = 3.5, width - 3.5
    top, bottom = 3.5, height - 3.5
    span = min(36.0, width * 0.10)
    has_events = 0.0 < chat_top < bottom
    painter.save()
    try:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(Qt.NoBrush)
        pen = QPen(chat_color, 2.0, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin)
        painter.setPen(pen)

        # 弹幕从下方进入。折线收在底边，气泡可一直排到窗口左右两侧。
        corner = QPainterPath()
        corner.moveTo(right, bottom - 15.0)
        corner.lineTo(right, bottom - 6.0)
        corner.lineTo(right - 6.0, bottom)
        corner.lineTo(right - span, bottom)
        painter.drawPath(corner)
        painter.drawLine(QLineF(left, bottom, left + 9.0, bottom))

        if has_events:
            # 互动区只占用顶部；短分隔刻度跟随实际分区边界移动。
            pen.setColor(event_color)
            painter.setPen(pen)
            corner = QPainterPath()
            corner.moveTo(left, top + 16.0)
            corner.lineTo(left, top + 6.0)
            corner.lineTo(left + 6.0, top)
            corner.lineTo(left + span, top)
            painter.drawPath(corner)
            painter.drawLine(QLineF(right - 8.0, top, right, top))
            painter.drawLine(QLineF(left, chat_top - 8.0, left, chat_top - 3.0))
            pen.setColor(chat_color)
            painter.setPen(pen)
            painter.drawLine(QLineF(left, chat_top + 3.0, left, chat_top + 8.0))
    finally:
        painter.restore()
