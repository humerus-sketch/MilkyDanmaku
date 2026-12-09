"""DMJ v1 的只读 WebSocket 客户端和展示事件适配。"""
from __future__ import annotations

import asyncio
import json
import math
import random
import re
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from ipaddress import ip_address
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import aiohttp

from ..config import DEFAULT_FEED_HOST
from ..models import (
    KIND_DANMAKU,
    KIND_ENTER,
    KIND_GIFT,
    KIND_GUARD,
    KIND_SUPER_CHAT,
    ChatBackfill,
    DanmakuMessage,
    DmjPageEvent,
    SuperChatDeletion,
)
from ..utils.bilibili_images import bilibili_image_url
from ..utils.logger import get_logger
from .dmj_history import ChatHistoryCursor, HistoryAnchor, history_lines, retry_after_seconds, sequence_number

log = get_logger("feed.dmj")

EVENTS_PATH = "/dmj/v1/events"
_HANDSHAKE_TIMEOUT = 12
_READY_TIMEOUT = 6
_HEARTBEAT_SECONDS = 20
_MAX_FRAME_BYTES = 512 * 1024
_MAX_SEEN = 4096
_MAX_IMAGE_URL_LENGTH = 2048
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43,128}\Z")
_EVENT_KINDS = {
    "chat": KIND_DANMAKU,
    "chat-mirror": KIND_DANMAKU,
    "gift": KIND_GIFT,
    "sc": KIND_SUPER_CHAT,
    "guard": KIND_GUARD,
    "room-enter": KIND_ENTER,
}
_GUARD_NAMES = {1: "总督", 2: "提督", 3: "舰长"}


