"""Give the legacy Windows speech engine short, code-page-safe resource paths."""

from contextlib import ExitStack, contextmanager
import ctypes
import os
from pathlib import Path
from tempfile import gettempdir, TemporaryDirectory


def _native_path(path: Path) -> Path | None:
    # The engine uses GetModuleFileNameA, FindFirstFileA and MAX_PATH buffers.
    # Leave space for the temporary folder and the longest relative asset name.
    def usable(value: str) -> bool:
        try:
            encoded = value.encode("mbcs", "strict")
            return len(encoded) <= 190 and encoded.decode("mbcs", "strict") == value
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


@contextmanager
def synthesis_workspace(voice: Path):
    import _winapi

    # A unique folder also keeps simultaneous app instances and auditions independent.
    with ExitStack() as stack:
        for base in (Path(gettempdir()), Path(os.environ["SystemRoot"]) / "Temp"):
            compatible = _native_path(base)
            if compatible is None:
                continue
            try:
                folder = stack.enter_context(TemporaryDirectory(prefix="dmj-", dir=compatible, ignore_cleanup_errors=True))
            except OSError:
                continue
            break
        else:
            raise OSError("No writable temporary path usable by Open JTalk")

        working = Path(folder)
        source = _native_path(voice)
        if source is None:
            # A junction accepts a Unicode target without requiring symlink privileges.
            # The native code sees only the ASCII leaf names inside the private folder.
            for name in ("bin", "dic_utf_8", "voice"):
                link = working / name
                _winapi.CreateJunction(str(voice / name), str(link))
                stack.callback(link.rmdir)
            source = working
        yield working, source / "bin" / "jsay.exe"
