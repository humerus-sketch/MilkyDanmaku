"""Check that the Windows client's actual Settings preview produces speech in the frozen process."""

import argparse
import asyncio
from pathlib import Path
import re
import subprocess

from packaged_windows import PackagedWindows


def drop_restore_privilege() -> None:
    """The GitHub runner has restore privileges that typical client accounts lack."""
    import ctypes
    from ctypes import wintypes

    class Luid(ctypes.Structure):
        _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]

    class TokenPrivilege(ctypes.Structure):
        _fields_ = [("count", wintypes.DWORD), ("luid", Luid), ("attributes", wintypes.DWORD)]

    # Remove only SeRestorePrivilege from this disposable test process' token.
    # Its child GUI inherits the result; this does not change machine/account policy.
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(wintypes.HANDLE(-1), 0x20 | 0x08, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        privilege = TokenPrivilege(count=1, attributes=4)  # SE_PRIVILEGE_REMOVED
        if not advapi.LookupPrivilegeValueW(None, "SeRestorePrivilege", ctypes.byref(privilege.luid)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not advapi.AdjustTokenPrivileges(token, False, ctypes.byref(privilege), 0, None, None):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        ctypes.windll.kernel32.CloseHandle(token)
    if b"SeRestorePrivilege" in subprocess.check_output(["whoami.exe", "/priv"]):
        raise RuntimeError("The preview driver still has SeRestorePrivilege")


async def check_preview(executable: Path) -> None:
    drop_restore_privilege()
    async with PackagedWindows(executable, "gemini", debug=True) as windows:
        # The isolated configuration has no token, so the application opens Settings
        # via its normal first-run path. The runner does not need an audio endpoint.
        await asyncio.to_thread(
            subprocess.run,
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
             str(Path(__file__).with_name("invoke_settings_voice_preview.ps1")),
             "-ClientPid", str(windows.process.pid)],
            check=True, timeout=85,
        )
        async with asyncio.timeout(40):
            while windows.process.poll() is None:
                log = windows.log.read_text(encoding="utf-8") if windows.log.exists() else ""
                match = re.search(r"Japanese speech PCM: rate=(\d+) frames=(\d+) peak=(\d+)", log)
                error = re.search(r"Japanese speech failed: (.+)", log)
                no_device = bool(error and error.group(1).strip() == "stage=output detail=NoDefaultDevice")
                if error and not no_device:
                    raise RuntimeError(f"Settings preview failed: {error.group(1)}")
                if match and (no_device or "Japanese speech preview playback completed" in log):
                    rate, frames, peak = map(int, match.groups())
                    if not (8_000 <= rate <= 96_000 and 0.5 <= frames / rate <= 20 and 128 < peak <= 32768):
                        raise RuntimeError(f"Invalid settings preview PCM: {match.group()}")
                    output = "no default audio device" if no_device else "Qt playback completed"
                    print(f"Packaged Settings preview: {frames / rate:.2f}s of non-silent PCM, "
                          f"rate={rate} Hz, peak={peak}, {output}", flush=True)
                    return
                await asyncio.sleep(0.2)
        raise RuntimeError(f"Packaged client exited during voice preview: {windows.process.returncode}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    asyncio.run(check_preview(parser.parse_args().executable))
