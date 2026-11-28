"""验证「外部流优先、断了切本地、恢复后切回」这套切源逻辑。

用法：python tools/feed_fallback_check.py

只测状态机本身，不建真窗口、不连真服务器：把 MilkyApplication 的几个方法
挂到一个带 QTimer 的替身上，模拟 status_changed 的几种取值。
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QObject, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.app import MilkyApplication  # noqa: E402
from app.config import AppConfig  # noqa: E402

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


class Harness(QObject):
    """只保留切源相关的行为，其余一律 mock。"""

    feed_takes_over = MilkyApplication.feed_takes_over
    connect_room = MilkyApplication.connect_room
    _connect_room_now = MilkyApplication._connect_room_now
    _on_feed_status = MilkyApplication._on_feed_status
    _schedule_fallback = MilkyApplication._schedule_fallback
    _fallback_to_local = MilkyApplication._fallback_to_local
    stop_feed = MilkyApplication.stop_feed
    # 切回本地采集时会预热本地模型；自检里不真的去起 llama-server
    prewarm_local_model = lambda self: None

    def __init__(self, cfg: AppConfig) -> None:
        super().__init__()
        self.cfg = cfg
        self.overlay = MagicMock()
        self.service = MagicMock()
        self.service.running = False
        self.feed = MagicMock()
        self._feed_connected = False
        self._status: list[str] = []
        self._feed_fallback_timer = QTimer(self)
        self._feed_fallback_timer.setSingleShot(True)
        self._feed_fallback_timer.timeout.connect(self._fallback_to_local)

    def _set_status(self, key: str, *_a, **_kw) -> None:
        self._status.append(key)

    def _hint_no_room(self) -> None:
        self._status.append("hint_no_room")


def build(enabled=True, exclusive=True, auto_fallback=True, seconds=8) -> Harness:
    cfg = AppConfig()
    cfg.connection.room_id = 12732630
    cfg.feed.enabled = enabled
    cfg.feed.exclusive = exclusive
    cfg.feed.auto_fallback = auto_fallback
    cfg.feed.fallback_seconds = seconds
    cfg.feed.url = "ws://127.0.0.1:9/events"
    cfg.feed.token = "x"
    return Harness(cfg)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)

    print("\n=== A 外部流连上时不连本地 ===")
    h = build()
    h._on_feed_status("connected", {})
    check("标记为已连接", h._feed_connected)
    check("没有去连本地", not h.service.start.called)
    check("兜底定时器没在跑", not h._feed_fallback_timer.isActive())

    print("\n=== B 断开后先等一会儿，不立刻换源 ===")
    h._on_feed_status("disconnected", {})
    check("标记为未连接", not h._feed_connected)
    check("启动了兜底计时", h._feed_fallback_timer.isActive())
    check("还没连本地（等抖动恢复）", not h.service.start.called)
    check(
        "等待时长按配置",
        h._feed_fallback_timer.interval() == 8000,
        str(h._feed_fallback_timer.interval()),
    )

    print("\n=== C 超时后切本地采集 ===")
    h._feed_fallback_timer.stop()
    h._fallback_to_local()
    check("连上了本地房间", h.service.start.called)
    check("给了「已切本地」提示", h.overlay.show_toast.called)

    print("\n=== D 外部流恢复后让位 ===")
    h.service.running = True
    h._on_feed_status("connected", {})
    check("重新标记为已连接", h._feed_connected)
    check("停掉了本地采集", h.service.stop.called)
    check("兜底定时器已停", not h._feed_fallback_timer.isActive())

    print("\n=== E 关掉自动兜底就不切 ===")
    h2 = build(auto_fallback=False)
    h2._on_feed_status("error", {"message": "401"})
    check("没有启动兜底计时", not h2._feed_fallback_timer.isActive())
    h2._fallback_to_local()
    check("兜底方法也不会连本地", not h2.service.start.called)

    print("\n=== F 没开优先外部流时不触发兜底 ===")
    h3 = build(exclusive=False)
    h3._on_feed_status("disconnected", {})
    check("不启动兜底计时", not h3._feed_fallback_timer.isActive())

    print("\n=== G 没有房间号时兜底不乱连 ===")
    h4 = build()
    h4.cfg.connection.room_id = 0
    h4._fallback_to_local()
    check("不调 service.start", not h4.service.start.called)
    check("明确提示「没填房间号切不了」", h4.overlay.show_toast.called)

    print("\n=== H 重复断开不会叠加计时器 ===")
    h5 = build()
    h5._on_feed_status("disconnected", {})
    interval = h5._feed_fallback_timer.interval()
    h5._on_feed_status("disconnected", {})
    check("计时器仍只有一个", h5._feed_fallback_timer.isActive() and h5._feed_fallback_timer.interval() == interval)

    print(f"\n结果：通过 {PASS} / 失败 {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
