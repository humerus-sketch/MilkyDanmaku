"""Provide Open JTalk with a writable working directory and explicit resource paths."""

from contextlib import contextmanager
import ctypes
from functools import lru_cache
import os
from pathlib import Path
from shutil import copyfile
from tempfile import gettempdir, TemporaryDirectory


def _native_path(path: Path, *, ascii_only: bool = False) -> Path | None:
    # The native library uses the current Windows code page and MAX_PATH.
    # Its config file parser additionally requires valid UTF-8, so use ASCII entries there.
    def usable(value: str) -> bool:
        try:
            encoding = "ascii" if ascii_only else "mbcs"
            encoded = value.encode(encoding, "strict")
            return len(encoded) <= 190 and encoded.decode(encoding, "strict") == value
        except UnicodeError:
            return False

    if usable(str(path)):
        return path
    short = ctypes.create_unicode_buffer(32768)
    shorten = ctypes.windll.kernel32.GetShortPathNameW
    shorten.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
    shorten.restype = ctypes.c_uint
    length = shorten(str(path), short, len(short))
    if 0 < length < len(short) and usable(short.value):
        return Path(short.value)
    return None


@lru_cache(maxsize=1)
def _portable_data(voice: Path, temp_base: Path) -> TemporaryDirectory:
    # Only used when the installation has no suitable ASCII name. All phrases in
    # this process can read the same dictionary; each still has a separate WAV.
    cache = TemporaryDirectory(prefix="dmj-data-", dir=temp_base, ignore_cleanup_errors=True)
    try:
        for group in ("dic_utf_8", "voice"):
            for original in (voice / group).rglob("*"):
                if original.is_file():
                    target = Path(cache.name) / original.relative_to(voice)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    try:
                        os.link(original, target)
                    except OSError:  # A different volume or a filesystem without hard links.
                        copyfile(original, target)
    except OSError:
        cache.cleanup()
        raise
    return cache


@contextmanager
def synthesis_workspace(voice: Path):
    for base in (Path(gettempdir()), Path(os.environ["SystemRoot"]) / "Temp"):
        compatible = _native_path(base)
        if compatible is not None:
            try:
                folder = TemporaryDirectory(prefix="dmj-", dir=compatible, ignore_cleanup_errors=True)
                break
            except OSError:
                continue
    else:
        raise OSError("No writable temporary path usable by Open JTalk")

    with folder:
        working = Path(folder.name)
        source = _native_path(voice, ascii_only=True)
        if source is None:
            cache = _portable_data(voice, working.parent)
            source = Path("..") / Path(cache.name).name
        # jsay loads config.ini from its cwd before scanning relative to its DLL.
        # Forward slashes avoid the native INI parser's backslash escape syntax.
        # The executable stays in the installation, alongside its runtime DLLs.
        config = (
            "[open_jtalk_config]\n"
            f'dic_dir = "{(source / "dic_utf_8").as_posix()}"\n'
            f'voice_dir = "{(source / "voice").as_posix()}"\n'
        )
        (working / "config.ini").write_text(config, encoding="ascii")
        yield working, voice / "bin" / "jsay.exe"
