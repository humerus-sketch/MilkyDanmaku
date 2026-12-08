"""把一条弹幕渲染为离屏 QPixmap（含头像、描边、背景）。"""

from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

from ..config import AppConfig, AppearanceConfig
from ..i18n import tr
from ..models import (
    KIND_DANMAKU,
    KIND_ENTER,
    KIND_GIFT,
    KIND_GUARD,
    KIND_SUPER_CHAT,
    KIND_SYSTEM,
    DanmakuMessage,
    Emote,
)
from .badge import draw_level, draw_medal, measure_level, measure_medal
from .textutil import BodyBlock, TextBlock, elide
from .theme import (
    make_font,
    pixel_font_family,
    pixel_font_size,
    qcolor,
    with_alpha,
)


NATIVE_EMOTE_KEY = "[原生表情]"
GIFT_ICON_KEY = "[礼物图标]"
_PAID_EFFECT_FOOTER = 14.0
_LIGHT_BUBBLE_LEVEL = 176
_LIGHT_BUBBLE_BODY = "#162747"
_LIGHT_BUBBLE_SECONDARY = "#2C4168"


class TransLayout:
    """译文行的绘制参数（坐标相对条目 pixmap 的左上角）。

    排版时顺手记下来，方便检查脚本、以及将来要在别的画布上单独重画这一行。
    主窗与推流窗现在都直接画整张 pixmap，不靠它逐行重绘。
    """

    __slots__ = (
        "block",
        "x",
        "y",
        "width",
        "color",
        "outline",
        "outline_width",
        "shadow",
        "shadow_offset",
    )

    def __init__(
        self,
        block: BodyBlock,
        x: float,
        y: float,
        width: float,
        color: QColor,
        outline: QColor | None = None,
        outline_width: float = 0.0,
        shadow: QColor | None = None,
        shadow_offset: float = 0.0,
    ) -> None:
        self.block = block
        self.x = float(x)
        self.y = float(y)
        self.width = float(width)
        self.color = color
        self.outline = outline
        self.outline_width = float(outline_width)
        self.shadow = shadow
        self.shadow_offset = float(shadow_offset)

    @property
    def height(self) -> float:
        return float(self.block.height)

    def draw(self, painter, dx: float = 0.0, dy: float = 0.0) -> None:
        """在 painter 上画这段译文；(dx, dy) 是条目左上角在目标窗口里的位置。"""
        self.block.draw(
            painter,
            self.x + dx,
            self.y + dy,
            self.color,
            self.outline,
            self.outline_width,
            self.shadow,
            self.shadow_offset,
        )


def trans_windows(lang: str) -> tuple[str, ...]:
    """这条译文该出现在哪些窗口。

    中文译文（日语弹幕 → 中文）：只进推流窗——主播端直接看日语原文，
    给观众看的那一路才需要中文。
    日文译文（中文 / 英文弹幕 → 日语）：只进本地主窗，观众端只留原文。

    也就是说两个窗口的译文集合完全不相交：一条弹幕至多在一个窗口里
    多一行译文，另一边的版面不会为它留空。
    """
    if not lang:
        return ()
    return ("stream",) if lang.startswith("zh") else ("main",)


def _sc_clock_text(seconds: int, compact: bool) -> str:
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    clock = f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
    return clock if compact else tr("tpl.sc_remaining", time=clock)


@dataclass(frozen=True, slots=True)
class ScCountdown:
    deadline: float
    font: QFont
    color: QColor
    width: float
    top: float
    header_height: float
    right_padding: float
    compact: bool

    def draw(self, painter: QPainter, x: float, y: float, item_width: float, now: float) -> None:
        remaining = math.ceil(self.deadline - now)
        if remaining <= 0:
            return
        height = min(self.header_height, float(self.font.pixelSize()) + 8.0)
        rect = QRectF(
            x + item_width - self.right_padding - self.width,
            y + self.top + (self.header_height - height) / 2.0,
            self.width, height,
        )
        painter.save()
        try:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(22, 26, 38, 218))
            painter.drawRoundedRect(rect, height / 2.0, height / 2.0)
            painter.setFont(self.font)
            painter.setPen(self.color)
            painter.drawText(rect, int(Qt.AlignCenter), _sc_clock_text(remaining, self.compact))
        finally:
            painter.restore()


ItemVariant = tuple[QPixmap, float, float, QRectF | None]
PaintedVariant = tuple[ItemVariant, TransLayout | None]


class VisualItem:
    """离屏位图及窗口排版。大航海特效的局部位置随各版位图一起保存。"""

    __slots__ = (
        "msg",
        "pixmap",
        "height",
        "width",
        "fx_rect",
        "born",
        "trans",
        "trans_windows",
        "bare_pixmap",
        "bare_height",
        "bare_width",
        "bare_fx_rect",
        "_window_variants",
        "_stream_panel",
        "sc_countdown",
        "gift_fx_x",
    )

    def __init__(
        self,
        msg: DanmakuMessage,
        pixmap: QPixmap,
        height: float,
        width: float,
        fx_rect: QRectF | None = None,
        trans: TransLayout | None = None,
        trans_windows: tuple[str, ...] = (),
        bare_pixmap: QPixmap | None = None,
        bare_height: float | None = None,
        bare_width: float | None = None,
        bare_fx_rect: QRectF | None = None,
        window_variants: dict[str, PaintedVariant] | None = None,
        sc_countdown: ScCountdown | None = None,
        gift_fx_x: float | None = None,
    ):
        self.msg = msg
        self.pixmap = pixmap
        self.height = height
        self.width = width
        self.fx_rect = fx_rect
        self.trans = trans
        self.born = time.monotonic()
        self.trans_windows = tuple(trans_windows)
        self._window_variants = window_variants
        self._stream_panel: tuple[bool, PaintedVariant] | None = None
        self.sc_countdown = sc_countdown
        self.gift_fx_x = gift_fx_x
        self.bare_pixmap = bare_pixmap if bare_pixmap is not None else pixmap
        self.bare_height = float(height if bare_height is None else bare_height)
        self.bare_width = float(width if bare_width is None else bare_width)
        if bare_fx_rect is not None:
            self.bare_fx_rect = bare_fx_rect
        elif self.bare_pixmap is pixmap:
            self.bare_fx_rect = fx_rect
        else:
            self.bare_fx_rect = None

    @property
    def trans_window(self) -> str:
        """译文的主归属窗口（多个时取第一个），便于日志 / 自检脚本查看。"""
        return self.trans_windows[0] if self.trans_windows else ""

    def variant(self, target: str = "main", split: bool = True) -> ItemVariant:
        """按窗口取位图、宽、高和大航海特效的局部位置。"""
        if target == "stream" and self._stream_panel is not None and self._stream_panel[0] == split:
            return self._stream_panel[1][0]
        if split:
            if self._window_variants is not None:
                entry = self._window_variants.get(target)
                if entry is not None:
                    return entry[0]
                return self.bare_pixmap, self.bare_width, self.bare_height, self.bare_fx_rect
            if self.trans_windows and target not in self.trans_windows:
                return self.bare_pixmap, self.bare_width, self.bare_height, self.bare_fx_rect
        return self.pixmap, self.width, self.height, self.fx_rect

    def translation_layout(self, target: str = "main", split: bool = True) -> TransLayout | None:
        """取指定窗口实际显示的译文排版。"""
        if target == "stream" and self._stream_panel is not None and self._stream_panel[0] == split:
            return self._stream_panel[1][1]
        if split:
            if self._window_variants is not None:
                entry = self._window_variants.get(target)
                if entry is not None:
                    return entry[1]
                return self.trans if self.bare_pixmap is self.pixmap else None
            if self.trans_windows and target not in self.trans_windows:
                return self.trans if self.bare_pixmap is self.pixmap else None
        return self.trans


def badge_text(msg: DanmakuMessage) -> str:
    if msg.kind == KIND_SUPER_CHAT and msg.sc_price > 0 and math.isfinite(msg.sc_price):
        return tr("tpl.sc_price", kind="SC", price=_fmt_price(msg.sc_price))
    mapping = {
        KIND_GIFT: "kind.gift",
        KIND_SUPER_CHAT: "kind.sc",
        KIND_GUARD: "kind.guard",
        KIND_ENTER: "kind.enter",
        KIND_SYSTEM: "kind.system",
    }
    key = mapping.get(msg.kind)
    return tr(key) if key else ""


def accent_color(msg: DanmakuMessage, cfg: AppConfig) -> QColor:
    ap = cfg.appearance
    if msg.kind == KIND_GIFT:
        return qcolor(ap.gift_color)
    if msg.kind == KIND_SUPER_CHAT:
        return qcolor(ap.sc_color)
    if msg.kind == KIND_GUARD:
        return qcolor(ap.guard_color)
    if msg.kind == KIND_SYSTEM:
        return qcolor(ap.system_color)
    return qcolor(ap.name_color)


def content_text(msg: DanmakuMessage) -> str:
    if msg.kind == KIND_GIFT:
        name = msg.gift_name or msg.content
        if msg.gift_price > 0:
            return tr("tpl.gift_price", name=name, count=msg.gift_count,
                      price=_fmt_price(msg.gift_price))
        return tr("tpl.gift", name=name, count=msg.gift_count)
    if msg.kind == KIND_GUARD:
        name = msg.gift_name or msg.content
        count = msg.gift_count or 1
        if count > 1:
            return tr("tpl.guard_count", name=name, count=count)
        return tr("tpl.guard", name=name)
    if msg.kind == KIND_ENTER:
        return tr("tpl.enter_full", name=msg.username)
    return msg.content


def _fmt_price(value: float) -> str:
    if value >= 100:
        return f"{value:,.0f}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def _emote_size(emote, font_size: int, max_width: float) -> tuple[float, float]:
    """表情在弹幕里的显示尺寸：小表情略高于字身，大表情约两行高，横图限宽。"""
    base = float(max(8, font_size))
    height = base * (1.85 if emote.is_big() else 1.18)
    ratio = (emote.width / emote.height) if emote.height else 1.0
    width = height * ratio
    limit = max(base * 2.0, min(float(max_width) * 0.6, base * 5.0))
    if width > limit:
        width = limit
        height = width / ratio if ratio > 0 else height
    return width, height


def _trans_body(
    text: str,
    msg: DanmakuMessage,
    font: QFont,
    width: float,
    ap,
    emote_pixmaps: dict[str, QPixmap] | None,
) -> BodyBlock:
    """译文正文：和原文一样把 `[表情]` 换成图片，表情图未下载完时先按文字显示。"""
    return BodyBlock(
        text,
        font,
        width,
        ap.line_spacing,
        msg.emotes,
        emote_pixmaps,
        lambda emote: _emote_size(emote, font.pixelSize(), width),
    )


