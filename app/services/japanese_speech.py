"""Play the streamer's Japanese subtitles with an installed Windows voice."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Hashable
from html import escape
from time import monotonic

from PySide6.QtCore import QLocale, QObject, QTimer, Signal


class JapaneseSpeech(QObject):
    """Own one native voice and a bounded FIFO for the entire client."""

    unavailable = Signal(str)
    _MAX_PENDING = 8
    _MAX_WAIT = 15.0  # seconds since the live subtitle reached the streamer

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._enabled = False
        self._failed = False
        self._engine = None
        self._current: Hashable | None = None
        self._pending: OrderedDict[Hashable, tuple[float, str]] = OrderedDict()
        self._dispatch = QTimer(self)
        self._dispatch.setSingleShot(True)
        self._dispatch.timeout.connect(self._speak_next)
        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.timeout.connect(self._playback_failed)

    def set_enabled(self, enabled: bool) -> None:
        if enabled == self._enabled:
            return
        self._enabled = enabled
        self._failed = False
        if enabled:
            self._open_engine()
        else:
            self.clear()
            self._release_engine()

    def _open_engine(self) -> None:
        # Keep installations without the optional Qt component usable with speech off.
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
        except ImportError:
            self._report_failure("engine")
            return

        installed = QTextToSpeech.availableEngines()
        reason = "engine"
        for name in ("winrt", "sapi"):
            if name not in installed:
                continue
            engine = QTextToSpeech(name, self)
            if engine.state() == QTextToSpeech.State.Ready:
                reason = "voice"
                japanese = QLocale.Language.Japanese
                for locale in engine.availableLocales():
                    if locale.language() != japanese:
                        continue
                    engine.setLocale(locale)
                    voice = next((v for v in engine.availableVoices() if v.language() == japanese), None)
                    if voice is None:
                        continue
                    engine.setVoice(voice)
                    if engine.voice().language() == japanese and engine.voice().name():
                        self._engine = engine
                        engine.stateChanged.connect(self._state_changed)
                        return
            elif engine.errorReason() == QTextToSpeech.ErrorReason.Configuration:
                reason = "voice"
            engine.deleteLater()
        self._report_failure(reason)

    def enqueue(self, key: Hashable, text: str) -> None:
        if not self._enabled or self._failed or key is None or self._current == key or key in self._pending:
            return
        text = text.strip()
        if not text:
            return
        self._pending[key] = (monotonic() + self._MAX_WAIT, text)
        if len(self._pending) > self._MAX_PENDING:
            self._pending.popitem(last=False)
        if self._current is None and not self._dispatch.isActive():
            self._dispatch.start(0)

    def cancel(self, key: Hashable) -> None:
        self._pending.pop(key, None)
        if key is not None and key == self._current:
            # A Windows backend can still be synthesizing while its public state is Ready.
            # Replace the engine so late notifications cannot terminate the next utterance.
            self._release_engine()
            if self._pending:
                self._dispatch.start(0)

    def clear(self) -> None:
        self._dispatch.stop()
        self._pending.clear()
        if self._current is not None:
            self._release_engine()

    def _release_engine(self) -> None:
        engine, self._engine = self._engine, None
        self._watchdog.stop()
        speaking = self._current is not None
        self._current = None
        if engine is not None:
            engine.stateChanged.disconnect(self._state_changed)
            if speaking:
                engine.stop(engine.BoundaryHint.Immediate)
            engine.deleteLater()

    def _speak_next(self) -> None:
        if not self._enabled or self._failed or self._current is not None:
            return
        while self._pending:
            key, (expires, text) = self._pending.popitem(last=False)
            if expires <= monotonic():
                continue
            if self._engine is None:
                self._open_engine()
            engine = self._engine
            if engine is None:
                return
            self._current = key
            self._watchdog.start(10_000)  # the system must start playback or report an error
            # Qt's SAPI plugin wraps input in SAPI XML; keep the subtitle literal.
            engine.say(escape(text, quote=False) if engine.engine() == "sapi" else text)
            return

    def _state_changed(self, state) -> None:
        engine = self._engine
        if engine is None or self.sender() != engine:
            return
        if state == engine.State.Error:
            self._playback_failed()
        elif self._current is not None:
            if state == engine.State.Speaking:
                self._watchdog.stop()
            elif state == engine.State.Ready:
                self._watchdog.stop()
                self._current = None
                if self._pending:
                    self._dispatch.start(0)

    def _playback_failed(self) -> None:
        self._report_failure("engine")

    def _report_failure(self, reason: str) -> None:
        self._failed = True
        self._dispatch.stop()
        self._pending.clear()
        self._release_engine()
        self.unavailable.emit(reason)
