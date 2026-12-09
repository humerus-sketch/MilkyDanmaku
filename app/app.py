"""应用主控：连接 DMJ 并协调悬浮窗、推流窗、托盘和快捷键。"""

from __future__ import annotations

import sys
from dataclasses import replace

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import APP_AUTHOR, __version__
from .config import (
    STREAM_HIDE_CLOAK,
    STREAM_HIDE_CLOSE,
    STREAM_HIDE_GHOST,
    AppConfig,
    ConfigStore,
    normalize_stream_hide_mode,
)
from .credentials import load_google_ai_key
from .feeds.dmj_binding import Binding
from .i18n import get_language, set_language, tr
from .page_presets import DEFAULT_PRESET_ID, resolve_page_preset
from .services.binding_service import BindingService
from .services.chat_explanations import ChatExplanations
from .services.client_updates import ClientUpdates
from .services.feed_service import FeedService
from .services.japanese_speech import JapaneseSpeech
from .services.update_installer import confirm_updated_startup
from .ui.page_preferences import PagePreferences
from .ui.page_scene import PageScene
from .ui.hotkeys import HotkeyManager
from .ui.icon import app_icon
from .ui.overlay import OverlayWindow
from .ui.settings_dialog import SettingsDialog
from .ui.stream_window import StreamWindow


DMJ_ERROR_STATUS = {
    "authentication": "status.dmj_auth_failed",
    "configuration": "status.dmj_invalid_config",
    "protocol": "conn.dmj_probe_invalid_protocol",
}


