"""翻译引擎抽象层与语言工具。"""

from __future__ import annotations

import re
from typing import Any

from ..config import TranslationConfig
from ..i18n import get_language, tr

# 目标语言代码（内部统一）
LANG_CODES = ["zh", "en", "ja", "ko", "ru", "fr", "de", "es", "pt", "th", "vi", "ar"]

# 伪目标语言：中日互译。选中后按每条弹幕的源语言自动决定方向
# （中文→日语、日语→中文），非中日文本跳过。
MUTUAL_ZH_JA = "zh_ja"
LANG_CODES_WITH_MUTUAL = LANG_CODES + [MUTUAL_ZH_JA]

# 各服务商的语言代码映射
GOOGLE_CODES = {
    "zh": "zh-CN", "en": "en", "ja": "ja", "ko": "ko", "ru": "ru", "fr": "fr",
    "de": "de", "es": "es", "pt": "pt", "th": "th", "vi": "vi", "ar": "ar", "auto": "auto",
}
DEEPL_CODES = {
    "zh": "ZH", "en": "EN-US", "ja": "JA", "ko": "KO", "ru": "RU", "fr": "FR",
    "de": "DE", "es": "ES", "pt": "PT-BR", "ar": "AR",
}
BAIDU_CODES = {
    "zh": "zh", "en": "en", "ja": "jp", "ko": "kor", "ru": "ru", "fr": "fra",
    "de": "de", "es": "spa", "pt": "pt", "th": "th", "vi": "vie", "ar": "ara", "auto": "auto",
}
YOUDAO_CODES = {
    "zh": "zh-CHS", "en": "en", "ja": "ja", "ko": "ko", "ru": "ru", "fr": "fr",
    "de": "de", "es": "es", "pt": "pt", "th": "th", "vi": "vi", "ar": "ar", "auto": "auto",
}


class TranslationError(Exception):
    """翻译失败（可直接展示给用户的消息）。"""


def default_prompt(target_lang: str) -> str:
    """内置翻译提示词（跟随界面语言）。"""
    target_name = tr(f"lang.{target_lang}") if target_lang in LANG_CODES else target_lang
    if get_language() == "ja":
        return (
            f"あなたはプロのライブ配信コメント翻訳者です。ユーザーのテキストを{target_name}に翻訳してください。"
            "翻訳結果のみを出力し、説明・引用符・前置きは一切付けないでください。"
            "原文をそのままコピーせず、話し言葉のニュアンスとテンションを保ち、簡潔にしてください。"
        )
    return (
        f"你是一名专业的直播弹幕翻译。请把用户发送的内容翻译成{target_name}。"
        "只输出译文本身，不要任何解释、引号或前缀，也不要照抄原文。"
        "保留口语语气与情绪，尽量简短。"
    )


class BaseEngine:
    """翻译引擎基类。"""

    provider = "base"
    needs_key = True
    # 是否支持「严格模式」：重试时在提示词里强调只输出目标语言。
    # 只有提示词可控的大模型引擎才支持，机器翻译 API 没有提示词。
    supports_strict = False

    def __init__(self, cfg: TranslationConfig) -> None:
        self.cfg = cfg
        self.strict = False

    def validate(self) -> str | None:
        """配置是否完整，返回错误信息（None 表示可用）。"""
        return None

    async def translate(self, session: Any, text: str, source: str, target: str) -> str:
        raise NotImplementedError

    # ------------------------------------------------------------------
    @staticmethod
    def _clean(text: str) -> str:
        text = (text or "").strip()
        # 去掉模型常见的「译文：」前缀
        text = _PREFIX_RE.sub("", text)
        # 去掉模型常见的包裹引号
        if len(text) >= 2 and text[0] in "「\"'“" and text[-1] in "」\"'”":
            text = text[1:-1].strip()
        return text


_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_KANA = re.compile(r"[\u3040-\u30ff]")
_HANGUL = re.compile(r"[\uac00-\ud7af\u1100-\u11ff]")
_CYRILLIC = re.compile(r"[\u0400-\u04ff]")
_ARABIC = re.compile(r"[\u0600-\u06ff]")
_LATIN = re.compile(r"[A-Za-z]")
_PREFIX_RE = re.compile(r"^(?:译文|翻译结果|翻译|译文如下|Translation|Translated text)\s*[:：]\s*", re.I)

# 中文里常见的虚词 / 口语词。用来救「中文夹一个假名」被误判成日语的情况，
# ACG 直播间里「主播好可爱の」这种写法非常常见。
_ZH_HINTS = (
    "的", "了", "吗", "呢", "吧", "啊", "呀", "哦", "嗯", "这", "那", "很", "是",
    "我", "你", "他", "她", "不", "没", "就", "都", "也", "还", "要", "会", "能",
    "什么", "怎么", "为什么", "哈哈", "谢谢", "真的", "可以", "主播", "直播",
)
# 日语语法标记：出现这些基本可以确定是日语（中文不会出现「です」「ます」）
_JA_HINTS = (
    "です", "ます", "ません", "ました", "でした", "ください", "ですね", "だよ",
    "かな", "して", "している", "って", "けど", "ので", "ありがとう", "おやすみ",
    "すごい", "かわいい", "よろしく",
)


