"""Milky弹幕姬 - 程序入口。

用法：
    python main.py                 # 正常启动
    python main.py --debug         # 输出调试日志
    python main.py --lang ja       # 强制日语界面
    python main.py --preview-japanese  # 打开设置并试听日语播报
"""

from __future__ import annotations

import argparse
import sys
import traceback

from PySide6.QtWidgets import QApplication

from app import APP_NAME, APP_TITLE, __version__
from app.app import MilkyApplication
from app.config import user_data_dir
from app.i18n import get_language
from app.ui.icon import app_icon
from app.ui.page_surface import register_preset_scheme
from app.ui.style import install
from app.utils.logger import setup_logging


def _install_excepthook(logger) -> None:
    def handler(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        logger.error("未捕获异常:\n%s", "".join(traceback.format_exception(exc_type, exc_value, exc_tb)))

    sys.excepthook = handler


def main() -> int:
    parser = argparse.ArgumentParser(description=APP_TITLE)
    parser.add_argument("--debug", action="store_true", help="输出调试日志")
    parser.add_argument("--lang", choices=["zh", "ja"], help="强制界面语言")
    parser.add_argument("--preview-japanese", action="store_true", help="打开设置并试听日语播报")
    args = parser.parse_args()

    logger = setup_logging(debug=args.debug, log_dir=user_data_dir())
    _install_excepthook(logger)

    register_preset_scheme()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_TITLE)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(app_icon())
    install(app)

    controller = MilkyApplication(app, language=args.lang)
    logger.info("%s v%s 启动 (lang=%s)", APP_TITLE, __version__, get_language())

    controller.start(preview_japanese=args.preview_japanese)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
