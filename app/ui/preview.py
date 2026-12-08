"""设置面板中的实时预览。"""

from __future__ import annotations

import math
import time
from collections import deque

from PySide6.QtCore import QEvent, QRect, QSignalBlocker, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig
from ..i18n import tr
from ..translate import MUTUAL_ZH_JA
from ..models import (
    KIND_DANMAKU,
    KIND_ENTER,
    KIND_GIFT,
    KIND_GUARD,
    KIND_SUPER_CHAT,
    DanmakuMessage,
    Emote,
)
from .avatar import AvatarLoader
from .danmaku_view import DanmakuView
from .icon import logo_pixmap

# 主播窗默认 75%，OBS 默认把实际宽度等比缩到设置面板内。
ZOOM_STEPS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0)
DEFAULT_ZOOM = 0.75
_FIT_ZOOM = "fit"

_BACKGROUNDS = {
    "game": ["#2B1055", "#7597DE", "#FF6B9D"],
    "dark": ["#0B0F17", "#1B2436", "#2C3A52"],
    "light": ["#F5F7FA", "#E4E9F2", "#FFFFFF"],
    "green": ["#0B3D1F", "#1F8A46", "#0B3D1F"],
    "checker": ["#202020", "#3A3A3A", "#202020"],
}

_TARGET_CHOICES = (("stream", "preview.target_obs"), ("main", "preview.target_main"))
_BACKGROUND_CHOICES = tuple((name, f"preview.bg_{name}") for name in ("obs", *_BACKGROUNDS))
_SAMPLE_CHOICES = (
    ("all", "preview.sample_all"),
    (KIND_DANMAKU, "preview.sample_chat"),
    (KIND_GIFT, "preview.sample_gift"),
    (KIND_SUPER_CHAT, "preview.sample_sc"),
    (KIND_GUARD, "preview.sample_guard"),
)
_PREVIEW_FACE = "preview:milky-avatar"
_PREVIEW_GIFT = "preview:milky-gift"
_PREVIEW_NAMES = ("Mika", "Hana", "Nao", "Rin")
_PREVIEW_EMOTE = "[礼盒]"

# 日/中/英样例用于展示译文方向。分窗时日译中进推流窗，中译日进主播窗。
# 字段：日语, 中文, 英文, 用户等级, 勋章等级, 勋章颜色, 大航海等级
_SAMPLE_DANMAKU = [
    ("初見です！夕焼けのステージに入った瞬間、曲と照明がぴったりで見入っちゃいました。",
     "初次见面！走进夕阳下的舞台那一刻，音乐和灯光配合得太好了，我一下就看入迷了。",
     "First time here! The music and lighting came together as soon as you stepped onto the stage at sunset.",
     14, 31, "#5C94FC", 0),
    ("このゲームのグラフィック、美しすぎる！",
     "这个游戏的画面也太好看了吧！", "The graphics in this game are gorgeous!",
     22, 25, "#5C94FC", 3),
    ("この曲知ってる！神曲すぎる",
     "这首歌我知道！简直是神曲", "I know this song! It's a total banger",
     32, 40, "#FFB62E", 2),
    ("立ち回りうまい、勉強になる",
     "主播的操作好稳，学到了", "Your plays are so steady, learned a lot",
     6, 17, "#FF86B3", 0),
]

# 礼物 / 醒目留言 / 上舰 / 进场 的样例，同样带三语文本（发送者名字同样按序号生成）
_SAMPLE_GIFT = ("小花花", 10, 1.0)
_SAMPLE_SC = ("がんばって！今日も楽しく配信してね～",
              "加油！今天也要开心地直播哦～", "Keep it up! Have fun streaming today~", 30, 60)
_SAMPLE_GUARD = ("舰长", 3)
_SAMPLE_ENTER = "Milky"


def _pair(ja: str, zh: str, en: str, target: str, index: int) -> tuple[str, str]:
    """按目标语言返回 (原文, 译文)。互译模式下交替演示两个方向。"""
    if target == "en":
        return ja, en
    if target == MUTUAL_ZH_JA:
        return (ja, zh) if index % 2 == 0 else (zh, ja)
    if target == "ja":
        return zh, ja
    return ja, zh


