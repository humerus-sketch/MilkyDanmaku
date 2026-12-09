"""Display a page preset in an off-the-record browser restricted to its own assets."""

from __future__ import annotations

import hashlib
import json
import math
import mimetypes
from pathlib import PurePosixPath
from functools import lru_cache

from PySide6.QtCore import QPoint, QFile, QIODevice, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QStackedLayout, QWidget
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings,
    QWebEngineUrlRequestInfo, QWebEngineUrlRequestInterceptor, QWebEngineUrlRequestJob,
    QWebEngineUrlScheme, QWebEngineUrlSchemeHandler,
)
from PySide6.QtWebEngineWidgets import QWebEngineView

from ..config import resource_dir
from ..feeds.dmj_feed import japanese_narration, window_subtitle
from ..i18n import tr
from ..page_presets import PagePreset
from .page_preferences import PagePreferences
from .page_scene import PageScene


_SCHEME = "milky-preset"
_READY = "milky-preset:ready"
_PREFS = "milky-preset:preferences:"
_PIN = "milky-preset:pin:"
_EXPLAIN = "milky-preset:explain:"
_CLEAR = "milky-preset:clear"
_PREFS_SCRIPT = """
(() => {
  let data = __INITIAL__;
  const copy = value => JSON.parse(JSON.stringify(value));
  function accept(value) {
    const next = JSON.stringify(value);
    if (JSON.stringify(data) === next) return false;
    data = JSON.parse(next);
    window.dispatchEvent(new CustomEvent('dmj-preferences', {detail: copy(data)}));
    return true;
  }
  window.addEventListener('milky-preferences-from-host', e => accept(e.detail));
  Object.defineProperty(window, 'MilkyPreferences', {value: Object.freeze({
    get: () => copy(data),
    set(value) {
      try {
        if (!value || Array.isArray(value) || typeof value !== 'object') return false;
        const packed = JSON.stringify(value);
        if (new TextEncoder().encode(packed).length > 16384) return false;
        if (accept(value)) console.debug('milky-preset:preferences:' + packed);
        return true;
      } catch (_) { return false; }
    }
  })});
})();
"""
_MIME = {".html": "text/html", ".htm": "text/html", ".js": "text/javascript",
         ".mjs": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
         ".json": "application/json", ".woff2": "font/woff2", ".wasm": "application/wasm"}


def _browser_value(value):
    # JSON.parse in Chromium uses binary64. Keep oversized platform identifiers exact.
    if type(value) is int and abs(value) > 9_007_199_254_740_991:
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {k: _browser_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_browser_value(v) for v in value]
    return value


@lru_cache(maxsize=1)
def _runtime_script() -> str:
    assets = resource_dir() / "assets"
    return "\n".join((assets / name).read_text(encoding="utf-8")
                     for name in ("dmj-locale.js", "dmj-page.js", "dmj-sections.js", "dmj-effects.js"))


def register_preset_scheme() -> None:
    scheme = QWebEngineUrlScheme(_SCHEME.encode())
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    scheme.setFlags(QWebEngineUrlScheme.Flag.SecureScheme | QWebEngineUrlScheme.Flag.CorsEnabled
                    | QWebEngineUrlScheme.Flag.FetchApiAllowed)
    QWebEngineUrlScheme.registerScheme(scheme)


def _origin(preset: PagePreset) -> str:
    if preset.builtin:
        return preset.id
    # Numeric IDs and underscores need not be legal URL hosts.
    return hashlib.sha256(preset.id.encode("ascii")).hexdigest()[:32] + ".imported"


