"""本地模型翻译引擎：Ollama / OpenAI 兼容接口 / 内置 llama.cpp（GGUF）。"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from ..i18n import tr
from .base import (
    LANG_NAMES_EN,
    BaseEngine,
    TranslationError,
    default_prompt,
    render_prompt,
    strict_prompt_suffix,
)
from .glossary import entries_from, format_terms_block, pick_terms
from .llama_local import MANAGER, resolve_server

# 混元翻译模型（Hy-MT）等专用翻译模型训练时用的是英文提示，
# 用官方句式能明显提升小模型的译文质量。
_EN_LANG_NAMES = LANG_NAMES_EN


# 混元翻译模型（Hy-MT）等专用翻译模型训练时用的是官方模板：
# 中文原文用中文模板（ZHXX），其它源语言用英文模板（XXXX）。
# 用错模板时小模型容易输出空内容或照抄原文。
_CN_LANG_NAMES = {
    "zh": "中文",
    "en": "英语",
    "ja": "日语",
    "ko": "韩语",
    "ru": "俄语",
    "fr": "法语",
    "de": "德语",
    "es": "西班牙语",
    "pt": "葡萄牙语",
    "th": "泰语",
    "vi": "越南语",
    "ar": "阿拉伯语",
}


class _LLMEngine(BaseEngine):
    """提示词可控的大模型引擎：支持自定义提示词与「严格模式」重试。"""

    supports_strict = True

    def _prompt(self, target: str, source: str = "") -> str:
        custom = (self.cfg.prompt or "").strip()
        if custom:
            text = render_prompt(custom, target)
        else:
            text = default_prompt(target)
        if self.strict:
            text += strict_prompt_suffix(target)
        return text

    def _glossary_block(self, text: str, source: str, target: str) -> str:
        """把这句话真正命中的术语拼成提示词前缀；没命中就返回空串（省 token）。"""
        if not source or not target or source == target:
            return ""
        custom = (self.cfg.prompt or "").strip()
        pairs = pick_terms(
            text,
            source,
            target,
            entries_from(getattr(self.cfg, "glossary", None)),
            # 用户自带提示词时不再塞内置术语，避免和自定义指令打架；
            # 但术语库里的自定义条目是用户明确要的，照样生效。
            builtin=bool(getattr(self.cfg, "local_terms", True)) and not custom,
            use_user=bool(getattr(self.cfg, "glossary_enabled", True)),
        )
        return format_terms_block(pairs, source)

    def _messages(self, text: str, target: str, source: str = "") -> list[dict[str, str]]:
        prompt = self._glossary_block(text, source, target) + self._prompt(target, source)
        return [
            {"role": "system", "content": prompt},
            {"role": "user", "content": text},
        ]


class OllamaEngine(_LLMEngine):
    provider = "ollama"
    needs_key = False

    def validate(self) -> str | None:
        if not self.cfg.ollama_url.strip():
            return "未填写 Ollama 地址"
        if not self.cfg.ollama_model.strip():
            return "未填写模型名称"
        return None

    async def translate(self, session: Any, text: str, source: str, target: str) -> str:
        base = self.cfg.ollama_url.strip().rstrip("/")
        if not base.startswith("http"):
            base = "http://" + base
        payload = {
            "model": self.cfg.ollama_model.strip(),
            "messages": self._messages(text, target, source),
            "stream": False,
            "options": {"temperature": float(self.cfg.temperature)},
        }
        try:
            async with session.post(
                f"{base}/api/chat", json=payload, timeout=self.cfg.timeout
            ) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200:
                    raise TranslationError(f"Ollama HTTP {resp.status}: {data}")
        except TranslationError:
            raise
        except asyncio.TimeoutError as exc:
            raise TranslationError("Ollama 请求超时（首次加载模型可能较慢，可调大超时）") from exc
        except Exception as exc:  # noqa: BLE001
            raise TranslationError(f"无法连接 Ollama（{base}）：{exc}") from exc
        message = (data.get("message") or {}).get("content") or ""
        if not message:
            raise TranslationError("Ollama 未返回内容")
        return self._clean(message)


class OpenAICompatEngine(_LLMEngine):
    provider = "openai"
    needs_key = False

    def validate(self) -> str | None:
        if not self.cfg.openai_base_url.strip():
            return "未填写接口地址"
        if not self.cfg.openai_model.strip():
            return "未填写模型名称"
        return None

    async def translate(self, session: Any, text: str, source: str, target: str) -> str:
        base = self.cfg.openai_base_url.strip().rstrip("/")
        if not base.startswith("http"):
            base = "http://" + base
        url = base + ("/chat/completions" if base.endswith("/v1") else "/v1/chat/completions")
        headers = {"Content-Type": "application/json"}
        if self.cfg.openai_key.strip():
            headers["Authorization"] = f"Bearer {self.cfg.openai_key.strip()}"
        payload = {
            "model": self.cfg.openai_model.strip(),
            "messages": self._messages(text, target, source),
            "temperature": float(self.cfg.temperature),
            "stream": False,
        }
        try:
            async with session.post(
                url, json=payload, headers=headers, timeout=self.cfg.timeout
            ) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200:
                    detail = data.get("error", {}).get("message") if isinstance(data, dict) else ""
                    raise TranslationError(f"HTTP {resp.status} {detail or ''}".strip())
        except TranslationError:
            raise
        except asyncio.TimeoutError as exc:
            raise TranslationError("本地模型请求超时") from exc
        except Exception as exc:  # noqa: BLE001
            raise TranslationError(f"无法连接本地模型服务（{base}）：{exc}") from exc
        choices = data.get("choices") or []
        if not choices:
            raise TranslationError("本地模型未返回内容")
        content = (choices[0].get("message") or {}).get("content") or ""
        if not content:
            raise TranslationError("本地模型返回内容为空")
        return self._clean(content)


class DeepSeekEngine(_LLMEngine):
    """DeepSeek 官方接口（OpenAI 兼容协议）。

    base 默认 https://api.deepseek.com，直接拼 /chat/completions；
    用户填 .../v1 时也兼容（DeepSeek 两种写法都收）。
    """

    provider = "deepseek"
    needs_key = True

    def validate(self) -> str | None:
        if not self.cfg.deepseek_key.strip():
            return "未填写 DeepSeek API Key"
        if not self.cfg.deepseek_model.strip():
            return "未填写模型名称（如 deepseek-chat）"
        return None

    async def translate(self, session: Any, text: str, source: str, target: str) -> str:
        base = (self.cfg.deepseek_base_url or "https://api.deepseek.com").strip().rstrip("/")
        if not base.startswith("http"):
            base = "https://" + base
        url = base + "/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.cfg.deepseek_key.strip()}",
        }
        payload = {
            "model": self.cfg.deepseek_model.strip() or "deepseek-chat",
            "messages": self._messages(text, target, source),
            "temperature": float(self.cfg.temperature),
            "stream": False,
        }
        try:
            async with session.post(
                url, json=payload, headers=headers, timeout=self.cfg.timeout
            ) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200:
                    detail = ""
                    if isinstance(data, dict):
                        detail = (data.get("error") or {}).get("message") or data.get("message") or ""
                    raise TranslationError(f"DeepSeek HTTP {resp.status} {detail}".strip())
        except TranslationError:
            raise
        except asyncio.TimeoutError as exc:
            raise TranslationError("DeepSeek 请求超时（可调大超时或换 deepseek-chat）") from exc
        except Exception as exc:  # noqa: BLE001
            raise TranslationError(f"无法连接 DeepSeek（{url}）：{exc}") from exc
        choices = data.get("choices") or []
        if not choices:
            raise TranslationError("DeepSeek 未返回内容（请检查 API Key 与余额）")
        content = (choices[0].get("message") or {}).get("content") or ""
        if not content:
            raise TranslationError("DeepSeek 返回内容为空")
        return self._clean(content)


class LlamaLocalEngine(_LLMEngine):
    """本地 GGUF 模型：内置 llama.cpp 的 llama-server 直连（OpenAI 兼容接口）。

    用户拖入 / 选中 .gguf 即可，无需安装 Ollama 或 CUDA；首次翻译时自动
    拉起随包的 llama-server（Vulkan 后端，可用显卡加速），之后常驻复用。
    """

    provider = "llama_local"
    needs_key = False

    def _messages(self, text: str, target: str, source: str = "") -> list[dict[str, str]]:
        """Hy-MT2 官方用法：**没有 system 提示词**，指令与原文放在同一条 user 消息里。"""
        head = self._glossary_block(text, source, target) + self._prompt(target, source)
        return [{"role": "user", "content": f"{head}\n\n{text}"}]

    def _prompt(self, target: str, source: str = "") -> str:
        custom = (self.cfg.prompt or "").strip()
        if custom:
            text = render_prompt(custom, target)
            if self.strict:
                text += strict_prompt_suffix(target)
            return text
        if source == "zh":
            # 中文原文走官方 ZHXX 模板，小模型最稳，也最不容易返回空
            name = _CN_LANG_NAMES.get(target, target)
            text = f"将以下文本翻译为{name}，注意只需要输出翻译后的结果，不要额外解释："
            if self.strict:
                text += f"只输出{name}译文，不要照抄原文，不要附加说明。"
            return text
        name = _EN_LANG_NAMES.get(target, target)
        if self.strict:
            # 非中文原文用官方英文模板；严格模式也用英文，避免破坏模型格式
            return (
                f"Translate the following segment into {name}. "
                "Only output the translation, never copy the source text, "
                "and add no explanation."
            )
        return (
            f"Translate the following segment into {name}, "
            "without additional explanation."
        )

    def validate(self) -> str | None:
        path = (getattr(self.cfg, "local_model_path", "") or "").strip()
        if not path:
            return "请选择本地模型文件（.gguf）"
        if not Path(path).is_file():
            return f"模型文件不存在：{path}"
        if resolve_server(self.cfg) is None:
            return "未找到 llama-server 推理程序（应随包在 assets/llama/ 下）"
        return None

    async def translate(self, session: Any, text: str, source: str, target: str) -> str:
        try:
            base = await asyncio.to_thread(MANAGER.ensure_started, self.cfg)
        except RuntimeError as exc:
            raise TranslationError(str(exc)) from exc
        payload = {
            "model": "local",
            "messages": self._messages(text, target, source),
            "temperature": float(self.cfg.temperature),
            # Hy-MT2 官方推荐的采样参数（top_p 0.6 / top_k 20 / 重复惩罚 1.05）
            "top_p": 0.6,
            "top_k": 20,
            "repeat_penalty": 1.05,
            "max_tokens": 512,
            "stream": False,
        }
        # 本地推理首句可能赶上模型加载，给足超时
        timeout = max(60.0, float(self.cfg.timeout))
        try:
            async with session.post(
                f"{base}/v1/chat/completions", json=payload, timeout=timeout
            ) as resp:
                data = await resp.json(content_type=None)
                if resp.status != 200:
                    detail = ""
                    if isinstance(data, dict):
                        detail = (data.get("error") or {}).get("message") or ""
                    raise TranslationError(
                        f"本地模型 HTTP {resp.status} {detail}".strip()
                    )
        except TranslationError:
            raise
        except asyncio.TimeoutError as exc:
            raise TranslationError(
                "本地模型响应超时（可调低并发，或换更小的模型）"
            ) from exc
        except Exception as exc:  # noqa: BLE001
            raise TranslationError(f"本地模型请求失败：{exc}") from exc
        choices = data.get("choices") or []
        if not choices:
            raise TranslationError("本地模型未返回内容")
        content = (choices[0].get("message") or {}).get("content") or ""
        if not content:
            raise TranslationError("本地模型返回内容为空")
        return self._clean(content)


LOCAL_ENGINES = {
    "ollama": OllamaEngine,
    "openai": OpenAICompatEngine,
    "deepseek": DeepSeekEngine,
    "llama_local": LlamaLocalEngine,
}


def provider_label(provider: str) -> str:
    labels = {
        "google": "Google " + tr("btn.test")[0:0] + "Translate",
        "deepl": "DeepL",
        "baidu": tr("lang.zh") + " · Baidu",
        "youdao": tr("lang.zh") + " · Youdao",
        "ollama": "Ollama",
        "openai": "OpenAI Compatible",
        "deepseek": "DeepSeek",
        "llama_local": "Local GGUF · llama.cpp",
    }
    return labels.get(provider, provider)