def render_item(
    msg: DanmakuMessage,
    cfg: AppConfig,
    max_width: int,
    avatar: QPixmap | None = None,
    dpr: float = 1.0,
    emote_pixmaps: dict[str, QPixmap] | None = None,
) -> VisualItem | None:
    """共用原文排版，为各窗口绘制适用的译文。"""
    ap = cfg.appearance
    max_width = max(80, int(max_width))
    dpr = max(1.0, float(dpr))
    emote_pixmaps = emote_pixmaps or {}
    gift_icon = emote_pixmaps.get(GIFT_ICON_KEY) if msg.kind == KIND_GIFT else None
    if not ap.show_emotes:
        emote_pixmaps = {}

    split = getattr(cfg.translation, "split_windows", True)
    translations = msg.translations
    primary_text = msg.translated or translations.get("ja") or translations.get("zh", "")
    pending = not primary_text and msg.translate_state == 1
    window_texts = {
        target: translations[lang]
        for target, lang in (("main", "ja"), ("stream", "zh"))
        if translations.get(lang)
    }
    windows = (
        tuple(window_texts) if translations
        else trans_windows(msg.trans_lang) if primary_text or pending
        else ()
    )

    # 普通弹幕使用气泡，柔和圆角款把昵称也收进同一张卡片。
    bubble = bool(ap.bubble_enabled) and msg.kind == KIND_DANMAKU
    bubble_style = bubble_style_of(ap) if bubble else ""
    soft_bubble = bubble_style == BUBBLE_STYLE_SWOOSH
    min_inner_width = 72.0 if soft_bubble else 40.0
    padding = max(0.0, min(float(ap.item_padding), (max_width - min_inner_width) / 2.0))
    inner_width = max_width - padding * 2.0

    # 像素字体模式下：换成内置点阵字、字号吸附到 12 的倍数、禁合成粗体
    pixel_text = bool(getattr(ap, "pixel_font", False))
    content_size = pixel_font_size(ap.font_size) if pixel_text else float(ap.font_size)

    def pick_font(size, bold=False, cap=None):
        if not pixel_text:
            return make_font(ap.font_family, size, bold)
        # 先按对正文的比例缩放，再吸附到 12 的倍数——直接吸 original 字号会把
        # 名字（0.82 倍）从 16px 掉到 12px，比正文小一大截
        ratio = float(size) / max(1.0, float(ap.font_size))
        snapped = pixel_font_size(content_size * ratio)
        if cap is not None:
            snapped = min(snapped, cap)
        return make_font(pixel_font_family(), snapped, False, pixel=True)

    content_font = pick_font(ap.font_size)
    name_font = pick_font(
        max(8, ap.font_size * ap.name_font_scale / 100.0), bold=True, cap=content_size
    )
    trans_font = pick_font(
        max(8, ap.font_size * ap.trans_font_scale / 100.0), cap=content_size
    )
    badge_font = pick_font(max(8, ap.font_size * 0.62), bold=True, cap=content_size)

    avatar_gap = 12.0
    reserved_text = 60.0
    if soft_bubble:
        # 给正文保留约四个字及两侧内边距。越窄越先收小头像和头像间隙。
        desired_text = min(104.0, max(48.0, content_size * 4.0)) + 24.0
        reserved_text = min(desired_text, max(60.0, inner_width * 0.72))
        avatar_gap = min(9.0, max(5.0, (inner_width - reserved_text) * 0.24))
    requested_avatar = max(0.0, float(ap.avatar_size)) if ap.show_avatar else 0.0
    avatar_size = min(requested_avatar, max(0.0, inner_width - reserved_text - avatar_gap))
    show_avatar = avatar_size > 0.0 and avatar_size >= min(12.0, requested_avatar)
    text_x = padding + (avatar_size + avatar_gap if show_avatar else 0.0)
    text_width = max_width - text_x - padding

    # 点阵字的行高比平滑字体更"实"，名字行和气泡之间要给宽一点，否则会顶上
    inner_gap = 6.0 if pixel_text else 3.0
    used_width = 0.0

    bubble_fill = _bubble_fill_color(ap, msg, bubble_style) if bubble else QColor()
    light_bubble = (
        bubble
        and bubble_style not in PIXEL_BUBBLE_STYLES
        and bubble_fill.lightness() >= _LIGHT_BUBBLE_LEVEL
    )
    vertical_padding = max(2.0, min(padding, 5.0)) if soft_bubble else padding
    height = vertical_padding * 2.0
    bubble_lift_px = bubble_lift(bubble_style) if bubble else 0.0
    bubble_drop_px = bubble_drop(bubble_style) if bubble else 0.0
    box_pad_x = 12.0 if soft_bubble else 10.0 if bubble else 0.0
    box_pad_y = 7.0 if soft_bubble else 8.0 if bubble else 0.0
    translation_gap = inner_gap
    if soft_bubble:
        translation_gap = min(18.0, max(9.0, trans_font.pixelSize() * 0.50 + 3.0))
    if bubble and bubble_style in PIXEL_BUBBLE_STYLES:
        # 像素框自带 3~5px 的边线，正文再让开一点才不会贴线
        box_pad_x = 15.0
        box_pad_y = 11.0
        if bubble_style == BUBBLE_STYLE_PX_TITLE:
            box_pad_y = 19.0   # 顶部那条灰标题带要被让过去
    box_pad_x = min(box_pad_x, max(0.0, (text_width - 40.0) / 2.0))
    body_width = max(1.0, text_width - box_pad_x * 2.0)
    gift_width = gift_height = gift_slot = 0.0
    if gift_icon is not None and not gift_icon.isNull():
        # 留出礼物图的实测宽度，并给并排正文留最低排版空间。
        limit = min(34.0, ap.font_size * 1.15, body_width - 46.0)
        if limit >= 8.0:
            scale = limit / max(1, gift_icon.width(), gift_icon.height())
            gift_width = gift_icon.width() * scale
            gift_height = gift_icon.height() * scale
            gift_slot = gift_width + 6.0
            body_width -= gift_slot

    # ---- 头部 ----
    header_width = body_width if soft_bubble else text_width
    badge = badge_text(msg)
    badge_metrics = QFontMetricsF(badge_font)
    if msg.kind == KIND_SUPER_CHAT and badge:
        badge_width = max(1.0, header_width - 18.0)
        if (
            msg.sc_price > 0
            and math.isfinite(msg.sc_price)
            and badge_metrics.horizontalAdvance(badge) > badge_width
        ):
            badge = f"¥{_fmt_price(msg.sc_price)}"
        badge = elide(badge, badge_font, badge_width)
    pill_w = badge_metrics.horizontalAdvance(badge) + 18.0 if badge else 0.0
    header_height = 0.0
    name_block: TextBlock | None = None
    time_text = msg.time_text() if ap.show_time else ""
    # 粉丝勋章 / 等级牌高度：跟着字号走，medal_scale 可整体缩放
    badge_h = max(13.0, float(ap.font_size) * 0.90 * max(50, ap.medal_scale) / 100.0)
    level_w = 0.0
    medal_w = 0.0
    badge_gap = max(4.0, ap.font_size * 0.18)
    time_font = pick_font(max(8, ap.font_size * 0.6), cap=content_size) if time_text else None
    time_w = QFontMetricsF(time_font).horizontalAdvance(time_text) + 12.0 if time_font else 0.0

    show_head = bool(
        ap.show_username and msg.username and msg.kind not in (KIND_ENTER, KIND_SYSTEM)
    )
    deadline = msg.sc_deadline if msg.kind == KIND_SUPER_CHAT else None
    countdown_font = None
    countdown_width = 0.0
    countdown_slot = 0.0
    compact_countdown = False
    if deadline is not None and badge:
        countdown_font = pick_font(max(8, ap.font_size * 0.62), cap=content_size)
        metrics = QFontMetricsF(countdown_font)
        digits = "0123456789"
        widest = max(digits, key=metrics.horizontalAdvance)
        digit_widths = str.maketrans(digits, widest * len(digits))
        seconds = max(1, math.ceil(deadline - time.monotonic()))
        available = header_width - pill_w - (40.0 if show_head else 0.0)
        for compact in (False, True):
            label = _sc_clock_text(seconds, compact).translate(digit_widths)
            width = math.ceil(metrics.horizontalAdvance(label)) + 12.0
            if width + 6.0 <= available:
                countdown_width = width
                countdown_slot = width + 6.0
                compact_countdown = compact
                break
            if compact and width <= header_width:
                # 同一行放不下时，另起一行放紧凑倒计时。
                countdown_width = width
                compact_countdown = True

    header_width -= countdown_slot
    if show_head:
        if ap.show_user_level and msg.user_level > 0:
            level_w = measure_level(msg.user_level, ap.font_family, badge_h)
        if ap.show_medal and msg.has_medal():
            medal_w = measure_medal(msg, ap.font_family, badge_h)
        badge_room = max(0.0, header_width - pill_w - 40.0)
        if medal_w and medal_w + badge_gap > badge_room:
            medal_w = 0.0
        badges_w = medal_w + badge_gap if medal_w else 0.0
        if level_w and badges_w + level_w + badge_gap > badge_room:
            level_w = 0.0
        if level_w:
            badges_w += level_w + badge_gap
        name_room = max(1.0, header_width - pill_w - badges_w)
        if time_w + 40.0 > name_room:
            time_w = 0.0
        name_avail = name_room - time_w
        display_name = msg.display_name()
        if soft_bubble:
            display_name = elide(" ".join(display_name.split()), name_font, name_avail)
        name_block = TextBlock(display_name, name_font, name_avail, 0)
        header_height = max(
            name_block.height,
            badge_h,
            (float(badge_font.pixelSize()) + 8.0) if pill_w else 0.0,
        )
        used_width = max(
            used_width,
            pill_w + badges_w + time_w + name_block.natural_width(name_avail),
        )
    elif badge:
        header_height = float(badge_font.pixelSize()) + 8.0
        used_width = max(used_width, pill_w + min(time_w, max(0.0, header_width - pill_w)))

    header_space = header_height + inner_gap if header_height else 0.0
    sc_countdown = None
    if countdown_width and countdown_font is not None and deadline is not None:
        countdown_top = vertical_padding
        countdown_height = header_height
        if countdown_slot:
            used_width += countdown_slot
        else:
            used_width = max(used_width, countdown_width)
            countdown_top += header_space
            countdown_height = float(countdown_font.pixelSize()) + 8.0
            header_space += countdown_height + inner_gap
        sc_countdown = ScCountdown(
            deadline, countdown_font, accent_color(msg, cfg).lighter(135), countdown_width,
            countdown_top, countdown_height, padding, compact_countdown,
        )

    height += header_space

    # ---- 正文 ----
    body = content_text(msg)
    body_emotes = msg.emotes
    native = emote_pixmaps.get(NATIVE_EMOTE_KEY) if msg.emoji_img_url else None
    if native is not None and not native.isNull():
        # DMJ 的原生贴图通常独占一条弹幕。仅在正文明确含占位符时按图文混排。
        if NATIVE_EMOTE_KEY not in body:
            body = NATIVE_EMOTE_KEY
        body_emotes = {
            **body_emotes,
            NATIVE_EMOTE_KEY: Emote(key=NATIVE_EMOTE_KEY, width=native.width(), height=native.height()),
        }
    elif msg.emoji_img_url and not body.strip():
        body = tr("msg.native_emote")
    if msg.kind == KIND_SYSTEM:
        body_color = qcolor(ap.system_color)
    elif msg.kind in (KIND_GIFT, KIND_GUARD):
        body_color = accent_color(msg, cfg)
    else:
        body_color = qcolor(ap.text_color)
    # 像素款自带底色（白底 / 黑底 / 深蓝底），字色必须跟着底色走，
    # 否则白底上飘白字、蓝底上压黑字，两种都看不清。
    px_colors = pixel_text_colors(bubble_style) if bubble else None
    body_uses_dark_ink = light_bubble and body_color == qcolor(AppearanceConfig.text_color)
    if px_colors is not None:
        body_color = qcolor(px_colors[0])
    elif body_uses_dark_ink:
        body_color = QColor(_LIGHT_BUBBLE_BODY)

    trans_color = qcolor(px_colors[1] if px_colors is not None else ap.trans_color)
    translation_uses_dark_ink = light_bubble and trans_color == qcolor(AppearanceConfig.trans_color)
    if translation_uses_dark_ink:
        trans_color = QColor(_LIGHT_BUBBLE_SECONDARY)

    body_block = BodyBlock(
        body, content_font, body_width, ap.line_spacing,
        body_emotes, emote_pixmaps,
        lambda emote: _emote_size(emote, content_font.pixelSize(), body_width),
    )
    body_row_height = max(body_block.height, gift_height)
    height += body_row_height + box_pad_y * 2.0 + bubble_lift_px + bubble_drop_px
    content_width_body_only = gift_slot + body_block.natural_width(body_width)
    height_body_only = height

    # 头像与气泡开头对齐，正文和译文换行时仍沿用同一位置。
    avatar_y = vertical_padding + (2.0 if soft_bubble else 0.0)
    avatar_rect = QRectF(padding, avatar_y, avatar_size, avatar_size) if show_avatar else None
    height_floor = avatar_rect.bottom() + vertical_padding if avatar_rect is not None else 0.0

    # 一个「草」字的气泡只有 50px 宽，像素款左上角的小标签会直接戳出去；
    # 只有带小标签的两款需要撑够宽度，否则标签会戳到气泡外面
    px_min_bubble = 0.0
    if px_colors is not None and bubble_style in (
        BUBBLE_STYLE_PX_TAG,
        BUBBLE_STYLE_PX_BLUE_TAG,
    ):
        px_min_bubble = 100.0

    def _fit_width(used: float) -> float:
        w = min(float(max_width), max(60.0, text_x + used + padding))
        if px_min_bubble:
            w = min(float(max_width), max(w, text_x + px_min_bubble + padding))
        return float(max(24, math.ceil(w)))

    outline = qcolor(ap.outline_color) if ap.outline_enabled and ap.outline_width > 0 else None
    outline_width = float(ap.outline_width) if outline is not None else 0.0
    shadow = with_alpha(qcolor(ap.shadow_color), ap.shadow_alpha) if ap.shadow_enabled else None
    shadow_offset = float(ap.shadow_offset) if shadow is not None else 0.0
    if px_colors is not None:
        # 纯色像素底上，描边和投影会把字糊成一团，也破坏块状观感
        outline = None
        outline_width = 0.0
        shadow = None
        shadow_offset = 0.0

    solid_soft_bubble = soft_bubble and not light_bubble and ap.bubble_opacity >= 70
    body_outline_width = min(outline_width, 1.0) if solid_soft_bubble else outline_width
    body_shadow = None if solid_soft_bubble else shadow
    body_shadow_offset = shadow_offset if body_shadow is not None else 0.0

    # 浅色预设的默认深色字用独立细边保护；气泡透明度仍直接控制底色。
    light_ink: tuple[QColor | None, float] = (None, 0.0)
    if light_bubble:
        strength = max(0.0, min(1.0, (82.0 - ap.bubble_opacity) / 48.0))
        if strength:
            light_ink = (
                with_alpha(QColor("#F4F7FF"), round(242 * strength)),
                0.8 + 0.4 * strength,
            )
    light_ink_edges = (*light_ink, None, 0.0)
    body_edges = (outline, body_outline_width, body_shadow, body_shadow_offset)
    panel_edges = (None, 0.0, None, 0.0) if ap.bubble_opacity >= 70 else body_edges
    original_edges = light_ink_edges if body_uses_dark_ink else body_edges
    translated_edges = light_ink_edges if translation_uses_dark_ink else body_edges
    if soft_bubble:
        # 分隔线的两侧各留足文字的描边和投影宽度。
        edge_clearance = max(original_edges[1], original_edges[3], translated_edges[1])
        translation_gap = max(translation_gap, 2.0 * edge_clearance + 4.0)

    effect_footer = 0.0
    if ap.paid_entry_effect and paid_effect_duration(msg):
        ink_overhang = max(outline_width, shadow_offset)
        effect_footer = _PAID_EFFECT_FOOTER + max(0.0, ink_overhang - vertical_padding)

    hints = QPainter.Antialiasing | QPainter.SmoothPixmapTransform
    if not pixel_text:
        # 点阵字一旦被平滑就糊成灰边，像素感全无
        hints |= QPainter.TextAntialiasing

    def _paint(trans_block: BodyBlock | None, *, placeholder: bool = False, stream_panel: bool = False) -> PaintedVariant:
        trans_w = trans_block.natural_width(body_width) if trans_block is not None else 0.0
        ink_shift = 0.0
        if (
            trans_block is not None
            and body_block.line_count == trans_block.line_count == 1
            and not body_block.is_rich and not trans_block.is_rich
        ):
            # 短句补偿首字留白，多行和表情直接共用正文起点。
            ink_delta = body_block.first_ink() - trans_block.first_ink()
            ink_shift = max(-min(2.0, box_pad_x / 2.0), min(2.0, body_width - trans_w, ink_delta))
        body_x = text_x + box_pad_x + gift_slot
        trans_x = body_x + ink_shift
        content_w = max(content_width_body_only, gift_slot + trans_w + ink_shift)
        bubble_content_w = max(content_w, used_width) if soft_bubble else content_w
        trans_height = translation_gap + trans_block.height if trans_block is not None else 0.0
        w = _fit_width(max(used_width, bubble_content_w + box_pad_x * 2.0))
        content_height = max(24.0, height_body_only + trans_height, height_floor)
        h = float(math.ceil(content_height + effect_footer))

        pm = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        painter = QPainter(pm)
        painter.setRenderHints(hints)
        trans: TransLayout | None = None
        fx: QRectF | None = None
        try:
            _draw_background(painter, QRectF(0, 0, w, h), msg, cfg)

            cy = vertical_padding
            header_right = w - padding - countdown_slot
            if bubble:
                # 软体系列：气泡往头像底下钻一点，圆角被头像挡住，
                # 视觉上就变成"从这个人身上长出来"，而不是旁边斜切一块。
                bubble_left = text_x
                bubble_extra = 0.0
                inset = bubble_inset(bubble_style, ap, avatar_size) if show_avatar else 0.0
                if inset > 0:
                    bubble_left = min(bubble_left, padding + avatar_size - inset)
                    bubble_extra = max(0.0, text_x - bubble_left)
                bubble_width = min(
                    text_width + bubble_extra,
                    bubble_content_w + box_pad_x * 2.0 + bubble_extra,
                )
                if px_min_bubble:
                    bubble_width = max(
                        bubble_width,
                        min(px_min_bubble + bubble_extra, text_width + bubble_extra),
                    )
                bubble_height = body_block.height + box_pad_y * 2.0 + trans_height
                bubble_top = cy + bubble_lift_px
                if soft_bubble:
                    bubble_height += header_space
                else:
                    bubble_top += header_space
                bubble_rect = QRectF(bubble_left, bubble_top, bubble_width, bubble_height)
                if soft_bubble:
                    header_right = bubble_rect.right() - box_pad_x
                if stream_panel:
                    _draw_stream_bubble(painter, bubble_rect, ap, msg)
                else:
                    _draw_bubble(painter, bubble_rect, ap, msg, avatar_rect, fill_color=bubble_fill)
            if header_height:
                fx = _draw_header(
                    painter, msg, cfg,
                    x=text_x + (box_pad_x if soft_bubble else 0.0),
                    y=cy + (box_pad_y if soft_bubble else 0.0),
                    right_edge=header_right, height=header_height,
                    name_block=name_block, badge=badge, badge_font=badge_font,
                    time_text=time_text, time_font=time_font, time_w=time_w,
                    level_w=level_w, medal_w=medal_w, badge_h=badge_h, badge_gap=badge_gap,
                    outline=panel_edges[0] if stream_panel else outline,
                    outline_width=panel_edges[1] if stream_panel else (body_outline_width if soft_bubble else outline_width),
                    shadow=panel_edges[2] if stream_panel else (body_shadow if soft_bubble else shadow),
                    shadow_offset=panel_edges[3] if stream_panel else (body_shadow_offset if soft_bubble else shadow_offset),
                    soft_bubble=soft_bubble, light_bubble=soft_bubble and light_bubble and not stream_panel,
                    light_ink=light_ink,
                )
            cy += header_space + bubble_lift_px + box_pad_y

            if gift_slot and gift_icon is not None:
                gift_rect = QRectF(
                    text_x + box_pad_x, cy + (body_row_height - gift_height) / 2.0,
                    gift_width, gift_height,
                )
                painter.drawPixmap(gift_rect, gift_icon, QRectF(gift_icon.rect()))

            body_block.draw(
                painter,
                body_x,
                cy + (body_row_height - body_block.height) / 2.0,
                qcolor(ap.text_color) if stream_panel else body_color,
                *(panel_edges if stream_panel else original_edges),
            )
            cy += body_row_height

            if trans_block is not None:
                if soft_bubble and bubble_content_w >= 12.0:
                    line_x = min(body_x, trans_x)
                    line_y = cy + translation_gap / 2.0
                    line_tint = QColor("#405A92" if light_bubble and not stream_panel else "#C5D4E7")
                    line_color = with_alpha(line_tint, round(ap.bubble_opacity * 0.72))
                    painter.setPen(QPen(line_color, 1.0))
                    painter.drawLine(
                        QPointF(line_x, line_y), QPointF(body_x + bubble_content_w, line_y)
                    )
                cy += translation_gap
                display_trans_color = qcolor(ap.trans_color) if stream_panel else trans_color
                if placeholder:
                    display_trans_color = with_alpha(display_trans_color, 170 if px_colors is not None else 150)
                trans = TransLayout(
                    trans_block,
                    trans_x,
                    cy,
                    trans_w,
                    display_trans_color,
                    *(panel_edges if stream_panel else translated_edges),
                )
                trans.draw(painter)

            if avatar_rect is not None:
                _draw_avatar(
                    painter, avatar, avatar_rect, msg, dpr,
                    rim_color=bubble_fill if soft_bubble and light_bubble else None,
                )
        finally:
            painter.end()
        return (pm, w, h, fx), trans

    # 同一份译文只绘制一次，主译文供不分窗时使用。
    variants_by_text: dict[str, PaintedVariant] = {}
    texts = {primary_text}
    if split:
        texts.update(window_texts.values())
    for text in texts:
        if text:
            block = _trans_body(text, msg, trans_font, body_width, ap, emote_pixmaps)
            variants_by_text[text] = _paint(block)

    if primary_text:
        primary = variants_by_text[primary_text]
    elif pending:
        primary = _paint(BodyBlock(tr("tpl.translating"), trans_font, body_width, 0), placeholder=True)
    else:
        primary = _paint(None)

    window_variants = (
        {target: variants_by_text[text] for target, text in window_texts.items()}
        if split and translations
        else None
    )
    if split and (primary[1] is not None or window_variants) and len(windows) < 2:
        bare, _ = _paint(None)
    else:
        bare = primary[0]

    (pixmap, width, height, fx_rect), trans_layout = primary
    bare_pixmap, bare_width, bare_height, bare_fx_rect = bare
    item = VisualItem(
        msg,
        pixmap,
        height,
        width,
        fx_rect,
        trans_layout,
        trans_windows=windows,
        bare_pixmap=bare_pixmap,
        bare_height=bare_height,
        bare_width=bare_width,
        bare_fx_rect=bare_fx_rect,
        window_variants=window_variants,
        sc_countdown=sc_countdown,
        gift_fx_x=text_x + gift_width / 2.0 if msg.kind == KIND_GIFT else None,
    )
    if soft_bubble and ap.stream_window:
        # 复用观众窗选中的译文和行宽，设置预览与直播采集使用同一张位图。
        layout = item.translation_layout("stream", split)
        panel = _paint(layout.block if layout else None, placeholder=pending, stream_panel=True)
        item._stream_panel = (split, panel)
    return item


