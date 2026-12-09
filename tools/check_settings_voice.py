"""Check that the Windows client's actual Settings preview produces speech in the frozen process."""

import argparse
import asyncio
from pathlib import Path
import re
import subprocess
import sys

from packaged_windows import PackagedWindows


def check_message_narration() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from PySide6.QtCore import QCoreApplication
    from app.config import BehaviorConfig
    from app.feeds.dmj_feed import japanese_narration
    from app.ui.page_scene import PageScene

    assert japanese_narration({"language": "ja", "text": "初見"}, True) == "初見"
    assert japanese_narration({"text": "大好き"}, True) == "大好き"
    for text in ("生日快樂", "hello・", "主播好可爱の", "🎉"):
        assert japanese_narration({"text": text}, True) == ""
    assert japanese_narration({"language": "ja", "text": "[笑顔]1️⃣", "emote": True}, True) == ""
    image_chat = {"language": "und", "text": "こんにちは［にこにこ］", "emojiImgUrl": "https://i0.hdslb.com/a.png"}
    assert japanese_narration(image_chat, True) == "こんにちは"
    both = {"language": "en", "status": "translated", "text": "Hello", "translation": "你好",
            "translationLanguage": "zh", "translations": {"zh": "你好", "ja": "こんにちは"}}
    assert japanese_narration(both, True) == "こんにちは"
    assert japanese_narration(both, False) == ""
    assert japanese_narration(dict(both, language="ja", text="こんにちは"), True) == "こんにちは"
    assert japanese_narration({"language": "zh", "text": "早", "translation": "おはよう"}, True) == "おはよう"

    application = QCoreApplication.instance() or QCoreApplication([])
    scene = PageScene(application)
    delivered, removed = [], []
    scene.live_chat.connect(lambda key, frame: delivered.append((key, frame["data"]["text"])))
    scene.live_chat_removed.connect(removed.append)
    scene.set_behavior(BehaviorConfig(block_keywords="非表示"))

    def send(kind, data, **extra):
        scene.accept({"version": 1, "instanceId": "voice", "type": kind, "data": data, **extra})

    send("ready", {})
    send("chat", {"sequence": 1, "text": "初見"})
    send("chat-mirror", {"sequence": 1, "text": "初見"})
    send("chat-mirror", {"sequence": 2, "text": "こんばんは"})
    send("chat", {"sequence": 3, "text": "履歴"}, history=True)
    send("chat", {"sequence": 3, "text": "履歴"})
    send("chat", {"sequence": 4, "text": "非表示"})
    send("chat", {"sequence": 5, "text": "再表示"}, replay=True)
    send("gift", {"giftName": "りんご"})
    send("sc", {"scId": "42", "text": "ありがとう"})
    send("sc", {"scId": "42", "text": "ありがとう"})
    send("sc-delete", {"scIds": ["42"]})
    token = next(row["pinToken"] for row in scene.snapshot() if row.get("data", {}).get("sequence") == 1)
    scene.set_pin(token)
    assert delivered == [(("voice", "sequence", "1"), "初見"), (("voice", "sequence", "2"), "こんばんは"),
                         (("voice", "sc", "42"), "ありがとう")]
    assert removed == [("voice", "sc", "42")]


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
    arguments = ("--debug", "--preview-japanese")
    async with PackagedWindows(executable, "gemini", arguments=arguments) as windows:
        async with asyncio.timeout(120):
            while windows.process.poll() is None:
                log = windows.log.read_text(encoding="utf-8") if windows.log.exists() else ""
                match = re.search(r"Japanese speech PCM: rate=(\d+) frames=(\d+) peak=(\d+)", log)
                error = re.search(r"Japanese speech failed: (.+)", log)
                no_device = bool(error and error.group(1).strip() == "stage=output detail=NoDefaultDevice")
                if error and not no_device:
                    raise RuntimeError(f"Settings preview failed: {error.group(1)}")
                if match and (no_device or "Japanese speech preview playback completed" in log):
                    rate, frames, peak = map(int, match.groups())
                    if not (rate == 24_000 and 0.5 <= frames / rate <= 20 and 128 < peak <= 32768):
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
    executable = parser.parse_args().executable
    check_message_narration()
    asyncio.run(check_preview(executable))