class _Assets(QWebEngineUrlSchemeHandler):
    preset: PagePreset | None = None

    def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:  # noqa: N802
        url = job.requestUrl()
        preset = self.preset
        origin = job.initiator()
        if (preset is None or url.host() != _origin(preset) or bytes(job.requestMethod()) != b"GET"
                or (origin.host() and (origin.scheme(), origin.host()) != (_SCHEME, _origin(preset)))):
            job.fail(job.Error.RequestDenied)
            return
        path = url.path(QUrl.ComponentFormattingOption.FullyDecoded).removeprefix("/")
        parts = PurePosixPath(path).parts
        if (not parts or "\\" in path or ":" in path or "\x00" in path or ".." in parts
                or PurePosixPath(path).is_absolute()):
            job.fail(job.Error.UrlInvalid)
            return
        try:
            root = preset.root.resolve(strict=True)
            target = root.joinpath(*parts).resolve(strict=True)
            if not target.is_relative_to(root) or not target.is_file():
                job.fail(job.Error.RequestDenied)
                return
        except (OSError, ValueError, RuntimeError):
            job.fail(job.Error.UrlNotFound)
            return
        device = QFile(str(target), job)
        if not device.open(QIODevice.OpenModeFlag.ReadOnly):
            job.fail(job.Error.UrlNotFound)
            return
        mime = _MIME.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0]
        job.reply((mime or "application/octet-stream").encode("ascii"), device)


class _Requests(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:  # noqa: N802
        url = info.requestUrl()
        scheme = url.scheme()
        if scheme in (_SCHEME, "data", "blob"):
            return
        image = info.resourceType() == QWebEngineUrlRequestInfo.ResourceType.ResourceTypeImage
        host = url.host().lower()
        allow = (image and scheme == "https" and url.port(443) == 443 and not url.userInfo()
                 and host.endswith((".hdslb.com", ".biliimg.com")))
        info.block(not allow)


class _Page(QWebEnginePage):
    ready_requested = Signal()
    preferences_requested = Signal(str)
    pin_requested = Signal(str)
    explain_requested = Signal(str, str, str)
    clear_requested = Signal()

    def __init__(self, profile, entry: QUrl, surface: str, preferences: dict, parent, *,
                 stream_scene: bool, event_motion: str, language: str, can_explain: bool):
        super().__init__(profile, parent)
        self.entry = entry
        self.setBackgroundColor(QColor(Qt.GlobalColor.transparent))
        settings = self.settings()
        for attribute in ("LocalContentCanAccessFileUrls", "LocalContentCanAccessRemoteUrls",
                          "JavascriptCanAccessClipboard", "JavascriptCanOpenWindows",
                          "AllowWindowActivationFromJavaScript",
                          "AllowRunningInsecureContent", "ScreenCaptureEnabled",
                          "NavigateOnDropEnabled", "PluginsEnabled"):
            attr = getattr(QWebEngineSettings.WebAttribute, attribute, None)
            if attr is not None:
                settings.setAttribute(attr, False)
        settings.setUnknownUrlSchemePolicy(QWebEngineSettings.UnknownUrlSchemePolicy.DisallowUnknownUrlSchemes)
        script = QWebEngineScript()
        script.setName("MilkyDanmaku page events")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld.value)
        script.setRunsOnSubFrames(False)
        script.setSourceCode(
            "Object.defineProperty(window, 'dmjCanExplain', {value:" + json.dumps(can_explain) + "});"
            "Object.defineProperty(window, 'dmjLanguage', {value:" + json.dumps(language) + "});"
            "Object.defineProperty(window, 'dmjSurface', {value:" + json.dumps(surface) + "});"
            "Object.defineProperty(window, 'dmjStreamScene', {value:" + json.dumps(stream_scene) + "});"
            "Object.defineProperty(window, 'dmjInitialEventMotion', {value:" + json.dumps(event_motion) + "});"
            "window.addEventListener('dmj-ready', () => console.debug('" + _READY + "'));"
            + _PREFS_SCRIPT.replace("__INITIAL__", "JSON.parse(" + json.dumps(json.dumps(preferences)) + ")")
            + "\n" + _runtime_script()
        )
        self.scripts().insert(script)
        if hasattr(self, "fileSystemAccessRequested"):
            self.fileSystemAccessRequested.connect(lambda request: request.reject())

    def acceptNavigationRequest(self, url, kind, is_main):  # noqa: N802
        # The entry has no fragment. An encoded %23 is part of the path, not an anchor.
        return is_main and bytes(url.toEncoded()).partition(b"#")[0] == bytes(self.entry.toEncoded())

    def chooseFiles(self, mode, old_files, accepted_types):  # noqa: N802
        return []

    def createWindow(self, kind):  # noqa: N802
        return None

    def javaScriptConsoleMessage(self, level, message, line, source):  # noqa: N802
        if message == _READY:
            self.ready_requested.emit()
        elif message == _CLEAR:
            self.clear_requested.emit()
        elif message.startswith(_PREFS) and len(message) <= 16 * 1024 + len(_PREFS):
            self.preferences_requested.emit(message[len(_PREFS):])
        elif message.startswith(_EXPLAIN) and len(message) <= len(_EXPLAIN) + 8192:
            try:
                data = json.loads(message[len(_EXPLAIN):])
            except (ValueError, RecursionError):
                return
            if not isinstance(data, dict):
                return
            token, action, question = data.get("token"), data.get("action"), data.get("question", "")
            if not (isinstance(token, str) and len(token) <= 24 and token.isascii() and token.isdecimal()):
                return
            if action not in ("open", "retry", "followup") or not isinstance(question, str):
                return
            if action == "followup" and not 0 < len(question.strip()) <= 1000:
                return
            self.explain_requested.emit(token, action, question.strip() if action == "followup" else "")
        elif message.startswith(_PIN) and len(message) <= len(_PIN) + 24:
            self.pin_requested.emit(message[len(_PIN):])


