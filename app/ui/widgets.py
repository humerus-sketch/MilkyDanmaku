"""设置面板使用的自定义控件。"""

from __future__ import annotations

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QCheckBox,
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .theme import qcolor


class _ColorDot(QAbstractButton):
    """一个可点的预设色圆点，选中时描一圈蓝边。"""

    picked = Signal(str)

    def __init__(self, color: str, size: int = 18, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = color
        self._size = size
        self._selected = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(color)
        self.clicked.connect(lambda: self.picked.emit(self._color))

    def set_selected(self, flag: bool) -> None:
        if self._selected != flag:
            self._selected = flag
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(1.5, 1.5, self._size - 3.0, self._size - 3.0)
        if self._selected:
            painter.setPen(QPen(QColor("#2F6FEB"), 2.0))
        else:
            painter.setPen(QPen(QColor(0, 0, 0, 45), 1.0))
        painter.setBrush(qcolor(self._color))
        painter.drawEllipse(rect)
        painter.end()


class ColorButton(QWidget):
    """颜色选择：左边是当前色块，右边一排预设色点，点一下就换。"""

    color_changed = Signal(str)
    PRESETS = (
        "#FFFFFF",
        "#FFD25F",
        "#7FD8FF",
        "#FF9BD2",
        "#FFC94D",
        "#8FE3FF",
        "#B8B8B8",
        "#20242C",
    )

    def __init__(self, value: str = "#FFFFFF", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._value = value or "#FFFFFF"
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self._chip = QPushButton(self)
        self._chip.setFixedHeight(26)
        self._chip.setMinimumWidth(96)
        self._chip.setCursor(Qt.PointingHandCursor)
        self._chip.clicked.connect(self._pick)
        layout.addWidget(self._chip, 0)
        layout.addSpacing(4)
        self._dots: list[_ColorDot] = []
        for preset in self.PRESETS:
            dot = _ColorDot(preset, 18, self)
            dot.picked.connect(self._use_preset)
            layout.addWidget(dot)
            self._dots.append(dot)
        layout.addStretch(1)
        self._refresh()

    @property
    def value(self) -> str:
        return self._value

    def set_value(self, value: str) -> None:
        self._value = value or "#FFFFFF"
        self._refresh()

    def _use_preset(self, color: str) -> None:
        if color.upper() == self._value.upper():
            return
        self._value = color.upper()
        self._refresh()
        self.color_changed.emit(self._value)

    def _refresh(self) -> None:
        color = qcolor(self._value)
        bright = (color.red() * 299 + color.green() * 587 + color.blue() * 114) / 1000 > 150
        text_color = "#111111" if bright else "#FFFFFF"
        self._chip.setText(self._value.upper())
        self._chip.setStyleSheet(
            f"QPushButton {{ background-color: {self._value}; color: {text_color};"
            " border: 1px solid rgba(0,0,0,45); border-radius: 6px; padding: 2px 8px;"
            " font-size: 11px; }}"
        )
        upper = self._value.upper()
        for dot in self._dots:
            dot.set_selected(dot._color.upper() == upper)

    def _pick(self) -> None:
        color = QColorDialog.getColor(qcolor(self._value), self, "Color")
        if color.isValid():
            self._value = color.name().upper()
            self._refresh()
            self.color_changed.emit(self._value)


class Switch(QCheckBox):
    """复选框的自绘版本：轨道 + 圆钮，带过渡动画。

    API 与 QCheckBox 完全一致（isChecked/setChecked/toggled），
    所以调用处只要把类名换掉即可。文字画在开关右侧，整行都能点。
    """

    TRACK_W = 30.0
    TRACK_H = 17.0
    KNOB = 13.0
    GAP = 9.0

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self._knob_pos = 1.0 if self.isChecked() else 0.0
        self._anim = QPropertyAnimation(self, b"knobPos", self)
        self._anim.setDuration(110)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._slide)

    def _get_pos(self) -> float:
        return self._knob_pos

    def _set_pos(self, value: float) -> None:
        self._knob_pos = float(value)
        self.update()

    knobPos = Property(float, _get_pos, _set_pos)

    def _slide(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._knob_pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def sizeHint(self) -> QSize:  # noqa: N802
        width = self.TRACK_W
        if self.text():
            width += self.GAP + self.fontMetrics().horizontalAdvance(self.text())
        return QSize(int(width) + 4, max(24, int(self.TRACK_H) + 9))

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        height = float(self.height())
        top = (height - self.TRACK_H) / 2.0
        enabled = self.isEnabled()
        if self.isChecked():
            track = QColor("#2F6FEB") if enabled else QColor("#B7C8E6")
        else:
            track = QColor("#CBD5E1") if enabled else QColor("#E4E8EF")
        if enabled and self.underMouse():
            track = track.lighter(107)

        painter.setPen(Qt.NoPen)
        painter.setBrush(track)
        radius = self.TRACK_H / 2.0
        painter.drawRoundedRect(QRectF(0.0, top, self.TRACK_W, self.TRACK_H), radius, radius)

        travel = self.TRACK_W - self.KNOB - 4.0
        knob_x = 2.0 + self._knob_pos * travel
        knob_y = top + (self.TRACK_H - self.KNOB) / 2.0
        painter.setBrush(QColor("#FFFFFF"))
        painter.drawEllipse(QRectF(knob_x, knob_y, self.KNOB, self.KNOB))

        text = self.text()
        if text:
            painter.setPen(QColor("#1F2937") if enabled else QColor("#9AA3B2"))
            text_x = self.TRACK_W + self.GAP
            painter.drawText(
                QRectF(text_x, 0.0, float(self.width()) - text_x - 2.0, height),
                Qt.AlignVCenter | Qt.AlignLeft,
                text,
            )
        painter.end()


class SlimSlider(QSlider):
    """细轨滑块：轨道 4px、圆钮 14px，拖动时数值气泡跟着圆钮走。"""

    TRACK_H = 4.0
    KNOB = 12.0
    HEIGHT = 28

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(Qt.Horizontal, parent)
        self.setFixedHeight(self.HEIGHT)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)
        self._hover = False
        self._dragging = False

    def _center_y(self) -> float:
        # 上半部留给数值气泡，轨道压在下沿
        return float(self.HEIGHT) - 7.0

    def _ratio(self) -> float:
        low, high = self.minimum(), self.maximum()
        if high <= low:
            return 0.0
        return max(0.0, min(1.0, (self.value() - low) / float(high - low)))

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        width = float(self.width())
        left = self.KNOB / 2.0
        right = width - self.KNOB / 2.0
        span = max(1.0, right - left)
        center_x = left + self._ratio() * span
        center_y = self._center_y()

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#E3EAF4"))
        painter.drawRoundedRect(
            QRectF(left, center_y - self.TRACK_H / 2.0, span, self.TRACK_H), 2.0, 2.0
        )
        painter.setBrush(QColor("#2F6FEB") if self.isEnabled() else QColor("#A9C0E8"))
        painter.drawRoundedRect(
            QRectF(left, center_y - self.TRACK_H / 2.0, max(0.0, center_x - left), self.TRACK_H),
            2.0,
            2.0,
        )

        diameter = 16.0 if (self._hover or self._dragging) else 14.0
        painter.setBrush(QColor("#FFFFFF"))
        painter.setPen(QPen(QColor("#2F6FEB"), 2.0))
        painter.drawEllipse(QPointF(center_x, center_y), diameter / 2.0, diameter / 2.0)

        if self._dragging:
            self._paint_bubble(painter, center_x, str(self.value()))
        painter.end()

    def _paint_bubble(self, painter: QPainter, center_x: float, text: str) -> None:
        font = QFont(self.font())
        font.setPixelSize(11)
        painter.setFont(font)
        text_w = float(painter.fontMetrics().horizontalAdvance(text))
        bubble_w = text_w + 12.0
        bubble_h = 16.0
        bubble_x = max(0.0, min(center_x - bubble_w / 2.0, float(self.width()) - bubble_w))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#1F2937"))
        painter.drawRoundedRect(QRectF(bubble_x, 0.0, bubble_w, bubble_h), 4.0, 4.0)
        tip = QPolygonF(
            [
                QPointF(center_x - 3.0, bubble_h),
                QPointF(center_x + 3.0, bubble_h),
                QPointF(center_x, bubble_h + 3.0),
            ]
        )
        painter.drawPolygon(tip)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(QRectF(bubble_x, 0.0, bubble_w, bubble_h), Qt.AlignCenter, text)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._dragging = False
        self.update()
        super().mouseReleaseEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)


