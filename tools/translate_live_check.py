"""翻译实况自检：真实请求 + 分流逻辑。

Part 1：用**当前配置的引擎**真发一次翻译请求，打印真实结果（或真实报错）。
        不打印任何 Key，只显示「已填写 / 空」。
Part 2：分流逻辑（不依赖网络，用可控延迟的假引擎）：
        语言方向分流 / 同语言跳过 / 同文本合并 / 队列上限丢弃 / 缓存命中不再请求。

用法：
    python tools/translate_live_check.py            # 真实请求用当前配置
    python tools/translate_live_check.py google ja  # 指定引擎与目标语言
    python tools/translate_live_check.py --offline  # 只跑分流，不发网络请求
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from app.config import ConfigStore, TranslationConfig  # noqa: E402
from app.translate.base import MUTUAL_ZH_JA, BaseEngine  # noqa: E402
from app.translate.manager import ALL_ENGINES, TranslationService  # noqa: E402

_passed = 0
_failed = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global _passed, _failed
    if cond:
        _passed += 1
        print(f"  [PASS] {name}" + (f"  {detail}" if detail else ""))
    else:
        _failed += 1
        print(f"  [FAIL] {name}" + (f"  {detail}" if detail else ""))


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def make_cfg(**kwargs) -> TranslationConfig:
    """干净的测试配置，按需覆盖字段。"""
    cfg = TranslationConfig()
    cfg.enabled = True
    cfg.provider = "slow"
    cfg.source_lang = "auto"
    cfg.target_lang = "ja"
    cfg.cache_enabled = False
    for key, value in kwargs.items():
        setattr(cfg, key, value)
    return cfg


class SlowEngine(BaseEngine):
    """可控延迟的假引擎：记录每次调用，按目标语言返回像样的译文。"""

    provider = "slow"
    needs_key = False
    supports_strict = False

    def __init__(self, cfg: TranslationConfig, delay: float = 0.15) -> None:
        super().__init__(cfg)
        self.delay = delay
        self.calls: list[tuple[str, str, str]] = []

    async def translate(self, session, text, source, target):  # noqa: ANN001
        self.calls.append((text, source, target))
        await asyncio.sleep(self.delay)
        if target == "ja":
            return "これはすごいですね"
        if target == "zh":
            return "这太厉害了"
        return f"[{target}] translated"


def run_batch(cfg: TranslationConfig, engine: BaseEngine, texts: list[str], wait_ms: int):
    """起服务 → 400ms 后把所有文本一次性提交 → wait_ms 后收尾。"""
    svc = TranslationService(cfg, Path(tempfile.mkdtemp(prefix="milu_live_")))
    svc._make_engine = lambda: engine  # noqa: SLF001
    got: list[tuple[str, str]] = []
    errs: list[tuple[str, str]] = []
    svc.translated.connect(lambda mid, text: got.append((mid, text)))
    svc.failed.connect(lambda mid, err: errs.append((mid, err)))
    svc.start()
    loop = QEventLoop()
    QTimer.singleShot(400, lambda: [svc.submit(f"m{i}", t) for i, t in enumerate(texts)])
    QTimer.singleShot(wait_ms, loop.quit)
    loop.exec()
    svc.stop()
    return got, errs


# ----------------------------------------------------------------------
# Part 1：真实请求
# ----------------------------------------------------------------------
def real_request(provider: str, target: str) -> None:
    section(f"1 真实翻译请求（引擎 {provider}，目标 {target}）")
    base = ConfigStore().load().translation
    cfg = make_cfg(provider=provider, target_lang=target, cache_enabled=False)
    # 沿用用户已填的 Key / 地址，别让人以为没配
    for field in (
        "deepl_key", "deepl_free", "baidu_appid", "baidu_key",
        "youdao_appid", "youdao_key", "google_endpoint",
        "deepseek_key", "deepseek_base_url", "deepseek_model",
        "openai_base_url", "openai_key", "openai_model",
        "ollama_url", "ollama_model", "timeout",
    ):
        setattr(cfg, field, getattr(base, field))

    engine_cls = ALL_ENGINES.get(provider)
    if engine_cls is None:
        print(f"  [SKIP] 没有名为 {provider} 的引擎，可选：{', '.join(sorted(ALL_ENGINES))}")
        return
    engine = engine_cls(cfg)
    problem = engine.validate()
    if problem:
        print(f"  [SKIP] 引擎当前不可用：{problem}")
        return
    print(f"  Key 状态：{'已填写' if getattr(cfg, f'{provider}_key', '').strip() else '不需要 / 空'}")

    svc = TranslationService(cfg, Path(tempfile.mkdtemp(prefix="milu_real_")))
    result: dict[str, object] = {}
    done = [False]
    loop = QEventLoop()

    def on_done(ok: bool, msg: str) -> None:
        result["ok"], result["msg"] = ok, msg
        done[0] = True
        loop.quit()

    svc.test_done.connect(on_done)
    svc.start()
    text = "大家好，欢迎来到直播间，今天我们玩这个游戏！"
    QTimer.singleShot(1500, lambda: svc.test_async(text))
    QTimer.singleShot(40000, loop.quit)
    loop.exec()
    svc.stop()

    if not done[0]:
        check("真实翻译请求有回应", False, "40 秒内没有任何结果，基本可以判定网络不通")
        return
    ok = bool(result.get("ok"))
    check("真实翻译请求成功", ok, f"原文：{text}")
    print(f"  {'译文' if ok else '报错'}：{result.get('msg')}")


# ----------------------------------------------------------------------
# Part 2：分流逻辑
# ----------------------------------------------------------------------
def diversion_checks() -> None:
    section("2-A 语言方向分流（中日互译模式）")
    cfg = make_cfg(target_lang=MUTUAL_ZH_JA)
    engine = SlowEngine(cfg, delay=0.05)
    got, _errs = run_batch(cfg, engine, ["这也太强了吧", "すごいですね", "hello world"], 2200)
    directions = {(s, t) for (_text, s, t) in engine.calls}
    check("中文走 zh→ja", ("zh", "ja") in directions, str(directions))
    check("日文走 ja→zh", ("ja", "zh") in directions, str(directions))
    check(
        "英文被分流掉（不翻译）",
        all(text != "hello world" for (text, _s, _t) in engine.calls),
        str([c[0] for c in engine.calls]),
    )
    check(
        "顺带检查：英文不会误产出译文",
        len(got) == 2,
        str(got),
    )

    section("2-B 目标语言相同则跳过（only_when_needed）")
    cfg2 = make_cfg(target_lang="ja", only_when_needed=True)
    engine2 = SlowEngine(cfg2, delay=0.05)
    got2, _ = run_batch(cfg2, engine2, ["今日はいい天気ですね", "今天天气真好"], 1600)
    check(
        "已是日文 → 不打引擎",
        all(t != "今日はいい天気ですね" for (t, _s, _t) in engine2.calls),
        str([c[0] for c in engine2.calls]),
    )
    check("中文 → 照常翻译", any(t == "今天天气真好" for (t, _s, _t) in engine2.calls))
    check("只产出一条译文", len(got2) == 1, str(got2))

    section("2-C 同文本合并（刷屏不重复打引擎）")
    cfg3 = make_cfg(target_lang="ja", cache_enabled=True)
    engine3 = SlowEngine(cfg3, delay=0.25)
    got3, _ = run_batch(cfg3, engine3, ["同一个梗刷屏了"] * 3, 2600)
    check("引擎只被调用 1 次", len(engine3.calls) == 1, str(engine3.calls))
    check("三条都拿到了译文", len(got3) == 3, str(got3))

    section("2-D 队列上限（弹幕风暴时按上限丢弃）")
    cfg4 = make_cfg(target_lang="ja", concurrency=1)  # 上限 = max(8, min(32, 1*4)) = 8
    engine4 = SlowEngine(cfg4, delay=0.30)
    svc4 = TranslationService(cfg4, Path(tempfile.mkdtemp(prefix="milu_storm_")))
    svc4._make_engine = lambda: engine4  # noqa: SLF001
    got4: list[str] = []
    svc4.translated.connect(lambda mid, _text: got4.append(mid))
    svc4.start()
    loop4 = QEventLoop()
    QTimer.singleShot(
        400,
        lambda: [svc4.submit(f"s{i}", f"第{i}条弹幕，快看这个操作") for i in range(30)],
    )
    QTimer.singleShot(9000, loop4.quit)
    loop4.exec()
    dropped = svc4._dropped  # noqa: SLF001 - 诊断用计数
    pending = svc4._pending  # noqa: SLF001
    svc4.stop()
    check("风暴时确实开始丢弃", dropped > 0, f"dropped={dropped} / 共 30 条")
    check("仍有一部分被处理", len(got4) > 0, f"完成 {len(got4)} 条")
    check("在途数量没有失控", pending <= 8, f"pending={pending}")

    section("2-E 命中缓存不再打引擎")
    cfg5 = make_cfg(target_lang="ja", cache_enabled=True)
    engine5 = SlowEngine(cfg5, delay=0.05)
    svc5 = TranslationService(cfg5, Path(tempfile.mkdtemp(prefix="milu_cache_")))
    svc5._make_engine = lambda: engine5  # noqa: SLF001
    got5: list[str] = []
    svc5.translated.connect(lambda mid, _text: got5.append(mid))
    svc5.start()
    loop5 = QEventLoop()
    QTimer.singleShot(400, lambda: svc5.submit("c1", "缓存测试的句子"))
    QTimer.singleShot(1200, lambda: svc5.submit("c2", "缓存测试的句子"))
    QTimer.singleShot(2200, loop5.quit)
    loop5.exec()
    svc5.stop()
    check("第二次走缓存", len(engine5.calls) == 1, f"引擎调用 {len(engine5.calls)} 次")
    check("两次都拿到译文", len(got5) == 2, str(got5))


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    offline = "--offline" in sys.argv[1:]

    if not offline:
        provider = args[0] if args else ConfigStore().load().translation.provider
        target = args[1] if len(args) > 1 else "ja"
        real_request(provider, target)

    diversion_checks()

    print(f"\n=== 结果汇总 ===\n  通过 {_passed} / 失败 {_failed}")
    return 0 if _failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