def _draw_stream_bubble(painter: QPainter, rect: QRectF, ap: AppearanceConfig, msg: DanmakuMessage) -> None:
    """观众侧通信面板按消息宽度收口，周围留给 OBS 的色键底。"""
    alpha = int(255 * max(0, min(100, ap.bubble_opacity)) / 100)
    if not alpha:
        return
    base = _guard_bubble_color(ap, msg)
    accent = QColor("#62D9E8") if base == AppearanceConfig.bubble_color else qcolor(base)
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    cut = min(11.0, rect.height() / 4, rect.width() / 5)
    plate = QPainterPath(QPointF(left + cut, top))
    plate.lineTo(right, top)
    plate.lineTo(right, bottom - cut)
    plate.lineTo(right - cut, bottom)
    plate.lineTo(left, bottom)
    plate.lineTo(left, top + cut)
    plate.closeSubpath()
    metal = QLinearGradient(rect.topLeft(), rect.bottomRight())
    metal.setColorAt(0, with_alpha(QColor("#1A364C"), alpha))
    metal.setColorAt(1, with_alpha(QColor("#141C32"), alpha))
    painter.save()
    try:
        painter.fillPath(plate, QBrush(metal))
        painter.setPen(QPen(with_alpha(accent, round(alpha * 0.48)), 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(plate)
        painter.setPen(QPen(with_alpha(accent, alpha), 2.0))
        painter.drawLine(QPointF(left + 1, top + cut), QPointF(left + cut, top + 1))
        painter.drawLine(QPointF(left + cut, top + 1), QPointF(left + 2 * cut, top + 1))
    finally:
        painter.restore()


def _guard_bubble_color(ap, msg: DanmakuMessage) -> str:
    """大航海专属气泡色：按 guard_level 取对应色，普通弹幕回退到全局气泡色。

    guard_level：3=舰长、2=提督、1=总督；其它（含 0）用 bubble_color。
    """
    return {
        3: ap.bubble_color_captain,
        2: ap.bubble_color_admiral,
        1: ap.bubble_color_governor,
    }.get(msg.guard_level, ap.bubble_color)


def _bubble_fill_color(ap: AppearanceConfig, msg: DanmakuMessage, style: str) -> QColor:
    color = qcolor(_guard_bubble_color(ap, msg))
    if style == BUBBLE_STYLE_SWOOSH and msg.guard_level in (3, 2, 1):
        return color.darker(175)
    return color


def _bubble_gradient(color: QColor, rect: QRectF, alpha: int) -> QLinearGradient:
    """大航海专属气泡的同色系垂直渐变：顶部柔光 → 本色 → 底部略沉。

    只改变明度、不改色相，白字对比度保持稳定；幅度克制，避免花哨。
    """
    base = with_alpha(color, alpha)
    grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    grad.setColorAt(0.00, base.lighter(150))
    grad.setColorAt(0.42, base)
    grad.setColorAt(1.00, base.darker(108))
    return grad


BUBBLE_STYLE_SWOOSH = "swoosh"    # 柔和圆角：微渐变、细边与可选弧尾
BUBBLE_STYLE_NEKO = "neko"        # 猫耳：弧形尾巴 + 顶部两只耳朵
BUBBLE_STYLE_STICKER = "sticker"  # 贴纸：白描边 + 顶部柔光
BUBBLE_STYLE_TUCK = "tuck"        # 贴肩：四角统一小圆角，角被头像挡住

# ---- 像素风系列（v1.6.25）· FC/SFC 游戏对话框 ----
# 全部直角（或像素级圆角）、关闭抗锯齿、逐层 fillRect 叠出「外线—间隙—内线」三道边。
BUBBLE_STYLE_PX_FRAME = "px_frame"        # 双框：白底黑字，四角小方块
BUBBLE_STYLE_PX_DOTTED = "px_dotted"      # 点线：白底黑字，点状边，四角十字
BUBBLE_STYLE_PX_CAPSULE = "px_capsule"    # 胶囊：白底黑字，像素圆角双线
BUBBLE_STYLE_PX_TITLE = "px_title"        # 标题栏：顶部灰色标题条 + 白底
BUBBLE_STYLE_PX_DARK = "px_dark"          # 暗框：黑底白字，浅灰双框，阶梯尾
BUBBLE_STYLE_PX_TAG = "px_tag"            # 标签：黑底 + 左上突出小标签
BUBBLE_STYLE_PX_BLUE = "px_blue"          # 蓝框：深蓝底淡蓝字
BUBBLE_STYLE_PX_BLUE_TAG = "px_blue_tag"  # 蓝标签：深蓝底 + 小标签 + 阶梯尾

PIXEL_BUBBLE_STYLES = (
    BUBBLE_STYLE_PX_FRAME,
    BUBBLE_STYLE_PX_DOTTED,
    BUBBLE_STYLE_PX_CAPSULE,
    BUBBLE_STYLE_PX_TITLE,
    BUBBLE_STYLE_PX_DARK,
    BUBBLE_STYLE_PX_TAG,
    BUBBLE_STYLE_PX_BLUE,
    BUBBLE_STYLE_PX_BLUE_TAG,
)

BUBBLE_STYLES = (
    # ---- 游戏风格（FC / SFC 对话框）----
    BUBBLE_STYLE_PX_FRAME,
    BUBBLE_STYLE_PX_DOTTED,
    BUBBLE_STYLE_PX_CAPSULE,
    BUBBLE_STYLE_PX_TITLE,
    BUBBLE_STYLE_PX_DARK,
    BUBBLE_STYLE_PX_TAG,
    BUBBLE_STYLE_PX_BLUE,
    BUBBLE_STYLE_PX_BLUE_TAG,
    # ---- 软体系列只留这四款 ----
    BUBBLE_STYLE_SWOOSH,    # 弧形尾巴
    BUBBLE_STYLE_TUCK,      # 贴肩
    BUBBLE_STYLE_NEKO,      # 猫耳
    BUBBLE_STYLE_STICKER,   # 贴纸
)

DEFAULT_BUBBLE_STYLE = BUBBLE_STYLE_SWOOSH

# 描边用更亮的白色（其余款式用一层很淡的白边）
SOFT_BUBBLE_STYLES = (BUBBLE_STYLE_TUCK,)

# 气泡往头像底下钻多少：钻进去被头像盖住，圆角就不"戳"出来了
_BUBBLE_INSET: dict[str, float] = {}


def bubble_inset(style: str, ap, avatar_size: float) -> float:
    """气泡应当藏到头像底下多少像素。

    贴肩款要让左上角**完全**被头像盖住，否则那条收口的小圆角会咬掉气泡的圆形轮廓。
    经验值：藏进去「圆角 + 2」px 时，圆角最右端刚好落回头像圆盘里。
    """
    if style == BUBBLE_STYLE_TUCK:
        return min(avatar_size * 0.46, max(10.0, float(ap.bubble_radius) + 2.0))
    return _BUBBLE_INSET.get(style, 0.0)

# 猫耳要往气泡上方多留一点空间，否则耳朵会被 pixmap 边缘切掉
_BUBBLE_LIFT = {
    BUBBLE_STYLE_NEKO: 11.0,
    # 像素款的左上角小标签是向上突出的，得在气泡上方预留它
    BUBBLE_STYLE_PX_TAG: 17.0,
    BUBBLE_STYLE_PX_BLUE_TAG: 17.0,
}


def bubble_style_of(ap) -> str:
    style = (getattr(ap, "bubble_style", "") or "").strip()
    return style if style in BUBBLE_STYLES else DEFAULT_BUBBLE_STYLE


def bubble_lift(style: str) -> float:
    """气泡上方需要预留的高度（猫耳 / 云朵 / 像素标签用）。"""
    return _BUBBLE_LIFT.get(style, 0.0)


# 尾巴要伸到气泡**底边以下**，画布得在底部多留一截，否则会被 pixmap 切掉
_BUBBLE_DROP = {
    BUBBLE_STYLE_PX_DARK: 18.0,
    BUBBLE_STYLE_PX_BLUE_TAG: 18.0,
}


def bubble_drop(style: str) -> float:
    """气泡下方需要预留的高度（阶梯尾用）。"""
    return _BUBBLE_DROP.get(style, 0.0)


def _draw_bubble(
    painter: QPainter,
    rect: QRectF,
    ap,
    msg: DanmakuMessage,
    avatar_rect: QRectF | None = None,
    *,
    fill_color: QColor | None = None,
) -> None:
    """圆角气泡：尾巴从**头像右下角**长出来，读起来像这个人在说话。

    款式由 appearance.bubble_style 决定，大航海三档仍用同色系垂直渐变。
    """
    style = bubble_style_of(ap)
    radius = max(0.0, min(float(ap.bubble_radius), rect.width() / 2.0, rect.height() / 2.0))
    alpha = int(255 * max(0, min(100, ap.bubble_opacity)) / 100)
    if style in PIXEL_BUBBLE_STYLES:
        # 像素风不走渐变 / 圆角路径，单独用整数像素逐层叠色
        _draw_pixel_bubble(painter, rect, style, alpha, bool(ap.bubble_tail))
        return
    if fill_color is None:
        fill_color = _bubble_fill_color(ap, msg, style)
    is_guard = msg.guard_level in (3, 2, 1)
    pale_fill = fill_color.lightness() >= _LIGHT_BUBBLE_LEVEL
    base = with_alpha(fill_color, alpha)
    if style == BUBBLE_STYLE_SWOOSH:
        fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        fill.setColorAt(0.0, base.lighter(112 if pale_fill else 130))
        fill.setColorAt(0.48, base)
        fill.setColorAt(1.0, base.darker(106 if pale_fill else 116))
    else:
        fill = _bubble_gradient(fill_color, rect, alpha) if is_guard else base

    tip = None
    if (
        ap.bubble_tail
        and style in (BUBBLE_STYLE_SWOOSH, BUBBLE_STYLE_NEKO)
        and (avatar_rect is not None or rect.left() >= 8.0)
    ):
        tip = _tail_tip(rect, avatar_rect, center_on_avatar=style == BUBBLE_STYLE_SWOOSH)

    if style == BUBBLE_STYLE_TUCK:
        path = _round_rect_path(rect, max(3.0, min(radius, rect.height() / 2.0)))
    elif style == BUBBLE_STYLE_NEKO:
        path = _bubble_neko_path(rect, radius, tip)
    elif style == BUBBLE_STYLE_STICKER:
        path = _round_rect_path(rect, radius)
    elif tip is not None:
        path = _bubble_swoosh_path(rect, radius, tip, tail_depth=22.0)
    else:
        path = _round_rect_path(rect, radius)

    painter.fillPath(path, fill)

    # 顶部柔光：贴纸款加一点，暗背景下更有"贴上去"的质感
    if style == BUBBLE_STYLE_STICKER:
        painter.save()
        painter.setClipPath(path)
        gloss = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.center().y()))
        gloss.setColorAt(0.0, QColor(255, 255, 255, 42))
        gloss.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillRect(
            QRectF(rect.left(), rect.top(), rect.width(), rect.height() * 0.5), gloss
        )
        painter.restore()

    painter.setBrush(Qt.NoBrush)
    if style == BUBBLE_STYLE_STICKER:
        painter.setPen(QPen(QColor(255, 255, 255, 205), 2.0))
    elif style == BUBBLE_STYLE_SWOOSH:
        stroke = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        if pale_fill:
            # 浅边在暗画面上拉出轮廓，外侧窄深边在亮画面上仍能辨认。
            painter.setPen(QPen(with_alpha(fill_color.darker(205), round(alpha * 0.44)), 2.0))
            painter.drawPath(path)
            stroke.setColorAt(0.0, with_alpha(QColor("#F8FBFF"), round(alpha * 0.90)))
            stroke.setColorAt(1.0, with_alpha(fill_color.darker(146), round(alpha * 0.42)))
        else:
            edge = qcolor(_guard_bubble_color(ap, msg)).lighter(156) if is_guard else QColor("#B5C5DA")
            stroke.setColorAt(0.0, with_alpha(edge, round(alpha * 0.52)))
            stroke.setColorAt(1.0, with_alpha(edge, round(alpha * 0.17)))
        painter.setPen(QPen(QBrush(stroke), 1.0))
    elif style in SOFT_BUBBLE_STYLES:
        painter.setPen(QPen(QColor(255, 255, 255, 46), 1.0))
    else:
        painter.setPen(QPen(QColor(255, 255, 255, 24), 1.0))
    painter.drawPath(path)


