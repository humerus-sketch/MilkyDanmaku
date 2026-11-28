"""弹幕源分工自检（v1.6.40）。

这一版改了三件事，这里逐条钉住：

A 主窗不再翻译日语
    日语弹幕 → 中文译文只进推流窗；本地主窗只显示原文。
    中文 / 英文弹幕 → 日语译文只进主窗。两个窗口的译文集合互不相交。

B 外部事件流接入
    默认地址 / 令牌 / 鉴权方式（auto），旧 trycloudflare 地址自动迁移，
    auto 模式会依次换鉴权方式试，连上就锁定那一种。

C 分工：服务器在线 → 只展示；断流 → 自己采集 + 翻译
    外部流推来的消息一律不提交本地翻译；本地采集的消息才提交。
    外部流接管时也不预热本地模型（省显存），切回本地采集时才预热。

用法：python tools/feed_mode_check.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QObject, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.app import MilkyApplication  # noqa: E402
from app.config import (  # noqa: E402
    DEFAULT_FEED_TOKEN,
    DEFAULT_FEED_URL,
    AppConfig,
)
from app.feeds.external_feed import (  # noqa: E402
    AUTO_AUTH_TRIES,
    ExternalFeedClient,
    parse_event,
)
from app.i18n import _STRINGS  # noqa: E402
from app.models import KIND_DANMAKU, DanmakuMessage  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.overlay import OverlayWindow  # noqa: E402
from app.ui.renderer import trans_windows  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


class FakeTranslator(QObject):
    """只记录提交了哪些消息，不真的翻译。"""

    def __init__(self) -> None:
        super().__init__()
        self.submitted: list[tuple[str, str]] = []

    def submit(self, msg_id: str, text: str, emotes=None) -> None:  # noqa: ANN001
        self.submitted.append((msg_id, text))

    def clear(self) -> None:
        self.submitted.clear()


class FakeService(QObject):
    running = False


class Probe(MilkyApplication):
    """借 app 的消息分发逻辑，但不起网络、不连房间、不碰配置文件。"""

    def __init__(self, cfg: AppConfig) -> None:
        QObject.__init__(self)
        self.cfg = cfg
        self.overlay = OverlayWindow(cfg, AvatarLoader())
        self.translator = FakeTranslator()
        self.service = FakeService()
        self.feed = FakeService()
        self.prewarmed = 0
        self._feed_connected = False
        self._feed_fallback_timer = QTimer(self)
        self._feed_fallback_timer.setSingleShot(True)
        self._feed_fallback_timer.timeout.connect(lambda: None)

    # 只关心「有没有被调用」
    def prewarm_local_model(self) -> None:
        self.prewarmed += 1

    def _rebuild_tray(self) -> None:
        return

    def _persist(self) -> None:
        return


def main() -> int:
    app = QApplication(sys.argv)  # noqa: F841

    print("=== A 主窗不翻译日语 / 译文集合互不相交 ===")
    check("中译日只进主窗", trans_windows("ja") == ("main",), str(trans_windows("ja")))
    check("日译中只进推流窗", trans_windows("zh") == ("stream",), str(trans_windows("zh")))
    check("没有译文不进任何窗口", trans_windows("") == (), str(trans_windows("")))
    check(
        "两个窗口的译文集合不重叠",
        not (set(trans_windows("zh")) & set(trans_windows("ja"))),
        f"{trans_windows('zh')} / {trans_windows('ja')}",
    )

    cfg = AppConfig()
    cfg.window.width, cfg.window.height = 460, 520
    cfg.appearance.stream_window = True
    cfg.feed.enabled = True
    cfg.feed.url = DEFAULT_FEED_URL
    cfg.feed.exclusive = True
    cfg.translation.enabled = True
    cfg.translation.split_windows = True
    probe = Probe(cfg)
    probe.overlay.setGeometry(60, 60, 460, 520)

    print("\n=== B 本地采集的弹幕：照旧自己翻 ===")
    probe._feed_connected = False
    probe.translator.clear()
    ja = DanmakuMessage(kind=KIND_DANMAKU, uid=1, username="ゆき", content="初見です、よろしくお願いします")
    probe._on_local_message(ja)
    check("日语弹幕会提交翻译（推流窗要中文）", len(probe.translator.submitted) == 1, str(probe.translator.submitted))
    check("日语弹幕的译文方向是 zh", ja.trans_lang == "zh", ja.trans_lang)

    probe.translator.clear()
    zh = DanmakuMessage(kind=KIND_DANMAKU, uid=2, username="小禾", content="这个游戏画面真好看")
    probe._on_local_message(zh)
    check("中文弹幕会提交翻译（主窗要日语）", len(probe.translator.submitted) == 1, str(probe.translator.submitted))
    check("中文弹幕的译文方向是 ja", zh.trans_lang == "ja", zh.trans_lang)

    print("\n=== C 服务器推来的弹幕：只展示，不本地翻译 ===")
    probe._feed_connected = True
    probe.translator.clear()
    for text in ("初見です、よろしくお願いします", "这个游戏画面真好看", "nice stream bro"):
        probe._on_feed_message(
            DanmakuMessage(kind=KIND_DANMAKU, uid=9, username="对端", content=text)
        )
    check("三条都没有提交本地翻译", not probe.translator.submitted, str(probe.translator.submitted))

    print("\n=== D 对端自带译文：直接显示，按语言分窗 ===")
    msgs = parse_event(
        {"type": "danmaku", "content": "こんにちは、初見です", "username": "ゆき", "translation": "你好，初次见面"}
    )
    check("宽容解析能认出对端的译文", bool(msgs) and msgs[0].translated == "你好，初次见面", str([m.translated for m in msgs]))
    check("中文译文归推流窗", bool(msgs) and msgs[0].trans_lang == "zh", str([m.trans_lang for m in msgs]))
    probe.translator.clear()
    probe._on_feed_message(msgs[0])
    check("自带译文不再提交翻译", not probe.translator.submitted, str(probe.translator.submitted))

    msgs_ja = parse_event({"content": "这个好看", "username": "小禾", "trans": "これ可愛い"})
    check("对端推日语译文时认成 ja", bool(msgs_ja) and msgs_ja[0].trans_lang == "ja", str([m.trans_lang for m in msgs_ja]))

    print("\n=== E 推流窗没开时，日语弹幕不必翻译 ===")
    probe.cfg.appearance.stream_window = False
    probe._feed_connected = False
    probe.translator.clear()
    probe._on_local_message(
        DanmakuMessage(kind=KIND_DANMAKU, uid=3, username="ゆき", content="こんばんは")
    )
    check("中译日没人看得到 → 不提交", not probe.translator.submitted, str(probe.translator.submitted))
    probe.translator.clear()
    probe._on_local_message(
        DanmakuMessage(kind=KIND_DANMAKU, uid=4, username="小禾", content="晚上好")
    )
    check("中译日照旧提交（主窗要看）", len(probe.translator.submitted) == 1, str(probe.translator.submitted))
    probe.cfg.appearance.stream_window = True

    print("\n=== F 预热：外部流接管时不预热，切本地才预热 ===")
    probe.prewarmed = 0
    probe._maybe_prewarm_local()
    check("外部流在 → 不预热本地模型", probe.prewarmed == 0, str(probe.prewarmed))
    probe.cfg.feed.enabled = False
    probe._maybe_prewarm_local()
    check("没有外部流 → 照常预热", probe.prewarmed == 1, str(probe.prewarmed))
    probe.cfg.feed.enabled = True

    print("\n=== G 断流判定：换鉴权方式重试不算断流 ===")
    probe._feed_fallback_timer.stop()
    probe._on_feed_status("auth_retry", {"message": "query"})
    check("换鉴权方式时不切本地", not probe._feed_fallback_timer.isActive())
    probe._feed_connected = True
    probe._on_feed_status("disconnected", {})
    check("真断了才安排切本地", probe._feed_fallback_timer.isActive())
    probe._feed_fallback_timer.stop()

    print("\n=== H 外部事件流默认接入点 ===")
    base = AppConfig().feed
    check("默认开启外部流", base.enabled)
    check("默认地址是新的 wss", base.url == DEFAULT_FEED_URL, base.url)
    check("默认带令牌", base.token == DEFAULT_FEED_TOKEN, base.token[:12] + "…")
    check("默认鉴权方式是 auto", base.auth_mode == "auto", base.auth_mode)
    check("默认独占弹幕源", base.exclusive)
    check("默认断流自动切本地", base.auto_fallback)

    print("\n=== I 旧隧道地址自动迁移 ===")
    legacy = AppConfig.from_dict(
        {"feed": {"url": "wss://selling-justin-yang-mit.trycloudflare.com/v1/events",
                  "token": "old", "auth_mode": "bearer", "enabled": True}}
    )
    check("地址换成新的", legacy.feed.url == DEFAULT_FEED_URL, legacy.feed.url)
    check("令牌换成新的", legacy.feed.token == DEFAULT_FEED_TOKEN, legacy.feed.token[:12] + "…")
    check("鉴权方式改成 auto", legacy.feed.auth_mode == "auto", legacy.feed.auth_mode)
    keep = AppConfig.from_dict({"feed": {"url": "wss://my-own.example/events", "token": "t"}})
    check("用户自己填的地址不动", keep.feed.url == "wss://my-own.example/events", keep.feed.url)

    print("\n=== J auto 鉴权：候选顺序 / 逐个换 / 连上就锁定 ===")
    client = ExternalFeedClient(DEFAULT_FEED_URL, token="tok", auth_mode="auto")
    check("候选顺序符合预期", client._auth_candidates == list(AUTO_AUTH_TRIES), str(client._auth_candidates))
    check("从第一种开始", client.active_auth_label == "bearer", client.active_auth_label)
    labels = [client.active_auth_label]
    while client._advance_auth():
        labels.append(client.active_auth_label)
    check("能一路换到最后一种", len(labels) == len(AUTO_AUTH_TRIES), str(labels))
    check("最后一种是「不鉴权」", labels[-1] == "none", labels[-1])
    check("换完了就说没得试了", not client._advance_auth())
    client._auth_locked = True
    check("连上之后不再换", not client._advance_auth())

    single = ExternalFeedClient(DEFAULT_FEED_URL, token="tok", auth_mode="query")
    check("非 auto 只有一种", single._auth_candidates == [("query", "")], str(single._auth_candidates))
    notoken = ExternalFeedClient(DEFAULT_FEED_URL, token="", auth_mode="auto")
    check("没令牌就直接不鉴权", notoken._auth_candidates == [("none", "")], str(notoken._auth_candidates))

    parts = {}
    for mode in ("bearer", "query", "header", "first_frame", "none"):
        c = ExternalFeedClient(DEFAULT_FEED_URL, token="tok", auth_mode=mode)
        url, headers, params, hello = c._request_parts()
        parts[mode] = (json_key(headers), json_key(params), "hello" if hello else "")
    check("bearer 走 Authorization 头", parts["bearer"][0] == "authorization", str(parts["bearer"]))
    check("query 走 URL 参数 token", parts["query"][1] == "token", str(parts["query"]))
    check("header 用配置里的头名", parts["header"][0] == "authorization", str(parts["header"]))
    check("first_frame 会发首帧", parts["first_frame"][2] == "hello", str(parts["first_frame"]))
    check("none 什么都不带", parts["none"] == ("", "", ""), str(parts["none"]))

    # 令牌通常是 64 位十六进制，对端很可能认 X-API-Key / api_key 这一套
    labels = [f"{m}:{k}" if k else m for m, k in AUTO_AUTH_TRIES]
    check("候选里有 X-API-Key 头", "header:X-API-Key" in labels, str(labels))
    check("候选里有 api_key 参数", "query:api_key" in labels, str(labels))

    print("\n=== K 文案键齐全 ===")
    for key in ("feed.auth.auto", "conn.feed_hint", "conn.feed_autofallback_hint", "status.feed_takeover"):
        check(f"{key} 有中日报文", key in _STRINGS and all(_STRINGS[key]), key)

    print(f"\n结果：通过 {PASS} / 失败 {FAIL}")
    return 0 if FAIL == 0 else 1


def json_key(headers: dict) -> str:
    return ",".join(sorted(k.lower() for k in headers if k.lower() != "user-agent"))


if __name__ == "__main__":
    raise SystemExit(main())
