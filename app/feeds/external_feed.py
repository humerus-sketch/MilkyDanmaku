"""外部事件流（WebSocket）接入。

对端只需满足两件事：一条 `wss://` 连接、每帧一个 JSON。

解析有两档，用哪个由有没有对照表决定：

- **有对照表**（`userdata/feed_schema.json`）：严格映射。字段路径写死，
  映射不上就判为无效帧并记一笔，绝不会"猜错之后静默变成空字符串"。
- **没对照表**：宽容猜测。从一组常见别名里挑正文、用户名、头像、事件类型，
  挑不到就退回「整帧当正文」，保证联调开局能看到东西。
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from typing import Any, Callable
from urllib.parse import urlencode

import aiohttp

from ..models import (
    KIND_DANMAKU,
    KIND_ENTER,
    KIND_GIFT,
    KIND_GUARD,
    KIND_SUPER_CHAT,
    DanmakuMessage,
)
from ..utils.logger import get_logger
from ..translate.base import guess_language
from .raw_log import RawRecorder
from .schema import FeedSchema

log = get_logger("feed")

MessageHandler = Callable[[DanmakuMessage], None]
StatusHandler = Callable[[str, dict[str, Any]], None]

# 正文 / 用户 / 头像 / 事件类型 的字段候选，按优先级排列
_TEXT_KEYS = (
    "content", "text", "message", "msg", "danmaku", "comment", "words", "body", "sentence",
)
_NAME_KEYS = (
    "username", "uname", "nickname", "nick", "user_name", "userName", "name", "sender_name",
)
_UID_KEYS = ("uid", "user_id", "userId", "mid", "sender_id")
_FACE_KEYS = ("face", "avatar", "avatar_url", "avatarUrl", "user_face", "head_url")
_TYPE_KEYS = ("type", "event", "kind", "cmd", "event_type", "eventType", "action")
# 对端如果已经翻好了，常见会放在这些字段里；没有就当它没翻
_TRANS_KEYS = (
    "translated", "translation", "trans", "trans_text", "translate",
    "translated_text", "target_text", "zh",
)
# 常见的事件外壳：真正的负载常被套一层
_WRAPPER_KEYS = ("data", "payload", "body", "event", "detail", "result", "content")

_KIND_BY_WORD = (
    ("super_chat", KIND_SUPER_CHAT),
    ("superchat", KIND_SUPER_CHAT),
    ("sc", KIND_SUPER_CHAT),
    ("gift", KIND_GIFT),
    ("present", KIND_GIFT),
    ("guard", KIND_GUARD),
    ("membership", KIND_GUARD),
    ("enter", KIND_ENTER),
    ("join", KIND_ENTER),
    ("danmaku", KIND_DANMAKU),
    ("chat", KIND_DANMAKU),
    ("comment", KIND_DANMAKU),
    ("message", KIND_DANMAKU),
)

# 只有类型标记和时间戳的帧，基本都是心跳，不该算「对照表映射失败」
_META_KEYS = {
    "type", "event", "kind", "cmd", "event_type", "eventType", "action",
    "op", "ts", "time", "timestamp", "id", "seq", "nonce", "ping", "pong",
}

# 鉴权方式设成 auto 时按这个顺序逐个试：常见的先试，最宽松的（不鉴权）放最后。
# 换服务器时不知道对方要哪种，试错比让用户猜要省事。
# 第二项是头名 / 参数名，留空表示用配置里的（头部默认 Authorization，参数默认 token）。
AUTO_AUTH_TRIES: tuple[tuple[str, str], ...] = (
    ("bearer", ""),
    ("query", "token"),
    ("query", "api_key"),
    ("header", "X-API-Key"),
    ("header", ""),
    ("first_frame", ""),
    ("none", ""),
)
# 兼容旧名字：自检脚本里按「模式名」看顺序
AUTO_AUTH_ORDER = tuple(mode for mode, _key in AUTO_AUTH_TRIES)


def _looks_like_meta(payload: Any) -> bool:
    if not isinstance(payload, dict) or len(payload) > 3:
        return False
    return set(payload) <= _META_KEYS


def normalize_ws_url(url: str) -> str:
    """把用户贴过来的地址换成合法的 ws 地址。

    联调时大家习惯复制浏览器地址栏里的 `https://…`，直接丢给 ws_connect
    会报 scheme 错误，这里统一转换，省得来回问。
    """
    text = (url or "").strip()
    if not text:
        return ""
    low = text.lower()
    if low.startswith("wss://") or low.startswith("ws://"):
        return text
    if low.startswith("https://"):
        return "wss://" + text[len("https://") :]
    if low.startswith("http://"):
        return "ws://" + text[len("http://") :]
    return "wss://" + text.lstrip("/")


def _first_str(data: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = data.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            text = str(value).strip()
            if text:
                return text
    return ""


def _first_int(data: dict[str, Any], keys: tuple[str, ...]) -> int:
    for key in keys:
        value = data.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            return value
        if isinstance(value, str) and value.strip().isdigit():
            return int(value.strip())
    return 0


def _nested(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def guess_kind(raw: dict[str, Any]) -> str:
    """从类型字段猜事件种类；猜不到就当普通弹幕。"""
    word = " ".join(
        str(raw.get(key) or "").lower() for key in _TYPE_KEYS
    ).strip()
    for needle, kind in _KIND_BY_WORD:
        if needle in word:
            return kind
    return KIND_DANMAKU


def unwrap(raw: dict[str, Any]) -> dict[str, Any]:
    """剥掉一层外壳：`{"type":"danmaku","data":{...}}` → 内层负载。

    只有当外层没有正文字段、内层有正文字段时才剥，避免把正文里的
    `data` 字段误当负载。
    """
    if _first_str(raw, _TEXT_KEYS):
        return raw
    for key in _WRAPPER_KEYS:
        inner = _nested(raw, key)
        if inner and _first_str(inner, _TEXT_KEYS):
            merged = dict(raw)
            merged.update(inner)
            return merged
    return raw


def parse_event(payload: Any, schema: FeedSchema | None = None) -> list[DanmakuMessage]:
    """一帧 → 0..n 条消息。数组按顺序展开，非 JSON / 空文本返回空列表。"""
    items = payload if isinstance(payload, list) else [payload]
    out: list[DanmakuMessage] = []
    for item in items:
        msg = parse_one(item, schema)
        if msg is not None:
            out.append(msg)
    return out


def _trans_lang_of(text: str) -> str:
    """对端推来的译文该进哪个窗口。

    默认当日语弹幕的中文译文（→ 推流窗）；真收到日语译文（中译日）也认得出来。
    """
    return "ja" if guess_language(text) == "ja" else "zh"


def _from_event(event: Any) -> DanmakuMessage:
    """对照表解析结果 → 统一消息结构。"""
    msg = DanmakuMessage(
        kind=event.kind,
        uid=event.uid,
        username=event.username,
        face=event.face,
        content=event.text,
    )
    if event.event_id:
        # 对端给了唯一 id 就别再靠「内容相同」去重：两人同时发「草」会被误吞
        msg.msg_id = f"ext-{event.event_id}"
    if event.translated:
        # 对端已经把译文一起推过来了，本机不必再翻一遍：省一次模型调用，
        # 也避免「它翻日文、我再翻一遍日文」这种叠字
        msg.translated = event.translated
        msg.translate_state = 2
        # 译文按语言分窗：中文译文给推流窗，日文译文给本地主窗
        msg.trans_lang = _trans_lang_of(event.translated)
    if event.timestamp > 0:
        # 对端时钟可能不准，偏一小时以上的时间戳不要，否则界面时间会很怪
        if abs(event.timestamp - time.time()) < 3600:
            msg.timestamp = event.timestamp
    msg.raw = event.raw if isinstance(event.raw, dict) else {}
    if event.kind == KIND_GIFT:
        msg.gift_name = event.gift_name or event.text
        msg.gift_count = event.gift_count or 1
        msg.gift_price = event.gift_price
    elif event.kind == KIND_SUPER_CHAT:
        msg.sc_price = event.sc_price
    elif event.kind == KIND_GUARD:
        msg.guard_level = event.guard_level or 3
        msg.gift_name = event.gift_name or event.text
        msg.gift_count = event.gift_count or 0
    return msg


def parse_one(item: Any, schema: FeedSchema | None = None) -> DanmakuMessage | None:
    if schema is not None:
        # 严格模式：不猜。对不上就是不认识的事件，交给上层计数
        if not isinstance(item, dict):
            return None
        event = schema.parse(item)
        return _from_event(event) if event is not None else None

    if isinstance(item, str):
        text = item.strip()
        return DanmakuMessage(kind=KIND_DANMAKU, username="", content=text) if text else None
    if not isinstance(item, dict):
        return None

    raw = unwrap(item)
    kind = guess_kind(raw)
    text = _first_str(raw, _TEXT_KEYS)

    user = _nested(raw, "user") or _nested(raw, "sender") or _nested(raw, "author")
    username = _first_str(raw, _NAME_KEYS) or _first_str(user, _NAME_KEYS)
    uid = _first_int(raw, _UID_KEYS) or _first_int(user, _UID_KEYS)
    face = _first_str(raw, _FACE_KEYS) or _first_str(user, _FACE_KEYS)

    # 礼物 / SC 的正文可能就是礼物名，别当成空帧丢掉
    if not text and kind in (KIND_GIFT, KIND_GUARD, KIND_SUPER_CHAT):
        text = _first_str(raw, ("gift_name", "giftName", "gift", "title", "name"))

    if not text:
        return None

    msg = DanmakuMessage(
        kind=kind,
        uid=uid,
        username=username,
        face=face,
        content=text,
    )
    msg.raw = raw if isinstance(raw, dict) else {}

    # 对端可能顺手把译文也推过来：认得出就用，认不出就等本机自己翻
    trans_text = _first_str(raw, _TRANS_KEYS)
    if trans_text and trans_text != text:
        msg.translated = trans_text
        msg.translate_state = 2
        msg.trans_lang = _trans_lang_of(trans_text)

    if kind == KIND_GIFT:
        msg.gift_name = _first_str(raw, ("gift_name", "giftName", "gift")) or text
        msg.gift_count = _first_int(raw, ("gift_count", "num", "count", "quantity")) or 1
    elif kind == KIND_SUPER_CHAT:
        price = raw.get("price") or raw.get("sc_price") or raw.get("amount")
        try:
            msg.sc_price = float(price) / (1000.0 if float(price) > 1000 else 1.0)
        except (TypeError, ValueError):
            msg.sc_price = 0.0
    elif kind == KIND_GUARD:
        msg.guard_level = _first_int(raw, ("guard_level", "guardLevel", "level")) or 3

    return msg


class ExternalFeedClient:
    """连一条外部 WebSocket 事件流，把每帧转成 DanmakuMessage。

    鉴权方式可选：Bearer 头 / 自定义头 / 查询参数 / 首帧发送 / 不鉴权。
    对端地址与 Token 都可能随联调变化，所以全部走配置，不在代码里写死。
    """

    def __init__(
        self,
        url: str,
        token: str = "",
        auth_mode: str = "bearer",
        header_name: str = "Authorization",
        on_message: MessageHandler | None = None,
        on_status: StatusHandler | None = None,
        auto_reconnect: bool = True,
        max_delay: int = 30,
        schema: FeedSchema | None = None,
        recorder: RawRecorder | None = None,
    ) -> None:
        self.url = normalize_ws_url(url)
        self.token = (token or "").strip()
        self.auth_mode = (auth_mode or "bearer").strip().lower()
        self.header_name = (header_name or "Authorization").strip() or "Authorization"
        self.on_message = on_message
        self.on_status = on_status
        self.auto_reconnect = auto_reconnect
        self.max_delay = max(3, int(max_delay))
        # 有对照表就走严格映射，没有就宽容猜测
        self.schema = schema
        self.recorder = recorder
        self._stop_event: asyncio.Event | None = None
        self.last_error = ""
        self.frames = 0
        self.messages = 0
        self.schema_misses = 0
        self._miss_samples = 0
        self._seen: dict[str, float] = {}
        # auto 模式下的试错游标：连上过一次就锁定，重连不再从头试
        self._auth_candidates = self._build_auth_candidates()
        self._auth_index = 0
        self._auth_locked = False

    # ------------------------------------------------------------------
    def _build_auth_candidates(self) -> list[tuple[str, str]]:
        if self.auth_mode != "auto":
            return [(self.auth_mode, "")]
        if not self.token:
            # 没令牌就没什么可试的，别白撞几次 401
            return [("none", "")]
        return list(AUTO_AUTH_TRIES)

    @property
    def active_auth_mode(self) -> str:
        return self._auth_try[0]

    @property
    def active_auth_label(self) -> str:
        mode, key = self._auth_try
        return f"{mode}:{key}" if key else mode

    @property
    def _auth_try(self) -> tuple[str, str]:
        return self._auth_candidates[self._auth_index]

    def _advance_auth(self) -> bool:
        """换成下一种鉴权方式，返回是否还有得试。"""
        if self.auth_mode != "auto" or self._auth_locked:
            return False
        if self._auth_index + 1 >= len(self._auth_candidates):
            return False
        self._auth_index += 1
        return True

    # ------------------------------------------------------------------
    def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()

    @property
    def stopped(self) -> bool:
        return self._stop_event is not None and self._stop_event.is_set()

    def _emit_status(self, state: str, **detail: Any) -> None:
        if self.on_status:
            try:
                self.on_status(state, detail)
            except Exception:  # noqa: BLE001
                pass

    def _emit_message(self, msg: DanmakuMessage) -> None:
        if self.on_message:
            try:
                self.on_message(msg)
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------
    def _request_parts(self) -> tuple[str, dict[str, str], dict[str, str], dict[str, Any] | None]:
        """按（当前生效的）鉴权方式算出 (url, headers, params, 首帧内容)。"""
        headers: dict[str, str] = {"User-Agent": "MilkyDanmaku/feed"}
        params: dict[str, str] = {}
        hello: dict[str, Any] | None = None
        token = self.token
        mode, key = self._auth_try

        if not token:
            return self.url, headers, params, None

        if mode == "bearer":
            headers["Authorization"] = f"Bearer {token}"
        elif mode == "header":
            headers[key or self.header_name] = token
        elif mode == "query":
            default = "token" if self.header_name == "Authorization" else self.header_name
            params[key or default] = token
        elif mode == "first_frame":
            hello = {"type": "auth", "token": token, "api_key": token}
        return self.url, headers, params, hello

    async def run(self) -> None:
        """连接 → 收帧 → 断线退避重连，直到 stop()。"""
        if not self.url:
            self._emit_status("error", message="未填写外部事件流地址")
            return
        self._stop_event = asyncio.Event()
        backoff = 1
        while not self.stopped:
            try:
                await self._connect_once()
                backoff = 1
            except asyncio.CancelledError:
                raise
            except aiohttp.WSServerHandshakeError as exc:
                # auto 模式：401/403 多半是猜错鉴权方式，立刻换下一种重试，
                # 不进退避——不然用户要干等好几轮才轮到对的那一种。
                if exc.status in (401, 403) and self._advance_auth():
                    log.info("鉴权方式换成 %s 再试", self.active_auth_label)
                    self._emit_status(
                        "auth_retry", message=self.active_auth_label, code=exc.status
                    )
                    continue
                self.last_error = f"握手失败 {exc.status}"
                hint = ""
                if exc.status in (401, 403):
                    hint = "（鉴权被拒：核对 Token / 鉴权方式；若地址是 CDN 中转，也可能是它限制了你所在地区）"
                self._emit_status("error", message=self.last_error + hint, code=exc.status)
                # 一轮全试完了：下次重连从头再来，免得一直卡在「不鉴权」那一种上
                if self.auth_mode == "auto" and not self._auth_locked:
                    self._auth_index = 0
            except Exception as exc:  # noqa: BLE001
                self.last_error = f"{type(exc).__name__}: {exc}"
                self._emit_status("error", message=self.last_error)
            if self.stopped or not self.auto_reconnect:
                break
            delay = min(self.max_delay, backoff) + random.uniform(0, 0.8)
            self._emit_status("reconnecting", delay=int(delay))
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
            backoff = min(self.max_delay, backoff * 2)
        self._emit_status("disconnected")

    async def _connect_once(self) -> None:
        url, headers, params, hello = self._request_parts()
        if params:
            joiner = "&" if "?" in url else "?"
            url = f"{url}{joiner}{urlencode(params)}"

        timeout = aiohttp.ClientTimeout(total=None, sock_connect=12, sock_read=None)
        self._emit_status("connecting", url=url)
        async with aiohttp.ClientSession(
            headers=headers, timeout=timeout, connector=aiohttp.TCPConnector(limit=4)
        ) as session:
            async with session.ws_connect(
                url, heartbeat=None, autoping=True, max_msg_size=0, compress=0
            ) as ws:
                # 连上了就说明这套鉴权是对的：锁定它，重连不用再从头试一遍
                if not self._auth_locked:
                    self._auth_locked = True
                    if self.auth_mode == "auto":
                        log.info("外部事件流鉴权方式确定为 %s", self.active_auth_label)
                self._emit_status(
                    "connected", url=url, auth_mode=self.active_auth_label
                )
                if hello is not None:
                    body = json.dumps(hello, ensure_ascii=False)
                    await ws.send_str(body)
                    if self.recorder is not None:
                        self.recorder.write(body, "out")

                pinger = asyncio.ensure_future(self._ping_loop(ws))
                try:
                    await self._read_loop(ws)
                finally:
                    pinger.cancel()

    async def probe_once(self, seconds: float = 5.0) -> tuple[bool, str, str]:
        """一次性试连，给设置里的「测试连接」用。

        返回 (是否连上, 结果说明, 首帧样例)。连上但没数据也算成功，
        因为对方可能只在有人发弹幕时才推。

        auto 模式下会把几种鉴权方式都试一遍，并报告是哪一种连上的——
        用户不用自己去猜对端要 Bearer 还是 URL 参数。
        """
        if self.auth_mode != "auto":
            return await self._probe_once(seconds)

        tried: list[str] = []
        for index in range(len(self._auth_candidates)):
            self._auth_index = index
            label = self.active_auth_label
            # 前面几种只等握手，最后一次才留满时间等数据
            budget = min(2.5, seconds) if index < len(self._auth_candidates) - 1 else seconds
            ok, message, sample = await self._probe_once(budget)
            if ok:
                if index == 0:
                    return True, message, sample
                return True, f"{message}（鉴权方式自动选中：{label}）", sample
            tried.append(label)
        return False, "几种鉴权方式都试过了，都没连上：" + "、".join(tried), ""

    async def _probe_once(self, seconds: float = 5.0) -> tuple[bool, str, str]:
        url, headers, params, hello = self._request_parts()
        if not url:
            return False, "未填写地址", ""
        if params:
            joiner = "&" if "?" in url else "?"
            url = f"{url}{joiner}{urlencode(params)}"
        timeout = aiohttp.ClientTimeout(total=seconds + 8, sock_connect=10)
        try:
            async with aiohttp.ClientSession(
                headers=headers, timeout=timeout, connector=aiohttp.TCPConnector(limit=2)
            ) as session:
                async with session.ws_connect(
                    url, autoping=True, max_msg_size=0, compress=0
                ) as ws:
                    if hello is not None:
                        await ws.send_str(json.dumps(hello, ensure_ascii=False))
                    deadline = asyncio.get_event_loop().time() + seconds
                    while asyncio.get_event_loop().time() < deadline:
                        try:
                            frame = await asyncio.wait_for(ws.receive(), timeout=1.5)
                        except asyncio.TimeoutError:
                            continue
                        if frame.type == aiohttp.WSMsgType.TEXT:
                            return True, "已连上，收到数据", str(frame.data)[:400]
                        if frame.type == aiohttp.WSMsgType.BINARY:
                            return True, "已连上，收到数据", frame.data.decode("utf-8", "replace")[:400]
                        if frame.type in (
                            aiohttp.WSMsgType.CLOSE,
                            aiohttp.WSMsgType.CLOSING,
                            aiohttp.WSMsgType.CLOSED,
                            aiohttp.WSMsgType.ERROR,
                        ):
                            return True, "已连上，但对方主动关闭了连接", ""
                    return True, "已连上（这段时间没有推送）", ""
        except aiohttp.WSServerHandshakeError as exc:
            if exc.status in (401, 403):
                return (
                    False,
                    f"鉴权被拒（HTTP {exc.status}）：Token 或鉴权方式不对；"
                    "若地址走 CDN，也可能是它限制了你所在地区",
                    "",
                )
            return False, f"握手失败（HTTP {exc.status}）", ""
        except asyncio.TimeoutError:
            return False, "连接超时", ""
        except Exception as exc:  # noqa: BLE001
            return False, f"{type(exc).__name__}: {exc}", ""

    async def _ping_loop(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        """20s 一次 ping：多数反代会话空闲 60s 就断，主动保活。"""
        try:
            while not ws.closed and not self.stopped:
                await asyncio.sleep(20)
                if not ws.closed:
                    await ws.ping()
        except Exception:  # noqa: BLE001
            return

    async def _read_loop(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        async for frame in ws:
            if frame.type == aiohttp.WSMsgType.TEXT:
                self._handle_payload(frame.data)
            elif frame.type == aiohttp.WSMsgType.BINARY:
                self._handle_payload(frame.data.decode("utf-8", "replace"))
            elif frame.type in (
                aiohttp.WSMsgType.CLOSE,
                aiohttp.WSMsgType.CLOSING,
                aiohttp.WSMsgType.CLOSED,
                aiohttp.WSMsgType.ERROR,
            ):
                break

    def _handle_payload(self, text: str) -> None:
        if not text:
            return
        self.frames += 1
        if self.recorder is not None:
            self.recorder.write(text, "in")

        payload = self._decode(text)
        messages = parse_event(payload, self.schema)

        if self.schema is not None and not messages:
            # 心跳和对照表明确划掉的类型（ready / status / 撤回）本来就不该出消息，
            # 别混进「映射失败」里刷日志
            if self.schema.ignores(payload) or _looks_like_meta(payload):
                return
            self._note_miss(text)
            return

        now = time.monotonic()
        for msg in messages:
            if not self._accept(msg, now):
                continue  # 同一事件被重复推送
            self.messages += 1
            self._emit_message(msg)

    @staticmethod
    def _decode(text: str) -> Any:
        try:
            return json.loads(text)
        except (ValueError, TypeError):
            return text  # 纯文本帧：整条当弹幕

    def _note_miss(self, text: str) -> None:
        """对照表在，但这一帧映射不出东西——留样本，方便对表改路径。"""
        self.schema_misses += 1
        if self._miss_samples < 5:
            self._miss_samples += 1
            log.warning("对照表解析不出内容（样本 %d）：%s", self._miss_samples, text[:300])

    def _accept(self, msg: DanmakuMessage, now: float) -> bool:
        """去重。有唯一 id 按 id（窗口 5 分钟），没有才退回「用户 + 正文」短窗口。"""
        if msg.msg_id.startswith("ext-"):
            key, window = msg.msg_id, 300.0
        else:
            key, window = f"{msg.username}\x00{msg.content}", 1.5
        last = self._seen.get(key)
        if last is not None and now - last < window:
            return False
        self._seen[key] = now
        if len(self._seen) > 1024:
            # 只留最近的，避免长时间直播把字典撑大
            self._seen = {k: v for k, v in self._seen.items() if now - v < window}
        return True