# ----------------------------------------------------------------------
# 像素风气泡（FC / SFC 游戏对话框风格）
# ----------------------------------------------------------------------
# 参考图的骨架永远是「外线 → 间隙 → 内线 → 填充」四层硬边，线宽 1~2px。
# 这里关掉抗锯齿，用 fillRect / drawRoundedRect 逐层叠色：放大后仍是方块，
# 不会被平滑成一圈灰蒙蒙的过渡边——那正是像素风和圆角风的区别。

_PX_PALETTE = {
    BUBBLE_STYLE_PX_FRAME: {
        "edge": (("#2B2B2B", 1.0), ("#FFFFFF", 2.0), ("#2B2B2B", 1.0)),
        "fill": "#FFFFFF",
        "text": "#1A1A1A",
        "trans": "#2F4F8F",
        "corner": "block",
    },
    BUBBLE_STYLE_PX_DOTTED: {
        "edge": (("#2B2B2B", 1.0),),
        "fill": "#FFFFFF",
        "text": "#1A1A1A",
        "trans": "#2F4F8F",
        "corner": "cross",
        "dotted": True,
    },
    BUBBLE_STYLE_PX_CAPSULE: {
        "edge": (("#2B2B2B", 1.0), ("#FFFFFF", 2.0), ("#2B2B2B", 1.0)),
        "fill": "#FFFFFF",
        "text": "#1A1A1A",
        "trans": "#2F4F8F",
        "round": True,
    },
    BUBBLE_STYLE_PX_TITLE: {
        "edge": (("#3A3A3A", 1.0), ("#FFFFFF", 1.0), ("#3A3A3A", 1.0)),
        "fill": "#FFFFFF",
        "text": "#1A1A1A",
        "trans": "#2F4F8F",
        "title": "#9A9A9A",
    },
    BUBBLE_STYLE_PX_DARK: {
        # 暗款如果只留一道浅边，在深色直播画面上会整个沉进背景，撑不起来
        "edge": (("#F2F2F4", 1.0), ("#3C3C48", 1.0), ("#F2F2F4", 1.0)),
        "fill": "#101016",
        "text": "#F4F4F6",
        "trans": "#9FE0FF",
        "tail": True,
    },
    BUBBLE_STYLE_PX_TAG: {
        "edge": (("#F2F2F4", 1.0), ("#3C3C48", 1.0), ("#F2F2F4", 1.0)),
        "fill": "#101016",
        "text": "#F4F4F6",
        "trans": "#9FE0FF",
        "tag": True,
    },
    BUBBLE_STYLE_PX_BLUE: {
        "edge": (("#E2E2F2", 1.0), ("#12123C", 1.0), ("#E2E2F2", 1.0)),
        "fill": "#2A2A7C",
        "text": "#DCDCFF",
        "trans": "#8FE6FF",
    },
    BUBBLE_STYLE_PX_BLUE_TAG: {
        "edge": (("#E2E2F2", 1.0), ("#12123C", 1.0), ("#E2E2F2", 1.0)),
        "fill": "#2A2A7C",
        "text": "#DCDCFF",
        "trans": "#8FE6FF",
        "tag": True,
        "tail": True,
    },
}


