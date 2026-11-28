"""真机窗口命中自检：窗口上的每个位置到底能不能接到鼠标。

这是之前所有回归漏掉的一环 —— 逻辑层（mousePressEvent 该不该拖）全绿，
但分层窗口的透明像素会把鼠标漏给桌面，事件压根到不了窗口。

用法：python tools/window_hit_check.py [--no-real]
  --no-real  只做 WindowFromPoint 命中检查，不真的移动鼠标
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEvent, QObject, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.overlay import DRAG_BAR_HEIGHT, OverlayWindow  # noqa: E402

PASS = 0
FAIL = 0

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SetProcessDPIAware()
GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x20
GA_ROOT = 2
LEFTDOWN = 0x0002
LEFTUP = 0x0004


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


class EventSpy(QObject):
    """记录窗口实际收到的鼠标事件，用来区分「事件没到」和「逻辑没处理」。"""

    NAMES = {
        QEvent.MouseButtonPress: "press",
        QEvent.MouseButtonRelease: "release",
        QEvent.MouseMove: "move",
        QEvent.Enter: "enter",
        QEvent.Leave: "leave",
    }

    def __init__(self) -> None:
        super().__init__()
        self.items: list[str] = []

    def clear(self) -> None:
        self.items.clear()

    def eventFilter(self, obj, ev):  # noqa: N802
        name = self.NAMES.get(ev.type())
        if name:
            try:
                pos = ev.position().toPoint()
                self.items.append(f"{name}@{pos.x()},{pos.y()}")
            except Exception:  # noqa: BLE001
                self.items.append(name)
        return False

    def summary(self) -> str:
        if not self.items:
            return "无（事件没到窗口）"
        return f"{len(self.items)} 个: " + ", ".join(self.items[:6])


def pump(ms: int = 120) -> None:
    app = QApplication.instance()
    end = time.time() + ms / 1000.0
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def ex_style(hwnd: int) -> int:
    return int(user32.GetWindowLongPtrW(wintypes.HWND(hwnd), GWL_EXSTYLE))


def is_transparent(hwnd: int) -> bool:
    return bool(ex_style(hwnd) & WS_EX_TRANSPARENT)


def win_rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def hit_root(x: int, y: int) -> int:
    pt = wintypes.POINT(x, y)
    hwnd = user32.WindowFromPoint(pt)
    return user32.GetAncestor(wintypes.HWND(hwnd), GA_ROOT) if hwnd else 0


def sample_points(rect: tuple[int, int, int, int]) -> list[tuple[str, int, int]]:
    x, y, w, h = rect
    return [
        ("顶部拖动条中间", x + w // 2, y + DRAG_BAR_HEIGHT // 2),
        ("拖动条左段", x + w // 4, y + 12),
        ("拖动条右段", x + w * 3 // 4, y + 12),
        ("条下方 40px", x + w // 2, y + 40),
        ("窗口正中", x + w // 2, y + h // 2),
        ("左下角内缩", x + 20, y + h - 20),
        ("右下角内缩", x + w - 20, y + h - 20),
        ("左边缘内缩", x + 4, y + h // 2),
        ("右边缘内缩", x + w - 4, y + h // 2),
    ]


def click_real(x: int, y: int) -> None:
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    try:
        user32.SetCursorPos(x, y)
        pump(90)
        user32.mouse_event(LEFTDOWN, 0, 0, 0, 0)
        pump(60)
        user32.mouse_event(LEFTUP, 0, 0, 0, 0)
        pump(120)
    finally:
        user32.SetCursorPos(saved.x, saved.y)


def drag_real(hwnd: int, sx: int, sy: int, dx: int, dy: int) -> tuple[int, int]:
    """系统级拖动：SetCursorPos + mouse_event，走 Windows 真实输入路径。"""
    before = win_rect(hwnd)
    saved = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(saved))
    try:
        user32.SetCursorPos(sx, sy)
        pump(100)
        user32.mouse_event(LEFTDOWN, 0, 0, 0, 0)
        pump(80)
        for i in range(1, 13):
            user32.SetCursorPos(sx + dx * i // 12, sy + dy * i // 12)
            pump(30)
        pump(50)
        user32.mouse_event(LEFTUP, 0, 0, 0, 0)
        pump(150)
    finally:
        user32.SetCursorPos(saved.x, saved.y)
    after = win_rect(hwnd)
    return after[0] - before[0], after[1] - before[1]


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    real = "--no-real" not in sys.argv
    if "--no-base" in sys.argv:
        # 对照组：关掉不可见铺底，复现「窗口看着在、鼠标却打不到」的老毛病
        import app.ui.overlay as ov

        ov._HIT_BASE_ALPHA = 0
        print("[对照组] 已关闭 alpha 铺底")

    cfg = AppConfig()
    cfg.window.click_through = False
    cfg.window.drag_bar = True
    cfg.window.always_on_top = True
    win = OverlayWindow(cfg, AvatarLoader())
    win.set_status("自检 · 拖动区域")
    win.setGeometry(60, 80, 480, 360)
    win.show()
    pump(400)

    hwnd = int(win.winId())
    rect = win_rect(hwnd)
    print(f"测试窗口 hwnd={hwnd:#x} rect={rect}")
    print(f"exstyle={ex_style(hwnd):#x} transparent={is_transparent(hwnd)}")

    print("\n=== A 编辑态：每个位置都要能命中自己 ===")
    check("不处于穿透态", not is_transparent(hwnd), f"exstyle={ex_style(hwnd):#x}")
    for name, px, py in sample_points(rect):
        got = hit_root(px, py)
        check(f"{name} ({px},{py}) 命中本窗", got == hwnd, f"实际命中 {got:#x}")

    if real:
        print("\n=== B 编辑态：真实鼠标拖动顶部条 ===")
        spy = EventSpy()
        win.installEventFilter(spy)
        cx, cy = rect[0] + rect[2] // 2, rect[1] + DRAG_BAR_HEIGHT // 2
        click_real(cx, cy)  # 先单击激活，排除「第一次点击只用来抢前台」
        pump(200)
        spy.clear()
        moved = drag_real(hwnd, cx, cy, 80, 50)
        print(f"  位移 = {moved}   捕获事件 = {spy.summary()}")
        check("拖得动", moved != (0, 0), f"位移 {moved}，事件 {spy.summary()}")
        win.removeEventFilter(spy)
        pump(120)
        rect = win_rect(hwnd)
        cx, cy = rect[0] + rect[2] // 2, rect[1] + rect[3] // 2
        moved_body = drag_real(hwnd, cx, cy, 40, 30)
        print(f"  弹幕区拖拽位移 = {moved_body}")
        check("弹幕区不拖动（保持纯浏览）", moved_body == (0, 0), f"位移 {moved_body}")

    print("\n=== C 穿透 <-> 编辑 往返 ===")
    for i in range(3):
        win.set_click_through(True)
        pump(250)
        hwnd = int(win.winId())
        check(f"第{i + 1}次进穿透：样式位已设", is_transparent(hwnd))
        ct, cy2 = win_rect(hwnd)[0] + 100, win_rect(hwnd)[1] + 15
        check(f"第{i + 1}次进穿透：点击漏到别处", hit_root(ct, cy2) != hwnd)
        win.set_click_through(False)
        pump(250)
        hwnd = int(win.winId())
        check(f"第{i + 1}次退穿透：样式位已清", not is_transparent(hwnd), f"exstyle={ex_style(hwnd):#x}")
        r = win_rect(hwnd)
        check(f"第{i + 1}次退穿透：顶部条重新收得到鼠标", hit_root(r[0] + r[2] // 2, r[1] + 15) == hwnd)

    print("\n=== D 铺底不影响画面（alpha 只有 2，截图应近似透明）===")
    pm = win.grab()
    img = pm.toImage()
    px = img.pixelColor(img.width() // 2, img.height() // 2)
    check("中心像素 alpha 极低", px.alpha() <= 8, f"alpha={px.alpha()}")

    print("\n=== E 穿透态不该铺底 ===")
    win.set_click_through(True)
    pump(200)
    img2 = win.grab().toImage()
    px2 = img2.pixelColor(img2.width() // 2, img2.height() // 2)
    check("穿透态中心完全透明", px2.alpha() == 0, f"alpha={px2.alpha()}")
    win.set_click_through(False)
    pump(200)

    win.close()
    pump(100)
    print(f"\n结果：通过 {PASS} / 失败 {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
