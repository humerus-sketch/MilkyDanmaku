"""验证保留的十二款气泡：尾巴锚点、猫耳顶部预留、像素款留白、关闭开关后的回退。

用法：python tools/bubble_style_check.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox  # noqa: E402

from app.config import AppConfig, ConfigStore, apply_preset, preset_payload  # noqa: E402
from app.i18n import set_language  # noqa: E402
from app.models import KIND_DANMAKU, DanmakuMessage  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.renderer import (  # noqa: E402
    BUBBLE_STYLES,
    BUBBLE_STYLE_NEKO,
    BUBBLE_STYLE_STICKER,
    BUBBLE_STYLE_SWOOSH,
    BUBBLE_STYLE_TUCK,
    BUBBLE_STYLE_PX_BLUE_TAG,
    BUBBLE_STYLE_PX_DARK,
    BUBBLE_STYLE_PX_FRAME,
    BUBBLE_STYLE_PX_TAG,
    DEFAULT_BUBBLE_STYLE,
    PIXEL_BUBBLE_STYLES,
    _tail_tip,
    bubble_drop,
    bubble_lift,
    pixel_text_colors,
    bubble_style_of,
    render_item,
)
from app.ui.danmaku_view import DanmakuView  # noqa: E402
from app.ui.preview import ZOOM_STEPS, PreviewPane, build_sample_messages  # noqa: E402
from app.ui.overlay import OverlayWindow  # noqa: E402
from app.ui.settings_dialog import SettingsDialog  # noqa: E402
from app.ui.style import app_stylesheet  # noqa: E402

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


def _spin(seconds: float) -> None:
    """跑一会儿事件循环，等预览的排版 / 滚动定时器把条目摆上去。"""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)


def make_avatar() -> QPixmap:
    pix = QPixmap(80, 80)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#4C7BD9"))
    painter.drawEllipse(0, 0, 80, 80)
    painter.end()
    return pix


def message(guard: int = 0) -> DanmakuMessage:
    return DanmakuMessage(
        uid=1,
        username="粉落とし",
        content="初見です、応援してます！",
        translated="初次见面，我会一直支持你的！",
        translate_state=2,
        guard_level=guard,
    )


def alpha_at(item, x: float, y: float) -> int:
    image = item.pixmap.toImage()
    px, py = int(round(x)), int(round(y))
    if px < 0 or py < 0 or px >= image.width() or py >= image.height():
        return -1
    return image.pixelColor(px, py).alpha()


def text_line_lefts(item, x_min: int = 100, x_max: int = 240) -> list[int]:
    """每一行文字的最左墨迹 x（物理像素）。用来检查中日两行首字是否对齐。"""
    import numpy as np
    from PySide6.QtGui import QImage

    img = item.pixmap.toImage().convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    stride = img.bytesPerLine()
    arr = np.frombuffer(img.constBits().tobytes(), np.uint8).reshape(h, stride // 4, 4)[:, :w, :]
    rgb = arr[:, :, :3].astype(int)
    alpha = arr[:, :, 3].astype(int)
    mask = (alpha > 200) & (rgb.max(2) > 150)
    mask[:, :x_min] = False
    mask[:, x_max:] = False
    ys = np.where(mask.any(1))[0]
    if not len(ys):
        return []
    groups = [[int(ys[0])]]
    for y in ys[1:]:
        if y - groups[-1][-1] <= 4:
            groups[-1].append(int(y))
        else:
            groups.append([int(y)])
    out = []
    for g in groups:
        band = mask[g[0] : g[-1] + 1]
        cols = np.where(band.any(0))[0]
        out.append(int(cols.min()) if len(cols) else -1)
    return out


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyleSheet(app_stylesheet())
    set_language("zh")
    cfg = AppConfig()
    avatar = make_avatar()

    print("\n=== A 默认值 ===")
    check(
        "默认款式是游戏风格双框",
        cfg.appearance.bubble_style == DEFAULT_BUBBLE_STYLE,
        cfg.appearance.bubble_style,
    )
    check("全部款式都在列表里（8 游戏 + 4 软体）", len(BUBBLE_STYLES) == 12, str(len(BUBBLE_STYLES)))
    check(
        "未知款式回退默认款",
        bubble_style_of(type("A", (), {"bubble_style": "???"})()) == DEFAULT_BUBBLE_STYLE,
    )
    check(
        "空值回退默认款",
        bubble_style_of(type("A", (), {"bubble_style": ""})()) == DEFAULT_BUBBLE_STYLE,
    )

    print("\n=== B 尾巴锚在头像右下角 ===")
    rect = QRectF(61, 36, 300, 80)
    avatar_rect = QRectF(9, 9, 40, 40)
    tip = _tail_tip(rect, avatar_rect)
    check("尖端 x = 头像右缘", abs(tip.x() - avatar_rect.right()) <= 1.0, f"{tip.x()}")
    check("尖端 y 在头像下部", avatar_rect.top() + 30 <= tip.y() <= avatar_rect.bottom(), f"{tip.y()}")
    no_avatar_tip = _tail_tip(rect, None)
    check("没有头像时贴气泡左侧", no_avatar_tip.x() < rect.left(), f"{no_avatar_tip.x()}")

    print("\n=== C 每款都能渲染，猫耳有额外高度 ===")
    heights = {}
    for style in BUBBLE_STYLES:
        cfg.appearance.bubble_style = style
        item = render_item(message(), cfg, 420, dpr=1.0, avatar=avatar)
        check(f"{style} 渲染成功", item is not None and item.width > 0 and item.height > 0)
        heights[style] = item.height if item else 0
    check("猫耳比弧形尾高", heights[BUBBLE_STYLE_NEKO] > heights[BUBBLE_STYLE_SWOOSH], str(heights))
    check("贴纸不加高", heights[BUBBLE_STYLE_STICKER] == heights[BUBBLE_STYLE_SWOOSH], str(heights))
    check(
        "lift 只有猫耳和像素标签",
        bubble_lift(BUBBLE_STYLE_NEKO) > 0
        and bubble_lift(BUBBLE_STYLE_SWOOSH) == 0
        and bubble_lift(BUBBLE_STYLE_TUCK) == 0,
    )

    print("\n=== C3 像素风八款（v1.6.25） ===")
    for style in PIXEL_BUBBLE_STYLES:
        check(f"{style} 在款式清单里", style in BUBBLE_STYLES)
        colors = pixel_text_colors(style)
        check(
            f"{style} 自带正文色（跟着底色走）",
            colors is not None and colors[0].lower() != cfg.appearance.text_color.lower(),
            str(colors),
        )
    check(
        "标签款在气泡上方留了标签位",
        bubble_lift(BUBBLE_STYLE_PX_TAG) > 0 and bubble_lift(BUBBLE_STYLE_PX_BLUE_TAG) > 0,
    )
    check(
        "阶梯尾款在气泡下方留了尾巴位",
        bubble_drop(BUBBLE_STYLE_PX_DARK) > 0 and bubble_drop(BUBBLE_STYLE_PX_BLUE_TAG) > 0,
    )
    check(
        "普通像素款不额外留白",
        bubble_lift(BUBBLE_STYLE_PX_FRAME) == 0 and bubble_drop(BUBBLE_STYLE_PX_FRAME) == 0,
    )
    check(
        "像素款比弧形尾高（边框更厚）",
        heights[BUBBLE_STYLE_PX_FRAME] > heights[BUBBLE_STYLE_SWOOSH],
        f"{heights[BUBBLE_STYLE_PX_FRAME]} vs {heights[BUBBLE_STYLE_SWOOSH]}",
    )

    print("\n=== C4 像素字体（v1.6.25） ===")
    from app.ui.theme import load_bundled_font, pixel_font_size

    family = load_bundled_font(ROOT / "assets" / "fonts" / "zpix.ttf")
    check("内置点阵字体能加载", bool(family), family or "(加载失败)")
    check(
        "字号吸附到 12 的倍数",
        all(pixel_font_size(s) % 12 == 0 for s in (10, 18, 22, 30, 60)),
        str([pixel_font_size(s) for s in (10, 18, 22, 30, 60)]),
    )
    check("22px 吸附成 24", pixel_font_size(22) == 24, str(pixel_font_size(22)))
    check("最小也有 12px", pixel_font_size(6) == 12, str(pixel_font_size(6)))
    cfg.appearance.pixel_font = True
    cfg.appearance.bubble_style = BUBBLE_STYLE_PX_FRAME
    px_item = render_item(message(), cfg, 420, dpr=1.0, avatar=avatar)
    check("像素字体下渲染成功", px_item is not None and px_item.height > 0)
    check(
        "像素字体不改变气泡宽度算法",
        px_item is not None and px_item.width <= 420,
        str(px_item.width if px_item else 0),
    )
    cfg.appearance.pixel_font = False

    print("\n=== C2 其余款式已下线（v1.6.28 收敛到十二款） ===")
    removed = (
        "fin", "fin_drill", "fin_round", "fin_low",
        "fin_fit", "tail", "neck", "onecorner", "sail", "nub",
        "pill", "bevel", "soft", "cloud", "classic",
    )
    check("款式清单里没有已下线款式", all(s not in BUBBLE_STYLES for s in removed), str(BUBBLE_STYLES))
    check("款式总数为 12", len(BUBBLE_STYLES) == 12, str(len(BUBBLE_STYLES)))
    # 旧配置 / 旧预设里存着已下线款式时，静默落到默认款，而不是变成空白气泡
    migrated = AppConfig.from_dict({"appearance": {"bubble_style": "pill"}})
    check(
        "旧配置 pill 落到默认款",
        migrated.appearance.bubble_style == DEFAULT_BUBBLE_STYLE,
        migrated.appearance.bubble_style,
    )
    old_fin = AppConfig.from_dict({"appearance": {"bubble_style": "fin"}})
    check(
        "旧配置 fin 也落到默认款",
        old_fin.appearance.bubble_style == DEFAULT_BUBBLE_STYLE,
        old_fin.appearance.bubble_style,
    )
    junk = AppConfig.from_dict({"appearance": {"bubble_style": "not_a_style"}})
    check(
        "认不出的款式落回默认款",
        junk.appearance.bubble_style == DEFAULT_BUBBLE_STYLE,
        junk.appearance.bubble_style,
    )

    print("\n=== C3 贴肩款：左上角被头像盖住 ===")
    cfg.appearance.bubble_style = BUBBLE_STYLE_TUCK
    item = render_item(message(), cfg, 420, dpr=1.0, avatar=avatar)
    check("贴肩可渲染", item is not None and item.width > 0)
    check(
        "贴肩本体实心",
        alpha_at(item, 120, 60) > 120,
        str(alpha_at(item, 120, 60)),
    )

    print("\n=== D 尾巴真的画出来了 ===")
    cfg.appearance.bubble_style = BUBBLE_STYLE_SWOOSH
    cfg.appearance.bubble_tail = True
    with_tail = render_item(message(), cfg, 420, dpr=1.0, avatar=avatar)
    cfg.appearance.bubble_tail = False
    without_tail = render_item(message(), cfg, 420, dpr=1.0, avatar=avatar)
    check(
        "尾巴开关会改变像素",
        zlib.crc32(with_tail.pixmap.toImage().constBits().tobytes())
        != zlib.crc32(without_tail.pixmap.toImage().constBits().tobytes()),
    )
    check("气泡外侧是透明的", alpha_at(with_tail, 6, 6) < 20, str(alpha_at(with_tail, 6, 6)))
    check("气泡本体是实心的", alpha_at(item, 90, 60) > 120, str(alpha_at(item, 90, 60)))

    cfg.appearance.bubble_tail = False
    item = render_item(message(), cfg, 420, dpr=1.0, avatar=avatar)
    check("关掉尾巴后该区域透明", alpha_at(item, 55, 46) < 20, str(alpha_at(item, 55, 46)))

    print("\n=== E 大航海气泡与关闭开关 ===")
    cfg.appearance.bubble_tail = True
    for level in (3, 2, 1, 0):
        cfg.appearance.bubble_style = BUBBLE_STYLE_NEKO
        item = render_item(message(level), cfg, 420, dpr=1.0, avatar=avatar)
        check(f"guard={level} 猫耳可渲染", item is not None)

    cfg.appearance.bubble_enabled = False
    item = render_item(message(), cfg, 420, dpr=1.0, avatar=avatar)
    check("关掉气泡仍可渲染", item is not None)

    cfg.appearance.bubble_enabled = True
    cfg.appearance.bubble_style = BUBBLE_STYLE_STICKER
    cfg.appearance.show_avatar = False
    item = render_item(message(), cfg, 420, dpr=1.0)
    check("无头像时贴纸可渲染", item is not None)

    print("\n=== F 设置页下拉 ===")
    cfg2 = AppConfig()
    dialog = SettingsDialog(cfg2, ConfigStore(Path(tempfile.gettempdir()) / "milky_bubble_check"), AvatarLoader())
    combo = None
    for widget in dialog.findChildren(QComboBox):
        values = [widget.itemData(i) for i in range(widget.count())]
        if BUBBLE_STYLE_SWOOSH in values:
            combo = widget
            break
    check("找到气泡款式下拉", combo is not None)
    if combo is not None:
        check("下拉有十二项", combo.count() == 12, str(combo.count()))
        index = [combo.itemData(i) for i in range(combo.count())].index(BUBBLE_STYLE_NEKO)
        combo.setCurrentIndex(index)
        check("切换后写进配置", dialog.cfg.appearance.bubble_style == BUBBLE_STYLE_NEKO, dialog.cfg.appearance.bubble_style)
        check("已下线款式不在列表里", "classic" not in [combo.itemData(i) for i in range(combo.count())])
    dialog.close()

    print("\n=== G 中文首字与日文首字墨迹对齐 ===")
    cfg.appearance.bubble_style = BUBBLE_STYLE_SWOOSH
    item = render_item(message(), cfg, 460, dpr=2.0, avatar=avatar)
    lefts = text_line_lefts(item)
    check("正文至少两行", len(lefts) >= 2, str(lefts))
    if len(lefts) >= 2:
        check(
            "中日两行首字对齐（差 ≤2px）",
            abs(lefts[-1] - lefts[-2]) <= 2,
            str(lefts),
        )

    print("\n=== H 预览缩放与序号命名 ===")
    samples = build_sample_messages("zh")
    names = [msg.username for msg in samples]
    check(
        "样例名字是 0、1、2… 的序号",
        names == [str(i) for i in range(len(samples))],
        str(names),
    )
    zoom_cfg = AppConfig()
    pane = PreviewPane(zoom_cfg, AvatarLoader())
    pane.resize(420, 720)
    pane.show()
    _spin(1.1)
    check("预览默认缩放 75%", abs(pane.zoom - 0.75) < 1e-6, str(pane.zoom))
    check("有 50% / 75% 这类缩小档", 0.5 in ZOOM_STEPS and 0.75 in ZOOM_STEPS, str(ZOOM_STEPS))
    pane.set_zoom(1.0)
    _spin(0.5)
    base_w = pane.canvas.width()
    check(
        "100% 时宽度正好贴合可视区（不出横向滚动条）",
        base_w > 200 and pane.scroll.horizontalScrollBar().maximum() == 0,
        f"canvas={base_w} hmax={pane.scroll.horizontalScrollBar().maximum()}",
    )
    widths_100 = {item.msg.msg_id: item.width for item in pane.view._items}
    pane.set_zoom(2.0)
    _spin(0.6)
    check(
        "放大后画布跟着变宽（换行位置保持 100% 的排版）",
        abs(pane.canvas.width() - base_w * 2) <= 4,
        f"{base_w} → {pane.canvas.width()}",
    )
    check("视图缩放同步", abs(pane.view.zoom - 2.0) < 1e-6, str(pane.view.zoom))
    widths_200 = {item.msg.msg_id: item.width for item in pane.view._items}
    shared = [key for key in widths_100 if key in widths_200]
    check(
        "放大不改变换行（同一条的逻辑宽度不变）",
        bool(shared) and all(abs(widths_100[k] - widths_200[k]) <= 1 for k in shared),
        f"{[widths_100[k] for k in shared]} vs {[widths_200[k] for k in shared]}",
    )
    pane.set_zoom(0.75)
    _spin(0.5)
    # 75% 时逻辑排版宽度变宽（画布宽 / 0.75），换行会重排，所以不再逐条比宽度，
    # 只确认「画布仍铺满 + 视图确实缩到 75%」
    check(
        "缩到 75%：画布仍铺满、视图同步缩小",
        abs(pane.canvas.width() - base_w) <= 16  # 竖向滚动条会在/不在，允许一档宽度差
        and abs(pane.view.zoom - 0.75) < 1e-6,
        f"canvas={pane.canvas.width()} zoom={pane.view.zoom}",
    )
    pane.close()

    print("\n=== I 滚轮回翻历史弹幕 ===")
    hist_cfg = AppConfig()
    hist_cfg.appearance.max_items = 4
    hist_cfg.appearance.wheel_history = True
    hist_view = DanmakuView(hist_cfg, AvatarLoader())
    hist_view.resize(420, 260)
    hist_view.show()
    for _ in range(6):
        hist_view.add_message(message())
        _spin(0.05)
    _spin(0.5)
    check("只保留最大条数", hist_view.count == 4, str(hist_view.count))
    moved = hist_view.scroll_history(2)
    check("滚轮能往回翻", moved and hist_view.history_scroll > 0, str(hist_view.history_scroll))
    hist_view.scroll_history(40)
    top = hist_view.history_scroll
    check(
        "回翻到底停在最旧一条",
        top > 0 and hist_view.scroll_history(10) is False,
        str(top),
    )
    check(
        "回翻上限不超过保留内容的高度",
        top <= hist_view.content_height,
        f"{top} / {hist_view.content_height}",
    )
    hist_view.scroll_history(-60)
    check("往下滚回到最新一条", hist_view.history_scroll == 0, str(hist_view.history_scroll))
    hist_cfg.appearance.wheel_history = False
    hist_view.set_config(hist_cfg)
    check("关掉开关后滚轮不再回翻", hist_view.scroll_history(3) is False)
    hist_view.close()

    print("\n=== J 预设文件导出 / 导入 ===")
    src_cfg = AppConfig()
    src_cfg.connection.room_id = 123456
    src_cfg.connection.cookie = "secret-cookie"
    src_cfg.translation.deepseek_key = "sk-secret"
    src_cfg.window.x, src_cfg.window.y = 111, 222
    src_cfg.window.width = 700
    src_cfg.appearance.font_size = 30
    src_cfg.appearance.bubble_style = BUBBLE_STYLE_PX_FRAME
    src_cfg.appearance.max_items = 20
    payload = preset_payload(src_cfg)
    blob = json.dumps(payload, ensure_ascii=False)
    check("预设不含房间号 / Cookie / 密钥", all(
        token not in blob for token in ("123456", "secret-cookie", "sk-secret", "room_id", "cookie")
    ))
    check("预设不带窗口坐标", "x" not in payload["sections"]["window"] and "y" not in payload["sections"]["window"])
    check(
        "预设带外观与窗口段",
        set(payload["sections"]) == {"appearance", "window"},
        str(list(payload["sections"])),
    )

    dst_cfg = AppConfig()
    count, skipped = apply_preset(dst_cfg, json.loads(blob))
    check("导入能把数值换掉", count > 40 and not skipped, f"{count} {skipped[:3]}")
    check(
        "关键值一致",
        dst_cfg.appearance.font_size == 30
        and dst_cfg.appearance.bubble_style == BUBBLE_STYLE_PX_FRAME
        and dst_cfg.appearance.max_items == 20
        and dst_cfg.window.width == 700,
        f"{dst_cfg.appearance.font_size}/{dst_cfg.appearance.bubble_style}/{dst_cfg.window.width}",
    )
    check("导入不动房间号", dst_cfg.connection.room_id == 0, str(dst_cfg.connection.room_id))
    check("导入不动窗口坐标", dst_cfg.window.x == -1 and dst_cfg.window.y == -1, f"{dst_cfg.window.x},{dst_cfg.window.y}")

    mixed_cfg = AppConfig()
    mixed_count, mixed_skipped = apply_preset(
        mixed_cfg,
        {"format": "milky-preset", "sections": {"appearance": {"font_size": 26, "nope": 1}}},
    )
    check(
        "有效项写入、未知项跳过",
        mixed_count == 1 and mixed_skipped == ["appearance.nope"] and mixed_cfg.appearance.font_size == 26,
        f"{mixed_count} {mixed_skipped} {mixed_cfg.appearance.font_size}",
    )

    dirty_raised = ""
    try:
        apply_preset(
            AppConfig(),
            {"format": "milky-preset", "sections": {"appearance": {"font_size": "abc", "max_items": "x"}}},
        )
    except ValueError as exc:
        dirty_raised = str(exc)
    check("全是脏值时报「没有可用项」", dirty_raised == "empty", dirty_raised)

    raised = 0
    for bad in ({"format": "other"}, {"format": "milky-preset", "sections": {}}, []):
        try:
            apply_preset(AppConfig(), bad)
        except ValueError:
            raised += 1
    check("非预设文件会报错", raised == 3, str(raised))

    # ---------------------------------------------------------------- K 译文独立层
    def _ink_pixels(img, color: QColor, tol: int = 45, step: int = 2) -> int:
        n = 0
        for y in range(0, img.height(), step):
            for x in range(0, img.width(), step):
                c = img.pixelColor(x, y)
                if (
                    c.alpha() > 40
                    and abs(c.red() - color.red()) < tol
                    and abs(c.green() - color.green()) < tol
                    and abs(c.blue() - color.blue()) < tol
                ):
                    n += 1
        return n

    def _ink_in(img, rect, color: QColor, tol: int = 45) -> int:
        x0, y0, w, h = rect
        n = 0
        for y in range(max(0, y0), min(img.height(), y0 + h), 2):
            for x in range(max(0, x0), min(img.width(), x0 + w), 2):
                c = img.pixelColor(x, y)
                if (
                    c.alpha() > 40
                    and abs(c.red() - color.red()) < tol
                    and abs(c.green() - color.green()) < tol
                    and abs(c.blue() - color.blue()) < tol
                ):
                    n += 1
        return n

    def _mean_diff(a, b) -> float:
        if a.size() != b.size():
            return 999.0
        total = 0
        count = 0
        for y in range(0, a.height(), 3):
            for x in range(0, a.width(), 3):
                ca = a.pixelColor(x, y)
                cb = b.pixelColor(x, y)
                total += (
                    abs(ca.red() - cb.red())
                    + abs(ca.green() - cb.green())
                    + abs(ca.blue() - cb.blue())
                    + abs(ca.alpha() - cb.alpha())
                ) / 4
                count += 1
        return total / max(1, count)

    tmsg = DanmakuMessage(
        kind=KIND_DANMAKU,
        uid=9001,
        username="0",
        content="この曲知ってる！神曲すぎる",
        translated="这首歌我知道！简直是神曲",
        translate_state=2,
        user_level=10,
        timestamp=time.time(),
    )
    plain_item = render_item(tmsg, AppConfig(), 420, None, 1.0, None)
    check(
        "译文绘制参数被记下来（推流窗口要按它重绘）",
        plain_item.trans is not None,
        str(plain_item.trans),
    )
    _tc = QColor(AppConfig().appearance.trans_color)
    _r = plain_item.trans
    _box = (int(_r.x) - 2, int(_r.y) - 2, int(_r.width) + 4, int(_r.height) + 4)
    check(
        "主窗照常画出译文（不再给独立层留白）",
        _ink_in(plain_item.pixmap.toImage(), _box, _tc) > 20,
        str(_ink_in(plain_item.pixmap.toImage(), _box, _tc)),
    )

    ov_cfg = AppConfig()
    ov_cfg.appearance.bubble_style = BUBBLE_STYLE_SWOOSH
    ov_cfg.window.width = 460
    ov_cfg.window.height = 620
    ov_cfg.window.x = 120
    ov_cfg.window.y = 120
    ov_cfg.appearance.stream_window = True
    overlay = OverlayWindow(ov_cfg, AvatarLoader())
    overlay.show()
    _spin(0.6)
    for _i in range(3):
        overlay.add_message(
            DanmakuMessage(
                kind=KIND_DANMAKU,
                uid=9100 + _i,
                username=str(_i),
                content="この曲知ってる！",
                translated="这首歌我知道！",
                translate_state=2,
                user_level=10,
                timestamp=time.time(),
            )
        )
    _spin(1.3)
    entries = overlay.view.translation_entries()
    check("主视图能给出每行译文的坐标", len(entries) == 3, str(len(entries)))

    from app.ui.stream_window import StreamWindow

    stream = StreamWindow(overlay.view, ov_cfg)
    stream.start()
    _spin(0.8)
    check("推流窗口已显示", stream.isVisible())
    check(
        "推流窗口与主窗同尺寸（否则译文错位）",
        stream.size() == overlay.view.size(),
        f"{stream.size()} vs {overlay.view.size()}",
    )
    stream_img = stream.grab().toImage()
    check(
        "推流窗口里画出了译文",
        _ink_pixels(stream_img, _tc) > 100,
        str(_ink_pixels(stream_img, _tc)),
    )
    check(
        "推流窗口底色不透明（OBS 窗口采集才抓得到）",
        stream_img.pixelColor(2, 2).alpha() == 255,
        str(stream_img.pixelColor(2, 2).alpha()),
    )
    _wtype = stream.windowFlags() & Qt.WindowType_Mask
    check(
        "推流窗口是普通顶层窗口（Qt.Tool 不会出现在 OBS 列表里）",
        _wtype != Qt.Tool,
        f"type=0x{int(_wtype):x}",
    )
    stream.stop()
    check("关掉后推流窗口隐藏", not stream.isVisible())
    stream.close()
    overlay.close()

    print(f"\n结果：通过 {_passed} / 失败 {_failed}")
    return 1 if _failed else 0


if __name__ == "__main__":
    sys.exit(main())
