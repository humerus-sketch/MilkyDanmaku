"""设置面板中的实时预览。"""

from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QRect, QTimer, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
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
)
from .avatar import AvatarLoader
from .danmaku_view import DanmakuView

# 预览缩放档位：默认 75%（一屏能看到更多条），100% 与悬浮窗等大，
# 往上是给「抠气泡形状」用的放大档
ZOOM_STEPS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0)
DEFAULT_ZOOM = 0.75

_BACKGROUNDS = {
    "game": ["#2B1055", "#7597DE", "#FF6B9D"],
    "dark": ["#0B0F17", "#1B2436", "#2C3A52"],
    "light": ["#F5F7FA", "#E4E9F2", "#FFFFFF"],
    "green": ["#0B3D1F", "#1F8A46", "#0B3D1F"],
    "checker": ["#202020", "#3A3A3A", "#202020"],
}

# 预览样例：每一条都配好日/中/英三份文本，展示时按目标语言挑「原文 + 译文」，
# 保证译文方向永远和界面语言一致（中文界面不出现日语或英语译文）。
# 发送者名字统一按预览里的显示顺序编号（0、1、2…），方便对着截图逐条说「第几条」。
# 字段：日语, 中文, 英文, 用户等级, 勋章等级, 勋章颜色, 大航海等级
_SAMPLE_DANMAKU = [
    ("初見です、応援してます！",
     "初次见面，我会一直支持你的！", "First time here, cheering for you!",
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


def build_sample_messages(target: str) -> list[DanmakuMessage]:
    """生成预览用的样例弹幕（设置面板预览与文档截图共用同一套文案）。

    发送者名字 = 该条在预览里的序号（0、1、2…），按「从上到下」的显示顺序排，
    方便和截图对照着说「第几条的名字/气泡不对」。
    """
    now = time.time()
    result: list[DanmakuMessage] = []

    def add_danmaku(index: int) -> None:
        ja, zh, en, level, medal_level, color, guard = _SAMPLE_DANMAKU[index]
        content, translated = _pair(ja, zh, en, target, len(result))
        result.append(
            DanmakuMessage(
                kind=KIND_DANMAKU,
                uid=1000 + index,
                username=str(len(result)),
                content=content,
                timestamp=now,
                translated=translated,
                translate_state=2,
                # 预览面板等同「本地主窗」，把译文标成日文让它一定落在主窗，
                # 调译文颜色 / 字号时才有得看（真实运行时按语言分窗）
                trans_lang="ja",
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
    content, translated = _pair(ja, zh, en, target, len(result))
    # 总督（guard_level=1）：金色大航海牌 + 三层流光 / 双环 / 金芒特效
    result.append(DanmakuMessage(kind=KIND_SUPER_CHAT, uid=2002, username=str(len(result)),
                                 content=content, sc_price=price, sc_time=seconds,
                                 sc_deadline=time.monotonic() + seconds,
                                 timestamp=now, translated=translated, translate_state=2,
                                 trans_lang="ja",
                                 user_level=45, medal_name="Milu喵", medal_level=52,
                                 medal_color="#FFB62E", guard_level=1))
    result.append(DanmakuMessage(kind=KIND_ENTER, uid=2004, username=str(len(result)),
                                 content=_SAMPLE_ENTER, timestamp=now))
    add_danmaku(3)
    return result


class _Canvas(QWidget):
    """模拟直播画面的背景，用于检查弹幕可读性。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = "game"
        self.view: QWidget | None = None

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.view is not None:
            self.view.setGeometry(0, 0, self.width(), self.height())

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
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
        self._zoom = DEFAULT_ZOOM
        self._syncing = False
        self.setMinimumWidth(340)
        self.setMaximumWidth(440)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        header = QHBoxLayout()
        self.bg_combo = QComboBox()
        self.bg_combo.addItem(tr("preview.bg_game"), "game")
        self.bg_combo.addItem(tr("preview.bg_dark"), "dark")
        self.bg_combo.addItem(tr("preview.bg_light"), "light")
        self.bg_combo.addItem(tr("preview.bg_green"), "green")
        self.bg_combo.addItem(tr("preview.bg_checker"), "checker")
        self.bg_combo.currentIndexChanged.connect(self._on_bg_changed)
        self.zoom_combo = QComboBox()
        for zoom in ZOOM_STEPS:
            self.zoom_combo.addItem(f"{int(round(zoom * 100))}%", zoom)
        self.zoom_combo.setFixedWidth(78)
        self.zoom_combo.setToolTip(tr("preview.zoom_hint"))
        # 先摆到默认档位再连信号，免得初始化时触发一次 resize
        self.zoom_combo.setCurrentIndex(ZOOM_STEPS.index(DEFAULT_ZOOM))
        self.zoom_combo.currentIndexChanged.connect(self._on_zoom_changed)
        self.refresh_btn = QPushButton(tr("btn.refresh"))
        self.refresh_btn.clicked.connect(self.refresh)
        header.addWidget(self.bg_combo, 1)
        header.addWidget(self.zoom_combo, 0)
        header.addWidget(self.refresh_btn, 0)
        root.addLayout(header)

        # 缩放＝整体等比缩放（像浏览器缩放）：画布宽度始终铺满，
        # 逻辑排版宽度 = 画布宽 / zoom，所以缩小/放大都不留白、不出横向滚动条。
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(False)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setContentsMargins(0, 0, 0, 0)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.canvas = _Canvas()
        self.scroll.setWidget(self.canvas)
        root.addWidget(self.scroll, 1)
        self.canvas.installEventFilter(self)

        self.view = DanmakuView(cfg, avatar_loader, avatar_loader, self.canvas)
        self.canvas.view = self.view
        self.view.setGeometry(self.canvas.rect())
        self.view.show()

        self._timers: list[QTimer] = []
        # 画布尺寸的重算推迟一拍：布局还没算完时 scroll 的尺寸是旧的。
        # 用挂在 self 上的定时器，窗口销毁时一起收掉，不会在关闭后回调。
        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.setInterval(0)
        self._sync_timer.timeout.connect(self._sync_canvas_size)
        self._restore_timer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.setInterval(0)
        self._restore_timer.timeout.connect(self._restore_scroll)
        self._start_timer = QTimer(self)
        self._start_timer.setSingleShot(True)
        self._start_timer.setInterval(120)
        self._start_timer.timeout.connect(self.refresh)
        self._scroll_ratio_v = 0.0
        self._scroll_ratio_h = 0.0
        self._sync_timer.start()
        self._start_timer.start()

    # ------------------------------------------------------------------
    def _on_bg_changed(self, _index: int) -> None:
        self.canvas.kind = self.bg_combo.currentData()
        self.canvas.update()

    def _on_zoom_changed(self, index: int) -> None:
        data = self.zoom_combo.itemData(index)
        # 记下滚动位置的比例，缩放后按比例还原，视野不会突然跳到角落
        vbar = self.scroll.verticalScrollBar()
        hbar = self.scroll.horizontalScrollBar()
        self._scroll_ratio_v = vbar.value() / vbar.maximum() if vbar.maximum() else 0.0
        self._scroll_ratio_h = hbar.value() / hbar.maximum() if hbar.maximum() else 0.0
        self._zoom = float(data) if data else 1.0
        self._sync_canvas_size()
        self._restore_timer.start()

    def _restore_scroll(self) -> None:
        vbar = self.scroll.verticalScrollBar()
        hbar = self.scroll.horizontalScrollBar()
        vbar.setValue(int(round(self._scroll_ratio_v * vbar.maximum())))
        hbar.setValue(int(round(self._scroll_ratio_h * hbar.maximum())))

    def _step_zoom(self, step: int) -> None:
        index = self.zoom_combo.currentIndex() + step
        index = max(0, min(self.zoom_combo.count() - 1, index))
        self.zoom_combo.setCurrentIndex(index)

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
        """按 zoom 撑开画布。

        基准取**滚动区自身的尺寸**而不是 viewport：viewport 会因为滚动条出现/消失
        而变化，用它会来回抖；滚动区尺寸只跟窗口有关，稳定。
        """
        if self._syncing:
            return
        self._syncing = True
        try:
            # 先重排再量高度：缩放会改变换行，内容高度是重排之后才知道的
            if abs(self.view.zoom - self._zoom) >= 1e-3:
                self.view.set_zoom(self._zoom)
            base_h = max(360, self.scroll.height() - 2)
            base_w = max(240, self.scroll.width() - 2)
            content_h = self.view.content_height
            height = max(base_h, int(round(content_h * self._zoom)) + 4)
            if height > base_h:
                # 内容比可视区高 → 竖向滚动条会占掉宽度，把它让出来，
                # 免得白出一条几像素的横向滚动条
                base_w = max(240, base_w - self.scroll.verticalScrollBar().sizeHint().width())
            # 缩小（<100%）：画布宽度铺满，逻辑排版宽度 = 画布宽 / zoom，
            #   于是换行更宽、一屏装下更多条，也不会左右留白；
            # 放大（>100%）：画布跟着变宽（逻辑宽度保持 100% 时的排版），
            #   看清气泡形状的同时换行位置不变，超出部分用滚动条平移。
            width = int(round(base_w * max(1.0, self._zoom)))
            if self.canvas.width() != width or self.canvas.height() != height:
                self.canvas.setFixedSize(width, height)
        finally:
            self._syncing = False

    @property
    def zoom(self) -> float:
        return self._zoom

    def set_zoom(self, zoom: float) -> None:
        """供测试 / 快捷键调用：按档位就近匹配。"""
        nearest = min(ZOOM_STEPS, key=lambda step: abs(step - float(zoom)))
        self.zoom_combo.setCurrentIndex(ZOOM_STEPS.index(nearest))

    def set_config(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self.view.set_config(self._preview_cfg())

    def refresh(self) -> None:
        for timer in self._timers:
            timer.stop()
            timer.deleteLater()
        self._timers.clear()
        self.view.clear()
        messages = self._sample_messages()
        delay = 0
        for message in messages:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda m=message: self.view.add_message(m))
            timer.start(delay)
            self._timers.append(timer)
            delay += 90
        # 全部条目渲染完再量一次高度：画布要长到能装下整摞弹幕，
        # 否则最上面几条会被裁到画布外面（原来的预览就是这样丢的）
        settle = QTimer(self)
        settle.setSingleShot(True)
        settle.timeout.connect(self._sync_canvas_size)
        settle.start(delay + 260)
        self._timers.append(settle)

    def _preview_cfg(self) -> AppConfig:
        cfg = self._cfg.clone()
        cfg.appearance.max_items = max(4, min(8, cfg.appearance.max_items))
        return cfg

    def _sample_messages(self) -> list[DanmakuMessage]:
        return build_sample_messages(self._cfg.translation.target_lang)

