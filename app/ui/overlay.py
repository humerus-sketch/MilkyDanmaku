"""透明置顶的弹幕悬浮窗：拖拽、缩放、鼠标穿透、状态提示。"""

from __future__ import annotations

import sys

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QMenu, QVBoxLayout, QWidget

# 分层窗口（WA_TranslucentBackground）在 Windows 上按像素 alpha 做命中测试：
# 完全透明的像素会把鼠标直接漏给桌面。所以编辑态必须铺一层「肉眼看不见但
# alpha 不为 0」的底，否则顶部拖动条看着在那儿，按下去却打不到窗口。
# 取 2 而不是 1，是为了防止部分驱动把 8bit alpha 量化到 5bit 时把 1 抹成 0。
_HIT_BASE_ALPHA = 2

# Win32 扩展样式里「鼠标穿透」的位
_WS_EX_TRANSPARENT = 0x00000020
_GWL_EXSTYLE = -20
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020

from ..config import AppConfig
from ..i18n import tr
from ..models import DanmakuMessage
from .avatar import AvatarLoader
from .danmaku_view import DanmakuView

EDGE_NONE = 0
EDGE_LEFT = 1
EDGE_RIGHT = 2
EDGE_TOP = 4
EDGE_BOTTOM = 8

# 顶部拖动条的高度。和状态条（_status_inset）同高，视觉上就是这条「标题栏」，
# 弹幕区不再参与拖动，浏览时手滑不会把窗口拖走。
DRAG_BAR_HEIGHT = 30


