"""探测外部 WebSocket 事件源：试几种常见鉴权方式，打印收到的原始帧。

用法：
    python tools/ws_probe.py <wss-url> <token> [--seconds 12]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import aiohttp


async def probe(url: str, token: str, mode: str, seconds: float) -> None:
    headers = {}
    params = {}
    if mode == "query-token":
        params["token"] = token
    elif mode == "query-key":
        params["key"] = token
    elif mode == "query-apikey":
        params["api_key"] = token
    elif mode == "bearer":
        headers["Authorization"] = f"Bearer {token}"
    print(f"\n--- 模式 {mode} ---")
    timeout = aiohttp.ClientTimeout(total=seconds + 5, sock_connect=10)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as sess:
            async with sess.ws_connect(url, headers=headers, params=params or None) as ws:
                print("握手成功", ws.ws_protocol or "")
                if mode == "first-frame":
                    await ws.send_str(
                        json.dumps({"type": "auth", "token": token, "api_key": token})
                    )
                elif mode == "first-frame-hello":
                    await ws.send_str(json.dumps({"token": token}))
                deadline = asyncio.get_event_loop().time() + seconds
                count = 0
                while asyncio.get_event_loop().time() < deadline:
                    try:
                        msg = await asyncio.wait_for(ws.receive(), timeout=3)
                    except asyncio.TimeoutError:
                        print("  (3s 无数据)")
                        continue
                    if msg.type in (
                        aiohttp.WSMsgType.CLOSE,
                        aiohttp.WSMsgType.CLOSING,
                        aiohttp.WSMsgType.CLOSED,
                        aiohttp.WSMsgType.ERROR,
                    ):
                        print("连接结束:", msg.type, msg.data)
                        break
                    count += 1
                    data = msg.data
                    text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
                    print(f"  [{msg.type.name}] {text[:400]}")
                    if count >= 8:
                        break
                print("共收到", count, "帧")
    except Exception as exc:  # noqa: BLE001
        print("失败:", type(exc).__name__, exc)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("token")
    ap.add_argument("--seconds", type=float, default=8)
    ap.add_argument("--mode", default="all")
    args = ap.parse_args()
    modes = (
        ["none", "bearer", "query-token", "query-key", "query-apikey", "first-frame"]
        if args.mode == "all"
        else [args.mode]
    )
    for mode in modes:
        await probe(args.url, args.token, mode, args.seconds)


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
