"""文字排版与描边/阴影绘制（支持弹幕表情图片内联）。"""

from __future__ import annotations

import math
import re

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPixmap,
    QTextCharFormat,
    QTextLayout,
    QTextLine,
    QTextOption,
)

# 正文里的表情占位符，例如 [鬼魂] / [比心] / [2026嘉然的画册_顿悟]
EMOTE_RE = re.compile(r"\[[^\[\]\s]{1,24}\]")
# 独立的 QTextLayout 不为图片对象测宽，使用透明字符保留图片位置。
_IMAGE_SLOT = "\u25a1"
_WRAP_OPPORTUNITY = "\u200b"


class TextBlock:
    """自动换行的文本块，支持描边与阴影绘制，可内联图片（表情）。

    images 为 [(字符位置, QPixmap, 宽, 高, 占位宽)]，对应文本里的占位符。
    隐藏字符的字距根据图片宽度设置，QTextLayout 据此换行。
    图片在文字画完后按行内坐标绘制一次。
    """

    __slots__ = ("layout", "lines", "rows", "width", "height", "line_spacing", "text")

    def __init__(
        self,
        text: str,
        font: QFont,
        width: float,
        line_spacing: int = 0,
        images: list[tuple[int, QPixmap, float, float, float]] | None = None,
    ) -> None:
        self.text = text or ""
        self.width = max(1.0, float(width))
        self.line_spacing = max(0, int(line_spacing))
        self.layout = QTextLayout(self.text, font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.layout.setTextOption(option)
        self.layout.setCacheEnabled(True)

        images = images or []
        if images:
            ranges = []
            slot_advance = max(1.0, QFontMetricsF(font).horizontalAdvance(_IMAGE_SLOT))
            for pos, _pixmap, _img_w, _img_h, slot_w in images:
                fmt = QTextCharFormat()
                fmt.setForeground(QBrush(Qt.transparent))
                fmt.setFontLetterSpacingType(QFont.SpacingType.PercentageSpacing)
                fmt.setFontLetterSpacing(100.0 * slot_w / slot_advance)
                rng = QTextLayout.FormatRange()
                rng.start = pos
                rng.length = 1
                rng.format = fmt
                ranges.append(rng)
            self.layout.setFormats(ranges)

        self.lines = []
        self.rows = []  # [(QTextLine, 该行实际高度, [(行内 x, pixmap, w, h)])]
        self.layout.beginLayout()
        y = 0.0
        while True:
            line = self.layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(self.width)
            # 不调用 setPosition：QTextLine.draw(pos) 会叠加行内位置，
            # 行内偏移保持 0，由绘制阶段统一按 cursor 逐行推进（可控制行距）。
            self.lines.append(line)

            start = line.textStart()
            end = start + line.textLength()
            items: list[tuple[float, QPixmap, float, float]] = []
            row_h = line.height()
            for pos, pixmap, img_w, img_h, slot_w in images:
                if start <= pos < end:
                    leading = line.cursorToX(pos, QTextLine.Edge.Leading)[0]
                    trailing = line.cursorToX(pos, QTextLine.Edge.Trailing)[0]
                    x_off = min(leading, trailing) + (slot_w - img_w) / 2.0
                    items.append((x_off, pixmap, img_w, img_h))
                    row_h = max(row_h, float(img_h))
            self.rows.append((line, row_h, items))
            y += row_h + self.line_spacing
        self.layout.endLayout()
        self.height = max(0.0, y - self.line_spacing) if self.rows else 0.0

    # ------------------------------------------------------------------
    def natural_width(self, limit: float) -> float:
        longest = 0.0
        for line, _h, items in self.rows:
            extent = float(line.naturalTextWidth())
            for x_off, _pixmap, img_w, _img_h in items:
                extent = max(extent, x_off + img_w)
            longest = max(longest, extent)
        return min(float(limit), longest)

    def draw(
        self,
        painter: QPainter,
        x: float,
        y: float,
        color: QColor,
        outline: QColor | None = None,
        outline_width: float = 0,
        shadow: QColor | None = None,
        shadow_offset: float = 0,
    ) -> None:
        if not self.rows:
            return
        cursor = y
        for line, row_h, items in self.rows:
            pos = QPointF(x, cursor + (row_h - line.height()) / 2.0)
            # 阴影 / 描边对所有行统一处理
            if shadow is not None and shadow_offset:
                painter.setPen(shadow)
                line.draw(painter, pos + QPointF(shadow_offset, shadow_offset))
            if outline is not None and outline_width > 0:
                painter.setPen(outline)
                radius = float(outline_width)
                for index in range(12):
                    angle = index * math.pi / 6.0
                    offset = QPointF(math.cos(angle) * radius, math.sin(angle) * radius)
                    line.draw(painter, pos + offset)
            painter.setPen(color)
            line.draw(painter, pos)

            for x_off, pixmap, img_w, img_h in items:
                painter.drawPixmap(
                    QRectF(x + x_off, cursor + (row_h - img_h) / 2.0, img_w, img_h),
                    pixmap, QRectF(pixmap.rect()),
                )
            cursor += row_h + self.line_spacing


class BodyBlock:
    """弹幕正文：把 `[表情名]` 换成图片，其余文字照常排版。

    表情图还没下载完时保留 `[名字]` 文字，等图片到位后由列表重渲染。
    """

    __slots__ = ("height", "_impl", "_has_image", "_font", "_first_char")

    def __init__(
        self,
        text: str,
        font: QFont,
        width: float,
        line_spacing: int = 0,
        emotes: dict | None = None,
        pixmaps: dict | None = None,
        emote_size=None,
    ) -> None:
        text = text or ""
        text = text.replace("\r\n", "\u2028").replace("\r", "\u2028").replace("\n", "\u2028")
        prepared, images = _prepare(
            text, emotes or {}, pixmaps or {}, emote_size,
            max_width=max(1.0, float(width)),
            gap=max(2.0, float(font.pixelSize() or 12) * 0.10),
        )
        self._has_image = bool(images)
        self._impl = TextBlock(prepared, font, width, line_spacing, images)
        self.height = self._impl.height
        self._font = font
        self._first_char = _first_ink_char(text)

    @property
    def line_count(self) -> int:
        return len(self._impl.rows)

    @property
    def is_rich(self) -> bool:
        return self._has_image

    def first_ink(self) -> float:
        """首字墨迹的左偏移（像素）。

        假名、汉字、拉丁字母在字体里预留的左侧留白并不一样：
        22px 字号下「こ」是 3.7px、「这」只有 0.25px。两行都按排版起点对齐时，
        中文首字会明显比日文首字往左突出，拿这个差值补偿就能视觉对齐。
        """
        if not self._first_char:
            return 0.0
        return float(QFontMetricsF(self._font).tightBoundingRect(self._first_char).left())

    def natural_width(self, limit: float) -> float:
        return self._impl.natural_width(limit)

    def draw(
        self,
        painter: QPainter,
        x: float,
        y: float,
        color: QColor,
        outline: QColor | None = None,
        outline_width: float = 0,
        shadow: QColor | None = None,
        shadow_offset: float = 0,
    ) -> None:
        self._impl.draw(painter, x, y, color, outline, outline_width, shadow, shadow_offset)


def _first_ink_char(text: str) -> str:
    """首行的第一个可见字符。前导空白跳过；以表情开头时放弃补偿。"""
    for ch in text or "":
        if ch == "\ufffc":
            return ""
        if not ch.isspace():
            return ch
    return ""


def _prepare(
    text: str,
    emotes: dict,
    pixmaps: dict,
    emote_size,
    *,
    max_width: float,
    gap: float,
) -> tuple[str, list[tuple[int, QPixmap, float, float, float]]]:
    """把可用的 `[名字]` 换成占位符并返回图片规格；没有可用表情时原样返回。

    图片两侧可换行，预留的间距和图片合计不超过正文宽度。
    """
    if not text or not emotes:
        return text, []
    out: list[str] = []
    images: list[tuple[int, QPixmap, float, float, float]] = []
    last = 0
    length = 0
    gap = min(gap, max_width / 8.0)
    for match in EMOTE_RE.finditer(text):
        key = match.group(0)
        emote = emotes.get(key)
        if emote is None:
            continue
        pixmap = pixmaps.get(key)
        if pixmap is None or pixmap.isNull():
            continue
        width, height = emote_size(emote) if emote_size else (emote.width, emote.height)
        if width <= 0 or height <= 0:
            continue
        scale = min(1.0, (max_width - gap) / width)
        width *= scale
        height *= scale
        segment = text[last:match.start()]
        out.append(segment + _WRAP_OPPORTUNITY)
        # QTextLayout 使用 UTF-16 位置，非 BMP 字符在 Qt 中占两个单元。
        length += len(segment.encode("utf-16-le", errors="surrogatepass")) // 2 + 1
        images.append((length, pixmap, width, height, width + gap))
        out.append(_IMAGE_SLOT + _WRAP_OPPORTUNITY)
        length += 2
        last = match.end()
    if not images:
        return text, []
    out.append(text[last:])
    return "".join(out), images


def measure(text: str, font: QFont, width: float, line_spacing: int = 0) -> tuple[QTextLayout, float]:
    block = TextBlock(text, font, width, line_spacing)
    return block.layout, block.height


def elide(text: str, font: QFont, width: float) -> str:
    metrics = QFontMetricsF(font)
    if metrics.horizontalAdvance(text) <= width:
        return text
    return metrics.elidedText(text, Qt.ElideRight, int(width))


def size_hint(text: str, font: QFont, line_spacing: int = 0) -> QSizeF:
    block = TextBlock(text, font, 10000, line_spacing)
    return QSizeF(block.layout.boundingRect().width(), block.height)