def build_sample_messages(target: str, *, split_windows: bool = False) -> list[DanmakuMessage]:
    """生成预览用的样例弹幕（设置面板预览与文档截图共用同一套文案）。

    截图工具沿用按顺序编号的样例；设置预览另外填入昵称和本地图片。
    """
    now = time.time()
    result: list[DanmakuMessage] = []

    def sample_text(ja: str, zh: str, en: str, index: int) -> tuple[str, str, dict[str, str]]:
        if split_windows:
            content, translated = _pair(ja, zh, en, MUTUAL_ZH_JA, index)
            return content, translated, {"zh" if index % 2 == 0 else "ja": translated}
        content, translated = _pair(ja, zh, en, target, len(result))
        return content, translated, {}

    def add_danmaku(index: int) -> None:
        ja, zh, en, level, medal_level, color, guard = _SAMPLE_DANMAKU[index]
        content, translated, translations = sample_text(ja, zh, en, index)
        result.append(
            DanmakuMessage(
                kind=KIND_DANMAKU,
                uid=1000 + index,
                username=str(len(result)),
                content=content,
                timestamp=now,
                translated=translated,
                translate_state=2,
                translations=translations,
                trans_lang=next(iter(translations), "ja"),
                user_level=level,
                medal_name="Milu喵",
                medal_level=medal_level,
                medal_color=color,
                guard_level=guard,
            )
        )

    add_danmaku(0)
    gift, count, price = _SAMPLE_GIFT
    result.append(DanmakuMessage(kind=KIND_GIFT, uid=2001, username=str(len(result)),
                                 content=gift, gift_name=gift, gift_count=count,
                                 gift_price=price, timestamp=now))
    add_danmaku(1)
    gift, guard_level = _SAMPLE_GUARD
    result.append(DanmakuMessage(kind=KIND_GUARD, uid=2003, username=str(len(result)),
                                 content=gift, gift_name=gift, gift_count=1,
                                 guard_level=guard_level, timestamp=now))
    add_danmaku(2)
    ja, zh, en, price, seconds = _SAMPLE_SC
    content, translated, translations = sample_text(ja, zh, en, 0)
    # 总督（guard_level=1）：金色大航海牌 + 三层流光 / 双环 / 金芒特效
    result.append(DanmakuMessage(kind=KIND_SUPER_CHAT, uid=2002, username=str(len(result)),
                                 content=content, sc_price=price, sc_time=seconds,
                                 sc_deadline=time.monotonic() + seconds,
                                 timestamp=now, translated=translated, translate_state=2,
                                 translations=translations,
                                 trans_lang=next(iter(translations), "ja"),
                                 user_level=45, medal_name="Milu喵", medal_level=52,
                                 medal_color="#FFB62E", guard_level=1))
    result.append(DanmakuMessage(kind=KIND_ENTER, uid=2004, username=str(len(result)),
                                 content=_SAMPLE_ENTER, timestamp=now))
    add_danmaku(3)
    return result


def _sample_gift_icon() -> QPixmap:
    """离线礼盒示意图，走实时礼物的图片排版和动效定位。"""
    pixmap = QPixmap(56, 56)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#E36C9D"))
    painter.drawRoundedRect(QRect(10, 25, 36, 25), 5, 5)
    painter.setBrush(QColor("#FBB4D0"))
    painter.drawRoundedRect(QRect(6, 18, 44, 12), 4, 4)
    ribbon = QColor("#FFE9A8")
    painter.fillRect(QRect(25, 18, 6, 32), ribbon)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(ribbon, 4.0))
    painter.drawEllipse(QRect(13, 7, 15, 12))
    painter.drawEllipse(QRect(28, 7, 15, 12))
    painter.end()
    return pixmap


class _PreviewView(DanmakuView):
    layout_height_changed = Signal()
    target = "stream"
    _measured_height = 0.0

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        try:
            self.paint_content(painter, target=self.target)
        finally:
            painter.end()
        height = self.content_height_for(self.target)
        if abs(self._measured_height - height) > 0.01:
            self._measured_height = height
            self.layout_height_changed.emit()


