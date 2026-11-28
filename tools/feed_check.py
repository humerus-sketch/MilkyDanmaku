"""外部事件流接入的自检：解析规则 + 真实 WebSocket 连接 + 鉴权失败分支。

    python tools/feed_check.py

全部在本地起一个假的 wss 服务，不访问外网。
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aiohttp import web  # noqa: E402

from app.feeds.external_feed import (  # noqa: E402
    ExternalFeedClient,
    normalize_ws_url,
    parse_event,
)
from app.feeds.raw_log import RawRecorder  # noqa: E402
from app.feeds.schema import FeedSchema, SchemaError, load_schema  # noqa: E402
from app.models import KIND_DANMAKU, KIND_GIFT  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        print(f"  FAIL  {name}  {detail}")


def part_parse() -> None:
    print("\n=== 1 解析规则 ===")
    msg = parse_event({"content": "你好", "username": "小禾苗"})
    check("标准字段", len(msg) == 1 and msg[0].content == "你好" and msg[0].username == "小禾苗")

    msg = parse_event({"type": "DANMU_MSG", "data": {"text": "外层没正文", "uname": "阿米"}})
    check(
        "剥一层外壳",
        len(msg) == 1 and msg[0].content == "外层没正文" and msg[0].username == "阿米",
        str(msg),
    )

    msg = parse_event([{"text": "A"}, {"text": "B"}, {"text": ""}])
    check("数组展开、空文本丢弃", len(msg) == 2, str(len(msg)))

    msg = parse_event("纯文本帧")
    check("纯文本帧当弹幕", len(msg) == 1 and msg[0].content == "纯文本帧")

    msg = parse_event({"content": "送了个火箭", "type": "gift", "gift_name": "火箭", "num": 3})
    check(
        "礼物事件",
        len(msg) == 1 and msg[0].kind == KIND_GIFT and msg[0].gift_count == 3,
        str(msg[0].kind if msg else None),
    )

    msg = parse_event({"content": "观众说", "type": "chat", "uid": "12345"})
    check("从字符串 uid 取整数", msg and msg[0].uid == 12345, str(msg[0].uid if msg else None))

    msg = parse_event({"foo": "bar"})
    check("无正文字段整帧丢弃", msg == [], str(msg))

    msg = parse_event({"text": "带用户对象", "user": {"name": "对象里的名字", "uid": 7}})
    check(
        "用户信息在 user 子对象里",
        msg and msg[0].username == "对象里的名字" and msg[0].uid == 7,
        str(msg[0].__dict__ if msg else None),
    )

    check("https 自动转 wss", normalize_ws_url("https://a.b/c") == "wss://a.b/c")
    check("无 scheme 补 wss", normalize_ws_url("a.b/c") == "wss://a.b/c")
    check("已是 wss 不动", normalize_ws_url("wss://a.b/c") == "wss://a.b/c")


GOOD = "j-good-token"

SCHEMA_DICT = {
    "name": "demo-v1",
    "unwrap": "data",
    "kind": "type",
    "kind_map": {"danmaku": "danmaku", "gift": "gift", "SC": "super_chat"},
    "text": "content",
    "username": "user.name",
    "uid": "user.uid",
    "face": "user.avatar",
    "event_id": "id",
    "timestamp": "ts",
    "time_unit": "ms",
    "gift_name": "gift.name",
    "gift_count": "gift.num",
}


def part_schema() -> None:
    print("\n=== 4 字段对照表（严格映射） ===")
    schema = FeedSchema.from_dict(SCHEMA_DICT, source="(test)")

    import time as _time

    # 用「此刻」的毫秒时间戳：对端时间戳偏一小时以上会被丢弃，那是防时钟错乱的设计
    now_ms = int(_time.time() * 1000)
    frame = {
        "type": "danmaku",
        "data": {
            "content": "对照表说的字段",
            "user": {"name": "小禾苗", "uid": 42, "avatar": "http://a/b.png"},
            "id": "ev-1",
            "ts": now_ms,
        },
    }
    msg = parse_event(frame, schema)
    check("按路径取到正文", bool(msg) and msg[0].content == "对照表说的字段", str(msg))
    check("按路径取到用户名", bool(msg) and msg[0].username == "小禾苗")
    check("uid 取整数", bool(msg) and msg[0].uid == 42)
    check("头像路径", bool(msg) and msg[0].face == "http://a/b.png")
    check(
        "毫秒时间戳转成秒",
        bool(msg) and abs(msg[0].timestamp - now_ms / 1000.0) < 1,
        str(msg[0].timestamp if msg else None),
    )

    # 严格模式的要点：路径不对就是没解析出来，绝不退回猜测
    wrong = {"type": "danmaku", "data": {"text": "字段名不对"}}
    check("路径对不上就丢弃（不再猜）", parse_event(wrong, schema) == [], str(parse_event(wrong, schema)))

    ping = {"type": "ping"}
    check("心跳帧不出消息", parse_event(ping, schema) == [])

    gift = {
        "type": "gift",
        "data": {"gift": {"name": "火箭", "num": 5}, "user": {"name": "阿米"}},
    }
    g = parse_event(gift, schema)
    check(
        "礼物名字与数量",
        bool(g) and g[0].kind == KIND_GIFT and g[0].gift_name == "火箭" and g[0].gift_count == 5,
        str(g[0].__dict__ if g else None),
    )

    sc = {"type": "SC", "data": {"content": "加油", "user": {"name": "土豪"}}}
    check("kind_map 里的大写值也能命中", bool(parse_event(sc, schema)))

    # 有唯一 id 时按 id 去重：同一事件改过正文也别重复上屏
    client = ExternalFeedClient("ws://127.0.0.1:9/events", schema=schema)
    a = parse_event(frame, schema)[0]
    b = parse_event(
        {
            "type": "danmaku",
            "data": {"content": "同一事件的另一份副本", "user": {"name": "小禾苗"}, "id": "ev-1"},
        },
        schema,
    )[0]
    check("msg_id 用对端事件 id", a.msg_id == "ext-ev-1", a.msg_id)
    # _accept 是去重入口，这里直接验证它的判定（工具脚本用私有方法可接受）
    check("同一 event id 只上一次", client._accept(a, 0.0) and not client._accept(b, 1.0))  # noqa: SLF001

    # 对照表本身写错要吵，不能悄悄不生效
    try:
        FeedSchema.from_dict({"txet": "content"})
        check("对照表写了错键要报错", False, "没有抛异常")
    except SchemaError as exc:
        check("对照表写了错键要报错", "txet" in str(exc), str(exc))
    try:
        FeedSchema.from_dict({"kind_map": {"x": "不存在的种类"}})
        check("kind_map 映射到未知种类要报错", False, "没有抛异常")
    except SchemaError:
        check("kind_map 映射到未知种类要报错", True)

    import tempfile

    tmp = Path(tempfile.mkdtemp())
    check("对照表文件不存在返回 None", load_schema(tmp / "nope.json") is None)
    (tmp / "s.json").write_text(json.dumps(SCHEMA_DICT, ensure_ascii=False), encoding="utf-8")
    loaded = load_schema(tmp / "s.json")
    check("从文件读对照表", loaded is not None and loaded.name == "demo-v1")
    (tmp / "bad.json").write_text("{不是 json", encoding="utf-8")
    try:
        load_schema(tmp / "bad.json")
        check("坏 JSON 要报错", False)
    except SchemaError:
        check("坏 JSON 要报错", True)

    # 原始帧留档：写进去能按行读回来
    rec = RawRecorder(tmp / "raw.jsonl")
    rec.write('{"a":1}')
    rec.write('纯文本帧', "out")
    rec.close()
    lines = (tmp / "raw.jsonl").read_text(encoding="utf-8").strip().splitlines()
    check("原始帧按行记录", len(lines) == 2, str(len(lines)))
    check(
        "记录里带方向与时间",
        all(set(json.loads(line)) >= {"ts", "dir", "raw"} for line in lines),
        lines[0] if lines else "",
    )


PUSH = [
    {"content": "第一条", "username": "小禾苗"},
    {"type": "danmaku", "data": {"text": "第二条", "uname": "阿米"}},
    {"text": "第三条", "user": {"name": "第三人", "uid": 9}},
]


def make_app() -> web.Application:
    async def handler(request: web.Request) -> web.WebSocketResponse:
        if request.headers.get("Authorization") != f"Bearer {GOOD}":
            return web.Response(status=401, text="unauthorized")
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        for item in PUSH:
            await ws.send_str(json.dumps(item, ensure_ascii=False))
        await ws.send_str(json.dumps(PUSH[0], ensure_ascii=False))  # 重复帧，应被去重
        await asyncio.sleep(0.4)
        await ws.close()
        return ws

    app = web.Application()
    app.router.add_get("/events", handler)
    return app


async def part_live() -> None:
    print("\n=== 2 真实连接（本地假服务） ===")
    runner = web.AppRunner(make_app())
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]  # noqa: SLF001
    url = f"ws://127.0.0.1:{port}/events"

    got: list = []
    states: list[str] = []
    client = ExternalFeedClient(
        url,
        token=GOOD,
        auth_mode="bearer",
        on_message=got.append,
        on_status=lambda state, detail: states.append(state),
        auto_reconnect=False,
    )
    await client.run()
    check("鉴权通过并连上", "connected" in states, str(states))
    check("收到 3 条去重后的消息", len(got) == 3, str([m.content for m in got]))
    check("正文顺序正确", [m.content for m in got] == ["第一条", "第二条", "第三条"])
    check("第二条剥了外壳", got[1].username == "阿米" if len(got) > 1 else False)
    check("重复帧被丢弃", sum(1 for m in got if m.content == "第一条") == 1)

    # 错误 token → 401，状态里要能看出是鉴权问题
    got2: list = []
    states2: list[tuple[str, dict]] = []
    bad = ExternalFeedClient(
        url,
        token="wrong",
        auth_mode="bearer",
        on_message=got2.append,
        on_status=lambda state, detail: states2.append((state, detail)),
        auto_reconnect=False,
    )
    await bad.run()
    errors = [d for (s, d) in states2 if s == "error"]
    check("错误 Token 触发 error 状态", bool(errors), str(states2))
    check(
        "错误信息点明鉴权被拒",
        bool(errors) and "鉴权" in str(errors[0].get("message", "")),
        str(errors[:1]),
    )
    check("鉴权失败时没有消息上屏", got2 == [], str(len(got2)))

    await runner.cleanup()


def part_service() -> None:
    """FeedService：线程 + Qt 信号这段接线也必须通，否则消息到不了界面。"""
    print("\n=== 3 FeedService 接线（Qt 信号） ===")
    import threading

    from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

    from app.config import ExternalFeedConfig
    from app.services.feed_service import FeedService

    app = QCoreApplication.instance() or QCoreApplication([])  # noqa: F841

    holder: dict[str, int] = {}
    ready = threading.Event()

    def serve() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        runner = web.AppRunner(make_app())
        loop.run_until_complete(runner.setup())
        site = web.TCPSite(runner, "127.0.0.1", 0)
        loop.run_until_complete(site.start())
        holder["port"] = site._server.sockets[0].getsockname()[1]  # noqa: SLF001
        ready.set()
        loop.run_forever()

    threading.Thread(target=serve, name="fake-feed", daemon=True).start()
    if not ready.wait(6):
        check("本地假服务启动", False, "超时")
        return

    got: list = []
    states: list[str] = []
    svc = FeedService()
    svc.message_received.connect(got.append)
    svc.status_changed.connect(lambda state, detail: states.append(state))
    cfg = ExternalFeedConfig(
        enabled=True,
        url=f"http://127.0.0.1:{holder['port']}/events",  # 故意用 http，验证自动转 ws
        token=GOOD,
        auth_mode="bearer",
        auto_reconnect=False,
        # 指一个不存在的对照表：本用例测的是线程与信号接线，不能被用户目录里
        # 已装的正式对照表（严格模式）影响，否则假服务的宽容帧会被整批丢掉
        schema_path=str(ROOT / "_tmp" / "feed_schema.absent.json"),
    )
    svc.start(cfg)
    loop = QEventLoop()
    QTimer.singleShot(4000, loop.quit)
    loop.exec()
    svc.stop()

    check("服务层收到 3 条消息", len(got) == 3, str([m.content for m in got]))
    check("服务层报告 connected", "connected" in states, str(states))


def part_takeover() -> None:
    """外部流独占时，绝不能悄悄把 B 站房间也连上（会两遍）。"""
    print("\n=== 5 独占弹幕源 ===")
    from unittest.mock import MagicMock

    from app.app import MilkyApplication
    from app.config import AppConfig

    class Harness:
        feed_takes_over = MilkyApplication.feed_takes_over
        connect_room = MilkyApplication.connect_room
        _connect_room_now = MilkyApplication._connect_room_now
        # 切回本地采集时会预热本地模型；自检里不真的去起 llama-server
        prewarm_local_model = lambda self: None

    def build(enabled: bool, exclusive: bool) -> tuple[Harness, MagicMock]:
        cfg = AppConfig()
        cfg.connection.room_id = 12732630
        cfg.feed.enabled = enabled
        cfg.feed.exclusive = exclusive
        cfg.feed.url = "ws://127.0.0.1:9/events"
        harness = Harness()
        harness.cfg = cfg
        harness.overlay = MagicMock()
        harness.service = MagicMock()
        harness._feed_connected = True
        return harness, harness.service

    h, service = build(True, True)
    check("开着独占就算接管", h.feed_takes_over())
    h.connect_room()
    check("外部流连着时点重连不连房间", not service.start.called)
    check("被拦下时给了提示", h.overlay.show_toast.called)

    # 外部流断了：本地采集必须放行，否则兜底就无从谈起
    h, service = build(True, True)
    h._feed_connected = False
    h.connect_room()
    check("外部流断开时允许连房间（兜底）", service.start.called)

    h, service = build(True, False)
    check("关掉独占就不再接管", not h.feed_takes_over())
    h.connect_room()
    check("关掉独占后仍可连房间", service.start.called)

    h, service = build(True, True)
    h.cfg.feed.url = ""
    check("没填地址不算接管", not h.feed_takes_over())

    h, service = build(False, True)
    check("没启用不算接管", not h.feed_takes_over())


MILKY_SCHEMA_FILE = ROOT / "docs" / "feed_schema.milky_v1.json"


def part_milky() -> None:
    """对端正式协议（WebSocket推送信息流对照表 v1）的实帧回归。"""
    print("\n=== 4b 正式对照表 milky-feed-v1（按 xlsx 对照表配置） ===")
    import time as _time

    schema = load_schema(MILKY_SCHEMA_FILE)
    check("对照表文件能读", schema is not None and schema.name == "milky-feed-v1")
    if schema is None:
        return

    now_ms = int(_time.time() * 1000)

    def frame(type_: str, data: dict | None = None, **extra) -> dict:
        item = {"version": 1, "type": type_, "instanceId": "inst-1", "serverTime": now_ms}
        item.update(extra)
        if data is not None:
            item["data"] = data
        return item

    chat = frame(
        "chat",
        {
            "id": "dm-1",
            "sequence": 12,
            "text": "哈喽早上好呀",
            "translation": "おはよう、朝だよ",
            "language": "zh",
            "status": "translated",
            "receivedAt": now_ms - 500,
            "completedAt": now_ms - 100,
            "name": "鳳翔阿郎李茂貞",
            "avatar": "https://i0.hdslb.com/bfs/face/x.jpg",
        },
    )
    m = parse_event(chat, schema)
    check("本房弹幕正文", bool(m) and m[0].content == "哈喽早上好呀", str(m))
    check("发言人取 data.name", bool(m) and m[0].username == "鳳翔阿郎李茂貞")
    check("头像取 data.avatar", bool(m) and m[0].face.endswith("x.jpg"))
    check("事件 id 取 data.id", bool(m) and m[0].msg_id == "ext-dm-1")
    check("对端译文直接上屏", bool(m) and m[0].translated == "おはよう、朝だよ")
    check("已有译文就标记为完成", bool(m) and m[0].translate_state == 2)
    check("serverTime 毫秒转秒", bool(m) and abs(m[0].timestamp - now_ms / 1000.0) < 1)

    # 日语原文直通时 translation 为 null，不该被当成「已翻译」
    ja = frame("chat", {"id": "dm-2", "text": "こんにちは", "translation": None, "language": "ja"})
    jm = parse_event(ja, schema)
    check("日语原文不硬塞译文", bool(jm) and jm[0].translated == "" and jm[0].translate_state == 0)

    ready = frame("ready", online=True)
    check("ready 不出消息", parse_event(ready, schema) == [])
    check("ready 算明确忽略", schema.ignores(ready))
    status = frame("status", online=True)
    check("status 算明确忽略", schema.ignores(status))

    # 关键回归：sc-delete 含 sc 前缀，不能被「包含匹配」抢成一条 SC 上屏
    sc_del = frame("sc-delete", {"scIds": ["sc:1", "sc:2"]})
    check("撤回不误当 SC 上屏", parse_event(sc_del, schema) == [], str(parse_event(sc_del, schema)))
    check("撤回算明确忽略", schema.ignores(sc_del))

    gift = frame(
        "gift",
        {"id": "g-1", "giftName": "小心心", "count": "10", "price": "100",
         "rPrice": "1980", "paid": True, "name": "阿米", "avatar": "https://x/a.jpg"},
    )
    g = parse_event(gift, schema)
    check(
        "礼物名称与数量",
        bool(g) and g[0].kind == KIND_GIFT and g[0].gift_name == "小心心" and g[0].gift_count == 10,
        str(g[0].__dict__ if g else None),
    )
    check("礼物价格按千分之一元换算", bool(g) and abs(g[0].gift_price - 1.98) < 1e-6)

    sc = frame("sc", {"id": "sc:9", "text": "加油！", "amount": "30", "name": "土豪", "avatar": "https://x/b.jpg"})
    sm = parse_event(sc, schema)
    check("SC 金额按元读（不再猜着除 1000）", bool(sm) and abs(sm[0].sc_price - 30.0) < 1e-6, str(sm))

    guard = frame("guard", {"id": "gd-1", "level": 2, "count": "3", "unit": "月", "price": "198000",
                            "name": "舰长哥", "avatar": "https://x/c.jpg"})
    gm = parse_event(guard, schema)
    check("大航海等级转名称", bool(gm) and gm[0].gift_name == "提督", str(gm))
    check("大航海数量", bool(gm) and gm[0].gift_count == 3)

    enter = frame("room-enter", {"id": "e-1", "name": "路人甲", "avatar": "https://x/d.jpg"})
    em = parse_event(enter, schema)
    check("进房事件带昵称", bool(em) and em[0].kind == "enter" and em[0].username == "路人甲")

    like = frame("like", {"count": "5", "name": "点赞狂"})
    check("点赞不上屏", parse_event(like, schema) == [] and schema.ignores(like))

    pe = frame("platform-event", {"cmd": "LIVE_OPEN_PLATFORM_X"}, cmd="LIVE_OPEN_PLATFORM_X")
    check("未知业务命令默认丢弃", parse_event(pe, schema) == [] and schema.ignores(pe))

    # 明确忽略的帧不能混进「映射失败」的计数里
    client = ExternalFeedClient("ws://127.0.0.1:9/events", schema=schema)
    client._handle_payload(json.dumps(ready, ensure_ascii=False))  # noqa: SLF001
    check("忽略帧不记映射失败", client.schema_misses == 0, str(client.schema_misses))
    client._handle_payload(json.dumps(chat, ensure_ascii=False))  # noqa: SLF001
    check("真弹幕照常上屏", client.messages == 1, str(client.messages))


def main() -> int:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    part_parse()
    part_schema()
    part_milky()
    asyncio.run(part_live())
    part_service()
    part_takeover()
    print(f"\n结果：通过 {PASS} / 失败 {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
