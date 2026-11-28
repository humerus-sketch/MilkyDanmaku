"""B 站直播弹幕 WebSocket 客户端（异步、自动重连）。"""

from __future__ import annotations

import asyncio
import json
import random
import re
from typing import Any, Callable

import aiohttp

from ..models import DanmakuMessage
from ..utils.logger import get_logger
from .auth import (
    WbiSigner,
    base_headers,
    describe_error,
    fetch_buvid,
    is_retryable,
    fetch_danmu_info,
    resolve_room,
)
from .parser import (
    OP_AUTH,
    OP_AUTH_REPLY,
    OP_HEARTBEAT,
    OP_HEARTBEAT_REPLY,
    OP_MESSAGE,
    decode_message,
    pack_packet,
    parse_command,
    unpack_packets,
)

log = get_logger("bili.client")

MessageHandler = Callable[[DanmakuMessage], None]
StatusHandler = Callable[[str, dict[str, Any]], None]
StatsHandler = Callable[[dict[str, Any]], None]


def uid_from_cookie(cookie: str) -> int:
    """从 Cookie 里取登录 uid。鉴权包带上它，服务器才按登录态给数据。"""
    match = re.search(r"DedeUserID=(\d+)", cookie or "")
    if not match:
        return 0
    try:
        return int(match.group(1))
    except ValueError:
        return 0


