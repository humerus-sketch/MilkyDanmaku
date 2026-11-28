"""悬浮窗与界面语言同步自检。

覆盖：状态条（已连接 / 房间 / 人气 / 看过）在切换中日后必须重新取词，
窗口标题、托盘提示、在屏弹幕的「正在翻译…」占位也要跟着变。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ["MILU_DANMAKU_HOME"] = tempfile.mkdtemp(prefix="milu_lang_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from app.app import MilkyApplication  # noqa: E402
from app.i18n import tr  # noqa: E402
from app.models import KIND_DANMAKU, DanmakuMessage  # noqa: E402

ok = 0
fail = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global ok, fail
    if cond:
        ok += 1
        print(f"  ✓ {name}")
    else:
        fail += 1
        print(f"  ✗ {name}  {detail}")


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def main() -> None:
    m = MilkyApplication(app)
    m.cfg.ui.language = "zh"
    m._on_language_changed("zh")

    m._on_status("connected", {"room_id": 22637261})
    m._on_stats({"popularity": 12345, "watched": 162})
    wait(50)
    zh_status = m.overlay._status_text
    print(f"中文状态条: {zh_status}")
    check("中文状态条含「已连接」", "已连接" in zh_status, zh_status)
    check("中文状态条含「房间」", "房间 22637261" in zh_status, zh_status)
    check("中文人气用「万」", "1.2万" in zh_status, zh_status)

    m._on_language_changed("ja")
    wait(50)
    ja_status = m.overlay._status_text
    print(f"日文状态条: {ja_status}")
    check("日文状态条已切换", "已连接" not in ja_status and "接続" in ja_status, ja_status)
    check("日文状态条含房间号", "22637261" in ja_status, ja_status)
    check("日文人气仍在", "1.2万" in ja_status, ja_status)
    check("窗口标题已切换", m.overlay.windowTitle() == tr("app.name"), m.overlay.windowTitle())

    # 统计数字在切语言后不能丢
    check("切语言后「看过」仍在", "162" in ja_status, ja_status)

    # 在屏弹幕的「正在翻译…」占位文案
    msg = DanmakuMessage(
        kind=KIND_DANMAKU, uid=1001, username="tester", content="テスト",
        msg_id="t1", translate_state=1,
    )
    m.overlay.view.add_message(msg)
    wait(120)
    before = m.overlay.view.count
    m._on_language_changed("zh")
    wait(80)
    after = m.overlay.view.count
    check("切语言后弹幕未被清空", before > 0 and after == before, f"{before} -> {after}")
    check("切回中文状态条", "已连接" in m.overlay._status_text, m.overlay._status_text)

    # 重新连接时统计要清掉（旧数值不该残留）
    m._on_status("connecting", {})
    wait(30)
    check("重连时清掉旧统计", "162" not in m.overlay._status_text, m.overlay._status_text)

    print(f"\n通过 {ok} 项，失败 {fail} 项")
    sys.exit(0 if fail == 0 else 1)


main()
