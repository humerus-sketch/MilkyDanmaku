"""验证悬浮窗原生窗口的生命周期：改窗口设置后 hwnd 不能丢。

背景（v1.6.30 现场）：窗口处于隐藏状态时改窗口类设置，`apply_config` 会走
destroy() 重建分支。旧代码只在 `visible` 为真时才 show()，隐藏态下 hwnd 就
一直是 0；此后即便再 show()，Qt 也只会把可见标记打开，原生窗口不会重建，
悬浮窗从此彻底消失（进程还在、托盘还在，但窗口再也出不来）。

用法：python tools/window_lifecycle_check.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.overlay import OverlayWindow  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def make_window(app: QApplication) -> OverlayWindow:
    cfg = AppConfig()
    cfg.window.click_through = False
    win = OverlayWindow(cfg, AvatarLoader())
    win.resize(420, 320)
    win.show()
    app.processEvents()
    return win


def variant(**overrides) -> AppConfig:
    """每次都给一份「完整且一致」的配置，避免只改一个键导致比较失真。"""
    cfg = AppConfig()
    cfg.window.click_through = False
    cfg.window.always_on_top = True
    cfg.window.show_in_taskbar = False
    for key, value in overrides.items():
        setattr(cfg.window, key, value)
    return cfg


def part_visible(win: OverlayWindow, app: QApplication) -> None:
    print("\n=== A 显示状态下重建 ===")
    before = win.internalWinId()
    check("起始有原生窗口", before != 0, str(before))
    win.apply_config(variant(always_on_top=False))
    app.processEvents()
    check("重建后仍有原生窗口", win.internalWinId() != 0, str(win.internalWinId()))
    check("重建后仍可见", win.isVisible())
    win.apply_config(variant(always_on_top=True))
    app.processEvents()
    check("连续重建仍可见", win.isVisible() and win.internalWinId() != 0)


def part_hidden(win: OverlayWindow, app: QApplication) -> None:
    print("\n=== B 隐藏状态下改设置（本次事故的直接原因）===")
    win.hide()
    app.processEvents()
    check("隐藏后 hwnd 仍在", win.internalWinId() != 0, str(win.internalWinId()))

    win.apply_config(variant(always_on_top=False))
    app.processEvents()
    check("隐藏态重建后 hwnd 不丢", win.internalWinId() != 0, str(win.internalWinId()))
    check("隐藏态重建后仍是隐藏的", not win.isVisible())

    win.show()
    app.processEvents()
    check("之后 show() 能把窗口显示出来", win.isVisible())
    check("show() 后 hwnd 正常", win.internalWinId() != 0, str(win.internalWinId()))


def part_matrix(win: OverlayWindow, app: QApplication) -> None:
    print("\n=== C 显示 / 隐藏 × 各窗口选项全组合 ===")
    lost = []
    combos = []
    for taskbar in (False, True):
        for top in (True, False):
            combos.append(dict(show_in_taskbar=taskbar, always_on_top=top))

    for hidden in (False, True):
        if hidden:
            win.hide()
        else:
            win.show()
        app.processEvents()
        for combo in combos:
            win.apply_config(variant(**combo))
            app.processEvents()
            if win.internalWinId() == 0:
                lost.append(("隐藏" if hidden else "显示", combo))
    check(f"{len(combos) * 2} 种组合都没丢窗口", not lost, str(lost[:3]))
    win.show()
    app.processEvents()
    check("组合跑完窗口仍可显示", win.isVisible())


def part_toggle(win: OverlayWindow, app: QApplication) -> None:
    print("\n=== D 穿透往返（F9）不丢窗口 ===")
    for i in range(6):
        win.set_click_through(True)
        app.processEvents()
        win.set_click_through(False)
        app.processEvents()
    check("六次穿透往返后 hwnd 正常", win.internalWinId() != 0, str(win.internalWinId()))
    check("六次穿透往返后仍可见", win.isVisible())


def part_drag_bar_toggle(win: OverlayWindow, app: QApplication) -> None:
    print("\n=== E 拖动条开关不影响窗口存在 ===")
    win.apply_config(variant(drag_bar=False))
    app.processEvents()
    check("关掉拖动条后窗口还在", win.isVisible() and win.internalWinId() != 0)
    check("关掉后没有拖动条区域", win._drag_bar_rect() is None)
    win.apply_config(variant(drag_bar=True))
    app.processEvents()
    check("重新打开后拖动条回来", win._drag_bar_rect() is not None)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    # 和 main.py 一致：窗口全关了也不退出，否则「关闭设置窗」会把程序带走
    app.setQuitOnLastWindowClosed(False)

    win = make_window(app)
    part_visible(win, app)
    part_hidden(win, app)
    part_matrix(win, app)
    part_toggle(win, app)
    part_drag_bar_toggle(win, app)

    win.close()
    print(f"\n结果：通过 {PASS} / 失败 {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
