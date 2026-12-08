"""OBS 采集窗口：使用与主浮窗同一套网页预设和 DMJ 场次。"""

from __future__ import annotations

import sys

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QMenu, QVBoxLayout, QWidget

from ..config import AppConfig
from ..i18n import tr
from .page_surface import PageSurface

# 隐身时的窗口不透明度：亮背景上基本看不出这一块，但仍算「在屏幕上」，
# DWM 会继续更新它的合成表面（OBS 采集的就是这份表面）
GHOST_OPACITY = 0.01

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    _user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    _user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    _GWL_EXSTYLE = -20
    _WS_EX_TRANSPARENT = 0x00000020
    # DWM 层的「cloak」：只把窗口从屏幕呈现里摘掉，窗口本身仍是可见窗口，
    # 照常收 WM_PAINT、照常重绘。和 hide() 完全不是一回事。
    _dwmapi = ctypes.windll.dwmapi
    _dwmapi.DwmSetWindowAttribute.argtypes = [
        wintypes.HWND,
        ctypes.c_uint,
        ctypes.c_void_p,
        ctypes.c_uint,
    ]
    _dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
    _DWMWA_CLOAK = 13


class StreamWindow(QWidget):
    """主窗画面的不透明镜像，跟随主窗的排版、尺寸与动画。"""

    # 右键菜单里的两项交给 app 处理：窗口自己不知道该不该写配置
    hide_requested = Signal()
    settings_requested = Signal()

    def __init__(self, view: PageSurface, cfg: AppConfig) -> None:
        super().__init__(None)
        self._view = view
        self._cfg = cfg
        self._bg = QColor("#000000")
        self._drag_offset: QPoint | None = None
        self.surface = PageSurface(view.scene, view.preferences, "obs", self)
        self.surface.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.surface)
        self._ghost = False
        self._cloaked = False
        self._geometry_initialized = False

        # 不用 Qt.Tool，否则不会出现在 OBS 的窗口列表里
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Window
        )
        # 不透明窗口：分层窗口抓不到，这里连合成都省掉
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMinimumSize(200, 120)


        self.apply_config(cfg)

    # ------------------------------------------------------------------
    def apply_config(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        color = QColor(str(cfg.appearance.stream_bg))
        self._bg = color if color.isValid() else QColor("#000000")
        self.setWindowTitle(f"{tr('app.name')} · {tr('stream.name')}")
        # 排版坐标是按主窗视图算的，尺寸必须一致，否则译文会错位
        if self._view.width() > 0 and self.size() != self._view.size():
            self.resize(self._view.size())
        self.update()

    def _target_size(self) -> tuple[int, int]:
        """排版坐标是按主窗视图算的，尺寸必须跟它一致。

        启动那一拍主窗刚 show、布局还没跑完，视图可能还是 0×0；这时用配置里的
        窗口尺寸兜底，否则会 show 出一个 0 尺寸窗口，之后再也长不回来。
        """
        w = self._view.width() or self._cfg.window.width or 560
        h = self._view.height() or self._cfg.window.height or 420
        return max(200, w), max(120, h)

    def set_geometry_from_config(self) -> None:
        x, y = self._cfg.appearance.stream_x, self._cfg.appearance.stream_y
        w, h = self._target_size()
        if (x, y) == (-1, -1):
            main = self._view.window()
            x, y = main.x() + main.width() + 24, main.y()
            screen = main.screen()
            if screen is not None:
                area = screen.availableGeometry()
                if x + w > area.right() + 1:
                    x = main.x() - w - 24
                x = max(area.left(), min(x, area.right() + 1 - w))
                y = max(area.top(), min(y, area.bottom() + 1 - h))
        self.setGeometry(x, y, w, h)
        self._geometry_initialized = True

    def current_geometry(self) -> tuple[int, int]:
        return self.x(), self.y()

    # ------------------------------------------------------------------
    def start(self) -> None:
        if not self._geometry_initialized:
            self.set_geometry_from_config()
        self.show()
        self.sync()
        self.raise_()

    def stop(self) -> None:
        self.set_cloak(False)
        self.set_ghost(False)
        self.hide()

    # ---- 隐身：本地看不见，但仍在屏幕上参与合成 ----
    @property
    def ghost(self) -> bool:
        return self._ghost

    @property
    def cloaked(self) -> bool:
        return self._cloaked

    def set_ghost(self, on: bool) -> None:
        """把窗口压到几乎看不见，但不 hide()。

        为什么不能真的 hide()
        --------------------
        Windows 只对「完整显示在屏幕上」的窗口维护合成表面。实测：窗口移出屏幕、
        只露 32px、被别的窗口盖住、真正 hide()，DWM 都不再更新它，OBS 的窗口采集
        就停在最后一帧。所以「藏起来还要继续更新」只能让窗口留在可见状态。

        隐身时同时去掉鼠标命中，免得看不见的窗口挡住点击。
        """
        on = bool(on)
        if on:
            self.set_cloak(False)
        if on == self._ghost:
            return
        self._ghost = on
        self.setWindowOpacity(GHOST_OPACITY if on else 1.0)
        if not self._cloaked:
            self._apply_no_input(on)

    def set_cloak(self, on: bool) -> None:
        """DWM 层隐藏：屏幕上完全不呈现，但窗口照常重绘、采集不断。

        比「压到 1% 不透明度」彻底 —— 后者在浅色背景上仍能看出一个淡淡的方块。
        cloak 是让 DWM 干脆不把这个窗口画进屏幕，所以桌面、截图、录屏里都看不到它；
        同时窗口还是「可见窗口」，WM_PAINT 照常派发，窗口 DC 里的内容一直在刷新
        （实测帧率与正常显示完全一致），EnumWindows 也照旧找得到，OBS 的窗口列表
        里能正常选中。

        系统不支持时退回近透明，至少不会把窗口露出来。
        """
        on = bool(on)
        if on:
            self.set_ghost(False)
        if on == self._cloaked:
            return
        ok = False
        if sys.platform == "win32":
            try:
                value = ctypes.c_int(1 if on else 0)
                rc = _dwmapi.DwmSetWindowAttribute(
                    wintypes.HWND(int(self.winId())),
                    _DWMWA_CLOAK,
                    ctypes.byref(value),
                    ctypes.sizeof(value),
                )
                ok = int(rc) == 0
            except Exception:  # noqa: BLE001
                ok = False
        if on and not ok:
            self.set_ghost(True)
            return
        self._cloaked = on
        self.setWindowOpacity(1.0)
        self._apply_no_input(on)

    def _apply_no_input(self, on: bool) -> None:
        """顶窗要显式加 WS_EX_TRANSPARENT 才会让鼠标穿过去。"""
        if sys.platform != "win32":
            return
        try:
            hwnd = wintypes.HWND(int(self.winId()))
            ex = _user32.GetWindowLongPtrW(hwnd, _GWL_EXSTYLE)
            want = (ex | _WS_EX_TRANSPARENT) if on else (ex & ~_WS_EX_TRANSPARENT)
            if want != ex:
                _user32.SetWindowLongPtrW(hwnd, _GWL_EXSTYLE, want)
        except Exception:  # noqa: BLE001
            # 拿不到原生句柄时静默跳过，不影响显示
            pass

    def sync(self) -> None:
        if not self.isVisible():
            return
        if self._view.size().isValid() and not self._view.size().isEmpty():
            if self._view.size() != self.size():
                self.resize(self._view.size())

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._bg)
        painter.end()

    # ---- 拖动：整个窗口都可以拖，拖完由 app 记住位置 ----
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            return
        self.setCursor(Qt.SizeAllCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None:
            self._drag_offset = None
            self.setCursor(Qt.SizeAllCursor)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is None:
            self.setCursor(Qt.ArrowCursor)

    # ---- 右键：临时隐藏 / 进设置 ----
    def _build_menu(self) -> QMenu:
        menu = QMenu(self)
        hint = menu.addAction(tr("stream.hint_obs"))
        hint.setEnabled(False)
        menu.addSeparator()
        hotkey = (self._cfg.behavior.hotkey_stream or "").strip()
        act_hide = menu.addAction(
            tr("stream.hide_menu", hotkey=hotkey) if hotkey else tr("tray.stream_hide")
        )
        act_hide.triggered.connect(lambda: self.hide_requested.emit())
        act_settings = menu.addAction(tr("tray.settings"))
        act_settings.triggered.connect(lambda: self.settings_requested.emit())
        return menu

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self._build_menu().exec(event.globalPos())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.update()

    def geometry_config(self) -> QRect:
        return self.geometry()
