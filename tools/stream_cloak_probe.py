"""推流窗「系统隐藏(cloak)」验证：屏幕上彻底看不见，同时表面仍在刷新。

解决的问题
----------
隐藏推流窗时不能真的 hide()：窗口一旦不可见，Windows 就不再更新它的合成表面，
OBS 的窗口采集会停在最后一帧。
上一版用「整窗不透明度 1%」绕过，但浅色背景上能看出一个淡方块。
这里验证 DWM 的 cloak（DWMWA_CLOAK）能不能两全：

  1) 屏幕上完全不呈现（白底上采样，像素值必须仍是纯白）
  2) 窗口 DC 仍持续刷新（OBS 的 BitBlt 采集读的就是它）
  3) PrintWindow 这条路径也拿得到新画面
  4) 取消 cloak 能立刻恢复正常显示

用法：python tools/stream_cloak_probe.py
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
from PySide6.QtGui import QColor, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.overlay import OverlayWindow  # noqa: E402
from app.ui.stream_window import StreamWindow  # noqa: E402

PASS = 0
FAIL = 0

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
dwmapi = ctypes.windll.dwmapi

for fn in ("GetWindowDC", "GetDC"):
    getattr(user32, fn).argtypes = [wintypes.HWND]
    getattr(user32, fn).restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, ctypes.c_uint]
user32.PrintWindow.restype = wintypes.BOOL
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]
gdi32.BitBlt.argtypes = [
    wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
]
gdi32.GetPixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.GetPixel.restype = wintypes.DWORD
dwmapi.DwmGetWindowAttribute.argtypes = [
    ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint
]

DWMWA_CLOAKED = 14
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
W, H = 420, 460
SX, SY = 640, 140  # 放在主窗右侧，别和主窗/白底叠在一起


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ok   {name}" + (f"   [{detail}]" if detail else ""))
    else:
        FAIL += 1
        print(f"  FAIL {name}" + (f"   [{detail}]" if detail else ""))


def spin(sec: float) -> None:
    end = time.time() + sec
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)


class White(QWidget):
    """纯白底：模拟浅色桌面 / 白文档，最容易被「隐约可见」暴露出来。"""

    def __init__(self) -> None:
        super().__init__()
        # 必须置顶：屏幕被全屏窗口占着时，普通窗口会被压在下面看不到
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setGeometry(SX - 40, SY - 40, W + 80, H + 80)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(255, 255, 255))
        p.end()


def cloaked_state(hwnd: int) -> int:
    v = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(hwnd), DWMWA_CLOAKED, ctypes.byref(v), 4)
    return int(v.value)


def is_layered(hwnd: int) -> bool:
    return bool(int(user32.GetWindowLongPtrW(wintypes.HWND(hwnd), GWL_EXSTYLE)) & WS_EX_LAYERED)


PTS = [(x, y) for x in range(20, W - 20, 28) for y in range(20, H - 20, 30)]


def screen_pixels() -> list[int]:
    """从屏幕 DC 抓窗口区域的亮度 —— 和 OBS「显示器采集」同一条 BitBlt 路径。"""
    hdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
    old = gdi32.SelectObject(mdc, bmp)
    gdi32.BitBlt(mdc, 0, 0, W, H, hdc, SX, SY, 0x00CC0020)
    vals = []
    for x, y in PTS:
        v = int(gdi32.GetPixel(mdc, x, y))
        vals.append(((v & 0xFF) + ((v >> 8) & 0xFF) + ((v >> 16) & 0xFF)) // 3)
    gdi32.SelectObject(mdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(None, hdc)
    return vals


def window_pixels(hwnd: int, via_print: bool = False) -> list[int]:
    """从窗口 DC 抓内容 —— OBS「窗口采集」读的就是这份。"""
    hdc = user32.GetWindowDC(wintypes.HWND(hwnd))
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
    old = gdi32.SelectObject(mdc, bmp)
    if via_print:
        ok = int(user32.PrintWindow(wintypes.HWND(hwnd), mdc, 2))
        if not ok:
            gdi32.SelectObject(mdc, old)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mdc)
            user32.ReleaseDC(wintypes.HWND(hwnd), hdc)
            return []
    else:
        gdi32.BitBlt(mdc, 0, 0, W, H, hdc, 0, 0, 0x00CC0020)
    vals = []
    for x, y in PTS:
        v = int(gdi32.GetPixel(mdc, x, y))
        vals.append(((v & 0xFF) + ((v >> 8) & 0xFF) + ((v >> 16) & 0xFF)) // 3 // 8)
    gdi32.SelectObject(mdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(wintypes.HWND(hwnd), hdc)
    return vals


def watch_window(
    hwnd: int, rounds: int = 6, gap: float = 0.3, via_print: bool = False, tick=None
) -> int:
    """连续采样窗口内容，返回出现了几种不同画面（1 = 冻住）。"""
    seen: set[tuple[int, ...]] = set()
    for _ in range(rounds):
        if tick is not None:
            tick()
        got = window_pixels(hwnd, via_print)
        if got:
            seen.add(tuple(got))
        spin(gap)
    return len(seen)


def main() -> int:
    app = QApplication(sys.argv)  # noqa: F841
    cfg = AppConfig()
    cfg.window.click_through = False
    cfg.appearance.stream_window = True
    cfg.appearance.stream_bg = "#000000"
    cfg.appearance.bubble_style = "px_frame"
    cfg.appearance.max_items = 6

    main_win = OverlayWindow(cfg, AvatarLoader())
    main_win.setGeometry(60, 60, W, H)
    main_win.show()

    white = White()
    white.show()
    white.raise_()
    spin(0.6)

    stream = StreamWindow(main_win.view, cfg)
    stream.setGeometry(SX, SY, W, H)
    stream.start()
    stream.raise_()
    spin(0.8)

    hwnd = int(stream.winId())
    from app.models import DanmakuMessage

    uid = 500

    def feed() -> None:
        nonlocal uid
        uid += 1
        main_win.view.add_message(
            DanmakuMessage(uid=uid, username="测试", content=f"第 {uid} 条，用来推动重绘")
        )

    def measure_screen(label: str) -> tuple[int, int]:
        """返回 (最暗, 偏离纯白的点数)。先把它抬到最上层，避免被白底压住。"""
        stream.raise_()
        for _ in range(3):
            feed()
            spin(0.35)
        vals = screen_pixels()
        return min(vals), sum(1 for v in vals if v < 254)

    print("=== A 白底上的可见度（越小越看不见）===")
    baseline = measure_screen("正常")
    print(f"       正常显示：最暗 {baseline[0]}, 偏离纯白 {baseline[1]}/{len(PTS)}")
    check("白底上能明显看到推流窗（对照）", baseline[0] < 30, f"最暗 {baseline[0]}")

    stream.set_ghost(True)
    spin(0.5)
    ghost = measure_screen("近透明")
    print(f"       近透明 1%：最暗 {ghost[0]}, 偏离纯白 {ghost[1]}/{len(PTS)}")
    check("近透明确实用得很少（不透明度 1%）", 0 < stream.windowOpacity() <= 0.05, str(stream.windowOpacity()))
    check("近透明比正常显示淡得多", ghost[0] > baseline[0] + 100, f"{ghost[0]} vs {baseline[0]}")

    stream.set_ghost(False)
    stream.set_cloak(True)
    spin(0.6)
    check("cloak 之后系统确认已摘掉呈现", cloaked_state(hwnd) != 0, str(cloaked_state(hwnd)))
    check("cloak 之后不是分层窗口（BitBlt 才抓得到）", not is_layered(hwnd))
    check("窗口仍是「可见窗口」（否则采集会停）", bool(user32.IsWindowVisible(wintypes.HWND(hwnd))))

    hidden = measure_screen("cloak")
    print(f"       cloak：最暗 {hidden[0]}, 偏离纯白 {hidden[1]}/{len(PTS)}")
    check("cloak 时白底上一点痕迹都没有", hidden[1] == 0, f"{hidden[1]}/{len(PTS)}")
    check("cloak 时像素回到纯白", hidden[0] == 255, f"最暗 {hidden[0]}")

    print("=== B cloak 期间窗口内容还在刷新 ===")
    via_dc = watch_window(hwnd, via_print=False, tick=feed)
    check("BitBlt 路径拿得到持续更新的画面", via_dc > 1, f"{via_dc} 种画面")
    via_pw = watch_window(hwnd, via_print=True, tick=feed)
    check("PrintWindow 路径也拿得到新画面", via_pw > 1, f"{via_pw} 种画面")

    print("=== C 可逆 ===")
    stream.set_cloak(False)
    spin(0.6)
    check("取消 cloak 后系统状态归零", cloaked_state(hwnd) == 0, str(cloaked_state(hwnd)))
    back = measure_screen("恢复")
    print(f"       恢复后：最暗 {back[0]}, 偏离纯白 {back[1]}/{len(PTS)}")
    check("恢复后白底上又能看到推流窗", back[0] < 30, f"最暗 {back[0]}")

    print(f"\n{PASS} passed, {FAIL} failed")
    stream.stop()
    main_win.hide()
    white.close()
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
