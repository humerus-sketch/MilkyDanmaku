"""推流窗「隐藏」自检。

语义（v1.6.39 起）
------------------
隐藏有三种做法（设置 → 外观 → 隐藏推流窗时），默认是「系统隐藏」：

  系统隐藏（stream_hide_mode="cloak"，默认）
      用 DWM 的 cloak 把窗口从屏幕呈现里摘掉：桌面、截图、录屏里都看不到它，
      但窗口仍是「可见窗口」，WM_PAINT 照常派发、窗口 DC 一直在刷新，
      OBS 的窗口采集不会冻在最后一帧。
      依据：真正 hide() / 移出屏幕 / 只露一条边 / 被别的窗口盖住，
      Windows 都会停止更新表面；只有 cloak 既能不呈现又能继续画。

  近透明（stream_hide_mode="ghost"）
      整窗不透明度压到 1%：也在刷新，但浅色背景上能看出一个淡淡的方块。

  彻底关闭（stream_hide_mode="close"）
      真的 hide()，省资源；代价是 OBS 里画面停住。

  三种都只是临时状态：配置里的「开启推流窗口」开关不动，OBS 采集源不受影响。
  入口：托盘菜单 / F8 全局快捷键 / 主窗右键 / 推流窗右键。

用法：python tools/stream_hide_check.py
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QObject  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.app import MilkyApplication  # noqa: E402
from app.config import AppConfig  # noqa: E402
from app.i18n import _STRINGS, set_language, tr  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.hotkeys import HotkeyManager  # noqa: E402
from app.ui.overlay import OverlayWindow  # noqa: E402
from app.ui.stream_window import StreamWindow  # noqa: E402

PASS = 0
FAIL = 0

NEW_KEYS = [
    "tray.stream_hide",
    "tray.stream_show",
    "stream.hint_obs",
    "stream.hide_menu",
    "status.stream_hidden",
    "status.stream_hidden_nokey",
    "status.stream_ghost",
    "status.stream_ghost_nokey",
    "status.stream_cloaked",
    "status.stream_cloaked_nokey",
    "status.stream_shown",
    "status.stream_disabled",
    "win.stream_hide_mode",
    "stream_hide.cloak",
    "stream_hide.ghost",
    "stream_hide.close",
    "hk.stream",
]

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def mouse_transparent(win) -> bool:
    u = ctypes.windll.user32
    u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    ex = u.GetWindowLongPtrW(ctypes.c_void_p(int(win.winId())), GWL_EXSTYLE)
    return bool(ex & WS_EX_TRANSPARENT)


DWMWA_CLOAKED = 14
WS_EX_LAYERED = 0x00080000


def layered(win) -> bool:
    """分层窗口 BitBlt 抓不到，所以 cloak 时必须已经摘掉这个样式。"""
    u = ctypes.windll.user32
    u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    ex = u.GetWindowLongPtrW(ctypes.c_void_p(int(win.winId())), GWL_EXSTYLE)
    return bool(ex & WS_EX_LAYERED)


def windows_cloaked(win) -> int:
    """系统自己怎么认这个窗口：0 = 正常，非 0 = 被 DWM 摘掉了呈现。"""
    dwm = ctypes.windll.dwmapi
    dwm.DwmGetWindowAttribute.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_void_p,
        ctypes.c_uint,
    ]
    value = ctypes.c_int(0)
    dwm.DwmGetWindowAttribute(
        ctypes.c_void_p(int(win.winId())),
        DWMWA_CLOAKED,
        ctypes.byref(value),
        ctypes.sizeof(value),
    )
    return int(value.value)


class Probe(MilkyApplication):
    """只借 app 的显隐逻辑：不起服务、不连房间、不碰真实配置文件。"""

    def __init__(self, cfg: AppConfig) -> None:
        QObject.__init__(self)
        self.cfg = cfg
        self._stream_hidden = False
        self._stream_enabled_prev = None
        self.tray = None
        self.settings_opened = 0
        self.overlay = OverlayWindow(cfg, AvatarLoader())
        self.stream = StreamWindow(self.overlay.view, cfg)
        self.overlay.stream_toggle_requested.connect(self.toggle_stream_visible)
        self.stream.hide_requested.connect(lambda: self.set_stream_hidden(True))
        self.stream.settings_requested.connect(self._fake_settings)

    def _fake_settings(self) -> None:
        self.settings_opened += 1

    def _rebuild_tray(self) -> None:  # 测试里没有托盘
        return

    def _persist(self) -> None:
        return


def menu_labels(menu) -> list[str]:
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def find_action(menu, needle: str):
    for action in menu.actions():
        if needle in action.text():
            return action
    return None


def main() -> int:
    app = QApplication(sys.argv)  # noqa: F841

    set_language("zh")
    cfg = AppConfig()
    cfg.window.click_through = False
    cfg.window.width, cfg.window.height = 460, 520
    cfg.appearance.stream_window = True
    cfg.behavior.hotkey_stream = "F8"

    probe = Probe(cfg)
    probe.overlay.setGeometry(60, 60, 460, 520)
    probe.overlay.show()

    print("=== A 默认值与快捷键 ===")
    base = AppConfig()
    check("默认方式是系统隐藏", base.appearance.stream_hide_mode == "cloak", base.appearance.stream_hide_mode)
    check("默认键是 F8", base.behavior.hotkey_stream == "F8", base.behavior.hotkey_stream)
    keys = [
        cfg.behavior.hotkey_click_through,
        cfg.behavior.hotkey_visible,
        cfg.behavior.hotkey_settings,
        cfg.behavior.hotkey_clear,
        cfg.behavior.hotkey_stream,
    ]
    check("五个默认键互不重复", len(set(keys)) == 5, str(keys))
    mapping = HotkeyManager.default_mapping(cfg)
    check("热键表里有 stream 动作", mapping.get("stream") == "F8", str(mapping))
    check("原有四个动作都还在", {"click_through", "visible", "settings", "clear"} <= set(mapping))

    print("=== B 系统隐藏（默认）===")
    probe._sync_stream_window()
    check("开了开关就出现", probe.stream.isVisible())
    check("同步定时器在跑", probe.stream._timer.isActive())
    before = probe.stream.current_geometry()

    probe.set_stream_hidden(True)
    check("系统隐藏时窗口仍是「可见窗口」（OBS 才不会冻帧）", probe.stream.isVisible())
    check("系统层面确实被 cloaked", windows_cloaked(probe.stream) != 0, str(windows_cloaked(probe.stream)))
    check("不透明度保持 1.0，不靠半透明藏", probe.stream.windowOpacity() > 0.99, str(probe.stream.windowOpacity()))
    check("隐藏时不再是分层窗口（BitBlt 采集才抓得到）", not layered(probe.stream))
    check("隐藏后仍继续重绘", probe.stream._timer.isActive())
    check("隐藏不改配置开关", probe.cfg.appearance.stream_window is True)
    check("隐藏时鼠标可以穿过去", mouse_transparent(probe.stream))
    check("提示说明本地完全不可见", "完全不可见" in probe.overlay._toast_text, probe.overlay._toast_text)

    probe._sync_stream_window()
    check("隐藏期间改设置仍是隐藏态", probe.stream.cloaked and probe.stream.isVisible())

    probe.set_stream_hidden(False)
    check("恢复后系统 cloak 已撤掉", windows_cloaked(probe.stream) == 0, str(windows_cloaked(probe.stream)))
    check("恢复后完全可见", probe.stream.windowOpacity() > 0.99 and not probe.stream.cloaked)
    check("恢复后鼠标不再穿透", not mouse_transparent(probe.stream))
    check("恢复后位置没变", probe.stream.current_geometry() == before, f"{probe.stream.current_geometry()} vs {before}")
    check("恢复有提示", "显示" in probe.overlay._toast_text, probe.overlay._toast_text)

    probe.toggle_stream_visible()
    check("F8 第一次按下是隐藏", probe._stream_hidden and probe.stream.cloaked)
    probe.toggle_stream_visible()
    check("F8 第二次按下是恢复", not probe._stream_hidden and not probe.stream.cloaked)

    probe._on_hotkey("stream")
    check("热键动作 stream 直通显隐", probe._stream_hidden and probe.stream.cloaked)
    probe._on_hotkey("stream")
    check("热键动作 stream 再按一次回来", not probe._stream_hidden and probe.stream.isVisible())

    print("=== B2 近透明（可选）===")
    probe.cfg.appearance.stream_hide_mode = "ghost"
    probe.set_stream_hidden(True)
    check("近透明模式下窗口仍在", probe.stream.isVisible())
    check("近透明确实压到了 1%", 0 < probe.stream.windowOpacity() <= 0.05, str(probe.stream.windowOpacity()))
    check("近透明不再是 cloaked", windows_cloaked(probe.stream) == 0)
    check("近透明不会同时挂 ghost 和 cloak", probe.stream.ghost and not probe.stream.cloaked)
    check("近透明也有提示", "隐身" in probe.overlay._toast_text, probe.overlay._toast_text)
    probe.set_stream_hidden(False)
    check("近透明能恢复成实心", probe.stream.windowOpacity() > 0.99 and not probe.stream.ghost)
    probe.cfg.appearance.stream_hide_mode = "cloak"

    print("=== C 彻底关闭（可选）===")
    probe.cfg.appearance.stream_hide_mode = "close"
    probe.set_stream_hidden(True)
    check("彻底关闭就真的收掉窗口", not probe.stream.isVisible())
    check("也不再空转重绘", not probe.stream._timer.isActive())
    check("彻底关闭有提示", "隐藏" in probe.overlay._toast_text, probe.overlay._toast_text)
    probe._sync_stream_window()
    check("彻底关闭时改设置不会弹回来", not probe.stream.isVisible())
    probe.set_stream_hidden(False)
    check("彻底关闭也能恢复", probe.stream.isVisible() and probe.stream.windowOpacity() > 0.99)
    probe.cfg.appearance.stream_hide_mode = "cloak"

    print("=== C2 方式切换时不留残影 ===")
    probe.cfg.appearance.stream_hide_mode = "ghost"
    probe.set_stream_hidden(True)
    probe.cfg.appearance.stream_hide_mode = "cloak"
    probe._sync_stream_window()
    check("从近透明切到系统隐藏，不透明度回到 1.0", probe.stream.windowOpacity() > 0.99, str(probe.stream.windowOpacity()))
    check("从近透明切到系统隐藏，真的 cloak 上了", windows_cloaked(probe.stream) != 0)
    check("切过来之后分层样式已摘掉", not layered(probe.stream))
    probe.cfg.appearance.stream_hide_mode = "ghost"
    probe._sync_stream_window()
    check("从系统隐藏切回近透明，cloak 已撤", windows_cloaked(probe.stream) == 0)
    check("从系统隐藏切回近透明，又压回 1%", 0 < probe.stream.windowOpacity() <= 0.05)
    probe.cfg.appearance.stream_hide_mode = "cloak"
    probe.set_stream_hidden(False)

    print("=== D 开关重开 ===")
    probe.set_stream_hidden(True)
    probe.cfg.appearance.stream_window = False
    probe._sync_stream_window()
    check("关掉开关，窗口消失", not probe.stream.isVisible())
    probe.cfg.appearance.stream_window = True
    probe._sync_stream_window()
    check("重新打开开关，隐藏标记被清掉", not probe._stream_hidden)
    check("重新打开开关，窗口实心回来", probe.stream.isVisible() and probe.stream.windowOpacity() > 0.99)

    print("=== E 与主窗显隐解耦 ===")
    probe.set_stream_hidden(True)
    probe.toggle_visible()  # 隐藏主窗
    check("主窗隐藏时推流窗保持隐藏态", probe.stream.cloaked and probe.stream.isVisible())
    probe.toggle_visible()  # 显示主窗
    check("主窗恢复后推流窗也没被弹成实心", probe.stream.cloaked and windows_cloaked(probe.stream) != 0)
    probe.set_stream_hidden(False)
    check("手动恢复仍然有效", probe.stream.isVisible() and not probe.stream.cloaked)

    print("=== F 菜单文案与入口 ===")
    probe._refresh_stream_menu_label()
    check("未隐藏时菜单写「隐藏推流窗」", probe.overlay._stream_menu_label == tr("tray.stream_hide"), str(probe.overlay._stream_menu_label))
    menu = probe.overlay._build_menu()
    labels = menu_labels(menu)
    check("主窗右键菜单有推流窗项", tr("tray.stream_hide") in labels, str(labels))
    find_action(menu, tr("tray.stream_hide")).trigger()
    check("点这一项就真的藏起来", probe._stream_hidden and probe.stream.cloaked)

    menu = probe.overlay._build_menu()
    labels = menu_labels(menu)
    check("隐藏后菜单变「显示推流窗」", tr("tray.stream_show") in labels, str(labels))
    find_action(menu, tr("tray.stream_show")).trigger()
    check("点这一项就真的回来", not probe._stream_hidden and not probe.stream.cloaked)

    menu = probe.stream._build_menu()
    labels = menu_labels(menu)
    check("推流窗右键菜单有「隐藏推流窗」", any("隐藏推流窗" in s for s in labels), str(labels))
    check("推流窗右键菜单有「设置」", tr("tray.settings") in labels, str(labels))
    find_action(menu, "隐藏推流窗").trigger()
    check("推流窗右键里点隐藏也生效", probe._stream_hidden and probe.stream.cloaked)
    find_action(probe.stream._build_menu(), tr("tray.settings")).trigger()
    check("推流窗右键能打开设置", probe.settings_opened == 1)

    print("=== G 语言切换 ===")
    probe.set_stream_hidden(False)
    set_language("ja")
    probe._refresh_stream_menu_label()
    check("日文下菜单是日文", probe.overlay._stream_menu_label == tr("tray.stream_hide") and "隠す" in probe.overlay._stream_menu_label, str(probe.overlay._stream_menu_label))
    probe.set_stream_hidden(True)
    check("日文隐藏提示语", "非表示" in probe.overlay._toast_text, probe.overlay._toast_text)
    set_language("zh")
    probe.set_stream_hidden(False)

    print("=== H 文案完整 ===")
    for key in NEW_KEYS:
        item = _STRINGS.get(key)
        ok = item is not None and len(item) == 2 and all(str(x).strip() for x in item)
        check(f"{key} 中日都齐全", ok, str(item))

    print("=== I 未开启推流窗时按 F8 ===")
    probe.cfg.appearance.stream_window = False
    probe._sync_stream_window()  # 开关关掉，窗口收走
    probe.toggle_stream_visible()
    check("没开推流窗时不会凭空建窗", not probe.stream.isVisible())
    check("并给出提示", "未开启" in probe.overlay._toast_text, probe.overlay._toast_text)
    probe.cfg.appearance.stream_window = True

    probe.stream.stop()
    probe.overlay.hide()

    print(f"\n{PASS} passed, {FAIL} failed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
