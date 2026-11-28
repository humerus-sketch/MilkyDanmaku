"""验证大航海专属气泡色：按 guard_level 取色，普通弹幕不受影响，且可在设置里改。

用法：QT_QPA_PLATFORM=offscreen python tools/guard_bubble_check.py
同时生成 docs/images/guard_bubble_preview.png 供目视确认。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.models import DanmakuMessage  # noqa: E402
from app.ui.renderer import (  # noqa: E402
    BUBBLE_STYLE_SWOOSH,
    _draw_bubble,
    _guard_bubble_color,
)

_passed = 0
_failed = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global _passed, _failed
    if cond:
        _passed += 1
        print(f"  PASS  {name}")
    else:
        _failed += 1
        print(f"  FAIL  {name}  {detail}")


def main() -> int:
    app = QApplication(sys.argv)
    cfg = AppConfig()
    ap = cfg.appearance
    # 后面这段拦的是 fillPath：像素款用 fillRect 叠色，拦不到。
    # 这里要验的是「大航海渐变 / 普通纯色」这条分支，与款式无关，固定用软体款
    ap.bubble_style = BUBBLE_STYLE_SWOOSH

    print("\n=== A 配置默认值 ===")
    check("舰长默认色", ap.bubble_color_captain == "#3A6FCF", ap.bubble_color_captain)
    check("提督默认色", ap.bubble_color_admiral == "#7548C8", ap.bubble_color_admiral)
    check("总督默认色", ap.bubble_color_governor == "#B0741E", ap.bubble_color_governor)

    print("\n=== B 按等级取色 ===")
    cases = [
        ("舰长(3)", 3, ap.bubble_color_captain),
        ("提督(2)", 2, ap.bubble_color_admiral),
        ("总督(1)", 1, ap.bubble_color_governor),
        ("普通(0)", 0, ap.bubble_color),
        ("未知(9)", 9, ap.bubble_color),
    ]
    for label, level, expect in cases:
        msg = DanmakuMessage(kind="danmaku", username="测试", content="测试", guard_level=level)
        got = _guard_bubble_color(ap, msg)
        check(f"{label} → {expect}", got == expect, f"实际 {got}")

    print("\n=== C 改配置后即时生效（可调）===")
    ap.bubble_color_captain = "#123456"
    msg = DanmakuMessage(kind="danmaku", guard_level=3)
    check("舰长色改成 #123456 后生效", _guard_bubble_color(ap, msg) == "#123456")
    ap.bubble_color_captain = "#3A6FCF"  # 复原

    print("\n=== D 实际绘制：三档渐变 / 普通纯色（拦截 fillPath）===")
    from PySide6.QtGui import QGradient

    img = QImage(400, 120, QImage.Format_ARGB32)
    img.fill(QColor("#1B1D22"))
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing)
    captured: list = []
    orig_fill = QPainter.fillPath

    def spy(self, path, brush):  # noqa: ANN001
        captured.append(brush)
        orig_fill(self, path, brush)

    QPainter.fillPath = spy
    try:
        for level in (3, 2, 1, 0):
            msg = DanmakuMessage(kind="danmaku", guard_level=level)
            _draw_bubble(painter, QRectF(10, 10, 90, 30), ap, msg)
    finally:
        QPainter.fillPath = orig_fill
        painter.end()

    ap_alpha = int(255 * max(0, min(100, ap.bubble_opacity)) / 100)
    check("绘制次数=4", len(captured) == 4, f"实际 {len(captured)}")

    # 前三档应为渐变（QGradient），普通纯色（QColor）
    for i, label in enumerate(("舰长", "提督", "总督")):
        if i < len(captured):
            check(f"{label}用渐变填充", isinstance(captured[i], QGradient), type(captured[i]).__name__)
    check("普通气泡仍是纯色", isinstance(captured[3], QColor), type(captured[3]).__name__)

    def luminance(c: QColor) -> float:
        return (c.red() * 299 + c.green() * 587 + c.blue() * 114) / 1000.0

    expect_rgb = [QColor("#3A6FCF"), QColor("#7548C8"), QColor("#B0741E")]
    for i, (label, exp) in enumerate(zip(("舰长", "提督", "总督"), expect_rgb)):
        if i >= len(captured) or not isinstance(captured[i], QGradient):
            continue
        stops = captured[i].stops()  # list[(pos, QColor)]
        check(f"{label}渐变有3个色阶", len(stops) == 3, f"实际 {len(stops)}")
        if len(stops) == 3:
            top, mid, bottom = stops[0][1], stops[1][1], stops[2][1]
            # 顶部最亮、底部最暗、中部为本色
            check(
                f"{label}渐变明度 顶>中>底",
                luminance(top) > luminance(mid) > luminance(bottom),
                f"{luminance(top):.0f}/{luminance(mid):.0f}/{luminance(bottom):.0f}",
            )
            check(
                f"{label}中部色=专属色",
                mid.red() == exp.red() and mid.green() == exp.green() and mid.blue() == exp.blue(),
                f"实际 #{mid.name()} 期望 #{exp.name()}",
            )
            check(
                f"{label}渐变各阶保留不透明度",
                all(abs(s[1].alpha() - ap_alpha) <= 1 for s in stops),
                f"alpha {[s[1].alpha() for s in stops]} 期望 {ap_alpha}",
            )
    if len(captured) > 3 and isinstance(captured[3], QColor):
        got = captured[3]
        exp = QColor(ap.bubble_color)
        ok = got.red() == exp.red() and got.green() == exp.green() and got.blue() == exp.blue()
        check("普通气泡仍为本色", ok, f"实际 #{got.name()}")

    print("\n=== E 生成预览图 ===")
    out = ROOT / "docs" / "images" / "guard_bubble_preview.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    W, H = 520, 300
    canvas = QImage(W, H, QImage.Format_ARGB32)
    canvas.fill(QColor("#1B1D22"))
    p = QPainter(canvas)
    p.setRenderHint(QPainter.Antialiasing)
    rows = [
        ("舰长", 3),
        ("提督", 2),
        ("总督", 1),
        ("普通观众", 0),
    ]
    from PySide6.QtGui import QFont, QFontMetricsF

    label_font = QFont("Microsoft YaHei", 13)
    p.setFont(label_font)
    for i, (label, level) in enumerate(rows):
        y = 20 + i * 70
        p.setPen(QColor("#C9CDD6"))
        p.drawText(16, y + 30, label)
        msg = DanmakuMessage(kind="danmaku", guard_level=level)
        _draw_bubble(p, QRectF(110, y, 200, 42), ap, msg)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(110, y, 200, 42), 0x0084, "欢迎来到直播间！")
    p.end()
    canvas.save(str(out))
    check("预览图已保存", out.exists() and out.stat().st_size > 0)
    print(f"  预览图：{out}")

    print(f"\n结果：通过 {_passed} / 失败 {_failed}")
    return 1 if _failed else 0


if __name__ == "__main__":
    sys.exit(main())