class OverlayWindow(QWidget):
    """悬浮窗本体。编辑模式下可拖动/缩放，穿透模式下完全不响应鼠标。"""

    settings_requested = Signal()
    clear_requested = Signal()
    reconnect_requested = Signal()
    disconnect_requested = Signal()
    quit_requested = Signal()
    stream_toggle_requested = Signal()
    geometry_changed = Signal(QRect)
    click_through_changed = Signal(bool)
    font_size_delta = Signal(int)

    def __init__(
        self,
        cfg: AppConfig,
        avatar_loader: AvatarLoader,
        emote_loader: AvatarLoader | None = None,
    ) -> None:
        super().__init__(None)
        self._cfg = cfg
        self._drag_offset: QPoint | None = None
        self._drag_hover = False
        self._resize_edges = EDGE_NONE
        self._resize_start_geo = QRect()
        # 缩放位移必须基于「按下鼠标那一刻的全局位置」，不能用窗口左上角，
        # 否则一按下就带着一个等于「按下点相对左上角偏移」的初始位移，
        # 右边框会瞬间弹出一个窗口宽度。
        self._resize_start_pos = QPoint()
        self._status_text = ""
        self._toast_text = ""
        # 推流窗那一项的菜单文案；None 表示当前配置下没有推流窗，不显示该项
        self._stream_menu_label: str | None = None
        # 「拖窗口请按住顶部那一条」只提示一次，免得每次点弹幕都刷
        self._drag_hint_shown = False
        self._applied_flags: tuple[bool, bool, bool] | None = None
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(self._clear_toast)

        self.setWindowTitle(tr("app.name"))
        # 透明分层窗口：必须在下一次属性变更前定好，之后改要重建窗口
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setMinimumSize(240, 160)
        self.setMouseTracking(True)

        self.view = DanmakuView(cfg, avatar_loader, emote_loader, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.view)

        self._apply_window_flags()
        self.apply_config(cfg, initial=True)

    # ------------------------------------------------------------------
    def _chrome_visible(self) -> bool:
        """编辑边框 / 状态条是否绘制：穿透模式下全部隐藏。"""
        return not self.click_through

    def _apply_window_flags(self) -> None:
        flags = Qt.FramelessWindowHint
        # Qt.Tool 会带上 WS_EX_TOOLWINDOW，这种窗口不会出现在 OBS 的窗口列表里，
        # 所以要求显示在任务栏时不用 Tool。
        if not self._cfg.window.show_in_taskbar:
            flags |= Qt.Tool
        if self._cfg.window.always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        if self._cfg.window.click_through:
            flags |= Qt.WindowTransparentForInput
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, self._cfg.window.click_through)
        self.view.set_top_inset(self._status_inset() if self._chrome_visible() else 0)
        self._applied_flags = (
            self._cfg.window.always_on_top,
            self._cfg.window.click_through,
            self._cfg.window.show_in_taskbar,
        )
        # setWindowFlags 在 Windows 上不总是把 WS_EX_TRANSPARENT 清干净，
        # 出现「已经退出穿透，鼠标却还是点不到」的假死，这里再补一刀。
        self._sync_native_click_through()

    def _sync_native_click_through(self) -> None:
        """直接改 HWND 的 WS_EX_TRANSPARENT，和配置里的穿透状态对齐。

        Qt 的 setWindowFlags 走的是「重建/改样式」路径，移除扩展样式时
        经常需要 SWP_FRAMECHANGED 才真正生效；这里用 SetWindowLongPtr +
        SetWindowPos 兜底，保证状态不会卡在穿透上。
        """
        if sys.platform != "win32":
            return
        # 还没建原生窗口时不要用 winId() 硬拽一个出来（会把生命周期搞乱），
        # 交给后面的 showEvent / apply_config 再对齐。
        if not self.testAttribute(Qt.WA_WState_Created):
            return
        try:
            import ctypes
            from ctypes import wintypes

            hwnd = int(self.winId())
            if not hwnd:
                return
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            get_long = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
            set_long = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
            get_long.restype = ctypes.c_ssize_t
            get_long.argtypes = [wintypes.HWND, ctypes.c_int]
            set_long.restype = ctypes.c_ssize_t
            set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
            ex = int(get_long(wintypes.HWND(hwnd), _GWL_EXSTYLE))
            want = bool(self._cfg.window.click_through)
            if bool(ex & _WS_EX_TRANSPARENT) == want:
                return
            ex = (ex | _WS_EX_TRANSPARENT) if want else (ex & ~_WS_EX_TRANSPARENT)
            set_long(wintypes.HWND(hwnd), _GWL_EXSTYLE, ex)
            user32.SetWindowPos(
                wintypes.HWND(hwnd),
                0,
                0,
                0,
                0,
                0,
                _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOZORDER | _SWP_NOACTIVATE | _SWP_FRAMECHANGED,
            )
        except Exception:  # noqa: BLE001
            # 拿不到原生句柄（还没建窗）时静默跳过，下次 show / 切穿透会再来一次
            pass

    @staticmethod
    def _status_inset() -> int:
        return 34

    def _drag_bar_rect(self) -> QRect | None:
        """顶部拖动条的命中区域；返回 None 表示「不限制，整窗都能拖」。

        三种情况退回整窗拖动，避免出现「完全拖不动」：
        - 穿透模式：本来就不收鼠标，拖动条也没有意义；
        - 配置里关掉了拖动条；
        - 边框和状态文字被隐藏（采集模式）：没有可见抓手，限制区域会让人找不到方位。
        """
        if self.click_through or not self._cfg.window.drag_bar:
            return None
        if not self._chrome_visible():
            return None
        return QRect(0, 0, self.width(), min(DRAG_BAR_HEIGHT, self.height()))

    def _point_in_drag_bar(self, pos: QPoint) -> bool:
        bar = self._drag_bar_rect()
        if bar is None or not bar.contains(pos):
            return False
        # 左右边缘（含左上/右上角）优先给缩放，不然角上的缩放手柄会被拖动条吃掉；
        # 正上边的垂直缩放则让位，保证整条 30px 都能按住拖。
        return not (self._edges_at(pos) & (EDGE_LEFT | EDGE_RIGHT))

    def apply_config(self, cfg: AppConfig, initial: bool = False) -> None:
        self._cfg = cfg
        # 用实例缓存比较，而不是和「上一份 cfg」比较：调用方可能复用同一个
        # AppConfig 对象，那样比较永远相等，切换就失效了。
        new_flags = (
            cfg.window.always_on_top,
            cfg.window.click_through,
            cfg.window.show_in_taskbar,
        )
        visible = self.isVisible()
        if new_flags != self._applied_flags:
            if visible:
                self.hide()
            self._apply_window_flags()
            # 旧 HWND 上烙着上一次的扩展样式，改属性不会自动清掉，
            # 丢掉原生窗口让它按新样式重建。
            self.destroy()
            # 即使当前是隐藏状态也要把原生窗口建回来：
            # hide() 状态下 destroy() 之后 Qt 不会自己重建，之后再 show()
            # 有可能只把可见标记打开而 HWND 始终是 0 —— 悬浮窗就此永久消失。
            self.create()
            if visible:
                self.show()
                self.raise_()
        opacity = max(0.2, min(1.0, cfg.window.opacity / 100.0))
        self.setWindowOpacity(opacity)
        has_position = cfg.window.x >= 0 and cfg.window.y >= 0
        if initial and not has_position:
            self._place_default(cfg.window.width, cfg.window.height)
        elif has_position and (initial or not visible):
            self.setGeometry(cfg.window.x, cfg.window.y, cfg.window.width, cfg.window.height)
        elif self.width() != cfg.window.width or self.height() != cfg.window.height:
            self.resize(cfg.window.width, cfg.window.height)
        self.view.set_config(cfg)
        self.update()

    def _place_default(self, width: int, height: int) -> None:
        from PySide6.QtGui import QGuiApplication

        screen = QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen else QRect(0, 0, 1280, 800)
        width = min(width, area.width() - 60)
        height = min(height, area.height() - 80)
        x = area.right() - width - 40
        y = area.bottom() - height - 60
        self.setGeometry(max(area.left(), x), max(area.top(), y), width, height)

    def add_message(self, msg: DanmakuMessage) -> None:
        self.view.add_message(msg)

    def clear(self) -> None:
        self.view.clear()

    def set_status(self, text: str) -> None:
        if text != self._status_text:
            self._status_text = text
            self.view.set_top_inset(
                self._status_inset() if (text and self._chrome_visible()) else 0
            )
            self.update()

    def set_stream_menu_label(self, label: str | None) -> None:
        """推流窗那一项的菜单文案。None = 没开推流窗，菜单里不出现。"""
        self._stream_menu_label = label or None

    def show_toast(self, text: str, duration: int = 1800) -> None:
        self._toast_text = text
        self._toast_timer.start(duration)
        self.update()

    def _clear_toast(self) -> None:
        self._toast_text = ""
        self.update()

    @property
    def click_through(self) -> bool:
        return self._cfg.window.click_through

    def set_click_through(self, enabled: bool) -> None:
        if self._cfg.window.click_through == enabled:
            return
        visible = self.isVisible()
        self._cfg.window.click_through = enabled
        self._drag_offset = None
        self._drag_hover = False
        self._resize_edges = EDGE_NONE
        # Windows 下切换 WS_EX_TRANSPARENT 后光靠 setWindowFlags 不保险：
        # 旧 HWND 上烙着的扩展样式改属性不会自动清掉，退出穿透后鼠标还是点不到。
        # 这里直接把原生窗口丢掉重建，和 apply_config 走同一套兜底。
        if visible:
            self.hide()
        self._apply_window_flags()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, enabled)
        self.destroy()
        self.create()
        self._sync_native_click_through()
        if visible:
            self.show()
            if not enabled:
                self.raise_()
                self.activateWindow()
        self.update()
        self.click_through_changed.emit(enabled)

    def current_geometry_config(self) -> tuple[int, int, int, int]:
        geo = self.geometry()
        return geo.x(), geo.y(), geo.width(), geo.height()

    # ------------------------------------------------------------------
    # 事件
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self._chrome_visible():
            # 关键一步：分层窗口按像素 alpha 做命中测试，全透明的地方鼠标会直接
            # 漏给桌面 —— 拖动条、弹幕空白处、滚轮、右键菜单统统收不到事件。
            # 铺一层 alpha=2 的黑（肉眼看不出来）把整个窗口变成「可命中」。
            painter.fillRect(self.rect(), QColor(0, 0, 0, _HIT_BASE_ALPHA))
            pen = QPen(QColor(64, 196, 255, 190), 1.4, Qt.DashLine)
            painter.setPen(pen)
            rect = QRectF(self.rect()).adjusted(3, 3, -3, -3)
            painter.drawRoundedRect(rect, 10, 10)
            # 右下角缩放手柄
            painter.setPen(QPen(QColor(64, 196, 255, 220), 2))
            w, h = self.width(), self.height()
            for offset in (0, 6, 12):
                painter.drawLine(w - 8 - offset, h - 4, w - 4, h - 8 - offset)

            # 顶部拖动条：悬停 / 拖动时才铺一层淡底，平时不打扰画面
            bar = self._drag_bar_rect()
            if bar is not None:
                active = self._drag_hover or self._drag_offset is not None
                if active:
                    painter.setPen(Qt.NoPen)
                    painter.setBrush(QColor(64, 196, 255, 44))
                    painter.drawRoundedRect(
                        QRectF(bar).adjusted(3.0, 3.0, -3.0, -3.0), 8.0, 8.0
                    )
                # 六点抓手：整数坐标 + 2px 实心块，缩放时不会发虚
                dot = QColor(64, 196, 255, 245 if active else 170)
                cx = bar.right() - 19
                cy = bar.center().y()
                for row in (-1, 0, 1):
                    for col in (-4, 2):
                        painter.fillRect(QRect(cx + col, cy + row * 4 - 1, 2, 2), dot)

        if self._status_text and self._chrome_visible():
            font = QFont(self._cfg.appearance.font_family)
            font.setPixelSize(12)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            text_rect = metrics.boundingRect(self._status_text).adjusted(-8, -4, 8, 4)
            text_rect.moveTopLeft(QPoint(10, 10))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(0, 0, 0, 150))
            painter.drawRoundedRect(text_rect, 6, 6)
            painter.setPen(QColor(210, 235, 255))
            painter.drawText(text_rect, Qt.AlignCenter, self._status_text)

        if self._toast_text:
            # 提示条不受穿透影响：切穿透时边框会整块隐藏，这条提示是唯一的反馈，
            # 不然按了热键却「什么都没发生」，很容易以为自己把窗口弄丢了。
            font = QFont(self._cfg.appearance.font_family)
            font.setPixelSize(14)
            font.setBold(True)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            text_rect = metrics.boundingRect(self._toast_text).adjusted(-14, -8, 14, 8)
            # 顶部有状态栏时把提示条往下让一行，避免压住「已连接 · 房间 xxx」
            center_y = 34 if not self._status_text else min(self.height() - 22, 34 + 26)
            text_rect.moveCenter(QPoint(self.width() // 2, center_y))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(20, 22, 30, 210))
            painter.drawRoundedRect(text_rect, 10, 10)
            painter.setPen(QColor(255, 255, 255, 240))
            painter.drawText(text_rect, Qt.AlignCenter, self._toast_text)
        painter.end()

    def _edges_at(self, pos: QPoint) -> int:
        margin = 10
        edges = EDGE_NONE
        if pos.x() <= margin:
            edges |= EDGE_LEFT
        elif pos.x() >= self.width() - margin:
            edges |= EDGE_RIGHT
        if pos.y() <= margin:
            edges |= EDGE_TOP
        elif pos.y() >= self.height() - margin:
            edges |= EDGE_BOTTOM
        return edges

    def _cursor_for(self, edges: int) -> Qt.CursorShape:
        if edges in (EDGE_LEFT | EDGE_TOP, EDGE_RIGHT | EDGE_BOTTOM):
            return Qt.SizeFDiagCursor
        if edges in (EDGE_RIGHT | EDGE_TOP, EDGE_LEFT | EDGE_BOTTOM):
            return Qt.SizeBDiagCursor
        if edges & (EDGE_LEFT | EDGE_RIGHT):
            return Qt.SizeHorCursor
        if edges & (EDGE_TOP | EDGE_BOTTOM):
            return Qt.SizeVerCursor
        return Qt.ArrowCursor

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.click_through:
            return
        if event.button() == Qt.RightButton:
            self._show_menu(event.globalPosition().toPoint())
            return
        if event.button() != Qt.LeftButton:
            return
        pos = event.position().toPoint()
        edges = self._edges_at(pos)
        bar = self._drag_bar_rect()
        in_bar = bar is not None and bar.contains(pos)
        # 左右边缘与四角优先缩放；正上边则让位给拖动条，否则那 10px 会变成
        # 一块点不动的死区，抓手看着能按其实按不下去。
        resizing = bool(edges & (EDGE_LEFT | EDGE_RIGHT)) or (bool(edges) and not in_bar)
        if resizing:
            self._resize_edges = edges
            self._resize_start_geo = self.geometry()
            self._resize_start_pos = event.globalPosition().toPoint()
        elif in_bar or bar is None:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            self.setCursor(Qt.ClosedHandCursor)
            self.update()
        else:
            # 限定拖动区域时，弹幕区只做浏览：手滑不会把整个窗口拖走。
            # 但用户第一次在弹幕区按下去想拖的时候得给个说法，否则就是「拖不动」。
            if not self._drag_hint_shown:
                self._drag_hint_shown = True
                self.show_toast(tr("status.drag_hint"), 2400)
            return
        # 抓取鼠标：拖动过程中即使光标移出窗口（快速拖动/窗口很小）也不会丢事件
        try:
            self.grabMouse()
        except Exception:  # noqa: BLE001
            pass
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self.click_through:
            return
        # 兜底：按键已在别处松开时，主动结束拖动并释放鼠标抓取
        if self._drag_offset is not None and not (event.buttons() & Qt.LeftButton):
            self._drag_offset = None
            self._resize_edges = EDGE_NONE
            try:
                self.releaseMouse()
            except Exception:  # noqa: BLE001
                pass
        pos = event.position().toPoint()
        global_pos = event.globalPosition().toPoint()

        if self._resize_edges and (event.buttons() & Qt.LeftButton):
            geo = QRect(self._resize_start_geo)
            # 相对「按下点」的位移：按下瞬间为 (0,0)，边框不会跳。
            delta = global_pos - self._resize_start_pos
            min_w, min_h = self.minimumWidth(), self.minimumHeight()
            if self._resize_edges & EDGE_LEFT:
                new_left = min(geo.left() + delta.x(), geo.right() - min_w)
                geo.setLeft(new_left)
            if self._resize_edges & EDGE_RIGHT:
                geo.setRight(max(geo.left() + min_w, geo.right() + delta.x()))
            if self._resize_edges & EDGE_TOP:
                new_top = min(geo.top() + delta.y(), geo.bottom() - min_h)
                geo.setTop(new_top)
            if self._resize_edges & EDGE_BOTTOM:
                geo.setBottom(max(geo.top() + min_h, geo.bottom() + delta.y()))
            self.setGeometry(geo)
            return

        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            self.move(global_pos - self._drag_offset)
            self.setCursor(Qt.ClosedHandCursor)
            return

        hover = self._point_in_drag_bar(pos)
        if hover != self._drag_hover:
            self._drag_hover = hover
            self.update()
        self.setCursor(
            Qt.OpenHandCursor if hover else self._cursor_for(self._edges_at(pos))
        )

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None or self._resize_edges:
            self._drag_offset = None
            self._resize_edges = EDGE_NONE
            try:
                self.releaseMouse()
            except Exception:  # noqa: BLE001
                pass
            local = self.mapFromGlobal(event.globalPosition().toPoint())
            self._drag_hover = self._point_in_drag_bar(local)
            self.setCursor(Qt.OpenHandCursor if self._drag_hover else Qt.ArrowCursor)
            self.geometry_changed.emit(self.geometry())
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if not self.click_through:
            self.setCursor(Qt.ArrowCursor)
        if self._drag_hover:
            self._drag_hover = False
            self.update()

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # 显示时再对齐一次扩展样式：hide/show 往返、重建原生窗口之后，
        # 穿透位有可能被系统按旧样式恢复回来。
        self._sync_native_click_through()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._drag_hover = False


    def wheelEvent(self, event) -> None:  # noqa: N802
        if self.click_through:
            return
        if event.modifiers() & Qt.ControlModifier:
            delta = 1 if event.angleDelta().y() > 0 else -1
            self.font_size_delta.emit(delta)
            event.accept()
            return
        # 普通滚轮：往回翻历史弹幕（上滚看更早的），翻到保留条数的最旧一条为止；
        # 已经翻到底/翻到头时不 accept，交给上层，免得吃掉别人的滚轮
        steps = event.angleDelta().y() / 120.0
        if steps and self.view.scroll_history(steps):
            event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self.click_through:
            return
        if event.button() == Qt.LeftButton:
            self.settings_requested.emit()

    def _build_menu(self, message: DanmakuMessage | None = None) -> QMenu:
        """菜单单独建：动作各自连信号，选完不用再按对象比对。"""
        menu = QMenu(self)
        pinned = self.view.pinned_message()
        if message is not None and (pinned is None or pinned.msg_id != message.msg_id):
            key = "menu.pin_message" if pinned is None else "menu.replace_pin"
            act_pin = menu.addAction(tr(key))
            act_pin.triggered.connect(lambda: self.view.pin_message(message))
        if pinned is not None:
            act_unpin = menu.addAction(tr("menu.unpin_message"))
            act_unpin.triggered.connect(self.view.unpin_message)
        if message is not None or pinned is not None:
            menu.addSeparator()
        act_settings = menu.addAction(tr("tray.settings"))
        act_settings.triggered.connect(lambda: self.settings_requested.emit())
        act_edit = menu.addAction(
            tr("tray.edit_mode") if self.click_through else tr("tray.click_through")
        )
        act_edit.triggered.connect(lambda: self.set_click_through(not self.click_through))
        menu.addSeparator()
        act_clear = menu.addAction(tr("tray.clear"))
        act_clear.triggered.connect(lambda: self.clear_requested.emit())
        act_reconnect = menu.addAction(tr("menu.dmj_reconnect"))
        act_reconnect.triggered.connect(lambda: self.reconnect_requested.emit())
        act_disconnect = menu.addAction(tr("menu.dmj_disconnect"))
        act_disconnect.triggered.connect(lambda: self.disconnect_requested.emit())
        if self._stream_menu_label:
            act_stream = menu.addAction(self._stream_menu_label)
            act_stream.triggered.connect(lambda: self.stream_toggle_requested.emit())
        menu.addSeparator()
        act_hide = menu.addAction(tr("tray.hide"))
        act_hide.triggered.connect(lambda: self.hide())
        act_quit = menu.addAction(tr("tray.quit"))
        act_quit.triggered.connect(lambda: self.quit_requested.emit())
        return menu

    def _show_menu(self, global_pos: QPoint) -> None:
        message = self.view.pinnable_message_at(self.view.mapFromGlobal(global_pos))
        menu = self._build_menu(message)
        try:
            menu.exec(global_pos)
        finally:
            menu.deleteLater()
