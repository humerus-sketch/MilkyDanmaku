"""推流窗「隐身」验证：不透明度压到 1% 时，窗口的合成表面还在更新吗？

为什么用 DWM 缩略图来判断
------------------------
OBS 的「窗口采集」（Windows 10/11 图形采集）读的是窗口的 DWM 合成表面，
DWM 缩略图读的也是同一份表面。把推流窗的缩略图显示在一个宿主窗口里，
往屏幕抓宿主窗口，就能看出「表面有没有跟上新弹幕」。

对照三个场景：
  完全可见           表面更新（基准）
  隐身（1% 不透明）   表面仍更新  ← 这就是「隐藏后弹幕不停」的依据
  hide()             表面冻结    ← 对照，证明不是我们代码的问题

用法：python tools/stream_ghost_probe.py
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.models import DanmakuMessage  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.overlay import OverlayWindow  # noqa: E402
from app.ui.stream_window import StreamWindow  # noqa: E402

PASS = 0
FAIL = 0
dwmapi = ctypes.windll.dwmapi


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long), ("top", ctypes.c_long),
        ("right", ctypes.c_long), ("bottom", ctypes.c_long),
    ]


class THUMBNAIL_PROPERTIES(ctypes.Structure):
    _fields_ = [
        ("dwFlags", wintypes.DWORD), ("rcDestination", RECT), ("rcSource", RECT),
        ("opacity", ctypes.c_ubyte), ("fVisible", wintypes.BOOL),
        ("fSourceClientAreaOnly", wintypes.BOOL),
    ]


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def diff_ratio(a: QImage, b: QImage, tol: int = 6) -> float:
    if a.size() != b.size():
        return 1.0
    bad = total = 0
    for y in range(0, a.height(), 2):
        for x in range(0, a.width(), 2):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            total += 1
            if (
                abs(ca.red() - cb.red()) > tol
                or abs(ca.green() - cb.green()) > tol
                or abs(ca.blue() - cb.blue()) > tol
            ):
                bad += 1
    return bad / total if total else 0.0


def spin(sec: float) -> None:
    end = time.monotonic() + sec
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def msg(i: int, text: str) -> DanmakuMessage:
    return DanmakuMessage(
        uid=i, username=f"观众{i}", content=text, translated="",
        translate_state=0, trans_lang="ja",
        medal_name="Milu喵", medal_level=52, medal_color="#FFB62E", guard_level=3,
    )


def main() -> int:
    app = QApplication(sys.argv)  # noqa: F841
    cfg = AppConfig()
    cfg.window.click_through = False
    cfg.window.width, cfg.window.height = 460, 520
    cfg.appearance.font_size = 20
    cfg.appearance.bubble_style = "px_frame"
    cfg.appearance.max_items = 8

    win = OverlayWindow(cfg, AvatarLoader())
    win.setGeometry(80, 80, 460, 520)
    win.show()

    stream = StreamWindow(win.view, cfg)
    stream.setGeometry(620, 80, 460, 520)
    stream.start()
    spin(0.6)

    host = QWidget()
    host.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
    host.setAttribute(Qt.WA_OpaquePaintEvent, True)
    host.setStyleSheet("background:#202020;")
    host.setGeometry(140, 600, 460, 420)
    host.show()
    spin(0.4)

    thumb = wintypes.HANDLE()
    dwmapi.DwmRegisterThumbnail.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.POINTER(wintypes.HANDLE)
    ]
    hr = dwmapi.DwmRegisterThumbnail(
        wintypes.HWND(int(host.winId())),
        wintypes.HWND(int(stream.winId())),
        ctypes.byref(thumb),
    )
    props = THUMBNAIL_PROPERTIES()
    props.dwFlags = 0x1 | 0x8
    props.rcDestination = RECT(0, 0, 460, 420)
    props.fVisible = True
    dwmapi.DwmUpdateThumbnailProperties(thumb, ctypes.byref(props))

    scr = QGuiApplication.primaryScreen()
    gx, gy = host.x(), host.y()

    def shot() -> QImage:
        pm: QPixmap = scr.grabWindow(0, gx, gy, 460, 420)
        return pm.toImage()

    uid = 70

    def measure(label: str) -> float:
        nonlocal uid
        spin(1.0)
        before = shot()
        win.add_message(msg(uid, f"{label} 的新弹幕，第{uid}条，看表面更新没有"))
        uid += 1
        spin(1.5)
        return diff_ratio(before, shot()) * 100

    print("=== 合成表面是否继续更新（OBS 抓的就是这份表面）===")
    check("DWM 缩略图注册成功", hr == 0, f"hr={hr}")

    base = measure("完全可见")
    check("完全可见时表面在更新（基准）", base > 2.0, f"{base:.2f}%")
    print(f"       完全可见：{base:.2f}%")

    stream.set_ghost(True)
    ghost = measure("隐身 1%")
    check("隐身时表面仍在更新（隐藏后弹幕不会停）", ghost > 2.0, f"{ghost:.2f}%")
    print(f"       隐身 1%：{ghost:.2f}%")

    stream.set_ghost(False)
    spin(0.5)
    stream.hide()
    hidden = measure("hide()")
    check("真 hide() 后表面冻结（对照，不是代码问题）", hidden < 0.5, f"{hidden:.2f}%")
    print(f"       hide()：{hidden:.2f}%")

    stream.show()
    stream.set_ghost(False)
    spin(0.4)
    back = measure("恢复可见")
    check("恢复后表面又跟上", back > 2.0, f"{back:.2f}%")
    print(f"       恢复可见：{back:.2f}%")

    stream.stop()
    dwmapi.DwmUnregisterThumbnail(thumb)
    host.close()
    win.hide()

    print(f"\n{PASS} passed, {FAIL} failed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