class DmjFeedError(Exception):
    """可直接显示和记录的连接失败，避免暴露请求内容。"""

    def __init__(
        self,
        message: str,
        reason: str,
        *,
        retryable: bool = False,
        code: int | None = None,
        retry_after: float = 0,
        probe_code: str = "",
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.retryable = retryable
        self.code = code
        self.retry_after = retry_after
        self.probe_code = probe_code

    def details(self) -> dict[str, Any]:
        detail: dict[str, Any] = {
            "message": str(self),
            "reason": self.reason,
            "retryable": self.retryable,
        }
        if self.code is not None:
            detail["code"] = self.code
        if self.probe_code:
            detail["probeCode"] = self.probe_code
        return detail


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    if "%" in host:
        return False
    try:
        address = ip_address(host)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    return mapped.is_loopback if mapped is not None else address.is_loopback


def dmj_events_url(url: str) -> str:
    """校验传输方式，并确定唯一的 DMJ 事件地址。"""
    value = (url or "").strip()
    if not value:
        raise DmjFeedError("请填写 DMJ 服务地址", "configuration")
    has_scheme = "://" in value
    if not has_scheme:
        value = "wss://" + value
    try:
        parts = urlsplit(value)
        host = parts.hostname
        port = parts.port
        if (
            parts.scheme not in ("ws", "wss", "http", "https")
            or not host
            or any(ch.isspace() or ord(ch) < 32 for ch in value)
            or "\\" in value
            or parts.username is not None
            or parts.password is not None
            or "?" in value
            or "#" in value
            or parts.path not in ("", "/", EVENTS_PATH, EVENTS_PATH + "/")
            or port == 0
        ):
            raise ValueError
    except ValueError:
        raise DmjFeedError("请填写 DMJ 服务根地址或 /dmj/v1/events 地址", "configuration") from None
    if parts.scheme in ("ws", "http") and host != DEFAULT_FEED_HOST and not _is_loopback(host):
        raise DmjFeedError(
            "此 DMJ 地址需要使用 WSS 或 HTTPS", "configuration", probe_code="insecure_transport"
        )
    use_plain_ws = parts.scheme in ("ws", "http") or (not has_scheme and host == DEFAULT_FEED_HOST)
    scheme = "ws" if use_plain_ws else "wss"
    return urlunsplit((scheme, parts.netloc, EVENTS_PATH, "", ""))


def dmj_endpoint(url: str, token: str) -> tuple[str, str]:
    endpoint = dmj_events_url(url)
    token = (token or "").strip()
    if not token:
        raise DmjFeedError("请填写房间绑定后发放的 DMJ 接收令牌", "configuration", probe_code="missing_token")
    if not _TOKEN.fullmatch(token):
        raise DmjFeedError("DMJ 接收令牌格式不正确", "configuration")
    return endpoint, token


def _handshake_error(exc: aiohttp.WSServerHandshakeError) -> DmjFeedError:
    code = exc.status
    if code in (401, 403):
        return DmjFeedError("DMJ 接收令牌未获授权，请核对房间绑定与令牌", "authentication", code=code)
    if code == 429:
        retry_after = exc.headers.get("Retry-After", "") if exc.headers else ""
        return DmjFeedError(
            "DMJ 接收连接数已达上限，稍后重试",
            "rate_limited",
            retryable=True,
            code=code,
            retry_after=retry_after_seconds(retry_after),
        )
    if code == 408 or 500 <= code <= 599:
        return DmjFeedError("DMJ 暂时无法建立连接", "transport", retryable=True, code=code)
    return DmjFeedError("DMJ WebSocket 握手失败，请核对服务地址", "protocol", code=code)


def _decode(frame: aiohttp.WSMessage) -> dict[str, Any] | None:
    if frame.type != aiohttp.WSMsgType.TEXT:
        return None
    try:
        value = json.loads(frame.data)
    except (ValueError, RecursionError):
        return None
    if not isinstance(value, dict) or type(value.get("version")) is not int or value["version"] != 1:
        return None
    return value


def _instance_id(frame: dict[str, Any]) -> str:
    value = frame.get("instanceId")
    return value if isinstance(value, str) and len(value) <= 256 and value.strip() else ""


def _status(frame: dict[str, Any]) -> dict[str, Any] | None:
    instance_id = _instance_id(frame)
    online = frame.get("online")
    if not instance_id or type(online) is not bool:
        return None
    return {"online": online, "instanceId": instance_id, "serverTime": sequence_number(frame.get("serverTime"))}


async def _reject_redirect(_session, _context, _params) -> None:
    raise DmjFeedError("DMJ 服务地址发生跳转，请填写最终地址", "configuration")


@asynccontextmanager
async def _connect(
    url: str, token: str, on_upgrade: Callable[[], None] | None = None
) -> AsyncIterator[tuple[aiohttp.ClientSession, aiohttp.ClientWebSocketResponse, dict[str, Any]]]:
    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(_reject_redirect)
    async with aiohttp.ClientSession(
        headers={"Authorization": f"Bearer {token}", "User-Agent": "MilkyDanmaku/dmj-v1"},
        timeout=aiohttp.ClientTimeout(total=None, sock_connect=_HANDSHAKE_TIMEOUT),
        trace_configs=[trace],
    ) as session:
        try:
            ws = await asyncio.wait_for(
                session.ws_connect(
                    url,
                    heartbeat=_HEARTBEAT_SECONDS,
                    autoping=True,
                    max_msg_size=_MAX_FRAME_BYTES,
                ),
                timeout=_HANDSHAKE_TIMEOUT,
            )
        except aiohttp.WSServerHandshakeError as exc:
            raise _handshake_error(exc) from None
        except aiohttp.ClientSSLError:
            raise DmjFeedError("无法验证 DMJ 服务的 TLS 证书", "configuration") from None
        except aiohttp.InvalidURL:
            raise DmjFeedError("DMJ 服务地址格式不正确", "configuration") from None
        except asyncio.TimeoutError:
            raise DmjFeedError("连接 DMJ 服务超时", "transport", retryable=True, probe_code="timeout") from None
        except (aiohttp.ClientError, OSError):
            raise DmjFeedError("暂时无法连接 DMJ 服务", "transport", retryable=True) from None

        try:
            if on_upgrade is not None:
                on_upgrade()
            try:
                first = await asyncio.wait_for(ws.receive(), timeout=_READY_TIMEOUT)
            except asyncio.TimeoutError:
                raise DmjFeedError(
                    "已连接但未收到 DMJ 就绪消息", "transport", retryable=True, probe_code="timeout"
                ) from None
            if first.type in (
                aiohttp.WSMsgType.CLOSE,
                aiohttp.WSMsgType.CLOSING,
                aiohttp.WSMsgType.CLOSED,
                aiohttp.WSMsgType.ERROR,
            ):
                raise DmjFeedError("DMJ 在就绪前关闭了连接", "transport", retryable=True)
            ready = _decode(first)
            status = _status(ready) if ready is not None and ready.get("type") == "ready" else None
            if status is None:
                raise DmjFeedError("服务未返回有效的 DMJ v1 就绪消息", "protocol")
            yield session, ws, status
        finally:
            try:
                await asyncio.wait_for(ws.close(), timeout=1)
            except (aiohttp.ClientError, OSError, asyncio.TimeoutError):
                pass


async def probe_dmj(url: str, token: str) -> tuple[bool, str, bool | None]:
    """只确认鉴权、协议和采集状态，无需等到有新弹幕。"""
    try:
        endpoint, token = dmj_endpoint(url, token)
        async with _connect(endpoint, token) as (_, _, ready):
            return True, "ready", ready["online"]
    except DmjFeedError as exc:
        default_code = {
            "authentication": "auth_failed",
            "configuration": "invalid_config",
            "protocol": "invalid_protocol",
            "rate_limited": "rate_limited",
            "transport": "connection_failed",
        }
        return False, exc.probe_code or default_code[exc.reason], None
    except asyncio.TimeoutError:
        return False, "timeout", None
    except (aiohttp.ClientError, OSError):
        return False, "connection_failed", None


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _number(value: Any) -> float:
    if isinstance(value, bool):
        return 0.0
    try:
        result = float(value)
    except (OverflowError, TypeError, ValueError):
        return 0.0
    return result if math.isfinite(result) and result >= 0 else 0.0


def _count(value: Any) -> int:
    if type(value) is int:
        return value if value >= 0 else 0
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 30:
        return int(value)
    return 0


def _event_id(value: Any) -> str:
    if type(value) is int:
        return str(value)
    if isinstance(value, str) and len(value) <= 256:
        return value.strip()
    return ""


_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
# Kana letters (including half-width katakana) distinguish text from punctuation.
_KANA = re.compile(r"[ぁ-ゖゝ-ゟァ-ヺヽ-ヿｦ-ｯｱ-ﾝ]")
_EMOTE_LABEL = re.compile(r"[\[［][^\[\]［］\r\n]{1,48}[\]］]")
_KEYCAP = re.compile(r"[#*0-9]\ufe0f?\u20e3")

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


def _translation_language(text: str) -> str:
    """Select a legacy primary subtitle language when DMJ omitted its language tag."""
    sample = text[:200]
    kana = len(_KANA.findall(sample))
    if not kana:
        return "zh"
    han = len(_CJK.findall(sample))
    if not han or any(h in sample for h in _JA_HINTS):
        return "ja"
    if kana <= 2 and any(h in sample for h in _ZH_HINTS):
        return "zh"
    return "ja" if kana >= 4 or (kana >= 2 and kana * 2 >= han) else "zh"


def _untagged_japanese_body(text: str) -> bool:
    if _translation_language(text) == "ja":
        return True
    # Short untagged comments such as 大好き or 食べ物 have just one kana.
    # Keep isolated の in Chinese slang and shared kanji-only strings ambiguous.
    sample = text[:200]
    return any(k != "の" for k in _KANA.findall(sample)) and not any(h in sample for h in _ZH_HINTS)


def _image_url(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > _MAX_IMAGE_URL_LENGTH:
        return ""
    if "\\" in value or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return ""
    try:
        parts = urlsplit("https:" + value if value.startswith("//") else value)
        port = parts.port
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username is not None
            or parts.password is not None
            or not parts.path.strip("/")
            or port == 0
        ):
            return ""
    except ValueError:
        return ""
    return value


def _avatar_url(data: dict[str, Any], raw: dict[str, Any]) -> str:
    profile = raw.get("user_info")
    user_face = profile.get("uface") if isinstance(profile, dict) else None
    for candidate in (data.get("avatar"), data.get("uface"), raw.get("uface"), user_face):
        url = bilibili_image_url(candidate)
        if url:
            return url
    return ""


def subtitle_values(data: dict[str, Any]) -> tuple[dict[str, str], str, str]:
    translations: dict[str, str] = {}
    values = data.get("translations")
    if isinstance(values, dict):
        for language in ("zh", "ja"):
            text = _text(values.get(language))
            if text:
                translations[language] = text

    primary = _text(data.get("translation"))
    language = _text(data.get("translationLanguage"))
    if primary:
        if language in ("zh", "ja"):
            translations.setdefault(language, primary)
        else:
            matching = [target for target, text in translations.items() if text == primary]
            language = matching[0] if len(matching) == 1 else _translation_language(primary)
    elif translations:
        if language not in translations:
            language = "ja" if "ja" in translations else "zh"
        primary = translations[language]
    return translations, primary, language


def window_subtitle(data: dict[str, Any], target: str | None) -> tuple[str, str]:
    """Return the caption and language selected for this window (None uses the primary)."""
    values, primary, language = subtitle_values(data)
    if target is None:
        return primary, language
    if values:
        return values.get(target, ""), target
    return (primary if language == target else ""), target


def japanese_narration(data: dict[str, Any], split_windows: bool) -> str:
    """Read Japanese message content shown on the streamer card, in display order."""
    original = _text(data.get("text"))
    body = original
    source = _text(data.get("language")).lower().replace("_", "-").partition("-")[0]
    # Native image messages can contain ordinary text next to a bracketed emote.
    if data.get("emote") or data.get("emojiImgUrl"):
        body = _EMOTE_LABEL.sub(" ", body).strip()
    body = _KEYCAP.sub("", body).strip()
    lines: list[str] = []
    if any(ch.isalnum() for ch in body):
        # An explicit source tag also covers Japanese written entirely in kanji.
        # Without a tag, shared Han characters cannot distinguish Japanese from Chinese.
        untagged = source in ("", "und")
        if source == "ja" or (untagged and _untagged_japanese_body(body)):
            lines.append(body)

    caption, target = window_subtitle(data, "ja" if split_windows else None)
    if caption == original:
        caption = body  # The card suppresses an identical subtitle.
    if target == "ja" and caption not in lines and any(ch.isalnum() for ch in caption):
        lines.append(caption)
    return "\n".join(lines)


def _set_translations(msg: DanmakuMessage, data: dict[str, Any]) -> None:
    msg.translations, primary, language = subtitle_values(data)
    if primary:
        msg.translated = primary
        msg.trans_lang = language
        msg.translate_state = 2


def _set_display_id(msg: DanmakuMessage, event_type: str, data: dict[str, Any]) -> None:
    if not msg.instance_id:
        return
    if msg.sequence:
        msg.msg_id = f"ext-{msg.instance_id}:chat:sequence:{msg.sequence}"
        return
    event_id = _event_id(data.get("id"))
    index_type = "id"
    if not event_id and msg.sc_id:
        event_id, index_type = msg.sc_id, "sc-id"
    if event_id:
        msg.msg_id = f"ext-{msg.instance_id}:{event_type}:{index_type}:{event_id}"


def map_dmj_event(frame: dict[str, Any]) -> DanmakuMessage | SuperChatDeletion | None:
    """将 DMJ 的展示和撤回事件转换为 Qt 可传递的消息模型。"""
    event_type = frame.get("type")
    data = frame.get("data")
    if not isinstance(event_type, str) or not isinstance(data, dict):
        return None
    instance_id = _instance_id(frame)
    if event_type == "sc-delete":
        values = data.get("scIds")
        if not instance_id or not isinstance(values, list):
            return None
        sc_ids = tuple(dict.fromkeys(value for item in values if (value := _event_id(item))))
        return SuperChatDeletion(instance_id, sc_ids, frame) if sc_ids else None

    kind = _EVENT_KINDS.get(event_type)
    if kind is None:
        return None
    text = _text(data.get("text"))
    emoji_img_url = _image_url(data.get("emojiImgUrl")) if kind == KIND_DANMAKU else ""
    gift_name = ""
    gift_count = 0
    platform = frame.get("platform")
    raw = platform.get("data") if isinstance(platform, dict) else None
    if not isinstance(raw, dict) or event_type == "chat-mirror":
        raw = {}
    guard_level = _count(data.get("level") if kind == KIND_GUARD else raw.get("guard_level"))
    if guard_level not in _GUARD_NAMES:
        guard_level = _count(raw.get("guard_level"))
    if guard_level not in _GUARD_NAMES:
        guard_level = 0
    if kind == KIND_GIFT:
        gift_name = _text(data.get("giftName")) or text
        gift_count = _count(data.get("count")) or 1
        text = text or gift_name
    elif kind == KIND_GUARD:
        gift_name = _GUARD_NAMES.get(guard_level) or text or "大航海"
        gift_count = _count(data.get("count"))
        text = text or gift_name
    elif kind == KIND_ENTER:
        text = text or "进入直播间"
    if not text and not emoji_img_url:
        return None

    msg = DanmakuMessage(
        kind=kind,
        raw=frame,
        username=_text(data.get("name")) if event_type != "chat-mirror" else "",
        face=_avatar_url(data, raw) if event_type != "chat-mirror" else "",
        content=text,
        gift_name=gift_name,
        gift_count=gift_count,
        guard_level=guard_level,
        emoji_img_url=emoji_img_url,
        instance_id=instance_id,
        sc_id=_event_id(data.get("scId")) if kind == KIND_SUPER_CHAT else "",
        sequence=sequence_number(data.get("sequence")) if kind == KIND_DANMAKU else 0,
    )
    medal_name = _text(raw.get("fans_medal_name"))
    medal_level = _count(raw.get("fans_medal_level"))
    wearing_medal = raw.get("fans_medal_wearing_status")
    if medal_name and medal_level > 0 and wearing_medal not in (False, 0, "0"):
        msg.medal_name = medal_name
        msg.medal_level = medal_level
    timestamp = _number(frame.get("serverTime")) / 1000
    if kind == KIND_GIFT:
        msg.gift_icon_url = (
            bilibili_image_url(data.get("giftIcon")) or bilibili_image_url(raw.get("gift_icon"))
        )
        if data.get("paid") not in (False, 0, "0"):
            gift_price = data.get("rPrice")
            if gift_price is None:
                gift_price = data.get("price")
            msg.gift_price = _number(gift_price) / 1000
    elif kind == KIND_SUPER_CHAT:
        msg.sc_price = _number(data.get("amount"))
        # DMJ 投影给毫秒，旧消息里的平台 end_time 仍是 Unix 秒。
        expires_at = _number(data.get("endsAt")) / 1000 or _number(raw.get("end_time"))
        if expires_at:
            remaining = expires_at - (timestamp or time.time())
            if remaining <= 0:
                return None
            msg.sc_deadline = time.monotonic() + remaining
    _set_display_id(msg, event_type, data)
    if timestamp and abs(timestamp - time.time()) < 3600:
        msg.timestamp = timestamp
    _set_translations(msg, data)
    return msg


class DmjFeedClient:
    def __init__(
        self,
        url: str,
        token: str,
        on_event: Callable[[DanmakuMessage | SuperChatDeletion | ChatBackfill | DmjPageEvent], None],
        on_status: Callable[[str, dict[str, Any]], None],
        *,
        include_page_events: bool = False,
        max_delay: int = 30,
        history_cursor: ChatHistoryCursor | None = None,
        backfill_state: Callable[[], tuple[int, float | None]] | None = None,
    ) -> None:
        self._url = url
        self._token = token
        self._on_event = on_event
        self._include_page_events = include_page_events
        self._on_status = on_status
        self._max_delay = max(3, int(max_delay))
        self._history = history_cursor if history_cursor is not None else ChatHistoryCursor()
        self._get_backfill_state = backfill_state or (lambda: (0, None))
        self._seen: OrderedDict[tuple[str, str, str], None] = OrderedDict()
        self.frames = 0
        self.messages = 0

    async def run(self) -> None:
        try:
            url, token = dmj_endpoint(self._url, self._token)
        except DmjFeedError as exc:
            self._on_status("error", exc.details())
            return

        backoff = 1
        while True:
            self._on_status("connecting", {})
            connected_at = None
            try:
                async with _connect(url, token, self._waiting_ready) as (session, ws, ready):
                    connected_at = time.monotonic()
                    await self._read_connection(session, ws, url, ready)
                error = DmjFeedError("DMJ 事件连接已断开", "transport", retryable=True)
            except DmjFeedError as exc:
                error = exc
            except (aiohttp.ClientError, OSError, asyncio.TimeoutError):
                error = DmjFeedError("DMJ 事件连接已断开", "transport", retryable=True)

            self._on_status("error", error.details())
            if not error.retryable:
                return
            if connected_at is not None and time.monotonic() - connected_at >= self._max_delay:
                backoff = 1
            delay = max(error.retry_after, backoff) + random.uniform(0, 0.8)
            self._on_status("reconnecting", {"delay": math.ceil(delay)})
            await asyncio.sleep(delay)
            backoff = min(self._max_delay, backoff * 2)

    def _waiting_ready(self) -> None:
        self._on_status("waiting_ready", {})

    async def _read_connection(
        self,
        session: aiohttp.ClientSession,
        ws: aiohttp.ClientWebSocketResponse,
        url: str,
        ready: dict[str, Any],
    ) -> None:
        request_revision, cleared_at = self._get_backfill_state()
        self._apply_status("ready", ready)
        instance_id = ready["instanceId"]
        anchor = self._history.anchor
        task = None
        if anchor is not None:
            reconnect_time = ready["serverTime"]
            if cleared_at is not None:
                # 用本次 ready 作为时钟参照，下次重连也不补清屏之前的历史。
                elapsed_ms = int(max(0.0, time.monotonic() - cleared_at) * 1000)
                clear_time = reconnect_time - elapsed_ms
                if clear_time > anchor.server_time:
                    # 清屏后的缺口从时间边界算，旧序号不再作为截断依据。
                    anchor = HistoryAnchor(0, clear_time)
                    self._history.anchor = anchor
            task = asyncio.create_task(
                self._backfill(session, url, instance_id, anchor, reconnect_time, request_revision)
            )
        try:
            async for frame in ws:
                self._handle_frame(frame)
                if task is not None and self._history.instance_id != instance_id:
                    task.cancel()
        finally:
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def _backfill(
        self,
        session: aiohttp.ClientSession,
        url: str,
        instance_id: str,
        anchor: HistoryAnchor,
        reconnect_time: int,
        request_revision: int,
    ) -> None:
        def current() -> bool:
            return (
                self._history.instance_id == instance_id
                and self._get_backfill_state()[0] == request_revision
            )

        result = await history_lines(session, url, instance_id, anchor, reconnect_time, current)
        if not current():
            if self._history.anchor is anchor:
                self._history.anchor = None
            return
        if result is None:
            log.warning("DMJ 弹幕回补未完成，保留回补起点供下次重连使用")
            return

        messages: list[DanmakuMessage] = []
        for _, row in sorted(result.rows.items()):
            message = map_dmj_event({
                "version": 1,
                "type": "chat",
                "instanceId": instance_id,
                "serverTime": row.get("completedAt"),
                "data": row,
            })
            if isinstance(message, DanmakuMessage) and self._history.claim(message.sequence, live=False):
                messages.append(message)
        self._history.anchor = None
        log.debug("DMJ 弹幕回补完成，可合并 %d 条", len(messages))
        # 空批次也确认回补成功，GUI 据此清除手动重连时使用的旧起点。
        self._on_event(
            ChatBackfill(instance_id, tuple(messages), result.truncated, request_revision)
        )

    def _apply_status(self, state: str, detail: dict[str, Any]) -> None:
        instance_id = detail["instanceId"]
        if instance_id != self._history.instance_id:
            self._seen.clear()
        self._history.apply_status(state, instance_id, detail["serverTime"])
        self._on_status(state, detail)

    def _handle_frame(self, frame: aiohttp.WSMessage) -> None:
        self.frames += 1
        event = _decode(frame)
        if event is None:
            return
        if event.get("type") == "status":
            status = _status(event)
            if status is not None:
                self._apply_status("status", status)
            return
        if _instance_id(event) != self._history.instance_id:
            return
        event_type, data = event.get("type"), event.get("data")
        if not isinstance(event_type, str) or not event_type or event_type == "ready" or not isinstance(data, dict):
            return
        message = map_dmj_event(event)
        if message is None and not self._include_page_events:
            return

        # 只有普通或跨房弹幕进入历史游标。无 ID 的即时事件逐条派发。
        sequence = sequence_number(data.get("sequence")) if event_type in ("chat", "chat-mirror") else 0
        if sequence:
            if not self._history.claim(sequence):
                return
        elif event_type != "sc-delete":
            id_field = "id"
            event_id = _event_id(data.get(id_field))
            if not event_id and event_type == "sc":
                id_field = "scId"
                event_id = _event_id(data.get(id_field))
            if event_id:
                key = (event_type, id_field, event_id)
                if key in self._seen:
                    return
                self._seen[key] = None
                if len(self._seen) > _MAX_SEEN:
                    self._seen.popitem(last=False)
        if event_type != "sc-delete":
            self.messages += 1
        self._on_event(message if message is not None else DmjPageEvent(event))
