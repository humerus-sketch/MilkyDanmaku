"""开发工具：验证「最新弹幕淡入卡在半透明偏暗」的修复。

场景：滚动动画不跑（animate=False 或动画已结束）、且不是舰长牌（无特效时钟）——
这正是旧代码里淡入 alpha 卡在 0.25 不动的根因。淡入专用时钟应持续重绘，
把 opacity 从 FADE_IN_MIN_ALPHA 一路推到 1.0，随后自动停表。

用法：QT_QPA_PLATFORM=offscreen python tools/fade_in_check.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtGui import QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.models import DanmakuMessage  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.danmaku_view import DanmakuView, FADE_IN_MIN_ALPHA, FADE_IN_SECONDS  # noqa: E402


def main() -> int:
    app = QApplication(sys.argv)

    cfg = AppConfig()
    # 最坏情况：关掉滚动动画 → 只有淡入时钟能驱动重绘
    cfg.appearance.animate = False
    cfg.appearance.fade_top = False  # 排除顶部淡出干扰，只看淡入
    view = DanmakuView(cfg, AvatarLoader())
    view.resize(400, 300)
    view.show()
    app.processEvents()

    # 拦截 setOpacity，记录每次真正绘制弹幕时用的 alpha
    alphas: list[float] = []
    orig_set_opacity = QPainter.setOpacity

    def spy(self, opacity: float) -> None:
        alphas.append(opacity)
        orig_set_opacity(self, opacity)

    QPainter.setOpacity = spy

    try:
        msg = DanmakuMessage(kind="danmaku", username="测试", content="淡入测试", guard_level=0)
        view.add_message(msg)
        # 跑够淡入时长 + 余量，让时钟把 alpha 推满并自停
        target_ms = int(FADE_IN_SECONDS * 1000) + 400
        view._drain_timer.start()  # ensure draining starts even if visibility quirks
        app.processEvents()
        import time
        deadline = time.monotonic() + target_ms / 1000.0
        while time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
    finally:
        QPainter.setOpacity = orig_set_opacity

    timer_running = view._fade_timer.isActive()
    peak = max(alphas) if alphas else 0.0
    early = min(alphas) if alphas else 0.0

    print(f"记录到 alpha 次数: {len(alphas)}")
    print(f"最暗 alpha: {early:.3f} (初始应≈{FADE_IN_MIN_ALPHA})")
    print(f"最亮 alpha: {peak:.3f} (应达到 1.0)")
    print(f"淡入时钟仍在运行: {timer_running} (应为 False)")

    ok = (
        len(alphas) >= 3
        and early <= FADE_IN_MIN_ALPHA + 0.05
        and peak >= 0.99
        and not timer_running
    )
    print("结果:", "PASS" if ok else "FAIL")
    view.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
