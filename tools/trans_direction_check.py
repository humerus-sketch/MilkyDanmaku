"""翻译判向自检：一条弹幕翻成什么语言、这条译文进哪些窗口。

规则（分窗开启时，v1.6.40 起）：
  日语弹幕        → 中文译文：只进推流窗（本地主窗保留日语原文，不再翻译）
  中文 / 英文弹幕 → 日文译文：只进本地主窗，观众端只留原文
两个窗口的译文集合互不相交，一条弹幕至多在一个窗口里多一行译文。
一条弹幕只翻一次，方向由原文语言决定（TranslationService._plan）。

用法：python tools/trans_direction_check.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import AppConfig  # noqa: E402
from app.translate.base import guess_language  # noqa: E402
from app.translate.manager import TranslationService  # noqa: E402
from app.ui.renderer import trans_windows  # noqa: E402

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


def service(**kwargs) -> TranslationService:
    cfg = AppConfig().translation
    for key, value in kwargs.items():
        setattr(cfg, key, value)
    return TranslationService(cfg, Path(tempfile.mkdtemp()))


def main() -> int:
    svc = service(split_windows=True, target_lang="zh_ja")

    print("=== A 原文语言 → 译文语言（分窗模式）===")
    cases = [
        ("这个游戏的画面也太好看了吧！", "zh", "ja"),
        ("初次见面的观众欢迎！", "zh", "ja"),
        ("初見です、よろしくお願いします！", "ja", "zh"),
        ("このゲーム、めっちゃ面白い", "ja", "zh"),
        ("nice stream bro", "en", "ja"),
        ("gg wp that was insane", "en", "ja"),
    ]
    for text, want_src, want_lang in cases:
        got_src = guess_language(text)
        plan = svc._plan(text)  # noqa: SLF001
        check(
            f"{text[:14]}… → {want_lang}",
            got_src == want_src and plan == (want_src, want_lang),
            f"识别 {got_src}，判向 {plan}",
        )

    print("\n=== B 译文语言 → 窗口（两窗互不相交）===")
    check("中文译文只进推流窗", trans_windows("zh") == ("stream",), str(trans_windows("zh")))
    check("日文译文只进本地主窗", trans_windows("ja") == ("main",), str(trans_windows("ja")))
    check("没有译文 → 不进任何窗口", trans_windows("") == (), str(trans_windows("")))

    print("\n=== C 组合矩阵：原文 → 译文 → 窗口 ===")
    matrix = [
        ("这个游戏的画面也太好看了吧！", "ja", ("main",)),
        ("初見です、よろしくお願いします！", "zh", ("stream",)),
        ("nice stream bro", "ja", ("main",)),
    ]
    for text, want_lang, want_windows in matrix:
        plan = svc._plan(text)  # noqa: SLF001
        lang = plan[1] if plan else ""
        check(
            f"{text[:12]}… → {lang} 进 {'+'.join(want_windows)}",
            lang == want_lang and trans_windows(lang) == want_windows,
            f"判向 {plan}，窗口 {trans_windows(lang)}",
        )

    print("\n=== D 分窗关闭时沿用配置的目标语言 ===")
    svc_off = service(split_windows=False, target_lang="en")
    check(
        "中文 → 英语",
        svc_off._plan("这个游戏太好看了") == ("auto", "en"),  # noqa: SLF001
        str(svc_off._plan("这个游戏太好看了")),  # noqa: SLF001
    )
    svc_mutual = service(split_windows=False, target_lang="zh_ja")
    check("互译模式：日语 → 中文", svc_mutual._plan("初見です") == ("ja", "zh"), str(svc_mutual._plan("初見です")))  # noqa: SLF001
    check("互译模式：英文跳过（非分窗不硬塞方向）", svc_mutual._plan("nice stream bro") is None)  # noqa: SLF001

    print("\n=== E 默认配置 ===")
    d = AppConfig().translation
    check("译文分窗默认开启", d.split_windows)
    check("默认目标语言是中日互译", d.target_lang == "zh_ja", d.target_lang)

    print(f"\n结果：通过 {PASS} / 失败 {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
