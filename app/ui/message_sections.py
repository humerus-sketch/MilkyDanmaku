"""主播置顶与推流端互动栏的紧凑布局，所有尺寸均为视图逻辑像素。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPixmap

from ..config import AppConfig
from ..i18n import tr
from ..models import KIND_DANMAKU, KIND_SUPER_CHAT, DanmakuMessage
from .renderer import badge_text, content_text, draw_paid_effect, paid_effect_duration, trans_windows


@dataclass(frozen=True)
class Notice:
    message: DanmakuMessage
    born: float


@dataclass(frozen=True)
class MessageSection:
    notice: Notice
    rect: QRectF
    others: int = 0


def _body_font(cfg: AppConfig, size: float | None = None) -> QFont:
    font = QFont(cfg.appearance.font_family)
    normal = max(12, min(28, cfg.appearance.font_size))
    font.setPixelSize(max(1, round(normal if size is None else min(size, normal))))
    return font


def _body_text(msg: DanmakuMessage, target: str, cfg: AppConfig) -> list[str]:
    translation = _translation(msg, target, cfg.translation.split_windows)
    return [text for text in (content_text(msg), translation) if text]


def _text_height(metrics: QFontMetricsF, width: float, text: str) -> float:
    if not text:
        return 0.0
    bounds = metrics.boundingRect(QRectF(0, 0, max(1.0, width), 8192), Qt.TextWrapAnywhere, text)
    return max(metrics.height(), bounds.height())


def layout_sections(
    messages: list[tuple[Notice, int]], width: float, height: float, inset: float, cfg: AppConfig, target: str,
) -> list[MessageSection]:
    if not messages or height <= inset or width < 20:
        return []
    available = height - inset
    margin = min(12.0, max(4.0, width * 0.026))
    gap = min(5.0, available * 0.015)
    # 小窗压缩成单行，始终留出下半部给滚动弹幕。
    budget = available * 0.56 - gap * (len(messages) + 1)
    if budget <= 0:
        return []
    metrics = QFontMetricsF(_body_font(cfg))
    heights = []
    for notice, _ in messages:
        msg = notice.message
        body_width = width - 2 * margin - 14
        if cfg.appearance.show_emotes and msg.emoji_img_url:
            body_width -= 39.0
        text_height = sum(_text_height(metrics, body_width, text) for text in _body_text(msg, target, cfg))
        footer = 10.0 if cfg.appearance.paid_entry_effect and msg.is_special() else 0.0
        heights.append(24.0 + max(metrics.height(), text_height) + footer)
    base = min(25.0, budget / len(messages))
    extra = sum(h - base for h in heights)
    scale = min(1.0, max(0.0, (budget - base * len(messages)) / max(1.0, extra)))
    y = inset + gap
    sections = []
    for (notice, others), preferred in zip(messages, heights):
        rect = QRectF(margin, y, width - 2 * margin, base + (preferred - base) * scale)
        sections.append(MessageSection(notice, rect, others))
        y = rect.bottom() + gap
    return sections


def _translation(msg: DanmakuMessage, target: str, split: bool) -> str:
    primary = msg.translated or msg.translations.get("ja") or msg.translations.get("zh", "")
    if split and msg.translations:
        return msg.translations.get("ja" if target == "main" else "zh", "")
    windows = trans_windows(msg.trans_lang)
    if split and windows and target not in windows:
        return ""
    return primary


def _line(painter: QPainter, rect: QRectF, text: str, size: float, color: QColor, *, bold: bool = False) -> None:
    font = QFont(painter.font())
    font.setPixelSize(max(1, round(size)))
    font.setBold(bold)
    painter.setFont(font)
    painter.setPen(color)
    visible = QFontMetricsF(font).elidedText(" ".join(text.splitlines()), Qt.ElideRight, rect.width())
    painter.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter | Qt.TextSingleLine, visible)


def paint_section(
    painter: QPainter, section: MessageSection, cfg: AppConfig, target: str, now: float,
    emote: QPixmap | None = None,
) -> None:
    msg, rect = section.notice.message, section.rect
    if rect.height() < 1:
        return
    is_pin = msg.kind == KIND_DANMAKU
    is_sc = msg.kind == KIND_SUPER_CHAT
    label = tr("danmaku.pinned") if is_pin else badge_text(msg)
    if is_sc and msg.sc_deadline is not None:
        seconds = max(0, math.ceil(msg.sc_deadline - now))
        label += f"  {seconds // 60}:{seconds % 60:02d}"
    if section.others:
        label += f"  +{section.others}"
    accent = QColor("#9ceadd" if is_pin else "#ffca91" if is_sc else "#dcb8ff")
    panel = QColor("#242638")
    key = QColor(cfg.appearance.stream_bg)
    if target == "stream" and key.isValid() and max(
        abs(panel.red() - key.red()), abs(panel.green() - key.green()), abs(panel.blue() - key.blue())
    ) < 48:
        panel = QColor("#52475c")
    text_color = QColor("#faf6ef")
    sender = msg.username if cfg.appearance.show_username else ""
    lines = _body_text(msg, target, cfg)
    if msg.emoji_img_url and not msg.content.strip() and (emote is None or emote.isNull()):
        lines.insert(0, tr("msg.native_emote"))
    painter.save()
    try:
        painter.setClipRect(rect, Qt.IntersectClip)
        painter.setPen(Qt.NoPen)
        painter.setBrush(panel)
        painter.drawRoundedRect(rect, 5.0, 5.0)
        painter.fillRect(QRectF(rect.x(), rect.y() + 3, 3, max(0.0, rect.height() - 6)), accent)
        footer = 1.0
        if cfg.appearance.paid_entry_effect and msg.is_special():
            footer = min(10.0, max(2.0, rect.height() * 0.14))
            duration = paid_effect_duration(msg)
            age = now - section.notice.born
            if 0.0 <= age < duration:
                lane = QRectF(rect.left() + 5, rect.bottom() - footer, rect.width() - 10, footer)
                draw_paid_effect(painter, lane, msg, cfg, age / duration)
        font = QFont(cfg.appearance.font_family)
        painter.setFont(font)
        inner = rect.adjusted(8, 1, -6, -footer)
        if inner.isEmpty():
            return
        if emote is not None and not emote.isNull():
            side = min(36.0, inner.height(), inner.width() * 0.16)
            image_rect = QRectF(inner.right() - side, inner.center().y() - side / 2, side, side)
            painter.drawPixmap(image_rect, emote, QRectF(emote.rect()))
            inner.setRight(image_rect.left() - 3)
        header = "  ·  ".join(value for value in (label, sender) if value)
        if inner.height() < 30:
            text = "  ".join(value for value in (label, *lines, sender) if value)
            _line(painter, inner, text, min(14.0, inner.height() * 0.74), text_color)
            return
        header_height = min(20.0, inner.height() * 0.32)
        heading = QRectF(inner.x(), inner.y(), inner.width(), header_height)
        _line(painter, heading, header, min(14.0, header_height * 0.79), accent, bold=True)
        if lines:
            available = inner.height() - header_height
            font = _body_font(cfg, available / len(lines) * 0.78)
            painter.setFont(font)
            painter.setPen(text_color)
            metrics = QFontMetricsF(font)
            heights = [_text_height(metrics, inner.width(), value) for value in lines]
            # 双语各留至少一行，其余高度按两段实际换行需求分配。
            base = min(metrics.height(), available / len(lines))
            extra = sum(max(0.0, h - base) for h in heights)
            ratio = min(1.0, max(0.0, (available - base * len(lines)) / max(1.0, extra)))
            y = heading.bottom()
            for value, height in zip(lines, heights):
                row = QRectF(inner.x(), y, inner.width(), base + (height - base) * ratio)
                painter.save()
                painter.setClipRect(row, Qt.IntersectClip)
                painter.drawText(row, Qt.AlignLeft | Qt.AlignTop | Qt.TextWrapAnywhere, value)
                painter.restore()
                y = row.bottom()
    finally:
        painter.restore()
