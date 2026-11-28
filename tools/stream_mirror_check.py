"""译文分窗自检：哪些译文进哪个窗口。

语义（用户要的效果，别再搞错；v1.6.40 起）：
  中文译文（日语弹幕 → 中文）  只进推流窗 —— 本地主窗保留日语原文，不翻译
  日文译文（中文 / 英文 → 日文）只进本地主窗，推流窗只留原文
两个窗口的译文集合互不相交，一条弹幕至多在一个窗口里多一行译文。

两个窗口共用同一份排版，但各自只取「自己需要的那一版位图」：
含译文版（原文 + 译文行）或仅原文版（连译文行的占位都没有）。
一条弹幕只翻一次，方向由原文语言决定。

用法：python tools/stream_mirror_check.py
产出：docs/images/stream_mirror.png（主窗 / 推流窗 / 抠像后 三联）
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.config import AppConfig  # noqa: E402
from app.models import DanmakuMessage  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.overlay import OverlayWindow  # noqa: E402
from app.ui.renderer import trans_windows  # noqa: E402
from app.ui.stream_window import StreamWindow  # noqa: E402

PASS = 0
FAIL = 0

# (昵称, 原文, 译文, 译文语言, 气泡)
SAMPLES = [
    # 中文弹幕 → 日语译文：只进本地主窗
    ("小禾苗", "这个游戏的画面也太好看了吧！", "このゲームのグラフィック、美しすぎる！", "ja", "px_frame"),
    # 日语弹幕 → 中文译文：只进推流窗（主窗保留原文）
    ("ゆき", "初見です、よろしくお願いします！", "初次见面，请多关照！", "zh", "px_frame"),
    ("夜航星", "初次见面的观众欢迎！", "初見の方はいらっしゃい！", "ja", "px_dotted"),
    # 英文弹幕 → 日语译文：只进本地主窗
    ("Alex", "nice stream bro, love this game", "いい配信だね、このゲーム最高", "ja", "px_tag"),
    ("たけし", "このゲーム、めっちゃ面白い", "这游戏也太好玩了", "zh", "px_capsule"),
]


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


def spin(seconds: float) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def compose_on_black(src: QImage) -> QImage:
    """把半透明的视图画面合成到黑底上，才能和推流窗逐点比。"""
    pm = QPixmap(src.size())
    pm.fill(QColor("#000000"))
    painter = QPainter(pm)
    painter.drawImage(0, 0, src)
    painter.end()
    return pm.toImage()


def diff_ratio(a: QImage, b: QImage, tol: int = 12) -> float:
    """两张图的差异像素占比（每 2px 采样一次）。"""
    if a.size() != b.size():
        return 1.0
    bad = 0
    total = 0
    for y in range(0, a.height(), 2):
        for x in range(0, a.width(), 2):
            ca = a.pixelColor(x, y)
            cb = b.pixelColor(x, y)
            total += 1
            if (
                abs(ca.red() - cb.red()) > tol
                or abs(ca.green() - cb.green()) > tol
                or abs(ca.blue() - cb.blue()) > tol
            ):
                bad += 1
    return bad / total if total else 0.0


def knockout(img: QImage, bg: QColor, tol: int = 26) -> QImage:
    """模拟 OBS 色度键：把接近底色的像素变透明。"""
    out = img.convertToFormat(QImage.Format_ARGB32)
    for y in range(out.height()):
        for x in range(out.width()):
            c = out.pixelColor(x, y)
            if (
                abs(c.red() - bg.red()) <= tol
                and abs(c.green() - bg.green()) <= tol
                and abs(c.blue() - bg.blue()) <= tol
            ):
                out.setPixelColor(x, y, QColor(0, 0, 0, 0))
    return out


def main() -> int:
    app = QApplication(sys.argv)  # noqa: F841

    cfg = AppConfig()
    cfg.window.click_through = False
    cfg.window.x, cfg.window.y = 80, 80
    cfg.window.width, cfg.window.height = 520, 560
    cfg.appearance.font_size = 20
    cfg.appearance.bubble_style = "px_frame"
    cfg.appearance.stream_window = True
    cfg.appearance.stream_bg = "#000000"
    cfg.appearance.max_items = 8
    # 分窗默认开：中日互译，两个窗口各取一个方向
    cfg.translation.split_windows = True
    cfg.translation.target_lang = "zh_ja"

    print("=== A 配置默认值 ===")
    check("译文分窗默认开启", AppConfig().translation.split_windows)
    check(
        "默认目标语言是中日互译",
        AppConfig().translation.target_lang == "zh_ja",
        AppConfig().translation.target_lang,
    )

    win = OverlayWindow(cfg, AvatarLoader())
    win.setGeometry(80, 80, 520, 560)
    win.show()
    win.set_status("已连接 · 房间 12732630")
    for i, (name, raw, trans, lang, style) in enumerate(SAMPLES):
        cfg.appearance.bubble_style = style
        win.view.set_config(cfg)
        msg = DanmakuMessage(
            uid=i,
            username=name,
            content=raw,
            translated=trans,
            translate_state=2,
            trans_lang=lang,
            medal_name="Milu喵",
            medal_level=52,
            medal_color="#FFB62E",
            guard_level=3,
        )
        win.add_message(msg)
        spin(0.4)
    spin(1.2)

    stream = StreamWindow(win.view, cfg)
    stream.setGeometry(700, 80, win.width(), win.height())
    stream.start()
    spin(0.8)

    print("\n=== B 尺寸与层级 ===")
    check("推流窗口已显示", stream.isVisible())
    check("与主窗同尺寸（坐标要按同一套排版）", stream.size() == win.size(), f"{stream.size()} vs {win.size()}")
    check(
        "不是 Qt.Tool（否则 OBS 列表里看不到）",
        (stream.windowFlags() & Qt.WindowType_Mask) == Qt.Window,
    )
    check("不透明（WA_TranslucentBackground 未开）", not stream.testAttribute(Qt.WA_TranslucentBackground))

    print("\n=== C 译文分派：中译日只进主窗，日译中只进推流窗 ===")
    items = list(win.view._items)  # noqa: SLF001 - 自检脚本
    check("条目数 = 样本数", len(items) == len(SAMPLES), f"{len(items)}")
    pairs = list(zip(SAMPLES, items))
    for (name, raw, trans, lang, _style), item in pairs:
        want = trans_windows(lang)
        check(
            f"{name}: {lang} 译文 → {'+'.join(want)}",
            item.trans_windows == want,
            f"实际 {item.trans_windows!r}（原文 {raw[:8]}… 译文语言 {lang}）",
        )

    print("\n=== D 不该有译文行的那一窗不留空白 ===")
    for (name, raw, trans, lang, _style), item in pairs:
        main_h = item.variant("main", True)[2]
        stream_h = item.variant("stream", True)[2]
        bare_h = item.bare_height
        if lang.startswith("zh"):  # 中文译文只进推流窗：主窗用紧凑版
            check(
                f"{name}: 主窗不带中译（日语只显示原文）",
                main_h < stream_h and abs(main_h - bare_h) < 0.5,
                f"主窗 {main_h} / 推流窗 {stream_h} / 紧凑版 {bare_h}",
            )
        else:  # 日语译文只进主窗：推流窗用紧凑版
            check(
                f"{name}: 推流窗无译文行也不留空",
                stream_h < main_h and abs(stream_h - bare_h) < 0.5,
                f"推流窗 {stream_h} / 主窗 {main_h} / 紧凑版 {bare_h}",
            )

    print("\n=== E 两个窗口内容确实不同 ===")
    raw_main = win.view.grab().toImage()
    main_img = compose_on_black(raw_main)
    stream_img = stream.grab().toImage()
    check("两图尺寸一致", main_img.size() == stream_img.size(), f"{main_img.size()} vs {stream_img.size()}")
    ratio = diff_ratio(main_img, stream_img)
    print(f"  分窗开启时不一致 {ratio * 100:.2f}%")
    check("画面存在差异（主窗有中译日，推流窗有日译中）", 0.005 < ratio < 0.6, f"{ratio * 100:.2f}%")

    print("\n=== F 关掉分窗 → 两边完全一致 ===")
    cfg.translation.split_windows = False
    win.view.set_config(cfg)
    stream.apply_config(cfg)
    stream.update()
    spin(0.6)
    main_off = compose_on_black(win.view.grab().toImage())
    stream_off = stream.grab().toImage()
    off_ratio = diff_ratio(main_off, stream_off)
    print(f"  分窗关闭时不一致 {off_ratio * 100:.2f}%")
    check("关掉后回到镜像（<2%）", off_ratio < 0.02, f"{off_ratio * 100:.2f}%")

    cfg.translation.split_windows = True
    win.view.set_config(cfg)
    stream.apply_config(cfg)
    spin(0.4)

    print("\n=== G 推流窗底色确实铺满（OBS 抓得到、不残留上一帧）===")
    img = stream.grab().toImage()
    corner = img.pixelColor(2, img.height() - 3)
    check(
        "角落就是底色",
        corner.red() < 30 and corner.green() < 30 and corner.blue() < 30,
        f"{corner.red()},{corner.green()},{corner.blue()}",
    )
    check("推流窗不透明", corner.alpha() == 255, f"alpha={corner.alpha()}")

    out = ROOT / "docs" / "images" / "stream_mirror.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    pad, gap, label = 24, 18, 26
    scale = 0.62
    tw = int(main_img.width() * scale)
    th = int(main_img.height() * scale)
    ko = knockout(stream_img, QColor("#000000"))
    ko_pm = QPixmap.fromImage(ko).scaled(tw, th, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    canvas = QPixmap(pad * 2 + tw * 3 + gap * 2, pad * 2 + label + th + 14)
    canvas.fill(QColor("#15161A"))
    p = QPainter(canvas)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setFont(QFont("Microsoft YaHei UI", 12))
    p.setPen(QColor("#9AA4B2"))
    for i, text in enumerate(
        ("本地主窗（中/英弹幕带日语译文）", "推流窗口（只有日译中）", "色度键去黑后（观众看）")
    ):
        p.drawText(pad + i * (tw + gap), pad + 16, text)
    p.drawPixmap(
        pad,
        pad + label,
        QPixmap.fromImage(main_img).scaled(tw, th, Qt.KeepAspectRatio, Qt.SmoothTransformation),
    )
    p.drawPixmap(
        pad + tw + gap,
        pad + label,
        QPixmap.fromImage(stream_img).scaled(tw, th, Qt.KeepAspectRatio, Qt.SmoothTransformation),
    )
    p.drawPixmap(pad + (tw + gap) * 2, pad + label, ko_pm)
    p.end()
    canvas.save(str(out))
    print(f"\n  → {out}")

    stream.close()
    win.close()
    spin(0.1)
    print(f"\n结果：通过 {PASS} / 失败 {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