class MilkyApplication(QObject):
    def __init__(self, qapp: QApplication, *, language: str | None = None) -> None:
        super().__init__()
        self.qapp = qapp
        self.store = ConfigStore()
        self.cfg: AppConfig = self.store.load()
        if language is not None:
            self.cfg.ui.language = language
        set_language(self.cfg.ui.language)

        self._status_key = "status.dmj_stopped"
        self._status_params: dict = {}
        self.speech = JapaneseSpeech(self)
        self.explanations = ChatExplanations(load_google_ai_key, self)
        self.updates = ClientUpdates(self)
        updatable = sys.platform == "win32" and getattr(sys, "frozen", False)
        self._update_view = ("idle" if updatable else "unsupported", "", -1, "")
        self.scene = PageScene(self)
        self.scene.set_behavior(self.cfg.behavior)
        self.page_preferences = PagePreferences(self.store.home, self)
        self._settings: SettingsDialog | None = None
        self._quitting = False
        self.tray: QSystemTrayIcon | None = None
        # 推流窗只是「临时藏起来」，不改配置里的开关；开关重新打开时清掉这个标记
        self._stream_hidden = False
        self._stream_enabled_prev: bool | None = None

        self.overlay = OverlayWindow(self.cfg, self.scene, self.page_preferences)
        self.stream = StreamWindow(self.overlay.view, self.cfg)
        self._apply_page_preset()
        self.feed = FeedService(self)
        self.binding = BindingService(self)
        self._bound_token = ""
        self._rejected_binding_token = ""
        self.hotkeys = HotkeyManager(self)

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(700)
        self._save_timer.timeout.connect(self._persist)

        self._wire()
        self._build_tray()
        self._apply_hotkeys()

        qapp.aboutToQuit.connect(self._on_quit)

    # ------------------------------------------------------------------
    def start(self, *, preview_japanese: bool = False) -> None:
        self.overlay.show()
        self.overlay.raise_()
        self.speech.set_enabled(self.cfg.translation.speak_japanese)
        # 推流窗口依赖主窗已经布局好（排版坐标按主窗视图算）
        self._sync_stream_window()
        self.start_feed()
        QTimer.singleShot(0, self._confirm_updated_startup)
        if preview_japanese:
            QTimer.singleShot(0, lambda: self.open_settings().play_speech_preview())
        elif not self.cfg.feed.binding_room and not self.cfg.feed.token.strip():
            QTimer.singleShot(0, self.open_settings)

    def _wire(self) -> None:
        self.updates.changed.connect(self._on_update_changed)
        self.binding.changed.connect(self._on_binding_state)
        self.binding.received.connect(self._on_binding_received)
        self.feed.frame_received.connect(self.scene.accept)
        self.scene.live_chat.connect(self._on_live_chat)
        self.scene.live_chat_removed.connect(self.speech.cancel)
        self.scene.live_interrupted.connect(self.speech.interrupt_live)
        self.overlay.view.speech_interrupted.connect(self.speech.interrupt_live)
        self.overlay.view.explain_requested.connect(self._explain_chat)
        self.explanations.updated.connect(self.overlay.view.show_explanation)
        self.scene.refreshed.connect(self._prune_explanations)
        self.scene.pin_changed.connect(self._prune_explanations)
        self.scene.live_chat_removed.connect(self._prune_explanations)
        self.speech.unavailable.connect(self._on_speech_unavailable)
        self.feed.history_received.connect(self._on_history_received)
        self.feed.status_changed.connect(self._on_feed_status)
        self.overlay.settings_requested.connect(self.open_settings)
        self.overlay.clear_requested.connect(self.clear_danmaku)
        self.overlay.reconnect_requested.connect(self.start_feed)
        self.overlay.disconnect_requested.connect(self.stop_feed)
        self.overlay.quit_requested.connect(self.quit)
        self.overlay.geometry_changed.connect(self._on_geometry_changed)
        self.overlay.view.installEventFilter(self)
        self.overlay.click_through_changed.connect(self._on_click_through_changed)
        self.overlay.font_size_delta.connect(self._on_font_delta)
        self.overlay.stream_toggle_requested.connect(self.toggle_stream_visible)
        self.stream.hide_requested.connect(lambda: self.set_stream_hidden(True))
        self.stream.settings_requested.connect(self.open_settings)
        self.hotkeys.triggered.connect(self._on_hotkey)

    def start_feed(self) -> None:
        if self._quitting:
            return
        if self.cfg.feed.binding_room:
            self._rejected_binding_token = ""
            self.feed.stop()
            self._bound_token = ""
            self.scene.transport("connecting")
            self.binding.request(self.cfg.feed.url, self.cfg.feed.binding_room)
            return
        if not self.cfg.feed.token.strip():
            self.feed.stop(reset_history=True)
            self.scene.transport("no_token")
            self._set_status("status.dmj_no_token")
            return
        self.scene.transport("connecting")
        self._set_status("status.dmj_connecting")
        self.feed.start(self.cfg.feed)

    def stop_feed(self) -> None:
        self.binding.cancel()
        self._bound_token = ""
        self.feed.stop()
        self.scene.transport("stopped")
        self._set_status("status.dmj_stopped")

    def _feed_signature(self) -> tuple[str, str]:
        return self.cfg.feed.url.strip(), self.cfg.feed.token.strip()

    def _on_binding_state(self, state: str, room: str, application_id: str) -> None:
        if self._settings is not None:
            self._settings.set_binding_status(state, room, application_id)
        if room and state not in ("idle", "ready") and not self.feed.running and not self._quitting:
            self._set_status("binding." + state)

    def _on_binding_received(self, url: str, binding: Binding) -> None:
        if self._quitting:
            return
        current = self.cfg.feed
        switched = (url, binding.room_id) != (current.url, current.binding_room)
        if switched:
            if binding.status not in ("pending", "approved"):
                return
            chosen = replace(current, url=url, binding_room=binding.room_id, token="", token_user_supplied=False)
            if not self.store.save(replace(self.cfg, feed=chosen)):
                self.binding.cancel()
                if self._settings is not None:
                    self._settings.show_feed_save_error()
                return
            self.cfg.feed = chosen
            self._bound_token = ""
            self.feed.stop(reset_history=True)
            self._rejected_binding_token = ""
            self.scene.clear(new_instance="")
            if self._settings is not None:
                self._settings.sync_binding_feed(chosen)
        token = binding.receiver_token if binding.status == "approved" else ""
        if not token:
            self._bound_token = ""
            self.feed.stop(reset_history=True)
            self.scene.transport("stopped")
            self._set_status("status.dmj_stopped")
            return
        if token == self._rejected_binding_token:
            # 已核对过同一个被拒令牌；保留错误提示，等待用户重连或修正服务配置。
            self._set_status("status.dmj_auth_failed")
            return
        if token != self._bound_token or not self.feed.running:
            self._bound_token = token
            self.scene.transport("connecting")
            self._set_status("status.dmj_connecting")
            # 领取的令牌只传给运行中的接收服务，普通 JSON 配置只保存所选服务和房号。
            self.feed.start(replace(self.cfg.feed, token=token))

    def _on_feed_status(self, state: str, detail: dict) -> None:
        if self._quitting:
            return
        if state in ("connecting", "waiting_ready", "reconnecting", "error"):
            self.scene.transport(state)
        if state in ("ready", "status"):
            self._rejected_binding_token = ""
            self._set_status("status.dmj_online" if detail["online"] else "status.dmj_offline")
        elif state == "connecting":
            self._set_status("status.dmj_connecting")
        elif state == "waiting_ready":
            self._set_status("status.dmj_waiting_ready")
        elif state == "reconnecting":
            self._set_status("status.dmj_reconnecting", seconds=detail.get("delay", 0))
        elif state == "error":
            if detail.get("probeCode") == "insecure_transport":
                self._set_status("status.dmj_insecure_transport")
            else:
                key = DMJ_ERROR_STATUS.get(detail.get("reason"), "status.dmj_connection_failed")
                self._set_status(key)
            if (detail.get("reason") == "authentication" and self.cfg.feed.binding_room
                    and self._bound_token and self._bound_token != self._rejected_binding_token
                    and (self.binding.url, self.binding.room) == (self.cfg.feed.url, self.cfg.feed.binding_room)):
                self._rejected_binding_token = self._bound_token
                self.binding.request(self.cfg.feed.url, self.cfg.feed.binding_room)

    def clear_danmaku(self) -> None:
        self.feed.discard_backfill()
        self.scene.clear()
        self.overlay.show_toast(tr("status.cleared"), 1200)

    def _explain_chat(self, token: str, action: str, question: str) -> None:
        if self._quitting:
            return
        frame = self.scene.chat_for_token(token)
        text = frame["data"].get("text") if frame else None
        if not isinstance(text, str) or not text.strip():
            self.overlay.view.show_explanation({
                "token": token, "turns": [], "pending": False, "error": tr("page.explain_unavailable"),
            })
            return
        self.explanations.request(token, action, text.strip(), question)

    def _prune_explanations(self, *_args) -> None:
        if self.explanations.tokens():
            self.explanations.retain(self.scene.retained_chat_tokens())

    def _on_live_chat(self, key: tuple, frame: dict) -> None:
        if self.cfg.translation.speak_japanese and not self._quitting:
            text = self.overlay.view.narration_for_chat(frame)
            if text:
                self.speech.enqueue(key, text)

    def _on_speech_unavailable(self, reason: str, detail: str) -> None:
        message = tr("speech." + reason)
        if detail:
            message += f"（{detail}）"
        if self._settings is not None:
            self._settings.show_speech_error(message)
        self.overlay.show_toast(message, 5500)

    def _on_history_received(self, batch) -> None:
        if not self._quitting and batch.truncated and batch.instance_id == self.scene.instance_id:
            self.overlay.show_toast(tr("status.backfill_truncated"), 3400)

    def _apply_page_preset(self) -> None:
        preset = resolve_page_preset(self.cfg.ui.page_preset, self.store.home)
        if preset is None and self.cfg.ui.page_preset != DEFAULT_PRESET_ID:
            self.cfg.ui.page_preset = DEFAULT_PRESET_ID
            preset = resolve_page_preset(DEFAULT_PRESET_ID, self.store.home)
        for surface in (self.overlay.view, self.stream.surface):
            surface.set_split_translations(self.cfg.translation.split_windows)
            surface.set_event_motion(self.cfg.ui.page_event_modes.get(self.cfg.ui.page_preset, "standard"))
            surface.set_preset(preset, stream_scene=self.cfg.appearance.stream_scene, language=get_language())
            surface.set_zoom(self.cfg.ui.page_zoom / 100)

    def _set_status(self, key: str, **params) -> None:
        self._status_key = key
        self._status_params = params
        self._render_status()

    def _render_status(self) -> None:
        text = tr(self._status_key, **self._status_params)
        self.overlay.set_status(text)
        if self._settings is not None:
            self._settings.set_dmj_status(text, self._feed_signature())
        if self.tray is not None:
            self.tray.setToolTip(f"{tr('app.name')}\n{text}\n{tr('app.author')}: {APP_AUTHOR}")

    # ------------------------------------------------------------------
    # 交互
    def open_settings(self) -> SettingsDialog:
        if self._settings is not None:
            self._settings.raise_()
            self._settings.activateWindow()
            return self._settings
        cfg = self.cfg.clone()
        # 同步当前窗口位置，避免应用设置时跳位
        geo = self.overlay.geometry()
        cfg.window.x, cfg.window.y = geo.x(), geo.y()
        cfg.window.width, cfg.window.height = geo.width(), geo.height()

        dialog = SettingsDialog(cfg, self.store)
        dialog.applied.connect(self.apply_config)
        dialog.feed_applied.connect(self.apply_feed_config)
        dialog.binding_requested.connect(self.binding.request_from_settings)
        dialog.language_changed.connect(self._on_language_changed)
        dialog.speech_preview_requested.connect(self.speech.preview)
        dialog.update_requested.connect(self.updates.check)
        dialog.install_update_requested.connect(self.updates.download)
        dialog.set_update_state(*self._update_view)
        dialog.finished.connect(self._on_settings_closed)
        self._settings = dialog
        dialog.set_binding_status(self.binding.state, self.binding.room, self.binding.application_id)
        self._render_status()
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        return dialog

    def _confirm_updated_startup(self) -> None:
        if confirm_updated_startup():
            self._on_update_changed("error", {"code": "rollback"})
            self.overlay.show_toast(tr("update.error_rollback"), 8000)

    def _on_update_changed(self, state: str, data: dict) -> None:
        if self._quitting:
            return
        if state == "restart":
            self.quit()
            return

        version = data.get("tag") or data.get("version", "")
        size = data.get("size", 0)
        percent = min(100, data.get("received", 0) * 100 // size) if size else -1
        if state == "cancelled":
            state = "idle"
        detail = "update.error_" + data["code"] if state == "error" and data.get("code") else ""
        self._update_view = state, version, percent, detail
        if self._settings is not None:
            self._settings.set_update_state(*self._update_view)

    def _on_settings_closed(self, _result: int) -> None:
        self._settings = None

    def apply_config(self, cfg: AppConfig) -> None:
        self._apply_config(cfg)
        self._persist()

    def apply_feed_config(self, url: str, token: str) -> None:
        previous = (self._feed_signature(), self.cfg.feed.binding_room)
        feed = replace(self.cfg.feed, url=url, token=token, token_user_supplied=True, binding_room="")
        if not self.store.save(replace(self.cfg, feed=feed)):
            if self._settings is not None:
                self._settings.show_feed_save_error()
            return
        self.binding.cancel()
        self._bound_token = ""
        self.cfg.feed = feed
        if self._settings is not None:
            self._settings.sync_binding_feed(feed)
        if (self._feed_signature(), feed.binding_room) != previous:
            self.feed.stop(reset_history=True)
            self.scene.clear(new_instance="")
        self.start_feed()

    def reload_config(self) -> None:
        self._apply_config(self.store.load())

    def _apply_config(self, cfg: AppConfig) -> None:
        old_feed = (self._feed_signature(), self.cfg.feed.binding_room)
        self.cfg = cfg
        self.scene.set_behavior(cfg.behavior)
        set_language(cfg.ui.language)
        self.overlay.apply_config(cfg)
        self._apply_page_preset()
        self.speech.set_enabled(cfg.translation.speak_japanese)
        self._sync_stream_window()
        self._apply_hotkeys()
        if (self._feed_signature(), cfg.feed.binding_room) != old_feed:
            self.binding.cancel()
            self._bound_token = ""
            self.feed.stop(reset_history=True)
            self.scene.clear(new_instance="")
            self.start_feed()
        else:
            self._render_status()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if watched is self.overlay.view and event.type() == QEvent.Type.Resize:
            self.stream.sync()
        return super().eventFilter(watched, event)

    def _on_geometry_changed(self, rect) -> None:
        self.cfg.window.x, self.cfg.window.y = rect.x(), rect.y()
        self.cfg.window.width, self.cfg.window.height = rect.width(), rect.height()
        self._save_timer.start()

    def _on_click_through_changed(self, enabled: bool) -> None:
        self.cfg.window.click_through = enabled
        self._save_timer.start()
        # 菜单文案随穿透状态变化，必须重建；延后一拍执行，避免在菜单项触发过程中替换菜单
        QTimer.singleShot(0, self._rebuild_tray)
        self.overlay.show_toast(
            tr("status.passthrough_on", hotkey=self.cfg.behavior.hotkey_click_through)
            if enabled
            else tr("status.passthrough_off"),
            1400,
        )

    def _on_font_delta(self, delta: int) -> None:
        zoom = max(25, min(300, self.cfg.ui.page_zoom + delta * 5))
        if zoom == self.cfg.ui.page_zoom:
            return
        self.cfg.ui.page_zoom = zoom
        self._apply_page_preset()
        self.overlay.show_toast(f"{tr('page.zoom')}: {zoom}%", 900)
        self._save_timer.start()

    def _on_hotkey(self, action: str) -> None:
        if action == "click_through":
            self.overlay.set_click_through(not self.overlay.click_through)
        elif action == "visible":
            self.toggle_visible()
        elif action == "settings":
            self.open_settings()
        elif action == "clear":
            self.clear_danmaku()
        elif action == "stream":
            self.toggle_stream_visible()

    def toggle_stream_visible(self) -> None:
        """推流窗的临时显隐（不动配置里的开关）。"""
        if not self.cfg.appearance.stream_window:
            self.overlay.show_toast(tr("status.stream_disabled"), 2200)
            return
        self.set_stream_hidden(not self._stream_hidden)

    def set_stream_hidden(self, hidden: bool) -> None:
        hidden = bool(hidden)
        self._stream_hidden = hidden
        self._apply_stream_conceal(hidden)
        mode = STREAM_HIDE_GHOST if self.stream.ghost else self._stream_hide_mode()
        # 隐藏后主窗是唯一的提示位：告诉用户怎么叫回来
        if self.overlay.isVisible():
            if hidden:
                hotkey = (self.cfg.behavior.hotkey_stream or "").strip()
                if mode == STREAM_HIDE_CLOSE:
                    key, fallback = "status.stream_hidden", "status.stream_hidden_nokey"
                elif mode == STREAM_HIDE_GHOST:
                    key, fallback = "status.stream_ghost", "status.stream_ghost_nokey"
                else:
                    key, fallback = "status.stream_cloaked", "status.stream_cloaked_nokey"
                self.overlay.show_toast(
                    tr(key, hotkey=hotkey) if hotkey else tr(fallback),
                    2600,
                )
            else:
                self.overlay.show_toast(tr("status.stream_shown"), 1400)
        self._refresh_stream_menu_label()
        QTimer.singleShot(0, self._rebuild_tray)

    def _refresh_stream_menu_label(self) -> None:
        if not self.cfg.appearance.stream_window:
            self.overlay.set_stream_menu_label(None)
            return
        self.overlay.set_stream_menu_label(
            tr("tray.stream_show") if self._stream_hidden else tr("tray.stream_hide")
        )

    def toggle_visible(self) -> None:
        """显示 / 隐藏悬浮窗，并同步托盘菜单文案。"""
        visible = not self.overlay.isVisible()
        self.overlay.setVisible(visible)
        # 用户手动藏起来的推流窗，不该因为主窗的显隐又被弹出来
        if self.cfg.appearance.stream_window and not self._stream_hidden:
            if visible:
                self.stream.start()
            else:
                self.stream.stop()
        self._refresh_stream_menu_label()
        QTimer.singleShot(0, self._rebuild_tray)

    def _on_language_changed(self, lang: str) -> None:
        self.cfg.ui.language = lang
        set_language(lang)
        self._apply_page_preset()
        self._retranslate()
        self._persist()

    def _retranslate(self) -> None:
        self.overlay.setWindowTitle(tr("app.name"))
        self.stream.setWindowTitle(f"{tr('app.name')} · {tr('stream.name')}")
        self._render_status()
        self._refresh_stream_menu_label()
        self._rebuild_tray()

    # ------------------------------------------------------------------
    # 托盘
    def _build_tray(self) -> None:
        self.tray: QSystemTrayIcon | None = None
        if not self.cfg.behavior.tray_enabled:
            return
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(tr("app.name"))
        self.tray.activated.connect(self._on_tray_activated)
        self._rebuild_tray()
        self.tray.show()

    def _rebuild_tray(self) -> None:
        if self.tray is None:
            return
        menu = QMenu()
        self._tray_menu = menu
        act_toggle = QAction(tr("tray.hide") if self.overlay.isVisible() else tr("tray.show"), menu)
        act_toggle.triggered.connect(self.toggle_visible)
        act_through = QAction(
            tr("tray.edit_mode") if self.overlay.click_through else tr("tray.click_through"), menu
        )
        act_through.triggered.connect(
            lambda: self.overlay.set_click_through(not self.overlay.click_through)
        )
        act_settings = QAction(tr("tray.settings"), menu)
        act_settings.triggered.connect(self.open_settings)
        act_clear = QAction(tr("tray.clear"), menu)
        act_clear.triggered.connect(self.clear_danmaku)
        act_reconnect = QAction(tr("menu.dmj_reconnect"), menu)
        act_reconnect.triggered.connect(self.start_feed)
        act_disconnect = QAction(tr("menu.dmj_disconnect"), menu)
        act_disconnect.triggered.connect(self.stop_feed)
        act_quit = QAction(tr("tray.quit"), menu)
        act_quit.triggered.connect(self.quit)

        header = QAction(f"{tr('app.name')}  v{__version__}", menu)
        header.setEnabled(False)
        author = QAction(f"{tr('app.author')}: {APP_AUTHOR}", menu)
        author.setEnabled(False)
        menu.addAction(header)
        menu.addAction(author)
        menu.addSeparator()
        menu.addAction(act_toggle)
        if self.cfg.appearance.stream_window:
            act_stream = QAction(
                tr("tray.stream_show") if self._stream_hidden else tr("tray.stream_hide"),
                menu,
            )
            act_stream.triggered.connect(self.toggle_stream_visible)
            menu.addAction(act_stream)
        menu.addAction(act_through)
        menu.addSeparator()
        menu.addAction(act_settings)
        menu.addAction(act_clear)
        menu.addAction(act_reconnect)
        menu.addAction(act_disconnect)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.DoubleClick:
            self.open_settings()

    # ------------------------------------------------------------------
    # 快捷键
    def _apply_hotkeys(self) -> None:
        if not self.cfg.behavior.hotkeys_enabled:
            self.hotkeys.stop()
            return
        self.hotkeys.apply(HotkeyManager.default_mapping(self.cfg))

    # ------------------------------------------------------------------
    def _sync_stream_window(self) -> None:
        """推流窗口的显隐与位置跟随配置。"""
        enabled = bool(self.cfg.appearance.stream_window)
        # 开关从关到开是一次新的「要推流」，此时清掉上次的临时隐藏
        if enabled != self._stream_enabled_prev:
            self._stream_enabled_prev = enabled
            if enabled:
                self._stream_hidden = False
        self._refresh_stream_menu_label()
        if not enabled:
            self.stream.stop()
            return
        self.stream.apply_config(self.cfg)
        self._apply_stream_conceal(self._stream_hidden)

    def _stream_hide_mode(self) -> str:
        return normalize_stream_hide_mode(self.cfg.appearance.stream_hide_mode)

    def _apply_stream_conceal(self, hidden: bool) -> None:
        """按配置的方式把推流窗藏起来 / 恢复。

        cloak 与 ghost 都会让窗口留在「可见」状态继续重绘，区别只在屏幕上呈现与否；
        close 是彻底收掉，OBS 会停在最后一帧。
        """
        if not self.cfg.appearance.stream_window:
            return
        mode = self._stream_hide_mode()
        if hidden and mode == STREAM_HIDE_CLOSE:
            self.stream.stop()
            return
        self.stream.start()
        if not hidden:
            self.stream.set_cloak(False)
            self.stream.set_ghost(False)
        elif mode == STREAM_HIDE_CLOAK:
            self.stream.set_cloak(True)
        else:
            self.stream.set_ghost(True)

    def _persist(self) -> None:
        # 推流窗被临时藏起来时也要记住位置，否则叫回来会跳回上次存的那一处
        if self.stream.isVisible() or (self._stream_hidden and not self.stream.size().isEmpty()):
            x, y = self.stream.current_geometry()
            self.cfg.appearance.stream_x, self.cfg.appearance.stream_y = x, y
        self.store.save(self.cfg)

    def quit(self) -> None:
        try:
            self._on_quit()
        finally:
            QApplication.quit()

    def _on_quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self.updates.close()
        self.explanations.close()
        self.speech.clear()
        self.binding.cancel()
        self._save_timer.stop()
        try:
            self.feed.stop()
            self.hotkeys.stop()
            self.page_preferences.flush()
            self._persist()
        finally:
            self.stream.stop()
            if self.tray is not None:
                self.tray.hide()


__all__ = ["MilkyApplication"]
