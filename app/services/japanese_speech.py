"""Synthesize the streamer's Japanese subtitles locally with the bundled Open JTalk voice."""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Hashable
from contextlib import ExitStack
import os
from pathlib import Path
import re
import sys
from time import monotonic

import PySide6
from PySide6.QtCore import QBuffer, QIODevice, QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal

from app.config import resource_dir
from app.services.voice_workspace import synthesis_workspace


def _voice_root() -> Path:
    root = resource_dir()
    return root / ("assets" if getattr(sys, "frozen", False) else "build") / "japanese_voice"


def _phrases(text: str) -> list[str]:
    # jsay reads up to 259 bytes per line. Stay within that boundary even for
    # four-byte Unicode, preferring a natural pause in a long subtitle.
    clean = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    if not any(c.isalnum() for c in clean):
        return []
    return re.findall(r".{1,60}(?:[。、！？!?，, ]|$)|.{1,60}", clean)


class _VoiceClip(QObject):
    """Run one cancellable synthesis process, then play its WAV on the default device."""

    finished = Signal()
    failed = Signal(str)

    def __init__(self, parent: QObject) -> None:
        from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer

        super().__init__(parent)
        self._device = QMediaDevices.defaultAudioOutput()
        self._closed = False
        self._workspace = ExitStack()
        self._wav_path: Path | None = None
        self._process = QProcess(self)
        self._process.finished.connect(self._synthesized)
        self._process.errorOccurred.connect(lambda _: self._fail("engine"))
        self._player = QMediaPlayer(self)
        self._audio = QAudioOutput(self._device, self)
        self._audio.setVolume(1.0)
        self._player.setAudioOutput(self._audio)
        self._buffer = QBuffer(self)
        self._player.mediaStatusChanged.connect(self._media_status)
        self._player.errorOccurred.connect(lambda *_: self._fail("output"))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(lambda: self._fail("output" if self._buffer.isOpen() else "engine"))
        self._player.positionChanged.connect(self._playing)

    def start(self, text: str) -> None:
        voice = _voice_root()
        executable = voice / "bin" / "jsay.exe"
        if not all(path.is_file() for path in (
            executable, voice / "bin/jtalk.dll", voice / "dic_utf_8/sys.dic",
            voice / "voice/mei/mei_normal.htsvoice",
        )):
            self._fail("voice")
            return
        if self._device.isNull():
            self._fail("output")
            return
        try:
            working, executable = self._workspace.enter_context(synthesis_workspace(voice))
        except OSError:
            self._fail("engine")
            return

        # Only trusted, fixed arguments enter the native command line. The child
        # finds the voice and dictionary in its private working folder. A relative WAV name
        # also works with non-ASCII Windows account names.
        env = QProcessEnvironment.systemEnvironment()
        root = resource_dir()
        qt_dir = Path(PySide6.__file__).resolve().parent
        env.insert("PATH", os.pathsep.join((str(root), str(qt_dir), env.value("PATH"))))
        self._process.setProcessEnvironment(env)
        self._wav_path = working / "speech.wav"
        self._process.setWorkingDirectory(str(working))
        self._process.setProgram(str(executable))
        self._process.setArguments(["-v", "mei_normal", "-o", "speech.wav"])
        self._process.started.connect(lambda: self._send(text))
        self._timer.start(20_000)
        self._process.start()

    def _send(self, text: str) -> None:
        if not self._closed:
            self._process.write((text + "\n").encode("utf-8-sig"))
            self._process.closeWriteChannel()

    def _synthesized(self, code: int, status: QProcess.ExitStatus) -> None:
        if self._closed:
            return
        if code or status != QProcess.ExitStatus.NormalExit:
            self._fail("engine")
            return
        try:
            wav = self._wav_path.read_bytes() if self._wav_path is not None else b""
        except OSError:
            wav = b""
        if len(wav) <= 44 or wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
            self._fail("engine")
            return
        self._buffer.setData(wav)
        self._buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self._timer.start(15_000)
        self._player.setSourceDevice(self._buffer, QUrl("speech.wav"))
        if not self._closed:
            self._player.play()

    def _playing(self, _position: int) -> None:
        if not self._closed:
            self._timer.start(15_000)

    def _media_status(self, status) -> None:
        if not self._closed and status == self._player.MediaStatus.EndOfMedia:
            self.finished.emit()
        elif status == self._player.MediaStatus.InvalidMedia:
            self._fail("output")

    def _fail(self, reason: str) -> None:
        if not self._closed:
            self.failed.emit(reason)

    def close(self) -> None:
        self._closed = True
        self._timer.stop()
        self._player.stop()
        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
            self._process.waitForFinished(1000)
        self._workspace.close()
        self.deleteLater()