class SliderSpin(QWidget):
    """滑块 + 数字框组合。"""

    value_changed = Signal(int)

    def __init__(
        self,
        minimum: int,
        maximum: int,
        value: int,
        step: int = 1,
        suffix: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.slider = SlimSlider(self)
        self.slider.setRange(minimum, maximum)
        self.slider.setSingleStep(step)
        self.slider.setPageStep(max(step, (maximum - minimum) // 10))
        self.slider.setValue(value)
        self.spin = QSpinBox(self)
        self.spin.setRange(minimum, maximum)
        self.spin.setSingleStep(step)
        self.spin.setValue(value)
        if suffix:
            self.spin.setSuffix(suffix)
        self.spin.setFixedWidth(64)
        self.spin.setAlignment(Qt.AlignCenter)
        # 用 QSS 把上下按钮收成 0 宽：换成 setButtonSymbols(NoButtons) 会让
        # QSpinBox 内部 lineEdit 宽度算成 1px，数字直接看不见
        self.spin.setStyleSheet(
            "QSpinBox { border: none; border-radius: 6px; background: #F1F5FB;"
            " padding: 3px 4px; color: #1F2937; font-size: 12px; }"
            "QSpinBox:focus { background: #E6F1FB; }"
            "QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: none; }"
            "QSpinBox::up-arrow, QSpinBox::down-arrow { width: 0px; height: 0px; }"
        )
        layout.addWidget(self.slider, 1)
        layout.addWidget(self.spin, 0)
        self.slider.valueChanged.connect(self._on_slider)
        self.spin.valueChanged.connect(self._on_spin)

    def _on_slider(self, value: int) -> None:
        if self.spin.value() != value:
            self.spin.blockSignals(True)
            self.spin.setValue(value)
            self.spin.blockSignals(False)
        self.value_changed.emit(value)

    def _on_spin(self, value: int) -> None:
        if self.slider.value() != value:
            self.slider.blockSignals(True)
            self.slider.setValue(value)
            self.slider.blockSignals(False)
        self.value_changed.emit(value)

    def value(self) -> int:
        return self.spin.value()

    def set_value(self, value: int) -> None:
        self.spin.setValue(value)
        self.slider.setValue(value)


class HotkeyEdit(QLineEdit):
    """按下按键组合即可录入快捷键。"""

    def __init__(self, sequence: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setPlaceholderText("—")
        self.setObjectName("keycap")
        self.setMaximumWidth(150)
        self.setMinimumHeight(26)
        self.setText(sequence)
        self.setAlignment(Qt.AlignCenter)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key_Backspace, Qt.Key_Delete, Qt.Key_Clear):
            self.setText("")
            return
        if key in (Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta):
            return
        modifiers = event.modifiers()
        sequence = QKeySequence(modifiers | key).toString()
        if not sequence:
            return
        # 字母/数字键必须搭配修饰键，避免全局抢占输入
        if len(sequence) == 1 and not (modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)):
            return
        self.setText(sequence)

    def sequence(self) -> str:
        return self.text().strip()


def make_swatch(color: str, size: int = 16) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(qcolor(color))
    painter.drawRoundedRect(0, 0, size, size, 4, 4)
    painter.end()
    return QIcon(pixmap)


def make_search_icon(size: int = 14, color: str = "#9AA3B2") -> QIcon:
    """放大镜图标：搜索框左侧那个位置，不画的话会留一块空白。"""
    scale = 2
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.setDevicePixelRatio(float(scale))
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    pen = QPen(qcolor(color))
    pen.setWidthF(1.6)
    painter.setPen(pen)
    radius = size * 0.30
    center = size * 0.42
    painter.drawEllipse(QPointF(center, center), radius, radius)
    painter.drawLine(
        QPointF(center + radius * 0.70, center + radius * 0.70),
        QPointF(size * 0.92, size * 0.92),
    )
    painter.end()
    return QIcon(pixmap)


def bold_font(widget: QWidget, size: int = 10) -> None:
    font = QFont()
    font.setBold(True)
    font.setPixelSize(size)
    widget.setFont(font)


class _FoldArrow(QWidget):
    """分组标题右侧的小三角，自绘（用 QLabel 显示 ◆ 会被布局宽度裁掉）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(14, 14)
        self._open = True

    def set_open(self, flag: bool) -> None:
        if self._open != flag:
            self._open = flag
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#9AA3B2"))
        cx, cy = 7.0, 7.0
        if self._open:
            points = [QPointF(cx - 4.5, cy - 2.5), QPointF(cx + 4.5, cy - 2.5), QPointF(cx, cy + 3.0)]
        else:
            points = [QPointF(cx - 2.5, cy - 4.5), QPointF(cx + 3.0, cy), QPointF(cx - 2.5, cy + 4.5)]
        painter.drawPolygon(QPolygonF(points))
        painter.end()


class SectionTitle(QWidget):
    """分组标题：粗体文字 + 一条细分割线，点一下可以收起这一组。

    不用「QLabel 加 border-bottom」是因为 QLabel 背景透明时那根线在部分
    主题下画不出来，单独放一个 1px 的 QFrame 更稳。
    """

    def __init__(self, text: str) -> None:
        super().__init__()
        self._collapsed = False
        self._form = None
        self._start = 0
        self._end = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 16, 0, 4)
        outer.setSpacing(6)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(6)
        self._label = QLabel(text)
        self._label.setObjectName("sectionTitleText")
        bold_font(self._label, 13)
        head.addWidget(self._label)
        head.addStretch(1)
        self._arrow = _FoldArrow(self)
        head.addWidget(self._arrow)
        outer.addLayout(head)

        line = QFrame()
        line.setObjectName("sectionLine")
        line.setFixedHeight(1)
        outer.addWidget(line)

    def bind_rows(self, form, start: int, end: int) -> None:
        """记住自己管辖的表单行区间，折叠时整段隐藏。"""
        self._form = form
        self._start = start
        self._end = end

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    def set_collapsed(self, flag: bool) -> None:
        if self._form is None:
            return
        self._collapsed = bool(flag)
        self._arrow.set_open(not flag)
        for row in range(self._start, self._end):
            self._form.setRowVisible(row, not flag)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self._form is not None:
            self.set_collapsed(not self._collapsed)
        super().mousePressEvent(event)


def section_title(text: str) -> QWidget:
    return SectionTitle(text)


__all__ = [
    "ColorButton",
    "SliderSpin",
    "SlimSlider",
    "Switch",
    "HotkeyEdit",
    "make_search_icon",
    "make_swatch",
    "section_title",
    "QSize",
]
