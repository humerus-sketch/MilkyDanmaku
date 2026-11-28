"""真机拖动探针：用系统级鼠标事件去拖运行中的悬浮窗，看窗口到底动没动。

不依赖 Qt 内部调用，走 SetCursorPos + mouse_event 的真实路径，
所以能区分「逻辑写错」和「事件根本没到窗口」。

用法：python tools/drag_real_probe.py [窗口标题片段] [--y 15]
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SetProcessDPIAware()

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_MOVE = 0x0001


def find_window(needle: str) -> int:
    """按标题模糊找可见窗口（Qt 会给标题追加应用名，所以不能精确匹配）。"""
    hits: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if needle in buf.value:
            hits.append((hwnd, buf.value))
        return True

    user32.EnumWindows(_cb, 0)
    if not hits:
        return 0
    print("  候选窗口：")
    for hwnd, title in hits:
        print(f"    {hwnd:#x}  {title!r}")
    # 优先主窗（标题就是应用名），别默认挑到「推流窗口」——两个窗口尺寸常常一样
    for hwnd, title in hits:
        if title.strip() == "Milky弹幕姬":
            return hwnd
    return hits[0][0]


def rect_of(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def cursor() -> tuple[int, int]:
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def glide(x: int, y: int, steps: int = 8) -> None:
    sx, sy = cursor()
    for i in range(1, steps + 1):
        user32.SetCursorPos(int(sx + (x - sx) * i / steps), int(sy + (y - sy) * i / steps))
        time.sleep(0.012)


def probe(hwnd: int, offset_y: int, dx: int = 80, dy: int = 60) -> bool:
    x, y, w, h = rect_of(hwnd)
    print(f"  窗口 rect = ({x}, {y}, {w}x{h})")
    start_x, start_y = x + w // 2, y + offset_y
    print(f"  按下点 = ({start_x}, {start_y})  偏移 y={offset_y}")
    saved = cursor()
    try:
        glide(start_x, start_y)
        time.sleep(0.08)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.06)
        for i in range(1, 11):
            user32.SetCursorPos(start_x + dx * i // 10, start_y + dy * i // 10)
            time.sleep(0.02)
        time.sleep(0.06)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.12)
    finally:
        user32.SetCursorPos(*saved)
    nx, ny, nw, nh = rect_of(hwnd)
    moved = (nx - x, ny - y)
    print(f"  拖后 rect = ({nx}, {ny}, {nw}x{nh})   位移 = {moved}")
    return moved != (0, 0)


def main() -> int:
    needle = "Milky"
    offset_y = 15
    args = sys.argv[1:]
    if args and not args[0].startswith("--"):
        needle = args.pop(0)
    if "--y" in args:
        offset_y = int(args[args.index("--y") + 1])

    hwnd = find_window(needle)
    if not hwnd:
        print(f"没找到标题含 {needle!r} 的可见窗口")
        return 2

    print(f"\n[1] 拖动 y={offset_y}（应命中顶部拖动条）")
    ok_bar = probe(hwnd, offset_y)
    print(f"  → {'动了' if ok_bar else '纹丝不动'}")

    print(f"\n[2] 拖动 y=200（弹幕区，设计上不拖动）")
    ok_body = probe(hwnd, 200)
    print(f"  → {'动了' if ok_body else '纹丝不动'}")

    # 复位
    if ok_bar:
        x, y, w, h = rect_of(hwnd)
        glide(x + w // 2, y + offset_y)
        time.sleep(0.05)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.05)
        for i in range(1, 11):
            user32.SetCursorPos(x + w // 2 - 80 * i // 10, y + offset_y - 60 * i // 10)
            time.sleep(0.02)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.1)
        print(f"\n复位后 rect = {rect_of(hwnd)}")

    print("\n结论：", "拖动条可用" if ok_bar else "拖动条没生效 —— 事件没到窗口或被拦截")
    return 0 if ok_bar else 1


if __name__ == "__main__":
    raise SystemExit(main())
