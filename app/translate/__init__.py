"""翻译子系统。"""

from .base import (
    MUTUAL_ZH_JA,
    BaseEngine,
    TranslationError,
    default_prompt,
    guess_language,
    is_mutual,
    resolve_langs,
    should_translate,
)
from .manager import ALL_ENGINES, TranslationService, describe_engine

__all__ = [
    "BaseEngine",
    "TranslationError",
    "default_prompt",
    "guess_language",
    "should_translate",
    "resolve_langs",
    "is_mutual",
    "MUTUAL_ZH_JA",
    "ALL_ENGINES",
    "TranslationService",
    "describe_engine",
]
