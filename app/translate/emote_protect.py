"""弹幕表情保护：翻译前把 `[表情]` / 表情包占位符换成保护标记，翻完再换回来。

B 站把表情写成正文里的 `[鬼魂]`、`[doge]` 这类占位符，渲染层按占位符换成图片。
如果直接把这些占位符丢给翻译引擎，轻则被翻成外语（`[鬼魂]` → `[ghost]`）导致
译文里露出方括号文字，重则整条弹幕语义被带偏。这里做两件事：

1. `mask_emotes`：把命中的占位符换成 `[[E0]]` 形式的标记，并记下顺序；
2. `restore_emotes`：把译文里的标记（容忍模型改动括号 / 加空格）换回原占位符，
   渲染层就能照常显示表情图（含表情包大图）。

标记丢了（模型把它吞了）也不会丢表情——剩下的按原顺序补在译文末尾。
"""

from __future__ import annotations

import re
from typing import Iterable

# 正文里的表情占位符：一个方括号，里面 1~40 个非方括号字符
EMOTE_RE = re.compile(r"\[[^\[\]\n]{1,40}\]")

# 保护标记。用双方括号 + 数字，翻译引擎基本原样保留；
# 部分模型会改成单括号、全角括号或加空格，还原时统一兼容。
_TOKEN = "[[E{}]]"
_TOKEN_RE = re.compile(
    r"[\[［【〔]\s*[\[［【〔]?\s*[EＥe]?\s*(\d{1,2})\s*[\]］】〕](?:\s*[\]］】〕])?"
)


def emote_keys(emotes: Iterable | dict | None) -> list[str]:
    """从 msg.emotes（dict）或占位符列表里取出需要保护的表情键。"""
    if not emotes:
        return []
    if isinstance(emotes, dict):
        values = list(emotes.keys())
    else:
        values = list(emotes)
    return [str(v) for v in values if v]


def mask_emotes(text: str, emotes: Iterable | dict | None) -> tuple[str, list[str]]:
    """把正文里的表情占位符换成保护标记。

    返回 `(待翻译文本, 按顺序记录的表情占位符)`。没有命中时原样返回、列表为空。
    """
    if not text or not emotes:
        return text, []
    keys = set(emote_keys(emotes))
    if not keys:
        return text, []
    used: list[str] = []

    def _repl(match: re.Match) -> str:
        key = match.group(0)
        if key not in keys:
            return key
        token = _TOKEN.format(len(used))
        used.append(key)
        return token

    masked = EMOTE_RE.sub(_repl, text)
    return masked, used


def restore_emotes(text: str, used: list[str]) -> str:
    """把译文里的保护标记换回原表情占位符。

    标记被模型改写（`[E0]` / `【E0】` / 全角）也能认；被吞掉的按原顺序补在末尾。
    """
    text = text or ""
    if not used:
        return text
    restored: set[int] = set()

    def _repl(match: re.Match) -> str:
        index = int(match.group(1))
        if 0 <= index < len(used) and index not in restored:
            restored.add(index)
            return used[index]
        return match.group(0)

    result = _TOKEN_RE.sub(_repl, text)
    missing = [key for i, key in enumerate(used) if i not in restored]
    if missing:
        # 模型把标记吞了：为免表情图整条消失，按原顺序补回末尾
        result = result.rstrip() + "".join(missing)
    return result


def has_translatable_text(masked: str) -> bool:
    """去掉保护标记和表情占位符后是否还剩可翻译的文字。

    用于判断「纯表情弹幕」：只发表情、纯 emoji、纯标点都不该生成译文行。
    没解析到图片地址的表情（`[未知表情]`）也算表情——它整条就是一个方括号词，
    翻出来只会是一行无意义的括号文字。
    """
    left = _TOKEN_RE.sub(" ", masked or "")
    left = EMOTE_RE.sub(" ", left)
    return bool(re.search(r"\w", left))


def strip_emotes(text: str, emotes: Iterable | dict | None) -> str:
    """去掉表情占位符后的纯文字（用于语言识别 / 长度判断）。"""
    masked, _ = mask_emotes(text, emotes)
    return _TOKEN_RE.sub(" ", masked)


__all__ = [
    "EMOTE_RE",
    "emote_keys",
    "mask_emotes",
    "restore_emotes",
    "has_translatable_text",
    "strip_emotes",
]
