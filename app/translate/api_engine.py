"""在线翻译 API 引擎：Google / DeepL / 百度 / 有道。"""

from __future__ import annotations

import asyncio
import hashlib
import random
import time
import urllib.parse
from typing import Any

from .base import (
    BAIDU_CODES,
    DEEPL_CODES,
    GOOGLE_CODES,
    YOUDAO_CODES,
    BaseEngine,
    TranslationError,
)


class GoogleEngine(BaseEngine):
    """Google 翻译免费接口（无需 Key）。"""

    provider = "google"
    needs_key = False

    ENDPOINTS = [
        "https://translate.googleapis.com/translate_a/single",
        "https://translate.google.com/translate_a/single",
    ]
    # 说明：translate.google.cn 已于 2022 年停止服务（固定返回 404），
    # 留在列表里只会多等一次，还把「连不上」误报成「HTTP 404」，所以去掉。

    def validate(self) -> str | None:
        return None

    async def translate(self, session: Any, text: str, source: str, target: str) -> str:
        params = {
            "client": "gtx",
            "sl": GOOGLE_CODES.get(source, "auto"),
            "tl": GOOGLE_CODES.get(target, target),
            "dt": "t",
            "q": text,
        }
        endpoints = self.ENDPOINTS
        if self.cfg.google_endpoint.strip():
            endpoints = [self.cfg.google_endpoint.strip()] + self.ENDPOINTS
        last_error = ""
        saw_response = False  # 有没有拿到过任何 HTTP 响应（区分「连不上」与「服务报错」）
        for url in endpoints:
            try:
                async with session.get(url, params=params, timeout=self.cfg.timeout) as resp:
                    saw_response = True
                    if resp.status != 200:
                        last_error = f"HTTP {resp.status}"
                        continue
                    payload = await resp.json(content_type=None)
                segments = payload[0] if payload and isinstance(payload, list) else []
                result = "".join(seg[0] for seg in segments if seg and seg[0])
                if result:
                    return self._clean(result)
                last_error = "返回内容为空"
            except asyncio.TimeoutError:
                last_error = "请求超时"
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
        if not saw_response:
            # 全是超时 / 连接失败：给出能照着做的提示，而不是一句 "请求超时"
            raise TranslationError(
                "连不上 Google 翻译（域名超时或被网络拦住了）。"
                "国内网络请改用百度 / 有道，或在「接口地址」里填一个可用的 Google 镜像。"
            )
        raise TranslationError(last_error or "Google 翻译请求失败")


class DeepLEngine(BaseEngine):
    provider = "deepl"
    needs_key = True

    def validate(self) -> str | None:
        if not self.cfg.deepl_key.strip():
            return "未填写 DeepL API Key"
        return None

    async def translate(self, session: Any, text: str, source: str, target: str) -> str:
        host = "api-free.deepl.com" if self.cfg.deepl_free else "api.deepl.com"
        url = f"https://{host}/v2/translate"
        data = {"text": text, "target_lang": DEEPL_CODES.get(target, target.upper())}
        if source and source != "auto" and source in DEEPL_CODES:
            data["source_lang"] = DEEPL_CODES[source].split("-")[0]
        headers = {"Authorization": f"DeepL-Auth-Key {self.cfg.deepl_key.strip()}"}
        try:
            async with session.post(url, data=data, headers=headers, timeout=self.cfg.timeout) as resp:
                payload = await resp.json(content_type=None)
                if resp.status != 200:
                    message = payload.get("message") if isinstance(payload, dict) else ""
                    raise TranslationError(message or f"HTTP {resp.status}")
        except asyncio.TimeoutError as exc:
            raise TranslationError("DeepL 请求超时") from exc
        except TranslationError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise TranslationError(f"DeepL 请求失败：{exc}") from exc
        translations = payload.get("translations") or []
        if not translations:
            raise TranslationError("DeepL 未返回译文")
        return self._clean(translations[0].get("text", ""))


class BaiduEngine(BaseEngine):
    provider = "baidu"
    needs_key = True

    def validate(self) -> str | None:
        if not self.cfg.baidu_appid.strip() or not self.cfg.baidu_key.strip():
            return "未填写百度翻译 APP ID / 密钥"
        return None

    async def translate(self, session: Any, text: str, source: str, target: str) -> str:
        url = "https://fanyi-api.baidu.com/api/trans/vip/translate"
        salt = str(int(time.time() * 1000))
        appid = self.cfg.baidu_appid.strip()
        key = self.cfg.baidu_key.strip()
        sign = hashlib.md5((appid + text + salt + key).encode("utf-8")).hexdigest()
        params = {
            "q": text,
            "from": BAIDU_CODES.get(source, "auto"),
            "to": BAIDU_CODES.get(target, "en"),
            "appid": appid,
            "salt": salt,
            "sign": sign,
        }
        try:
            async with session.get(url, params=params, timeout=self.cfg.timeout) as resp:
                payload = await resp.json(content_type=None)
        except asyncio.TimeoutError as exc:
            raise TranslationError("百度翻译请求超时") from exc
        except Exception as exc:  # noqa: BLE001
            raise TranslationError(f"百度翻译请求失败：{exc}") from exc
        if payload.get("error_code"):
            raise TranslationError(f"百度翻译错误 {payload['error_code']}: {payload.get('error_msg', '')}")
        results = payload.get("trans_result") or []
        if not results:
            raise TranslationError("百度翻译未返回译文")
        return self._clean("\n".join(item.get("dst", "") for item in results))


class YoudaoEngine(BaseEngine):
    provider = "youdao"
    needs_key = True

    def validate(self) -> str | None:
        if not self.cfg.youdao_appid.strip() or not self.cfg.youdao_key.strip():
            return "未填写有道翻译应用 ID / 密钥"
        return None

    async def translate(self, session: Any, text: str, source: str, target: str) -> str:
        url = "https://openapi.youdao.com/api"
        appid = self.cfg.youdao_appid.strip()
        key = self.cfg.youdao_key.strip()
        salt = str(random.randint(10000, 99999))
        curtime = str(int(time.time()))
        sign = hashlib.sha256(
            (appid + _truncate(text) + salt + curtime + key).encode("utf-8")
        ).hexdigest()
        params = {
            "q": text,
            "from": YOUDAO_CODES.get(source, "auto"),
            "to": YOUDAO_CODES.get(target, "en"),
            "appKey": appid,
            "salt": salt,
            "sign": sign,
            "signType": "v3",
            "curtime": curtime,
        }
        try:
            async with session.post(url, data=params, timeout=self.cfg.timeout) as resp:
                payload = await resp.json(content_type=None)
        except asyncio.TimeoutError as exc:
            raise TranslationError("有道翻译请求超时") from exc
        except Exception as exc:  # noqa: BLE001
            raise TranslationError(f"有道翻译请求失败：{exc}") from exc
        code = str(payload.get("errorCode", "0"))
        if code != "0":
            raise TranslationError(f"有道翻译错误码 {code}")
        translations = payload.get("translation") or []
        if not translations:
            raise TranslationError("有道翻译未返回译文")
        return self._clean(str(translations[0]))


def _truncate(text: str) -> str:
    if len(text) <= 20:
        return text
    return text[:10] + str(len(text)) + text[-10:]


API_ENGINES = {
    "google": GoogleEngine,
    "deepl": DeepLEngine,
    "baidu": BaiduEngine,
    "youdao": YoudaoEngine,
}

__all__ = ["API_ENGINES", "GoogleEngine", "DeepLEngine", "BaiduEngine", "YoudaoEngine",
           "urllib"]
