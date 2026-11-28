"""术语库：内置直播术语 + 用户自定义固定译法。

设计要点：

* 术语只在「原文里真的出现」时才拼进提示词。全量塞进去在小模型上会明显拖慢
  首字延迟，而直播弹幕大多只命中一两个词。
* 用户在设置里加的条目优先于内置条目（同一原文以用户为准）。
* 条目可以限定方向。留空表示任意方向，适合「Milu → ミル」这种两边都一样的名字。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Iterable

# 内置直播术语：官方 Hy-MT2 会把「主播」译成「アンカン」、「配信」译成
# 「传播工作」，先给几条对照能完全纠正（实测单句只多 0.08s）。
BUILTIN_TERMS: dict[tuple[str, str], tuple[tuple[str, str], ...]] = {
    ("zh", "ja"): (
        ("主播", "配信者"),
        ("开播", "配信開始"),
        ("直播", "ライブ配信"),
        ("弹幕", "コメント"),
        ("礼物", "ギフト"),
        ("关注", "フォロー"),
        ("上舰", "艦長登録"),
    ),
    ("ja", "zh"): (
        ("配信", "直播"),
        ("配信者", "主播"),
        ("コメント", "弹幕"),
        ("ギフト", "礼物"),
        ("フォロー", "关注"),
        ("艦長", "舰长"),
    ),
}

# 设置页「方向」下拉：(源语言, 目标语言, i18n 键)。空字符串表示不限。
DIRECTIONS: tuple[tuple[str, str, str], ...] = (
    ("", "", "gloss.dir_any"),
    ("zh", "ja", "gloss.dir_zh_ja"),
    ("ja", "zh", "gloss.dir_ja_zh"),
    ("zh", "en", "gloss.dir_zh_en"),
    ("en", "zh", "gloss.dir_en_zh"),
    ("ja", "en", "gloss.dir_ja_en"),
    ("en", "ja", "gloss.dir_en_ja"),
)

# 单句最多带多少条术语；再多对 1.8B 这种小模型的提示跟随反而有害
MAX_TERMS = 24


@dataclass
class GlossaryEntry:
    """一条术语：原文 → 指定译法。"""

    source: str = ""
    target: str = ""
    src_lang: str = ""      # 空 = 任意源语言
    dst_lang: str = ""      # 空 = 任意目标语言
    note: str = ""
    enabled: bool = True

    # ---------------- 序列化 ----------------
    @classmethod
    def from_dict(cls, data: Any) -> GlossaryEntry | None:
        if isinstance(data, cls):
            return data
        if not isinstance(data, dict):
            return None
        source = str(data.get("source") or "").strip()
        target = str(data.get("target") or "").strip()
        if not source or not target:
            return None
        return cls(
            source=source,
            target=target,
            src_lang=str(data.get("src_lang") or "").strip().lower(),
            dst_lang=str(data.get("dst_lang") or "").strip().lower(),
            note=str(data.get("note") or ""),
            enabled=bool(data.get("enabled", True)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "target": self.target,
            "src_lang": self.src_lang,
            "dst_lang": self.dst_lang,
            "note": self.note,
            "enabled": bool(self.enabled),
        }

    # ---------------- 匹配 ----------------
    def applies_to(self, source: str, target: str) -> bool:
        if self.src_lang and self.src_lang != source:
            return False
        if self.dst_lang and self.dst_lang != target:
            return False
        return True

    def found_in(self, text_cf: str) -> bool:
        return bool(self.source) and self.source.casefold() in text_cf


def entries_from(values: Iterable[Any] | None) -> list[GlossaryEntry]:
    """把配置里的原始列表（dict / 对象混杂）转成条目列表，坏数据直接丢掉。"""
    result: list[GlossaryEntry] = []
    for item in values or []:
        entry = GlossaryEntry.from_dict(item)
        if entry is not None:
            result.append(entry)
    return result


def pick_terms(
    text: str,
    source: str,
    target: str,
    entries: Iterable[GlossaryEntry] | None = None,
    *,
    builtin: bool = True,
    use_user: bool = True,
    limit: int = MAX_TERMS,
) -> list[tuple[str, str]]:
    """挑出这句话真正用得上的术语，用户条目优先于内置条目。"""
    if not text or source == target:
        return []
    text_cf = text.casefold()
    seen: set[str] = set()
    picked: list[tuple[str, str]] = []

    def take(pairs: Iterable[tuple[str, str]]) -> None:
        for src, dst in pairs:
            if len(picked) >= limit:
                return
            if not src or not dst:
                continue
            key = src.casefold()
            if key in seen:
                continue
            if key not in text_cf:
                continue
            seen.add(key)
            picked.append((src, dst))

    if use_user:
        for entry in entries or ():
            if len(picked) >= limit:
                break
            if entry.enabled and entry.applies_to(source, target):
                take(((entry.source, entry.target),))
    if builtin and len(picked) < limit:
        take(BUILTIN_TERMS.get((source, target), ()))
    return picked


def format_terms_block(pairs: Iterable[tuple[str, str]], source: str) -> str:
    """按官方句式拼术语块；块内语言与指令语言保持一致。"""
    pairs = list(pairs)
    if not pairs:
        return ""
    if source == "zh":
        lines = "\n".join(f"{a} 翻译成 {b}" for a, b in pairs)
        return f"参考下面的翻译：\n{lines}\n"
    lines = "\n".join(f"{a} translates to {b}" for a, b in pairs)
    return f"Reference the following translations:\n{lines}\n"


def glossary_signature(cfg: Any) -> str:
    """术语配置指纹，并进翻译缓存键：改了术语库，旧的缓存译文自动失效。"""
    parts: list[str] = []
    if bool(getattr(cfg, "glossary_enabled", True)):
        for entry in entries_from(getattr(cfg, "glossary", None)):
            if not entry.enabled:
                continue
            parts.append(
                f"{entry.src_lang}>{entry.dst_lang}:{entry.source}={entry.target}"
            )
    if bool(getattr(cfg, "local_terms", True)):
        parts.append("builtin")
    if not parts:
        return ""
    joined = "|".join(sorted(parts))
    return hashlib.md5(joined.encode("utf-8")).hexdigest()[:8]


def builtin_entries() -> list[GlossaryEntry]:
    """把内置术语转成可编辑条目，供设置页「载入内置术语」用。"""
    result: list[GlossaryEntry] = []
    for (src, dst), pairs in BUILTIN_TERMS.items():
        for source, target in pairs:
            result.append(GlossaryEntry(source, target, src, dst, note="内置"))
    return result


_VALID_DIRS = {f"{src}>{dst}": (src, dst) for src, dst, _key in DIRECTIONS}
_HEADER_WORDS = {"source", "target", "direction", "note", "原文", "译文", "指定译法", "方向", "备注"}


def parse_glossary_text(text: str) -> list[GlossaryEntry]:
    """解析导入内容：每行「原文<Tab>译文[<Tab>方向[<Tab>备注]]」。

    兼容逗号与「原文=译文」两种写法；表头行、空行、# 注释自动跳过。
    """
    entries: list[GlossaryEntry] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "\t" in line:
            parts = [part.strip() for part in line.split("\t")]
        elif "," in line:
            parts = [part.strip() for part in line.split(",")]
        elif "=" in line:
            parts = [part.strip() for part in line.split("=", 1)]
        else:
            continue
        if len(parts) < 2 or not parts[0] or not parts[1]:
            continue
        if parts[0].casefold() in _HEADER_WORDS and parts[1].casefold() in _HEADER_WORDS:
            continue  # 表头
        src_lang, dst_lang = _VALID_DIRS.get(parts[2] if len(parts) > 2 else "", ("", ""))
        note = parts[3] if len(parts) > 3 else ""
        entries.append(GlossaryEntry(parts[0], parts[1], src_lang, dst_lang, note, True))
    return entries


def format_glossary_tsv(entries: Iterable[GlossaryEntry]) -> str:
    """导出成 TSV（带表头），Excel 直接可读。"""
    lines = ["source\ttarget\tdirection\tnote"]
    for entry in entries:
        lines.append(
            f"{entry.source}\t{entry.target}\t"
            f"{entry.src_lang}>{entry.dst_lang}\t{entry.note}"
        )
    return "\n".join(lines) + "\n"