def pixel_text_colors(style: str) -> tuple[str, str] | None:
    """像素款自带底色，正文/译文的颜色必须跟着底色走；其它款式返回 None。"""
    spec = _PX_PALETTE.get(style)
    if not spec:
        return None
    return spec["text"], spec["trans"]


def _px_shape(painter: QPainter, rect: QRectF, radius: float, color: QColor) -> None:
    if rect.width() < 1.0 or rect.height() < 1.0:
        return
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    if radius >= 1.0:
        painter.drawRoundedRect(rect, radius, radius)
    else:
        painter.fillRect(rect, color)


def _px_tail_path(rect: QRectF, inset: float = 0.0) -> QPainterPath:
    """从气泡底边**左下角往下**伸的阶梯尾巴：7 级、每级 2px。

    尾巴必须往外落到气泡下面，不能在内部或左侧——左侧上半部是头像，
    标签款那里还有小标签，尾巴放过去不是被盖住就是和标签撞成一团。
    inset 用来生成往里收的同形轮廓，套出「浅边 + 深芯」。
    """
    n, step = 5, 3.0
    x0 = rect.left() + 2.0 + inset * 0.5
    y0 = rect.bottom() - 2.0 + inset * 0.5
    reach = n * step - inset
    drop = n * step - inset
    points = [QPointF(x0, y0)]
    for i in range(1, n + 1):
        x = x0 - reach * i / n
        points.append(QPointF(x, y0 + drop * (i - 1) / n))
        points.append(QPointF(x, y0 + drop * i / n))
    points.append(QPointF(x0, y0 + drop))
    path = QPainterPath()
    path.moveTo(points[0])
    for point in points[1:]:
        path.lineTo(point)
    path.closeSubpath()
    return path


def _px_dotted_frame(painter: QPainter, rect: QRectF, color: QColor) -> None:
    """点状边：横向 2x1、纵向 1x2，间隔 1px。"""
    step = 3.0
    x = rect.left()
    while x + 2 <= rect.right():
        painter.fillRect(QRectF(x, rect.top(), 2, 1), color)
        painter.fillRect(QRectF(x, rect.bottom() - 1, 2, 1), color)
        x += step
    y = rect.top()
    while y + 2 <= rect.bottom():
        painter.fillRect(QRectF(rect.left(), y, 1, 2), color)
        painter.fillRect(QRectF(rect.right() - 1, y, 1, 2), color)
        y += step


def _px_corner_blocks(
    painter: QPainter, rect: QRectF, color: QColor, inner: QColor
) -> None:
    """四角空心小方块：整个压在框内，往外凸会在暗背景上露出一块白。

    视觉上等于「边框在四个角加粗成小方框」，和参考素材一致。
    """
    size = 5.0
    anchors = (
        (rect.left(), rect.top(), 1.0, 1.0),
        (rect.right(), rect.top(), -1.0, 1.0),
        (rect.left(), rect.bottom(), 1.0, -1.0),
        (rect.right(), rect.bottom(), -1.0, -1.0),
    )
    for px, py, dx, dy in anchors:
        x = px if dx > 0 else px - size
        y = py if dy > 0 else py - size
        painter.fillRect(QRectF(x, y, size, size), color)
        painter.fillRect(QRectF(x + 1.4, y + 1.4, size - 2.8, size - 2.8), inner)