def guess_language(text: str) -> str:
    """粗略语言识别，用于「已是目标语言则跳过」和中日互译的方向判断。"""
    if not text:
        return "unknown"
    sample = text[:200]
    kana = len(_KANA.findall(sample))
    han = len(_CJK.findall(sample))
    hangul = len(_HANGUL.findall(sample))

    if kana and han:
        # 先看语法标记：日语假名助词 / 中文虚词，比单纯数比例可靠
        if any(h in sample for h in _JA_HINTS):
            return "ja"
        if any(h in sample for h in _ZH_HINTS) and kana <= 2:
            return "zh"
        # 日语句子里假名占比通常不低；中文夹一两个假名（の、w、あ）不能算日语
        if kana >= 2 and kana * 2 >= han:
            return "ja"
        if kana >= 4:
            return "ja"
        return "zh"
    if kana:
        return "ja"
    if han:
        return "zh"
    if hangul > 0:
        return "ko"
    if len(_CYRILLIC.findall(sample)) > 2:
        return "ru"
    if len(_ARABIC.findall(sample)) > 2:
        return "ar"
    if _LATIN.search(sample):
        return "en"
    return "unknown"


def should_translate(text: str, target: str) -> bool:
    """判断是否需要翻译：目标语言与检测语言一致时跳过纯文本。"""
    lang = guess_language(text)
    if lang == "unknown":
        return False
    return lang != target


def resolve_langs(text: str, source: str, target: str) -> tuple[str, str] | None:
    """把（源语言, 目标语言）解析为本次实际使用的 (source, target)。

    普通模式原样返回；中日互译模式（target == MUTUAL_ZH_JA）按文本语言定方向：
    中文→(zh, ja)、日语→(ja, zh)，其余语种返回 None 表示跳过。
    """
    if target != MUTUAL_ZH_JA:
        return source, target
    lang = guess_language(text)
    if lang == "zh":
        return "zh", "ja"
    if lang == "ja":
        return "ja", "zh"
    return None


def is_mutual(target: str) -> bool:
    """目标语言是否为中日互译模式。"""
    return target == MUTUAL_ZH_JA


# ----------------------------------------------------------------------
# 提示词渲染：自定义提示词里可用 {target} / {target_en} 自动替换目标语言
# ----------------------------------------------------------------------
LANG_NAMES_EN = {
    "zh": "Chinese",
    "en": "English",
    "ja": "Japanese",
    "ko": "Korean",
    "ru": "Russian",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "pt": "Portuguese",
    "th": "Thai",
    "vi": "Vietnamese",
    "ar": "Arabic",
}


def language_name(code: str, english: bool = False) -> str:
    """目标语言的显示名：默认跟随界面语言，english=True 用英文名。"""
    if english:
        return LANG_NAMES_EN.get(code, code)
    return tr(f"lang.{code}") if code in LANG_CODES else code


def render_prompt(template: str, target: str) -> str:
    """把自定义提示词里的 {target} / {target_en} 换成当前目标语言。

    普通模式 target 固定；中日互译模式下每条弹幕方向不同，靠变量才能写一句
    对两个方向都正确的提示词。
    """
    if not template:
        return template
    return (
        template.replace("{target_en}", language_name(target, english=True))
        .replace("{target}", language_name(target))
    )


def strict_prompt_suffix(target: str, english: bool = False) -> str:
    """「严格模式」追加的提示：把「只输出目标语言」说到模型必须照做。"""
    name = language_name(target, english=english)
    if english:
        return (
            f" Important: output {name} only. Never repeat or copy the source text, "
            "and never add explanations."
        )
    if get_language() == "ja":
        return f" 重要：出力は必ず{name}のみにしてください。原文をそのままコピーしないでください。"
    return f" 重要：输出必须完全是{name}，不要照抄原文，不要附加任何说明。"


def _squash(text: str) -> str:
    """归一化：去掉空白和标点，用于判断模型是否原样回显。"""
    return re.sub(r"[\s\W_]+", "", text or "", flags=re.UNICODE).lower()


# 表情占位符（[鬼魂] / [[E0]] / 【名字】）：判断译文语言前先剥掉，
# 否则中文字的表情名会把英文译文误判成中文。
_BRACKET_RE = re.compile(r"[\[［【〔][^\[\]［］【】〔〕\n]{0,40}[\]］】〕]")


def _strip_brackets(text: str) -> str:
    return _BRACKET_RE.sub(" ", text or "")


def is_untranslated(result: str, source_text: str, source: str, target: str) -> bool:
    """译文是否「没翻」——原样回显、或仍停留在原文语言。

    中日互译时最典型的失败是中文原文直接返回中文，译文行和原文一模一样。
    这里在展示前做一次校验，可疑就重试，避免把原文当译文显示。
    """
    text = (result or "").strip()
    if not text:
        return True
    plain = _strip_brackets(text)
    plain_source = _strip_brackets(source_text)
    squashed = _squash(plain)
    if squashed and squashed == _squash(plain_source):
        return True

    out_lang = guess_language(plain)
    # 目标语言的硬性要求：日文必须有假名、韩文必须有谚文、英文必须有拉丁字母
    if target == "ja" and not _KANA.search(plain):
        return True
    if target == "ko" and not _HANGUL.search(plain):
        return True
    if target == "en" and not _LATIN.search(plain):
        return True
    if target == "zh":
        if not _CJK.search(plain):
            return True
        # 目标是中文却返回日语（假名），说明方向翻了
        if out_lang == "ja":
            return True
    # 通用兜底：输出语言和原文一致、且不是目标语言
    if out_lang == source and out_lang != target and out_lang in {
        "zh", "ja", "ko", "en", "ru", "ar"
    }:
        return True
    return False