class JapaneseSpeech(QObject):
    unavailable = Signal(str)
    _MAX_PENDING = 8
    _MAX_WAIT = 15.0
    _PREVIEW = object()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._enabled = False
        self._last_error: str | None = None
        self._retry_after = 0.0
        self._current: Hashable | None = None
        self._clip: _VoiceClip | None = None
        self._phrases: deque[str] = deque()
        self._pending: OrderedDict[Hashable, tuple[float, str]] = OrderedDict()
        self._dispatch = QTimer(self)
        self._dispatch.setSingleShot(True)
        self._dispatch.timeout.connect(self._speak_next)

    def set_enabled(self, enabled: bool) -> None:
        if enabled != self._enabled:
            self._enabled = enabled
            self._last_error = None
            self._retry_after = 0.0
            if not enabled:
                self.clear()

    def preview(self) -> None:
        self._stop_current()
        self._last_error = None
        self._retry_after = 0.0
        self._current = self._PREVIEW
        self._phrases.append("こんにちは。日本語の読み上げを確認しています。")
        self._dispatch.start(0)

    def enqueue(self, key: Hashable, text: str) -> None:
        if not self._enabled or monotonic() < self._retry_after:
            return
        if key is None or self._current == key or key in self._pending:
            return
        if not text.strip():
            return
        self._pending[key] = (monotonic() + self._MAX_WAIT, text)
        if len(self._pending) > self._MAX_PENDING:
            self._pending.popitem(last=False)
        if self._current is None:
            self._dispatch.start(0)

    def cancel(self, key: Hashable) -> None:
        self._pending.pop(key, None)
        if key is not None and key == self._current:
            self._stop_current()
            if self._pending:
                self._dispatch.start(0)

    def interrupt_live(self) -> None:
        if self._current is self._PREVIEW:
            self._pending.clear()
        else:
            self.clear()

    def clear(self) -> None:
        self._dispatch.stop()
        self._pending.clear()
        self._stop_current()

    def _stop_current(self) -> None:
        self._current = None
        self._phrases.clear()
        if self._clip is not None:
            clip, self._clip = self._clip, None
            clip.close()

    def _speak_next(self) -> None:
        if self._clip is not None:
            return
        while self._enabled and not self._phrases and self._pending:
            key, (expires, text) = self._pending.popitem(last=False)
            if expires > monotonic():
                self._phrases.extend(_phrases(text))
                self._current = key
        if not self._phrases:
            self._current = None
            return
        try:
            clip = self._clip = _VoiceClip(self)
        except (ImportError, OSError):
            self._handle_failure("output")
            return
        clip.failed.connect(self._report_failure)
        clip.finished.connect(self._finished)
        clip.start(self._phrases.popleft())

    def _finished(self) -> None:
        if self.sender() != self._clip or self._clip is None:
            return
        self._last_error = None
        clip, self._clip = self._clip, None
        clip.close()
        if not self._phrases:
            self._current = None
        self._dispatch.start(0)

    def _report_failure(self, reason: str) -> None:
        if self.sender() == self._clip:
            self._handle_failure(reason)

    def _handle_failure(self, reason: str) -> None:
        notify = reason != self._last_error
        self._last_error = reason
        self._retry_after = monotonic() + 5.0
        self.clear()
        if notify:
            self.unavailable.emit(reason)