def _px_corner_crosses(painter: QPainter, rect: QRectF, color: QColor) -> None:
    """四角小十字：整体压在框内，伸出去会在边上戳出几条断线。"""
    anchors = (
        (rect.left(), rect.top(), 1.0, 1.0),
        (rect.right(), rect.top(), -1.0, 1.0),
        (rect.left(), rect.bottom(), 1.0, -1.0),
        (rect.right(), rect.bottom(), -1.0, -1.0),
    )
    for px, py, dx, dy in anchors:
        cx = px + 4.0 * dx
        cy = py + 4.0 * dy
        painter.fillRect(QRectF(cx - 4, cy - 1, 8, 2), color)
        painter.fillRect(QRectF(cx - 1, cy - 4, 2, 8), color)


def _draw_pixel_bubble(
    painter: QPainter,
    rect: QRectF,
    style: str,
    alpha: int,
    with_tail: bool,
) -> None:
    spec = _PX_PALETTE.get(style)
    if spec is None:
        return
    # 全部对齐到整像素，否则 1px 的线会落在半格上发虚
    r = QRectF(
        round(rect.left()),
        round(rect.top()),
        max(10.0, float(round(rect.width()))),
        max(10.0, float(round(rect.height()))),
    )
    edge = spec["edge"]
    fill_color = with_alpha(QColor(spec["fill"]), alpha)
    outer = with_alpha(QColor(edge[0][0]), alpha)
    radius = max(2.0, min(14.0, r.height() * 0.42)) if spec.get("round") else 0.0

    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, False)
    painter.setPen(Qt.NoPen)

    if spec.get("dotted"):
        _px_shape(painter, r, 0.0, fill_color)
        _px_dotted_frame(painter, r, outer)
    else:
        # 尾巴先落，随后主体覆盖重叠部分，接缝自然
        if with_tail and spec.get("tail"):
            # 尾巴和气泡同构：浅色外线 + 深色填充。
            # 只填浅色实心，浅色背景上会整块糊进背景、尾巴直接消失。
            painter.fillPath(_px_tail_path(r), outer)
            painter.fillPath(_px_tail_path(r, inset=2.0), fill_color)
        cur = QRectF(r)
        rad = radius
        for color, thick in edge:
            _px_shape(painter, cur, rad, with_alpha(QColor(color), alpha))
            cur = QRectF(
                cur.left() + thick,
                cur.top() + thick,
                cur.width() - 2 * thick,
                cur.height() - 2 * thick,
            )
            rad = max(0.0, rad - thick)
            if cur.width() < 3 or cur.height() < 3:
                break
        if cur.width() >= 3 and cur.height() >= 3:
            _px_shape(painter, cur, rad, fill_color)

    # 顶部标题条（灰色横带 + 下沿深线）
    if spec.get("title"):
        bar = QRectF(r.left() + 3, r.top() + 3, r.width() - 6, 11)
        painter.fillRect(bar, with_alpha(QColor(spec["title"]), alpha))
        painter.fillRect(
            QRectF(bar.left(), bar.bottom(), bar.width(), 1),
            with_alpha(QColor(edge[-1][0]), alpha),
        )

    # 左上角突出的小标签（参考图里的「フキダシ」「サンプル」）
    if spec.get("tag"):
        tag_h = 16.0
        tag = QRectF(r.left() + 7, r.top() - tag_h, 52.0, tag_h + 2)
        painter.fillRect(tag, outer)
        inner_tag = tag.adjusted(1.5, 1.5, -1.5, -1.5)
        painter.fillRect(inner_tag, fill_color)
        # 三个方块排成一行会被读成「省略号」，改成三条短横线，像标签里的小字
        dot = with_alpha(QColor(edge[-1][0]), alpha)
        for i in range(3):
            painter.fillRect(
                QRectF(inner_tag.left() + 8 + i * 10, inner_tag.center().y() - 1, 7, 2),
                dot,
            )

    if spec.get("corner") == "block":
        _px_corner_blocks(
            painter, r, with_alpha(QColor(edge[-1][0]), alpha), fill_color
        )
    elif spec.get("corner") == "cross":
        _px_corner_crosses(painter, r, outer)

    painter.restore()


def _round_rect_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def _tail_tip(
    rect: QRectF, avatar_rect: QRectF | None, *, center_on_avatar: bool = False,
) -> QPointF:
    """尾尖跟随头像可见圆弧；头像隐藏时与气泡边缘保持固定距离。"""
    if avatar_rect is not None and avatar_rect.isValid():
        if center_on_avatar:
            center = avatar_rect.center()
            radius = avatar_rect.width() / 2.0
            y = max(rect.top() + 5.0, min(center.y(), rect.top() + min(rect.height() * 0.46, 22.0)))
            dx = math.sqrt(max(0.0, radius ** 2 - (y - center.y()) ** 2))
            return QPointF(center.x() + dx - 1.0, y)
        return QPointF(
            avatar_rect.right() + 0.5,
            avatar_rect.bottom() - avatar_rect.height() * 0.06,
        )
    return QPointF(rect.left() - 7.0, rect.top() + 13.0)


def _bubble_swoosh_path(
    rect: QRectF, radius: float, tip: QPointF, *, tail_depth: float = 17.0,
) -> QPainterPath:
    """弧形尾巴：顶边顺势斜切到尖角，尖角贴在头像右下角（参考图那种）。"""
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    r = min(max(2.0, radius), rect.width() / 2.0, rect.height() / 2.0)
    tip_x = min(tip.x(), left - 4.0)
    tip_y = min(max(tip.y(), top + 5.0), top + min(rect.height() * 0.46, tail_depth))
    shoulder = min(left + max(16.0, r * 1.15), right - r)

    path = QPainterPath()
    path.moveTo(shoulder, top)
    path.lineTo(right - r, top)
    path.arcTo(QRectF(right - 2 * r, top, 2 * r, 2 * r), 90.0, -90.0)
    path.lineTo(right, bottom - r)
    path.arcTo(QRectF(right - 2 * r, bottom - 2 * r, 2 * r, 2 * r), 0.0, -90.0)
    path.lineTo(left + r, bottom)
    path.arcTo(QRectF(left, bottom - 2 * r, 2 * r, 2 * r), 270.0, -90.0)
    path.lineTo(left, min(tip_y + 5.0, bottom - r - 1.0))
    # 左边缘向外收成尖角
    path.quadTo(left - 1.4, tip_y + 1.8, tip_x, tip_y)
    # 尖角斜着回到顶边，肩部用二次曲线收圆，避免生硬的折角
    path.quadTo(
        left + (shoulder - left) * 0.55,
        top + (tip_y - top) * 0.18,
        shoulder,
        top,
    )
    path.closeSubpath()
    return path


def _bubble_neko_path(rect: QRectF, radius: float, tip: QPointF | None) -> QPainterPath:
    """猫耳款：弧形尾巴 + 顶部两只圆润耳朵。"""
    r = max(5.0, min(rect.height() / 2.0, radius))
    path = (
        _bubble_swoosh_path(rect, r, tip)
        if tip is not None
        else _round_rect_path(rect, r)
    )
    width = rect.width()
    ear_w = max(13.0, min(19.0, width * 0.17))
    ear_h = max(9.0, min(13.0, rect.height() * 0.36))
    for cx in (rect.left() + width * 0.27, rect.left() + width * 0.73):
        base = rect.top() + 1.5
        ear = QPainterPath()
        ear.moveTo(cx - ear_w / 2.0, base)
        ear.lineTo(cx - 1.8, rect.top() - ear_h)
        ear.quadTo(cx, rect.top() - ear_h - 1.8, cx + 1.8, rect.top() - ear_h)
        ear.lineTo(cx + ear_w / 2.0, base)
        ear.closeSubpath()
        path = path.united(ear)
    return path


def _rounded_polygon(points: list[QPointF], radii: list[float]) -> QPainterPath:
    """给任意多边形逐个顶点倒圆角（顶点处用二次曲线，切线连续）。"""
    count = len(points)
    path = QPainterPath()
    for i in range(count):
        cur = points[i]
        prev = points[(i - 1) % count]
        nxt = points[(i + 1) % count]
        r = max(0.0, radii[i])
        v1 = QPointF(prev.x() - cur.x(), prev.y() - cur.y())
        v2 = QPointF(nxt.x() - cur.x(), nxt.y() - cur.y())
        l1 = max(0.001, (v1.x() ** 2 + v1.y() ** 2) ** 0.5)
        l2 = max(0.001, (v2.x() ** 2 + v2.y() ** 2) ** 0.5)
        d1 = min(r, l1 * 0.5)
        d2 = min(r, l2 * 0.5)
        p1 = QPointF(cur.x() + v1.x() / l1 * d1, cur.y() + v1.y() / l1 * d1)
        p2 = QPointF(cur.x() + v2.x() / l2 * d2, cur.y() + v2.y() / l2 * d2)
        if i == 0:
            path.moveTo(p1)
        else:
            path.lineTo(p1)
        path.quadTo(cur, p2)
    path.closeSubpath()
    return path


def _radii_rect_path(
    rect: QRectF, tl: float, tr: float, br: float, bl: float
) -> QPainterPath:
    """四角可以给不同半径的圆角矩形。"""
    left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
    h = rect.height()
    limit = h / 2.0
    tl, tr, br, bl = (max(0.0, min(v, limit)) for v in (tl, tr, br, bl))
    path = QPainterPath()
    path.moveTo(left + tl, top)
    path.lineTo(right - tr, top)
    if tr > 0.5:
        path.arcTo(QRectF(right - 2 * tr, top, 2 * tr, 2 * tr), 90.0, -90.0)
    else:
        path.lineTo(right, top)
    path.lineTo(right, bottom - br)
    if br > 0.5:
        path.arcTo(QRectF(right - 2 * br, bottom - 2 * br, 2 * br, 2 * br), 0.0, -90.0)
    else:
        path.lineTo(right, bottom)
    path.lineTo(left + bl, bottom)
    if bl > 0.5:
        path.arcTo(QRectF(left, bottom - 2 * bl, 2 * bl, 2 * bl), 270.0, -90.0)
    else:
        path.lineTo(left, bottom)
    path.lineTo(left, top + tl)
    if tl > 0.5:
        path.arcTo(QRectF(left, top, 2 * tl, 2 * tl), 180.0, -90.0)
    else:
        path.lineTo(left, top)
    path.closeSubpath()
    return path