class PageSurface(QWidget):
    explain_requested = Signal(str, str, str)
    speech_interrupted = Signal()
    menu_requested = Signal(QPoint)
    clear_requested = Signal()

    def __init__(self, scene: PageScene, preferences: PagePreferences, role: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.scene = scene
        self.preferences = preferences
        self._role = role
        self._language = "zh"
        self._stream_scene = False
        self._event_motion = "standard"
        self._split_translations = True
        self._loaded = False
        self._active = False
        self._needs_load = False
        self._failed = False
        self._zoom = 1.0
        self._page: _Page | None = None
        self._view = QWebEngineView(self)
        self._profile = QWebEngineProfile(self)
        self._assets = _Assets(self._profile)
        self._requests = _Requests(self._profile)
        self._profile.installUrlSchemeHandler(_SCHEME.encode(), self._assets)
        self._profile.setUrlRequestInterceptor(self._requests)
        self._profile.downloadRequested.connect(lambda item: item.cancel())
        self._view.setAcceptDrops(False)
        self._view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._view.customContextMenuRequested.connect(
            lambda pos: self.menu_requested.emit(self._view.mapToGlobal(pos))
        )
        self._note = QLabel(self)
        self._note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._note.setWordWrap(True)
        self._note.setStyleSheet("background: #171a23; color: #ffffff; padding: 12px;")
        self._stack = QStackedLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._stack.addWidget(self._note)
        self._stack.addWidget(self._view)
        self._note.setText(tr("page.not_found"))
        self._replay = QTimer(self)
        self._replay.setSingleShot(True)
        self._replay.timeout.connect(self.replay)
        self._send_timer = QTimer(self)
        self._send_timer.setSingleShot(True)
        self._send_timer.timeout.connect(self._flush)
        self._buffer: list[dict] = []
        self._deferred_explanations: dict[str, dict] = {}
        preferences.changed.connect(self._apply_preferences)
        scene.changed.connect(self._queue)
        scene.refreshed.connect(self.replay)
        scene.pin_changed.connect(self._send_pin)

    def set_split_translations(self, enabled: bool) -> None:
        if self._split_translations != enabled:
            self._split_translations = enabled
            self.speech_interrupted.emit()
            self.replay()

    def set_event_motion(self, mode: str) -> None:
        if self._event_motion != mode:
            self._event_motion = mode
            self._send_event_motion()

    def _send_event_motion(self) -> None:
        if self._loaded and self._active and self._page is not None:
            self._page.runJavaScript(
                "window.dispatchEvent(new CustomEvent('milky-event-motion', {detail:"
                + json.dumps(self._event_motion) + "}));"
            )

    def set_zoom(self, factor: float) -> None:
        self._zoom = max(0.25, min(5.0, factor))
        if self._page is not None:
            self._page.setZoomFactor(self._zoom)

    def set_preset(self, preset: PagePreset | None, *, stream_scene: bool = True, language: str = "zh") -> None:
        show_scene = self._role == "obs" and stream_scene
        if (self._assets.preset == preset and self._stream_scene == show_scene
                and self._language == language and not self._failed):
            return
        self._language = language
        self._deferred_explanations.clear()
        self.speech_interrupted.emit()
        self._stream_scene = show_scene
        self._loaded = False
        self._failed = False
        self._buffer.clear()
        self._replay.stop()
        self._send_timer.stop()
        if self._page is not None and (not self._active or preset is None):
            old_page, self._page = self._page, None
            self._view.stop()
            old_page.deleteLater()
        self._assets.preset = preset
        self._stack.setCurrentWidget(self._note)
        self._note.setText(tr("page.loading" if preset else "page.not_found"))
        self._needs_load = preset is not None
        if self._active:
            self._load_pending()

    def _load_pending(self) -> None:
        preset = self._assets.preset
        if not self._needs_load or preset is None:
            return
        self._needs_load = False
        url = QUrl()
        url.setScheme(_SCHEME)
        url.setHost(_origin(preset))
        url.setPath("/" + preset.entry.relative_to(preset.root).as_posix())
        page = _Page(self._profile, url, self._role, self.preferences.get(preset.id), self._view,
                     stream_scene=self._stream_scene, event_motion=self._event_motion, language=self._language,
                     can_explain=self._role == "overlay" and preset.builtin)
        self._page = page
        # Qt deletes the previous page when it is parented to this view.
        self._view.setPage(page)
        page.setZoomFactor(self._zoom)
        page.loadFinished.connect(lambda ok: self._finished(page, ok))
        page.ready_requested.connect(lambda: self._request_replay(page))
        page.preferences_requested.connect(lambda message: self._save_preferences(page, message))
        if self._role == "overlay":
            page.pin_requested.connect(lambda token: self._request_pin(page, token))
            if preset.builtin:
                page.explain_requested.connect(
                    lambda token, action, question: self._request_explanation(page, token, action, question)
                )
            page.clear_requested.connect(lambda: self._request_clear(page))
        page.renderProcessTerminated.connect(lambda *_: self._finished(page, False, crashed=True))
        page.load(url)

    def _save_preferences(self, page: _Page, message: str) -> None:
        preset = self._assets.preset
        if page is self._page and preset and page.entry.host() == _origin(preset):
            self.preferences.replace(preset.id, message)

    def _apply_preferences(self, preset_id: str, value: dict) -> None:
        preset = self._assets.preset
        if (self._loaded and self._page is not None and preset is not None
                and preset_id == preset.id and self._page.entry.host() == _origin(preset)):
            data = json.dumps(json.dumps(value, separators=(",", ":")))
            self._page.runJavaScript(
                "window.dispatchEvent(new CustomEvent('milky-preferences-from-host',"
                "{detail:JSON.parse(" + data + ")}));"
            )

    def _request_replay(self, page: _Page) -> None:
        if page is self._page and self._loaded and not self._replay.isActive():
            self._replay.start(25)

    def _request_pin(self, page: _Page, token: str) -> None:
        if page is self._page and self._loaded and self._active:
            self.scene.set_pin(token)

    def _request_explanation(self, page: _Page, token: str, action: str, question: str) -> None:
        if page is self._page and self._loaded and self._active:
            self.explain_requested.emit(token, action, question)

    def show_explanation(self, state: dict) -> None:
        preset = self._assets.preset
        if self._role != "overlay" or not preset or not preset.builtin or self._page is None:
            return
        if not self._active or not self._loaded:
            self._deferred_explanations[state["token"]] = state
            return
        payload = json.dumps(json.dumps(state, ensure_ascii=True, separators=(",", ":")))
        self._page.runJavaScript(
            "window.dispatchEvent(new CustomEvent('milky-explanation-from-host',"
            "{detail:JSON.parse(" + payload + ")}));"
        )

    def _request_clear(self, page: _Page) -> None:
        preset = self._assets.preset
        if page is self._page and self._loaded and self._active and preset and preset.builtin:
            self.clear_requested.emit()

    def _project_frame(self, frame: dict) -> dict:
        data = frame.get("data")
        if not isinstance(data, dict) or not (data.get("translations") or data.get("translation")):
            return frame
        target = "zh" if self._role == "obs" else "ja"
        subtitle, _ = window_subtitle(data, target if self._split_translations else None)
        return dict(frame, displayTranslation=subtitle)

    def narration_for_chat(self, frame: dict) -> str:
        if self._role != "overlay" or not self._active or not self._loaded:
            return ""
        return japanese_narration(frame["data"], self._split_translations)

    def _send_pin(self) -> None:
        if self._page is None or not self._loaded or not self._active:
            return
        frame = self.scene.pinned_frame()
        value = _browser_value(self._project_frame(frame)) if frame is not None else None
        data = json.dumps(json.dumps(value, ensure_ascii=True, separators=(",", ":")))
        self._page.runJavaScript(
            "window.dispatchEvent(new CustomEvent('milky-pin-from-host',{detail:JSON.parse(" + data + ")}));"
        )

    def _finished(self, page: _Page, ok: bool, *, crashed: bool = False) -> None:
        if page is not self._page or self._assets.preset is None:
            return
        if not ok and self._loaded and not crashed:
            return  # A denied external navigation leaves the current document intact.
        self._loaded = ok
        self._failed = not ok
        self._stack.setCurrentWidget(self._view if ok else self._note)
        if ok:
            self._send_event_motion()
            preset_id = self._assets.preset.id
            self._apply_preferences(preset_id, self.preferences.get(preset_id))
            self.replay()
            if not self._active:
                self._freeze_if_hidden()
        else:
            self.speech_interrupted.emit()
            self._note.setText(tr("page.load_failed"))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._active = True
        self._load_pending()
        if self._page is not None:
            self._page.setLifecycleState(QWebEnginePage.LifecycleState.Active)
            self._send_event_motion()
            preset = self._assets.preset
            if preset is not None:
                self._apply_preferences(preset.id, self.preferences.get(preset.id))
        self.replay()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._active = False
        self.speech_interrupted.emit()
        if self._loaded and self._page is not None:
            self._page.runJavaScript("window.dispatchEvent(new Event('milky-surface-hidden'));")
        self._buffer.clear()
        self._send_timer.stop()
        self._replay.stop()
        super().hideEvent(event)
        QTimer.singleShot(0, self._freeze_if_hidden)

    def _freeze_if_hidden(self) -> None:
        if self._loaded and not self._active and self._page is not None and not self._page.isVisible():
            self._page.setLifecycleState(QWebEnginePage.LifecycleState.Frozen)

    def _queue(self, frames: list[dict]) -> None:
        if self._loaded and self._active:
            self._buffer.extend(frames)
            if len(self._buffer) > 160:
                self.replay()
            elif not self._send_timer.isActive():
                self._send_timer.start(12)

    def _flush(self) -> None:
        frames, self._buffer = self._buffer, []
        if frames:
            self._dispatch(frames, reset=False)

    def replay(self) -> None:
        self._buffer.clear()
        if self._loaded and self._active:
            self._dispatch(self.scene.snapshot(), reset=True)
            self._send_pin()
            if self._deferred_explanations:
                retained = self.scene.retained_chat_tokens()
                for token, state in self._deferred_explanations.items():
                    if token in retained:
                        self.show_explanation(state)
                self._deferred_explanations.clear()

    def _dispatch(self, frames: list[dict], *, reset: bool) -> None:
        if self._page is None:
            return
        script = ""
        if reset:
            detail = json.dumps({"generation": self.scene.generation})
            script = "window.dispatchEvent(new CustomEvent('dmj-reset', {detail:" + detail + "}));"
        payload = json.dumps(_browser_value([self._project_frame(frame) for frame in frames]),
                             ensure_ascii=True, separators=(",", ":"))
        script += ("for (const frame of JSON.parse(" + json.dumps(payload) + ")) {"
                   "window.dispatchEvent(new CustomEvent('dmj-frame', {detail:frame}));}")
        self._page.runJavaScript(script)