class LiveClient:
    """连接直播间弹幕服务器，把原始数据包转换为统一消息对象。"""

    def __init__(
        self,
        room_id: int,
        cookie: str = "",
        on_message: MessageHandler | None = None,
        on_status: StatusHandler | None = None,
        on_stats: StatsHandler | None = None,
        auto_reconnect: bool = True,
        max_delay: int = 30,
    ) -> None:
        self.room_id = int(room_id)
        self.cookie = cookie or ""
        # 未登录时 uid 必须是 0；登录后要带上真实 uid，否则仍按访客下发打码昵称
        self.uid = uid_from_cookie(self.cookie)
        self.on_message = on_message
        self.on_status = on_status
        self.on_stats = on_stats
        self.auto_reconnect = auto_reconnect
        self.max_delay = max(3, int(max_delay))

        self.room_info: dict[str, Any] = {}
        self._stop_event: asyncio.Event | None = None
        self._signer = WbiSigner()
        self._connected_once = False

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
                log.debug("status handler 异常", exc_info=True)

    def _emit_message(self, msg: DanmakuMessage) -> None:
        if self.on_message:
            try:
                self.on_message(msg)
            except Exception:  # noqa: BLE001
                log.debug("message handler 异常", exc_info=True)

    # ------------------------------------------------------------------
    async def run(self) -> None:
        """主循环：连接 -> 收包 -> 断线退避重连，直到 stop()。"""
        self._stop_event = asyncio.Event()
        backoff = 1
        fatal = False
        while not self.stopped:
            try:
                await self._connect_once()
                backoff = 1
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                log.warning("连接异常: %s", exc)
                if self.stopped:
                    break
                self._emit_status("error", message=describe_error(exc))
                if not is_retryable(exc):
                    # 房间不存在 / 被封禁 / 风控：继续重连没有意义
                    log.warning("不可重试的错误，停止重连: %s", exc)
                    fatal = True
                    break
            if self.stopped or not self.auto_reconnect:
                break
            delay = min(self.max_delay, backoff) + random.uniform(0, 0.8)
            self._emit_status("reconnecting", delay=int(delay))
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
            backoff = min(self.max_delay, backoff * 2)
        if not fatal:
            self._emit_status("disconnected")

    # ------------------------------------------------------------------
    async def _connect_once(self) -> None:
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=12, sock_read=None)
        connector = aiohttp.TCPConnector(limit=8)
        async with aiohttp.ClientSession(
            headers=base_headers(self.cookie), timeout=timeout, connector=connector
        ) as session:
            self._emit_status("resolving", room=self.room_id)
            room = await resolve_room(session, self.room_id, self.cookie)
            self.room_info = room
            real_id = int(room["room_id"])
            self._emit_status("connecting", room=real_id, room_info=room)

            info = await fetch_danmu_info(session, real_id, self.cookie, self._signer)
            host = info["host"]
            port = 443
            for item in info["hosts"]:
                if item.get("host") == host:
                    port = int(item.get("wss_port") or 443)
                    break
            token = info["token"]
            buvid = await fetch_buvid(session, self.cookie)

            url = f"wss://{host}:{port}/sub"
            ws_headers = {
                "User-Agent": base_headers()["User-Agent"],
                "Origin": "https://live.bilibili.com",
                "Referer": f"https://live.bilibili.com/{real_id}",
            }
            if self.cookie:
                ws_headers["Cookie"] = self.cookie
            log.info("连接弹幕服务器 %s (房间 %s)", url, real_id)

            async with session.ws_connect(
                url, headers=ws_headers, heartbeat=None, max_msg_size=0, autoping=True, compress=0
            ) as ws:
                auth = {
                    "uid": self.uid,
                    "roomid": real_id,
                    "protover": 3,
                    "buvid": buvid,
                    "platform": "web",
                    "type": 2,
                    "key": token,
                }
                await ws.send_bytes(pack_packet(OP_AUTH, json.dumps(auth).encode("utf-8")))

                heartbeat = asyncio.create_task(self._heartbeat_loop(ws))
                try:
                    await self._read_loop(ws)
                finally:
                    heartbeat.cancel()
                    try:
                        await ws.close()
                    except Exception:  # noqa: BLE001
                        pass

    async def _heartbeat_loop(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        try:
            while not self.stopped and not ws.closed:
                await asyncio.sleep(28)
                if ws.closed:
                    break
                await ws.send_bytes(pack_packet(OP_HEARTBEAT, b"[object Object]"))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.debug("心跳发送失败: %s", exc)

    async def _read_loop(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        while not self.stopped:
            try:
                msg = await asyncio.wait_for(ws.receive(), timeout=75)
            except asyncio.TimeoutError as exc:
                raise ConnectionError("心跳超时（长时间未收到数据）") from exc

            if msg.type == aiohttp.WSMsgType.BINARY:
                self._handle_binary(msg.data)
            elif msg.type in (
                aiohttp.WSMsgType.CLOSE,
                aiohttp.WSMsgType.CLOSING,
                aiohttp.WSMsgType.CLOSED,
            ):
                raise ConnectionError(f"服务器关闭连接（code={ws.close_code}）")
            elif msg.type == aiohttp.WSMsgType.ERROR:
                raise ConnectionError(f"WebSocket 错误: {ws.exception()}")
            elif msg.type == aiohttp.WSMsgType.TEXT:
                self._handle_binary(msg.data.encode("utf-8"))

    def _handle_binary(self, data: bytes) -> None:
        for op, _protover, body in unpack_packets(data):
            if op == OP_HEARTBEAT_REPLY:
                if len(body) >= 4:
                    popularity = int.from_bytes(body[:4], "big")
                    if self.on_stats:
                        self.on_stats({"popularity": popularity})
            elif op == OP_AUTH_REPLY:
                payload = decode_message(body) or {}
                code = payload.get("code", 0)
                if code == 0:
                    self._connected_once = True
                    self._emit_status(
                        "connected",
                        room=self.room_info.get("room_id", self.room_id),
                        room_info=self.room_info,
                    )
                else:
                    raise ConnectionError(f"鉴权失败 code={code}（token 可能已失效）")
            elif op == OP_MESSAGE:
                payload = decode_message(body)
                if not payload:
                    continue
                messages, stats = parse_command(
                    payload,
                    anchor_uid=int(self.room_info.get("uid") or 0),
                    room_id=int(self.room_info.get("room_id") or 0),
                )
                for msg in messages:
                    self._emit_message(msg)
                if stats and self.on_stats:
                    self.on_stats(stats)