# 喉管款：上下两条边落在气泡左边缘的位置（占气泡高度比例）+ 汇聚点落在头像内部的哪一点
_TAIL_SPAN = (0.12, 0.60)
_TAIL_APEX = (0.18, 0.52)   # 以头像半径为单位的偏移


# 脖颈款：过渡弧落脚在头像圆周的哪个角度（0=正右，90=正下）
_NECK_ANGLE = 62.0


# ----------------------------------------------------------------------
# 付费条目（礼物 / 上舰 / SC）款式
# ----------------------------------------------------------------------
PAID_STYLE_CLASSIC = "classic"
PAID_STYLE_GLOW = "glow"
PAID_STYLE_CARD = "card"
PAID_STYLE_GLASS = "glass"
PAID_STYLE_BAR = "bar"

PAID_STYLES = (
    PAID_STYLE_GLOW,
    PAID_STYLE_CARD,
    PAID_STYLE_GLASS,
    PAID_STYLE_BAR,
    PAID_STYLE_CLASSIC,
)


def _rounded_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def _paid_alpha(ap, value: float) -> int:
    """按「付费条目不透明度」设置缩放款式里写死的 alpha。

    默认 85 对应 1:1，用户调低这一项时整个卡片会一起变淡，调到 0 等于关掉底色。
    """
    scale = max(0.0, min(140.0, float(ap.paid_bg_opacity))) / 85.0
    return max(0, min(255, int(value * scale)))


def _style_glow(painter: QPainter, rect: QRectF, msg: DanmakuMessage, cfg: AppConfig) -> None:
    """色晕渐变：左侧浓、右侧淡出的同色晕染，配一根细竖条。"""
    ap = cfg.appearance
    accent = accent_color(msg, cfg)
    radius = max(6.0, float(ap.item_radius) - 2.0)
    path = _rounded_path(rect, radius)

    start = QColor(accent)
    start.setAlpha(_paid_alpha(ap, 132))
    middle = QColor(accent)
    middle.setAlpha(_paid_alpha(ap, 58))
    end = QColor(accent)
    end.setAlpha(0)
    gradient = QLinearGradient(rect.left(), 0.0, rect.right(), 0.0)
    gradient.setColorAt(0.00, start)
    gradient.setColorAt(0.45, middle)
    gradient.setColorAt(0.88, end)
    gradient.setColorAt(1.00, end)
    painter.fillPath(path, gradient)

    bar = QRectF(rect.left() + 1.0, rect.top() + 5.0, 3.2, max(2.0, rect.height() - 10.0))
    painter.fillPath(_rounded_path(bar, 1.6), QColor(accent))


def _style_card(painter: QPainter, rect: QRectF, msg: DanmakuMessage, cfg: AppConfig) -> None:
    """原生色卡：accent 与夜蓝混出的深色卡 + 顶部渐变光带 + 同色细描边。"""
    ap = cfg.appearance
    accent = accent_color(msg, cfg)
    radius = max(6.0, float(ap.item_radius) - 4.0)
    path = _rounded_path(rect, radius)

    base = QColor(
        int(20 * 0.70 + accent.red() * 0.30),
        int(22 * 0.70 + accent.green() * 0.30),
        int(30 * 0.70 + accent.blue() * 0.30),
    )
    base.setAlpha(_paid_alpha(ap, 238))
    painter.fillPath(path, base)

    painter.save()
    painter.setClipPath(path, Qt.IntersectClip)
    top = QColor(accent)
    top.setAlpha(_paid_alpha(ap, 255))
    mid = QColor(accent)
    mid.setAlpha(_paid_alpha(ap, 120))
    tail = QColor(accent)
    tail.setAlpha(0)
    gradient = QLinearGradient(rect.left(), 0.0, rect.right(), 0.0)
    gradient.setColorAt(0.00, top)
    gradient.setColorAt(0.45, mid)
    gradient.setColorAt(1.00, tail)
    painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 3.6), gradient)
    painter.restore()

    edge = QColor(accent)
    edge.setAlpha(_paid_alpha(ap, 92))
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(edge, 1.0))
    painter.drawPath(path)


def _style_glass(painter: QPainter, rect: QRectF, msg: DanmakuMessage, cfg: AppConfig) -> None:
    """玻璃卡片：中性暗玻璃 + 左上同色柔光 + 白色高光边缘。"""
    ap = cfg.appearance
    accent = accent_color(msg, cfg)
    radius = max(8.0, float(ap.item_radius))
    path = _rounded_path(rect, radius)

    painter.fillPath(path, QColor(16, 18, 28, _paid_alpha(ap, 168)))

    painter.save()
    painter.setClipPath(path, Qt.IntersectClip)
    glow = QRadialGradient(
        rect.left() + rect.width() * 0.16,
        rect.top(),
        max(1.0, rect.width() * 0.85),
    )
    inner = QColor(accent)
    inner.setAlpha(_paid_alpha(ap, 62))
    outer = QColor(accent)
    outer.setAlpha(0)
    glow.setColorAt(0.0, inner)
    glow.setColorAt(1.0, outer)
    painter.fillRect(rect, glow)
    painter.restore()

    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor(255, 255, 255, 46), 1.0))
    painter.drawPath(path)

    painter.save()
    painter.setClipPath(path, Qt.IntersectClip)
    painter.fillRect(
        QRectF(rect.left() + 2.0, rect.top(), max(0.0, rect.width() - 4.0), 1.0),
        QColor(255, 255, 255, 74),
    )
    painter.restore()


def _style_bar(painter: QPainter, rect: QRectF, msg: DanmakuMessage, cfg: AppConfig) -> None:
    """极简侧带：极淡黑底 + 一条贯穿全高的粗色带。"""
    ap = cfg.appearance
    accent = accent_color(msg, cfg)
    radius = max(4.0, float(ap.item_radius) - 6.0)
    path = _rounded_path(rect, radius)

    painter.fillPath(path, QColor(0, 0, 0, _paid_alpha(ap, 118)))

    painter.save()
    painter.setClipPath(path, Qt.IntersectClip)
    top = QColor(accent)
    top.setAlpha(_paid_alpha(ap, 255))
    bottom = QColor(accent).darker(140)
    bottom.setAlpha(_paid_alpha(ap, 170))
    gradient = QLinearGradient(0.0, rect.top(), 0.0, rect.bottom())
    gradient.setColorAt(0.0, top)
    gradient.setColorAt(1.0, bottom)
    painter.fillRect(QRectF(rect.left(), rect.top(), 5.5, rect.height()), gradient)
    painter.restore()


_PAID_STYLE_DRAWERS = {
    PAID_STYLE_GLOW: _style_glow,
    PAID_STYLE_CARD: _style_card,
    PAID_STYLE_GLASS: _style_glass,
    PAID_STYLE_BAR: _style_bar,
}


def _draw_paid_background(
    painter: QPainter, rect: QRectF, msg: DanmakuMessage, cfg: AppConfig, style: str
) -> None:
    drawer = _PAID_STYLE_DRAWERS.get(style)
    if drawer is not None:
        drawer(painter, rect, msg, cfg)


_PAID_EFFECT_SECONDS = {KIND_GIFT: 1.20, KIND_SUPER_CHAT: 1.55}
_GUARD_EFFECT_SECONDS = {3: 1.25, 2: 1.50, 1: 1.80}


def paid_effect_duration(msg: DanmakuMessage) -> float:
    if msg.kind == KIND_GUARD:
        return _GUARD_EFFECT_SECONDS.get(msg.guard_level, 1.25)
    return _PAID_EFFECT_SECONDS.get(msg.kind, 0.0)


def paid_effect_bounds(card: QRectF) -> QRectF:
    """返回卡片底部的动效区，排版已给正文及其描边、阴影留足空间。"""
    return card.adjusted(10.0, card.height() - _PAID_EFFECT_FOOTER + 2.0, -10.0, -3.0)


def _draw_gift_sparks(
    painter: QPainter, bounds: QRectF, color: QColor, count: int,
    origin: float | None, progress: float, strength: float,
) -> None:
    # 从礼物图标下方散开，礼物数量越多，星点越密。
    x_start = bounds.left() + bounds.width() * 0.22 if origin is None else origin
    x_start = max(bounds.left() + 5.0, min(x_start, bounds.right() - 5.0))
    y_start = bounds.center().y()
    core = color.lighter(145)
    for index in range(4 + min(4, max(0, count - 1))):
        age = progress - index * 0.042
        if age <= 0.0:
            continue
        target = bounds.left() + 3.0 if index % 3 == 2 else bounds.right() - 3.0
        travel = (1.0 - (1.0 - age) ** 2) * (0.42 + index * 0.075)
        x = x_start + (target - x_start) * travel
        y = y_start + (index % 3 - 1) * 1.5 * math.sin(age * math.pi)
        size = (3.5 if index % 2 == 0 else 2.2) * (1.0 - age * 0.55)
        star = QPainterPath()
        star.moveTo(x, y - size)
        star.quadTo(x + 0.7, y - 0.7, x + size, y)
        star.quadTo(x + 0.7, y + 0.7, x, y + size)
        star.quadTo(x - 0.7, y + 0.7, x - size, y)
        star.quadTo(x - 0.7, y - 0.7, x, y - size)
        star.closeSubpath()
        alpha = round(255 * strength * min(1.0, age * 15.0))
        painter.fillPath(star, with_alpha(core, alpha))


def _draw_sc_sweep(
    painter: QPainter, bounds: QRectF, color: QColor, progress: float, strength: float,
) -> None:
    # 从左往右扫过底边，SC 的金额和倒计时留在上方原位。
    track = bounds.adjusted(0.0, 2.5, 0.0, -2.5)
    path = _rounded_path(track, track.height() / 2.0)
    painter.fillPath(path, with_alpha(color.darker(170), round(135 * strength)))
    span = min(52.0, bounds.width() * 0.28)
    x = bounds.left() - span + progress * (bounds.width() + span * 2.0)
    light = QLinearGradient(x - span, 0.0, x + span, 0.0)
    light.setColorAt(0.0, with_alpha(color, 0))
    light.setColorAt(0.35, with_alpha(color, round(140 * strength)))
    light.setColorAt(0.58, with_alpha(color.lighter(160), round(255 * strength)))
    light.setColorAt(1.0, with_alpha(color, 0))
    painter.fillPath(path, QBrush(light))


