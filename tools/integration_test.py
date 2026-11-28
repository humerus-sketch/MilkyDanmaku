"""开发工具：端到端联调（真实连接直播间 + 截图）。

用法：
    python tools/integration_test.py [房间号] [秒数]
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 这个脚本会真的起一个 MilkyApplication，配置的自动保存会写盘。
# 不隔离就会把用户的真实设置（房间号、窗口位置、气泡款式）冲成一堆默认值，
# 所以必须在 import app.* 之前把配置根目录指到临时位置。
os.environ.setdefault("MILU_DANMAKU_HOME", str(ROOT / "_tmp" / "integration_home"))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.app import MilkyApplication  # noqa: E402
from app.config import AppConfig  # noqa: E402
from tools.preview_shot import make_backdrop  # noqa: E402


def main() -> int:
    room = int(sys.argv[1]) if len(sys.argv) > 1 else 22637261
    seconds = int(sys.argv[2]) if len(sys.argv) > 2 else 14

    app = QApplication(sys.argv)
    controller = MilkyApplication(app)
    controller.cfg = AppConfig()
    controller.cfg.connection.room_id = room
    controller.cfg.window.click_through = False
    controller.overlay.apply_config(controller.cfg, initial=True)
    controller.start()

    received = {"count": 0}
    controller.service.message_received.connect(lambda _m: received.__setitem__("count", received["count"] + 1))

    def finish() -> None:
        print("收到的弹幕数:", received["count"], "| 界面条目:", controller.overlay.view.count)
        print("状态:", controller.overlay._status_text)
        geo = controller.overlay.geometry()
        backdrop = make_backdrop(geo.width(), geo.height())
        painter = QPainter(backdrop)
        controller.overlay.render(painter, controller.overlay.rect().topLeft())
        painter.end()
        out = ROOT / "live_overlay_debug.png"
        backdrop.save(str(out))
        print("saved", out)
        controller.quit()

    QTimer.singleShot(seconds * 1000, finish)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
