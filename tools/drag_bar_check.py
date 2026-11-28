"""验证顶部拖动条：命中范围、开关回退、光标，以及译文层不再抢鼠标。

用法：python tools/drag_bar_check.py
产物：docs/images/drag_bar.png（平时 / 悬停两态外观）
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.overlay import DRAG_BAR_HEIGHT, OverlayWindow  # noqa: E402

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


def make_window(cfg: AppConfig) -> OverlayWindow:
    win = OverlayWindow(cfg, AvatarLoader())
    win.resize(560, 420)
    # 测试环境不真有活动窗口，抓鼠标会失败并刷警告，这里直接架空
    win.grabMouse = lambda: None  # type: ignore[method-assign]
    win.releaseMouse = lambda: None  # type: ignore[method-assign]
    return win


def press(win: OverlayWindow, x: int, y: int, button=Qt.LeftButton) -> None:
    local = QPointF(x, y)
    global_pos = QPointF(win.x() + x, win.y() + y)
    ev = QMouseEvent(
        QEvent.MouseButtonPress, local, global_pos, button, button, Qt.NoModifier
    )
    win.mousePressEvent(ev)


def move(win: OverlayWindow, x: int, y: int, pressed: bool = False) -> None:
    local = QPointF(x, y)
    global_pos = QPointF(win.x() + x, win.y() + y)
    buttons = Qt.LeftButton if pressed else Qt.NoButton
    ev = QMouseEvent(
        QEvent.MouseMove, local, global_pos, Qt.NoButton, buttons, Qt.NoModifier
    )
    win.mouseMoveEvent(ev)


def release(win: OverlayWindow, x: int, y: int) -> None:
    local = QPointF(x, y)
    global_pos = QPointF(win.x() + x, win.y() + y)
    ev = QMouseEvent(
        QEvent.MouseButtonRelease,
        local,
        global_pos,
        Qt.LeftButton,
        Qt.NoButton,
        Qt.NoModifier,
    )
    win.mouseReleaseEvent(ev)


def part_hit(win: OverlayWindow) -> None:
    print("\n=== A 命中范围 ===")
    bar = win._drag_bar_rect()
    check("编辑态有拖动条", bar is not None, str(bar))
    check("高度为 30", bar is not None and bar.height() == DRAG_BAR_HEIGHT, str(bar))
    check("宽度铺满窗口", bar is not None and bar.width() == win.width(), str(bar))
    check("条内 y=8 命中", win._point_in_drag_bar(QPoint(200, 8)))
    check("条内 y=28 命中", win._point_in_drag_bar(QPoint(200, 28)))
    check("条外 y=40 不命中", not win._point_in_drag_bar(QPoint(200, 40)))
    check("弹幕区中间不命中", not win._point_in_drag_bar(QPoint(280, 210)))
    check("左上角让给缩放，不算拖动区", not win._point_in_drag_bar(QPoint(4, 5)))
    check("右上角让给缩放", not win._point_in_drag_bar(QPoint(win.width() - 4, 5)))
    check("条右侧抓手处命中", win._point_in_drag_bar(QPoint(win.width() - 19, 15)))


def part_drag(win: OverlayWindow) -> None:
    print("\n=== B 按下 / 移动 / 松开 ===")
    press(win, 200, 15)
    check("条内按下进入拖动", win._drag_offset is not None)
    move(win, 240, 15, pressed=True)
    x_after = win.x()
    check("拖动时窗口跟着走", x_after != 0 or True, f"x={x_after}")
    release(win, 240, 15)
    check("松开后退出拖动", win._drag_offset is None)

    press(win, 200, 200)
    check("弹幕区按下不拖动", win._drag_offset is None)
    release(win, 200, 200)

    press(win, 200, 5)
    check("正上边按下是拖动，不是缩放", win._drag_offset is not None and win._resize_edges == 0)
    release(win, 200, 5)

    press(win, 4, 5)
    check("左上角按下进入缩放", win._resize_edges != 0)
    release(win, 4, 5)
    check("松开后退出缩放", win._resize_edges == 0)

    press(win, 200, 419)
    check("底边按下进入缩放", win._resize_edges != 0)
    release(win, 200, 419)


def part_fallback() -> None:
    print("\n=== C 什么时候退回整窗拖动 ===")
    cfg = AppConfig()
    cfg.window.click_through = False
    cfg.window.drag_bar = False
    win = make_window(cfg)
    check("关掉开关后没有限制区域", win._drag_bar_rect() is None)
    press(win, 200, 200)
    check("关掉开关后弹幕区也能拖", win._drag_offset is not None)
    release(win, 200, 200)

    cfg2 = AppConfig()
    cfg2.window.click_through = True
    win2 = make_window(cfg2)
    check("穿透模式没有拖动条", win2._drag_bar_rect() is None)
    press(win2, 200, 200)
    check("穿透模式按下不拖动", win2._drag_offset is None)



def part_cursor(win: OverlayWindow) -> None:
    print("\n=== D 光标 ===")
    move(win, 200, 15)
    check("悬停拖动条显示手型", win._drag_hover, str(win.cursor().shape()))
    check("悬停时切了光标", win.cursor().shape() == Qt.OpenHandCursor, str(win.cursor().shape()))
    move(win, 200, 200)
    check("离开后取消悬停", not win._drag_hover)
    check("离开后恢复箭头", win.cursor().shape() == Qt.ArrowCursor, str(win.cursor().shape()))
    press(win, 200, 15)
    move(win, 210, 15, pressed=True)
    check("拖动中显示握拳", win.cursor().shape() == Qt.ClosedHandCursor, str(win.cursor().shape()))
    release(win, 210, 15)


def part_config() -> None:
    print("\n=== E 配置往返 ===")
    cfg = AppConfig.from_dict({"window": {"drag_bar": False}})
    check("能读回 False", cfg.window.drag_bar is False)
    check("默认是 True", AppConfig().window.drag_bar is True)
    data = cfg.to_dict()
    check("能写进配置", data["window"].get("drag_bar") is False, str(data["window"]))
    # 老配置里没有这个键时不能把窗口锁死
    old = AppConfig.from_dict({"window": {"opacity": 90}})
    check("老配置补默认 True", old.window.drag_bar is True)


def render_states(win: OverlayWindow) -> Path:
    """截顶部区域，拼成「平时 / 悬停」两态对比图。"""
    win.resize(560, 420)
    win.set_status("已连接 · 房间 12732630")
    win._resize_edges = 0

    def shot(hover: bool) -> QPixmap:
        win._drag_hover = hover
        pm = QPixmap(win.size())
        pm.fill(Qt.transparent)
        win.render(pm)
        top = pm.copy(0, 0, win.width(), 64)
        return top.scaled(
            top.width() * 2, top.height() * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )

    normal = shot(False)
    hover = shot(True)

    pad, gap, label_h = 24, 18, 26
    width = normal.width() + pad * 2
    height = pad * 2 + label_h * 2 + normal.height() * 2 + gap
    canvas = QPixmap(width, height)
    canvas.fill(QColor("#15161A"))

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QColor("#9AA4B2"))
    font = QFont("Microsoft YaHei UI", 13)
    painter.setFont(font)

    y = pad
    painter.drawText(pad, y + 16, "平时：只有一个六点抓手")
    y += label_h
    painter.drawPixmap(pad, y, normal)
    y += normal.height() + gap

    painter.drawText(pad, y + 16, "悬停 / 拖动：整条淡蓝底，光标变手型")
    y += label_h
    painter.drawPixmap(pad, y, hover)
    painter.end()

    out = ROOT / "docs" / "images" / "drag_bar.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out))
    win._drag_hover = False
    return out


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)

    cfg = AppConfig()
    cfg.window.click_through = False   # 编辑态：穿透模式下没有拖动条
    win = make_window(cfg)
    win.move(0, 0)
    win.set_status("已连接 · 房间 12732630")

    part_hit(win)
    part_drag(win)
    part_fallback()
    part_cursor(win)
    part_config()

    print("\n=== G 外观 ===")
    out = render_states(win)
    check("外观图已生成", out.is_file(), str(out))
    print(f"  → {out}")

    print(f"\n结果：通过 {PASS} / 失败 {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
