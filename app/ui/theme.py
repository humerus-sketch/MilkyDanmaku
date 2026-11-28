"""颜色、字体与通用绘图工具。"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase

from ..utils.logger import get_logger

_log = get_logger("ui.theme")


def qcolor(value: str, alpha: int | None = None) -> QColor:
    """字符串 -> QColor，支持 #RRGGBB / #AARRGGBB / 颜色名。"""
    color = QColor(value) if value else QColor("#FFFFFF")
    if not color.isValid():
        color = QColor("#FFFFFF")
    if alpha is not None:
        color.setAlpha(max(0, min(255, int(alpha))))
    return color


def with_alpha(color: QColor, alpha: int) -> QColor:
    out = QColor(color)
    out.setAlpha(max(0, min(255, int(alpha))))
    return out


def make_font(family: str, size: float, bold: bool = False, pixel: bool = False) -> QFont:
    """建字体。pixel=True 时走点阵模式：关抗锯齿、禁合成粗体。

    点阵字本身没有抗锯齿信息，一旦被平滑就变成"糊一层的宋体"；
    Zpix 也没有粗体字形，Qt 会自己糊一层假粗体，同样会毁掉块状笔画。
    """
    font = QFont(family)
    font.setPixelSize(max(6, int(round(size))))
    font.setBold(bold and not pixel)
    font.setHintingPreference(QFont.PreferFullHinting)
    font.setStyleStrategy(QFont.NoAntialias if pixel else QFont.PreferAntialias)
    return font


# ---- 内置点阵字体（Zpix）----
# 12px 一个设计格，字号必须是它的整数倍，否则笔画粗细会一粗一细。
PIXEL_FONT_STEP = 12.0

_pixel_font_loaded = False
_pixel_font_family = ""


def load_bundled_font(path) -> str:
    """注册内置字体，返回可用的 family 名；加载不到返回空串（只提示一次）。"""
    global _pixel_font_loaded, _pixel_font_family
    if _pixel_font_loaded:
        return _pixel_font_family
    _pixel_font_loaded = True
    from pathlib import Path

    file = Path(path)
    try:
        if not file.exists():
            _log.warning("内置点阵字体缺失：%s", file)
            return ""
        font_id = QFontDatabase.addApplicationFont(str(file))
        if font_id < 0:
            _log.warning("内置点阵字体注册失败（文件可能损坏）：%s", file)
            return ""
        families = QFontDatabase.applicationFontFamilies(font_id)
        if families:
            _pixel_font_family = families[0]
            _log.info("内置点阵字体已就绪：%s", _pixel_font_family)
        else:
            _log.warning("内置点阵字体注册后取不到 family：%s", file)
    except Exception as exc:  # noqa: BLE001
        _log.warning("内置点阵字体加载异常：%s", exc)
        return ""
    return _pixel_font_family


def pixel_font_ready() -> bool:
    return bool(_pixel_font_family)


def pixel_font_family() -> str:
    """点阵字体 family。没装载成功时退回系统里带点阵的等宽字。"""
    return _pixel_font_family or "Fixedsys"


def pixel_font_size(size: float) -> float:
    """把字号吸附到 12 的整数倍，点阵字才能等比放大。"""
    steps = max(1, int(round(max(6.0, float(size)) / PIXEL_FONT_STEP)))
    return float(steps) * PIXEL_FONT_STEP


def system_fonts() -> list[str]:
    return list(QFontDatabase.families())


def is_color_light(color: QColor) -> bool:
    # 感知亮度
    return (color.red() * 299 + color.green() * 587 + color.blue() * 114) / 1000 > 150


def rgba_css(color: str, alpha: float) -> str:
    c = qcolor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {max(0.0, min(1.0, alpha)):.3f})"
