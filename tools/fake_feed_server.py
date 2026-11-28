"""本地假事件流：用来验证接入链路，或给对端当样例。

    python tools/fake_feed_server.py --port 18999 --token j-demo

连上后每 1.2s 推一条 JSON，顺便演示几种常见外形（标准字段 / 外壳 / 礼物）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from aiohttp import web

SAMPLES = [
    {"content": "你好，这是外部事件流", "username": "小禾苗", "uid": 1001},
    {"type": "danmaku", "data": {"text": "第二行：带外壳的格式", "uname": "阿米"}},
    {"content": "本地联调用的礼物事件", "type": "gift", "gift_name": "小花花", "num": 2},
    {"text": "第四条：字段名换成 text", "user": {"name": "第三人", "uid": 1003}},
]


def make_app(token: str) -> web.Application:
    async def handler(request: web.Request) -> web.StreamResponse:
        if token and request.headers.get("Authorization") != f"Bearer {token}":
            return web.Response(status=401, text="unauthorized")
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        index = 0
        while not ws.closed:
            item = SAMPLES[index % len(SAMPLES)]
            index += 1
            try:
                await ws.send_str(json.dumps(item, ensure_ascii=False))
            except Exception:  # noqa: BLE001
                break  # 客户端已断开，正常收场，别刷 traceback
            await asyncio.sleep(1.2)
        return ws

    app = web.Application()
    app.router.add_get("/v1/events", handler)
    app.router.add_get("/events", handler)
    return app


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=18999)
    ap.add_argument("--token", default="j-demo")
    args = ap.parse_args()
    runner = web.AppRunner(make_app(args.token))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", args.port)
    await site.start()
    print(f"假事件流已启动：ws://127.0.0.1:{args.port}/v1/events  token={args.token}")
    print("Ctrl+C 结束")
    await asyncio.Event().wait()


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