class _Canvas(QWidget):
    """模拟直播画面的背景，用于检查弹幕可读性。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = "obs"
        self.stream_bg = QColor("#000000")
        self.view: QWidget | None = None

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.view is not None:
            self.view.setGeometry(0, 0, self.width(), self.height())

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        if self.kind == "obs":
            painter.fillRect(self.rect(), self.stream_bg)
            painter.end()
            return
        painter.setRenderHint(QPainter.Antialiasing)
        colors = _BACKGROUNDS.get(self.kind, _BACKGROUNDS["game"])
        gradient = QLinearGradient(0, 0, self.width(), self.height())
        gradient.setColorAt(0.0, QColor(colors[0]))
        gradient.setColorAt(0.5, QColor(colors[1]))
        gradient.setColorAt(1.0, QColor(colors[2]))
        painter.fillRect(self.rect(), gradient)

        if self.kind == "checker":
            painter.setPen(Qt.NoPen)
            size = 18
            for row in range(self.height() // size + 1):
                for col in range(self.width() // size + 1):
                    if (row + col) % 2 == 0:
                        painter.setBrush(QColor(255, 255, 255, 18))
                        painter.drawRect(col * size, row * size, size, size)
        else:
            # 抽象画面元素，模拟真实直播内容
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 22))
            path = QPainterPath()
            path.addEllipse(self.width() * 0.55, self.height() * 0.12, self.width() * 0.7,
                            self.width() * 0.7)
            painter.fillPath(path, QColor(255, 255, 255, 26))
            painter.setBrush(QColor(0, 0, 0, 45))
            painter.drawRoundedRect(
                QRect(int(self.width() * 0.05), int(self.height() * 0.68),
                      int(self.width() * 0.9), int(self.height() * 0.22)), 14, 14
            )
            painter.setPen(QPen(QColor(255, 255, 255, 40), 1))
            painter.drawLine(0, int(self.height() * 0.62), self.width(), int(self.height() * 0.62))
        painter.end()


class PreviewPane(QWidget):
    """左侧是配置项，右侧实时预览（支持缩放，放大后拖动滚动条看细节）。"""

    def __init__(self, cfg: AppConfig, avatar_loader: AvatarLoader, parent: QWidget | None = None):
        super().__init__(parent)
        self._cfg = cfg
        self._loader = avatar_loader
        self._gift_icon = _sample_gift_icon()
        self._sample_options = self._replay_options(cfg)
        self._sample_queue: deque[DanmakuMessage] = deque()
        self._stream_width = 0
        self._zoom = 1.0
        self._zoom_choices = {"stream": _FIT_ZOOM, "main": DEFAULT_ZOOM}
        self._syncing = False
        self.setMinimumWidth(340)
        self.setMaximumWidth(440)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        header = QHBoxLayout()
        self.target_combo = QComboBox()
        self.bg_combo = QComboBox()
        self.sample_combo = QComboBox()
        for combo, choices in self._choices():
            for value, label in choices:
                combo.addItem(tr(label), value)
        self.zoom_combo = QComboBox()
        self.zoom_combo.setToolTip(tr("preview.zoom_hint"))
        self._populate_zoom_choices("stream")
        self.zoom_combo.currentIndexChanged.connect(self._on_zoom_changed)
        self.refresh_btn = QPushButton(tr("preview.replay"))
        header.addWidget(self.target_combo, 1)
        header.addWidget(self.bg_combo, 1)
        header.addWidget(self.zoom_combo, 0)
        root.addLayout(header)

        playback = QHBoxLayout()
        playback.addWidget(self.sample_combo, 1)
        playback.addWidget(self.refresh_btn)
        root.addLayout(playback)

        # 预览能独立缩放，放大后可滚动查看画布的边缘。
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignHCenter | Qt.AlignBottom)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setContentsMargins(0, 0, 0, 0)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.canvas = _Canvas()
        self.scroll.setWidget(self.canvas)
        root.addWidget(self.scroll, 1)
        self.canvas.installEventFilter(self)

        self._update_stream_background()
        self.view = _PreviewView(self._preview_cfg(), avatar_loader, avatar_loader, self.canvas)
        self.canvas.view = self.view
        self.view.setGeometry(self.canvas.rect())
        self.view.show()

        # 画布尺寸的重算推迟一拍：布局还没算完时 scroll 的尺寸是旧的。
        # 用挂在 self 上的定时器，窗口销毁时一起收掉，不会在关闭后回调。
        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.setInterval(0)
        self._sync_timer.timeout.connect(self._sync_canvas_size)
        self.view.layout_height_changed.connect(self._sync_timer.start)
        self._restore_timer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.setInterval(0)
        self._restore_timer.timeout.connect(self._restore_scroll)
        self._start_timer = QTimer(self)
        self._start_timer.setSingleShot(True)
        self._start_timer.setInterval(120)
        self._start_timer.timeout.connect(self.refresh)
        self._replay_timer = QTimer(self)
        self._replay_timer.setInterval(85)
        self._replay_timer.timeout.connect(self._play_next)
        self.target_combo.currentIndexChanged.connect(self._on_target_changed)
        self.bg_combo.currentIndexChanged.connect(self._on_bg_changed)
        self.sample_combo.currentIndexChanged.connect(lambda _index: self.refresh())
        self.refresh_btn.clicked.connect(self.refresh)
        self._scroll_ratio_v = 0.0
        self._scroll_ratio_h = 0.0
        self._sync_timer.start()
        self._start_timer.start()

    def _choices(self) -> tuple:
        return (
            (self.target_combo, _TARGET_CHOICES),
            (self.bg_combo, _BACKGROUND_CHOICES),
            (self.sample_combo, _SAMPLE_CHOICES),
        )

    def _populate_zoom_choices(self, target: str) -> None:
        with QSignalBlocker(self.zoom_combo):
            self.zoom_combo.clear()
            if target == "stream":
                self.zoom_combo.addItem(tr("preview.zoom_fit"), _FIT_ZOOM)
            for zoom in ZOOM_STEPS:
                self.zoom_combo.addItem(f"{int(round(zoom * 100))}%", zoom)
            self.zoom_combo.setFixedWidth(104 if target == "stream" else 78)
            self.zoom_combo.setCurrentIndex(self.zoom_combo.findData(self._zoom_choices[target]))

    def retranslate(self) -> None:
        for combo, choices in self._choices():
            for index, (_value, label) in enumerate(choices):
                combo.setItemText(index, tr(label))
        fit_index = self.zoom_combo.findData(_FIT_ZOOM)
        if fit_index >= 0:
            self.zoom_combo.setItemText(fit_index, tr("preview.zoom_fit"))
        self.zoom_combo.setToolTip(tr("preview.zoom_hint"))
        self.refresh_btn.setText(tr("preview.replay"))
        self.view.retranslate()

    def _on_target_changed(self, _index: int) -> None:
        self.view.target = self.target_combo.currentData()
        self._populate_zoom_choices(self.view.target)
        self._sync_timer.start()
        self.refresh()

    def set_stream_width(self, width: int) -> None:
        """跟随 OBS 采集所用的实际弹幕视图；尺寸未就绪时回退到配置。"""
        width = max(0, int(width))
        if width != self._stream_width:
            self._stream_width = width
            if self.view.target == "stream":
                self._sync_timer.start()

    def _update_stream_background(self) -> None:
        color = QColor(str(self._cfg.appearance.stream_bg))
        self.canvas.stream_bg = color if color.isValid() else QColor("#000000")
        self.canvas.update()

    def _on_bg_changed(self, _index: int) -> None:
        self.canvas.kind = self.bg_combo.currentData()
        self.canvas.update()

    def _on_zoom_changed(self, index: int) -> None:
        data = self.zoom_combo.itemData(index)
        # 记下滚动位置的比例，缩放后按比例还原，视野不会突然跳到角落
        vbar = self.scroll.verticalScrollBar()
        hbar = self.scroll.horizontalScrollBar()
        self._scroll_ratio_v = vbar.value() / vbar.maximum() if vbar.maximum() else 1.0
        self._scroll_ratio_h = (
            hbar.value() / hbar.maximum() if hbar.maximum()
            else float(self._cfg.appearance.align_right)
        )
        self._zoom_choices[self.view.target] = data
        self._sync_canvas_size()
        self._restore_timer.start()

    def _restore_scroll(self) -> None:
        vbar = self.scroll.verticalScrollBar()
        hbar = self.scroll.horizontalScrollBar()
        vbar.setValue(int(round(self._scroll_ratio_v * vbar.maximum())))
        hbar.setValue(int(round(self._scroll_ratio_h * hbar.maximum())))

    def _step_zoom(self, step: int) -> None:
        candidates = [zoom for zoom in ZOOM_STEPS if (zoom - self._zoom) * step > 1e-6]
        if candidates:
            self.set_zoom(min(candidates) if step > 0 else max(candidates))

    def eventFilter(self, watched, event: QEvent) -> bool:  # noqa: N802
        # Ctrl + 滚轮 = 缩放，和看图软件的习惯一致
        if watched is self.canvas and event.type() == QEvent.Wheel:
            if event.modifiers() & Qt.ControlModifier:
                self._step_zoom(1 if event.angleDelta().y() > 0 else -1)
                return True
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        # 布局还没算完时 scroll 的尺寸是旧的，推迟一拍再量（用 self 所属的定时器，
        # 窗口销毁时一起收掉，不会在关闭后回调）
        self._sync_timer.start()

    def _sync_canvas_size(self) -> None:
        # 基准取滚动区自身尺寸，避免滚动条出现时反复改变适应比例。
        if self._syncing:
            return
        self._syncing = True
        try:
            available_width = max(1, self.scroll.width() - 2)
            available_height = max(1, self.scroll.height() - 2)
            base_height = max(360, available_height)
            bar_width = self.scroll.verticalScrollBar().sizeHint().width()

            if self.view.target == "stream":
                width, height = self._stream_canvas_size(
                    available_width, available_height, base_height, bar_width,
                )
            else:
                self._zoom = float(self._zoom_choices["main"])
                self.view.set_zoom(self._zoom)
                content_height = self.view.content_height_for("main")
                height = max(base_height, round(content_height * self._zoom) + 4)
                base_width = max(240, available_width)
                if height > available_height:
                    base_width = max(240, base_width - bar_width)
                width = round(base_width * max(1.0, self._zoom))

            if self.canvas.width() != width or self.canvas.height() != height:
                vbar = self.scroll.verticalScrollBar()
                hbar = self.scroll.horizontalScrollBar()
                at_bottom = vbar.value() == vbar.maximum()
                at_right = self._cfg.appearance.align_right and hbar.value() == hbar.maximum()
                self.canvas.setFixedSize(width, height)
                if at_bottom:
                    vbar.setValue(vbar.maximum())
                if at_right:
                    hbar.setValue(hbar.maximum())
        finally:
            self._syncing = False

    def _stream_canvas_size(
        self, available_width: int, available_height: int, base_height: int, bar_width: int,
    ) -> tuple[int, int]:
        # Qt 控件的逻辑宽度与 OBS 源一致，缩放只改变画布上的显示尺寸。
        layout_width = self._stream_width or max(240, self._cfg.window.width)
        self.view.set_zoom(self.view.zoom, layout_width=layout_width)
        content_height = self.view.content_height_for("stream")
        selection = self._zoom_choices["stream"]
        fit_width = available_width
        if selection == _FIT_ZOOM:
            zoom = min(1.0, fit_width / layout_width)
            if max(base_height, math.ceil(content_height * zoom) + 4) > available_height:
                fit_width = max(1, available_width - bar_width)
                zoom = min(1.0, fit_width / layout_width)
        else:
            zoom = float(selection)

        self._zoom = zoom
        self.view.set_zoom(zoom, layout_width=layout_width)
        width = max(1, math.ceil(layout_width * zoom))
        if selection == _FIT_ZOOM:
            width = min(fit_width, width)
        height = max(base_height, math.ceil(content_height * zoom) + 4)
        return width, height

    @property
    def zoom(self) -> float:
        return self._zoom

    def set_zoom(self, zoom: float) -> None:
        """供测试 / 快捷键调用：按档位就近匹配。"""
        nearest = min(ZOOM_STEPS, key=lambda step: abs(step - float(zoom)))
        self.zoom_combo.setCurrentIndex(self.zoom_combo.findData(nearest))

    @staticmethod
    def _replay_options(cfg: AppConfig) -> tuple:
        return (
            cfg.translation.split_windows,
            cfg.translation.target_lang,
            cfg.appearance.animate,
            cfg.appearance.paid_entry_effect,
            cfg.appearance.guard_effect,
        )

    def set_config(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self.view.set_config(self._preview_cfg())
        self._update_stream_background()
        options = self._replay_options(cfg)
        if self._sample_options != options:
            self._sample_options = options
            self.refresh()
        self._sync_timer.start()

    def refresh(self) -> None:
        self._start_timer.stop()
        self._replay_timer.stop()
        self.view.clear()
        self._loader.put(_PREVIEW_FACE, logo_pixmap(96))
        self._loader.put(_PREVIEW_GIFT, self._gift_icon)
        self._sample_queue = deque(self._sample_messages())
        vbar = self.scroll.verticalScrollBar()
        vbar.setValue(vbar.maximum())
        # 相邻的付费样例在各自动效结束前依次入场，方便检查同屏效果。
        self._replay_timer.start()
        self._play_next()

    def _play_next(self) -> None:
        if self._sample_queue:
            message = self._sample_queue.popleft()
            if message.kind == KIND_SUPER_CHAT:
                message.sc_deadline = time.monotonic() + message.sc_time
            self.view.add_message(message)
        if not self._sample_queue:
            self._replay_timer.stop()

    def _preview_cfg(self) -> AppConfig:
        cfg = self._cfg.clone()
        # 关闭真实推流窗时，设置中的观众预览仍需要独立的推流气泡。
        cfg.appearance.stream_window = True
        cfg.appearance.max_items = max(4, min(8, cfg.appearance.max_items))
        cfg.appearance.wheel_history = True  # 由外层滚动区展示超出视野的样例
        return cfg

    def _sample_messages(self) -> list[DanmakuMessage]:
        translation = self._cfg.translation
        samples = build_sample_messages(
            translation.target_lang, split_windows=translation.split_windows,
        )
        kind = self.sample_combo.currentData()
        if kind == "all":
            language = "zh" if self.view.target == "stream" else "ja"
            chat = next(
                (
                    message for message in samples
                    if message.kind == KIND_DANMAKU
                    and not message.guard_level
                    and language in message.translations
                ),
                samples[0],
            )
            interactions = [
                next(message for message in samples if message.kind == sample_kind)
                for sample_kind in (KIND_GIFT, KIND_SUPER_CHAT, KIND_GUARD)
            ]
            samples = [chat, *interactions]
        else:
            samples = [msg for msg in samples if msg.kind == kind]

        for index, message in enumerate(samples):
            message.username = _PREVIEW_NAMES[index]
            if message.uid != 1001:
                message.face = _PREVIEW_FACE
            if message.kind == KIND_GIFT:
                message.gift_icon_url = _PREVIEW_GIFT
            if message.uid == 1000:
                # 在长弹幕及对应译文里放入同一个行内表情。
                message.emotes[_PREVIEW_EMOTE] = Emote(
                    key=_PREVIEW_EMOTE, url=_PREVIEW_GIFT,
                    width=self._gift_icon.width(), height=self._gift_icon.height(),
                )
                message.content += f" {_PREVIEW_EMOTE}"
                message.translated += f" {_PREVIEW_EMOTE}"
                message.translations = {
                    lang: f"{text} {_PREVIEW_EMOTE}" for lang, text in message.translations.items()
                }
        return samples