def _draw_guard_wings(
    painter: QPainter, bounds: QRectF, color: QColor, level: int, progress: float, strength: float,
) -> None:
    # 舰长、提督、总督的翼纹从中心向两边展开，层数按等级递增。
    center = bounds.center()
    layers = {1: 3, 2: 2}.get(level, 1)
    for index in range(layers):
        age = progress - index * 0.10
        if age <= 0.0:
            continue
        unfold = 1.0 - (1.0 - min(1.0, age * 3.5)) ** 3
        width = bounds.width() * (0.40 - index * 0.075) * unfold
        y = center.y() + (index - (layers - 1) / 2.0) * 2.4
        tip = center.x()
        wing = QPainterPath()
        wing.moveTo(tip - width, y - 1.2)
        wing.lineTo(tip - width * 0.30, y - 1.2)
        wing.lineTo(tip, y + 1.2)
        wing.lineTo(tip + width * 0.30, y - 1.2)
        wing.lineTo(tip + width, y - 1.2)
        alpha = round(245 * strength * min(1.0, age * 10.0))
        tint = with_alpha(color.lighter(148 - index * 10), alpha)
        painter.strokePath(wing, QPen(tint, 1.65, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))


def draw_paid_effect(
    painter: QPainter, bounds: QRectF, msg: DanmakuMessage, cfg: AppConfig, progress: float,
    *, gift_origin: float | None = None,
) -> None:
    """绘制单条付费互动的短动效，严格裁剪在排版预留的区域内。"""
    strength = min(1.0, progress * 12.0) * (1.0 - progress) ** 0.70
    color = accent_color(msg, cfg)
    painter.save()
    try:
        painter.setClipRect(bounds, Qt.IntersectClip)
        if msg.kind == KIND_GIFT:
            _draw_gift_sparks(painter, bounds, color, msg.gift_count, gift_origin, progress, strength)
        elif msg.kind == KIND_SUPER_CHAT:
            _draw_sc_sweep(painter, bounds, color, progress, strength)
        elif msg.kind == KIND_GUARD:
            if msg.guard_level in (1, 2, 3):
                color = qcolor(_guard_bubble_color(cfg.appearance, msg))
            _draw_guard_wings(painter, bounds, color, msg.guard_level, progress, strength)
    finally:
        painter.restore()


def _draw_background(painter: QPainter, rect: QRectF, msg: DanmakuMessage, cfg: AppConfig) -> None:
    ap = cfg.appearance
    radius = float(ap.item_radius)
    use_bubble = bool(ap.bubble_enabled) and msg.kind == KIND_DANMAKU
    paid = msg.kind in (KIND_GIFT, KIND_SUPER_CHAT, KIND_GUARD)
    style = str(getattr(ap, "paid_style", PAID_STYLE_GLOW) or PAID_STYLE_GLOW)

    # 付费条目走独立款式；classic 或关掉条目背景时保留老画法
    if paid and ap.bg_enabled and style != PAID_STYLE_CLASSIC:
        _draw_paid_background(painter, rect, msg, cfg, style)
        return

    opacity = ap.paid_bg_opacity if paid else ap.bg_opacity
    if ap.bg_enabled and opacity > 0 and not use_bubble:
        alpha = int(255 * max(0, min(100, opacity)) / 100)
        color = qcolor(ap.bg_color, alpha)
        if msg.kind == KIND_SUPER_CHAT:
            # SC 用暗金色底，保证白色文字依然清晰
            color = qcolor(ap.sc_color, alpha).darker(380)
            color.setAlpha(alpha)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        painter.fillPath(path, color)

    if msg.kind in (KIND_GIFT, KIND_SUPER_CHAT, KIND_GUARD):
        accent = accent_color(msg, cfg)
        bar_width = 4.0
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, bar_width * 2, rect.height()), bar_width, bar_width)
        gradient = QLinearGradient(0, 0, 0, rect.height())
        gradient.setColorAt(0.0, accent)
        gradient.setColorAt(1.0, with_alpha(accent, 90))
        painter.fillPath(path, QBrush(gradient))


def _draw_header(
    painter: QPainter,
    msg: DanmakuMessage,
    cfg: AppConfig,
    x: float,
    y: float,
    right_edge: float,
    height: float,
    name_block: TextBlock | None,
    badge: str,
    badge_font: QFont,
    time_text: str,
    time_font: QFont | None,
    time_w: float,
    level_w: float,
    medal_w: float,
    badge_h: float,
    badge_gap: float,
    outline: QColor | None,
    outline_width: float,
    shadow: QColor | None,
    shadow_offset: float,
    soft_bubble: bool,
    light_bubble: bool,
    light_ink: tuple[QColor | None, float],
) -> QRectF | None:
    """绘制头部，返回粉丝牌的矩形（大航海牌会据此叠加动画特效）。"""
    ap = cfg.appearance
    cursor = x
    fx_rect: QRectF | None = None
    # 类型标签（礼物 / SC / 上舰 …），与其它徽章同一水平线
    pill_h = float(badge_font.pixelSize()) + 8.0
    if badge:
        accent = accent_color(msg, cfg)
        metrics = QFontMetricsF(badge_font)
        pill_w = metrics.horizontalAdvance(badge) + 12.0
        pill_rect = QRectF(cursor, y + (height - pill_h) / 2.0, pill_w, pill_h)
        path = QPainterPath()
        path.addRoundedRect(pill_rect, pill_h / 2.0, pill_h / 2.0)
        painter.fillPath(path, with_alpha(accent, 235))
        painter.setPen(QColor("#101014"))
        painter.setFont(badge_font)
        painter.drawText(pill_rect, int(Qt.AlignCenter), badge)
        cursor += pill_w + 6.0

    # 徽章对齐名字的第一行，名字折行时不会浮到中间
    badge_top = _badge_top(y, height, badge_h, name_block)
    if level_w > 0:
        draw_level(painter, cursor, badge_top, badge_h, msg.user_level, ap.font_family)
        cursor += level_w + badge_gap
    if medal_w > 0:
        draw_medal(painter, cursor, badge_top, badge_h, msg, ap.font_family, ap.medal_color)
        if msg.guard_level:
            fx_rect = QRectF(cursor, badge_top, medal_w, badge_h)
        cursor += medal_w + badge_gap

    if name_block is not None:
        name_color = qcolor(ap.name_color)
        if msg.guard_level:
            name_color = qcolor(ap.guard_color)
        elif soft_bubble and name_color == qcolor(AppearanceConfig.name_color):
            name_color = QColor("#273A66" if light_bubble else "#DCE7F6")
            if light_bubble:
                outline, outline_width = light_ink
                shadow = None
                shadow_offset = 0.0
        name_block.draw(
            painter,
            cursor,
            y + (height - name_block.height) / 2.0,
            name_color,
            outline,
            outline_width,
            shadow,
            shadow_offset,
        )
        cursor += name_block.natural_width(name_block.width)

    if time_font is not None and time_w > 0:
        start = max(cursor, right_edge - time_w)
        # 空间实在不够就不画时间，避免和用户名叠在一起
        if start + time_w <= right_edge + 1.0:
            time_color = qcolor(ap.text_color)
            if light_bubble and time_color == qcolor(AppearanceConfig.text_color):
                time_block = TextBlock(time_text, time_font, time_w, 0)
                time_block.draw(
                    painter, right_edge - time_block.natural_width(time_w),
                    y + (height - time_block.height) / 2.0,
                    QColor(_LIGHT_BUBBLE_SECONDARY), *light_ink,
                )
            else:
                painter.setFont(time_font)
                painter.setPen(with_alpha(time_color, 190 if light_bubble else 160))
                painter.drawText(
                    QRectF(start, y, right_edge - start, height),
                    int(Qt.AlignRight | Qt.AlignVCenter),
                    time_text,
                )

    return fx_rect


def _badge_top(y: float, height: float, badge_h: float, name_block: TextBlock | None) -> float:
    """徽章垂直位置：优先与名字第一行居中对齐。"""
    if name_block is not None and name_block.lines:
        first = float(name_block.lines[0].height())
        if first >= badge_h:
            return y + (first - badge_h) / 2.0
    return y + (height - badge_h) / 2.0


def _draw_avatar(
    painter: QPainter,
    avatar: QPixmap | None,
    rect: QRectF,
    msg: DanmakuMessage,
    dpr: float,
    *,
    rim_color: QColor | None = None,
) -> None:
    size = rect.width()
    circle = QPainterPath()
    circle.addEllipse(rect)

    painter.save()
    painter.setClipPath(circle)
    if avatar is not None and not avatar.isNull():
        scaled = avatar.scaled(
            int(size * dpr),
            int(size * dpr),
            Qt.KeepAspectRatioByExpanding,
            Qt.SmoothTransformation,
        )
        source = QRectF(
            max(0.0, (scaled.width() - size * dpr) / 2.0),
            max(0.0, (scaled.height() - size * dpr) / 2.0),
            min(float(scaled.width()), size * dpr),
            min(float(scaled.height()), size * dpr),
        )
        painter.drawPixmap(rect, scaled, source)
    else:
        name = msg.username.strip()
        color = _fallback_color(msg) if name else QColor("#303A49")
        if rim_color is not None and name:
            color = QColor.fromHsl(color.hslHue(), 104, 95)
        sheen = QLinearGradient(rect.topLeft(), rect.bottomRight())
        sheen.setColorAt(0.0, color.lighter(135))
        sheen.setColorAt(1.0, color)
        painter.fillPath(circle, sheen)
        foreground = QColor(241, 245, 252, 220)
        if name:
            painter.setFont(make_font("Microsoft YaHei UI", size * 0.43, bold=True))
            painter.setPen(foreground)
            painter.drawText(rect, Qt.AlignCenter, name[:1].upper())
        else:
            x, y = rect.center().x(), rect.top()
            painter.setPen(Qt.NoPen)
            painter.setBrush(foreground)
            painter.drawEllipse(QPointF(x, y + size * 0.37), size * 0.10, size * 0.10)
            painter.drawRoundedRect(
                QRectF(x - size * 0.17, y + size * 0.51, size * 0.34, size * 0.19),
                size * 0.10, size * 0.10,
            )
    painter.restore()

    painter.setBrush(Qt.NoBrush)
    if rim_color is not None:
        painter.setPen(QPen(with_alpha(rim_color.darker(250), 205), 1.6))
        painter.drawEllipse(rect.adjusted(0.8, 0.8, -0.8, -0.8))
        painter.setPen(QPen(with_alpha(rim_color.lighter(132), 225), 1.0))
        painter.drawEllipse(rect.adjusted(1.9, 1.9, -1.9, -1.9))
    else:
        painter.setPen(QPen(QColor(255, 255, 255, 60), 1.2))
        painter.drawEllipse(rect.adjusted(0.6, 0.6, -0.6, -0.6))


def _fallback_color(msg: DanmakuMessage) -> QColor:
    seed = f"{msg.uid}-{msg.username}".encode("utf-8", errors="ignore")
    digest = hashlib.md5(seed).digest()
    hue = digest[0] * 360 // 256
    return QColor.fromHsl(hue, 75, 62)
