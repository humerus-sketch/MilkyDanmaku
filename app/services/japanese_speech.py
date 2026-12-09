"""Synthesize the streamer's Japanese subtitles locally with the bundled Open JTalk voice."""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Hashable
from contextlib import ExitStack
from io import BytesIO
import os
from pathlib import Path
import re
import sys
from time import monotonic
import wave

import PySide6
from PySide6.QtCore import QBuffer, QIODevice, QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal

from app.config import resource_dir
from app.services.voice_workspace import synthesis_workspace
from app.utils.logger import get_logger


log = get_logger("speech")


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


def _error_code(error: BaseException) -> str:
    code = getattr(error, "winerror", None)
    if code is not None:
        return f"WinError {code}"
    code = getattr(error, "errno", None)
    return f"errno {code}" if code is not None else type(error).__name__


class _VoiceClip(QObject):
    """Run one cancellable synthesis process, then play its WAV on the default device."""

    finished = Signal()
    failed = Signal(str, str)

    def __init__(self, parent: QObject, *, preview: bool) -> None:
        super().__init__(parent)
        self._preview = preview
        self._closed = False
        self._workspace = ExitStack()
        self._wav_path: Path | None = None
        self._process = QProcess(self)
        self._process.finished.connect(self._synthesized)
        self._process.errorOccurred.connect(self._process_error)
        self._player = None
        self._audio = None
        self._buffer = QBuffer(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._timed_out)

    def start(self, text: str) -> None:
        voice = _voice_root()
        required = ("bin/jsay.exe", "bin/jtalk.dll", "dic_utf_8/sys.dic", "voice/mei/mei_normal.htsvoice")
        for resource in required:
            if not (voice / resource).is_file():
                self._fail("voice", Path(resource).name)
                return
        try:
            working, executable = self._workspace.enter_context(synthesis_workspace(voice))
            # The upstream file reader accepts UTF-8 with a BOM. Using a file also
            # works in a frozen windowed app, without console or pipe semantics.
            (working / "speech.txt").write_bytes((text + "\n").encode("utf-8-sig"))
        except OSError as error:
            self._fail("workspace", _error_code(error))
            return

        env = QProcessEnvironment.systemEnvironment()
        root = resource_dir()
        qt_dir = Path(PySide6.__file__).resolve().parent
        env.insert("PATH", os.pathsep.join((str(root), str(qt_dir), env.value("PATH"))))
        self._process.setProcessEnvironment(env)
        self._wav_path = working / "speech.wav"
        self._process.setWorkingDirectory(str(working))
        self._process.setProgram(str(executable))
        self._process.setArguments(["-v", "mei_normal", "-f", "speech.txt", "-o", "speech.wav"])
        self._timer.start(30_000)
        self._process.start()

    def _process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._fail("launch", error.name)
        elif error != QProcess.ProcessError.Crashed:
            self._fail("engine", error.name)
        # After a crash QProcess emits finished with the native exit code.

    def _timed_out(self) -> None:
        if self._player is None:
            self._fail("timeout", "30 s")
        else:
            self._fail("output", "playback timeout")

    def _synthesized(self, code: int, status: QProcess.ExitStatus) -> None:
        if self._closed:
            return
        self._timer.stop()
        if code or status != QProcess.ExitStatus.NormalExit:
            detail = f"{status.name} 0x{code & 0xffffffff:08X}"
            stderr = bytes(self._process.readAllStandardError())
            if b"OpenJTalk Initialization" in stderr:
                detail += " OpenJTalk init"
            self._fail("engine", detail)
            return
        try:
            wav = self._wav_path.read_bytes()
            with wave.open(BytesIO(wav), "rb") as reader:
                rate, count = reader.getframerate(), reader.getnframes()
                if (reader.getcomptype() != "NONE" or reader.getsampwidth() != 2
                        or reader.getnchannels() != 1 or not 8000 <= rate <= 96000 or not count):
                    self._fail("wav", "PCM format")
                    return
                if self._preview:
                    pcm = reader.readframes(count)
                    if len(pcm) != count * 2:
                        self._fail("wav", "truncated PCM")
                        return
                    samples = memoryview(pcm).cast("h")
                    peak = max(abs(min(samples)), max(samples))
                    if peak <= 128:
                        self._fail("wav", "silent PCM")
                        return
                    log.debug("Japanese speech PCM: rate=%d frames=%d peak=%d", rate, count, peak)
        except (OSError, EOFError, wave.Error) as error:
            self._fail("wav", _error_code(error))
            return
        self._play(wav)

    def _play(self, wav: bytes) -> None:
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer

            device = QMediaDevices.defaultAudioOutput()
            if device.isNull():
                self._fail("output", "NoDefaultDevice")
                return
            self._player = QMediaPlayer(self)
            self._audio = QAudioOutput(device, self)
        except (OSError, ImportError) as error:
            self._fail("output", _error_code(error))
            return
        self._audio.setVolume(1.0)
        self._player.setAudioOutput(self._audio)
        self._player.mediaStatusChanged.connect(self._media_status)
        self._player.errorOccurred.connect(lambda error, *_: self._fail("output", error.name))
        self._player.positionChanged.connect(self._playing)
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
            if self._preview:
                log.debug("Japanese speech preview playback completed")
            self.finished.emit()
        elif status == self._player.MediaStatus.InvalidMedia:
            self._fail("output", "InvalidMedia")

    def _fail(self, reason: str, detail: str) -> None:
        if not self._closed:
            self.failed.emit(reason, detail)

    def close(self) -> None:
        self._closed = True
        self._timer.stop()
        if self._player is not None:
            self._player.stop()
        if self._process.state() != QProcess.ProcessState.NotRunning:
            self._process.kill()
            self._process.waitForFinished(1000)
        self._workspace.close()
        self.deleteLater()


class JapaneseSpeech(QObject):
    unavailable = Signal(str, str)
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
            clip = self._clip = _VoiceClip(self, preview=self._current is self._PREVIEW)
        except (ImportError, OSError) as error:
            self._handle_failure("output", _error_code(error))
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

    def _report_failure(self, reason: str, detail: str) -> None:
        if self.sender() == self._clip:
            self._handle_failure(reason, detail)

    def _handle_failure(self, reason: str, detail: str) -> None:
        log.warning("Japanese speech failed: stage=%s detail=%s", reason, detail)
        notify = reason != self._last_error
        self._last_error = reason
        self._retry_after = monotonic() + 5.0
        self.clear()
        if notify:
            self.unavailable.emit(reason, detail)
