"""翻译功能自检。

Part A：纯本地逻辑（语言识别 / 跳过判断 / 提示词 / 清理 / 引擎映射 / 配置校验 / 缓存）
Part B：完整链路真实翻译（走 TranslationService，用配置里的 DeepSeek Key 发一次请求）

注意：Key 只从配置读入内存用于请求，绝不打印。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from app.config import ConfigStore, TranslationConfig
from app.translate.api_engine import BaiduEngine, DeepLEngine, GoogleEngine
from app.translate.base import (
    MUTUAL_ZH_JA,
    BaseEngine,
    default_prompt,
    guess_language,
    is_mutual,
    is_untranslated,
    render_prompt,
    resolve_langs,
    should_translate,
)
from app.translate.local_engine import DeepSeekEngine
from app.translate.manager import ALL_ENGINES, TranslationService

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


# ----------------------------------------------------------------------
# Part A：本地逻辑
# ----------------------------------------------------------------------
section("A1 语言识别 guess_language")
check("中文 → zh", guess_language("你好世界") == "zh", repr(guess_language("你好世界")))
check("日文 → ja", guess_language("こんにちは世界") == "ja", repr(guess_language("こんにちは世界")))
check("韩文 → ko", guess_language("안녕하세요") == "ko", repr(guess_language("안녕하세요")))
check("英文 → en", guess_language("hello world") == "en", repr(guess_language("hello world")))
check("俄文 → ru", guess_language("привет мир") == "ru", repr(guess_language("привет мир")))
check("空文本 → unknown", guess_language("") == "unknown")

section("A2 跳过判断 should_translate")
check("中文目标日语 → 需翻译", should_translate("你好", "ja") is True)
check("日文目标日语 → 跳过", should_translate("こんにちは", "ja") is False)
check("纯符号 → 跳过", should_translate("???", "ja") is False)

section("A3 提示词 default_prompt")
prompt = default_prompt("ja")
check("提示词含目标语言", ("日本" in prompt or "日本語" in prompt), repr(prompt[:46]))
check("提示词含'只输出译文'约束", ("只输出译文" in prompt or "翻訳結果のみ" in prompt))

section("A4 译文清理 _clean")
check("去中文引号", BaseEngine._clean("「こんにちは」") == "こんにちは")
check("去英文引号", BaseEngine._clean('"hello"') == "hello")

section("A5 引擎映射完整性")
for prov in ["google", "deepl", "baidu", "youdao", "ollama", "openai", "deepseek"]:
    check(f"引擎已注册 {prov}", prov in ALL_ENGINES)

section("A6 配置校验 validate（空配置）")
empty = TranslationConfig()
check("Google 无需 key → 通过", GoogleEngine(empty).validate() is None)
check("DeepL 缺 key → 报错", DeepLEngine(empty).validate() is not None)
check("百度缺 key → 报错", BaiduEngine(empty).validate() is not None)
check("DeepSeek 缺 key → 报错", DeepSeekEngine(empty).validate() is not None)

section("A-互译 方向解析 resolve_langs")
check("互译-中文→(zh,ja)", resolve_langs("你好世界", "auto", MUTUAL_ZH_JA) == ("zh", "ja"))
check("互译-日文→(ja,zh)", resolve_langs("こんにちは世界", "auto", MUTUAL_ZH_JA) == ("ja", "zh"))
check("互译-英文→跳过(None)", resolve_langs("hello world", "auto", MUTUAL_ZH_JA) is None)
check("互译-韩文→跳过(None)", resolve_langs("안녕하세요", "auto", MUTUAL_ZH_JA) is None)
check("普通模式不受影响", resolve_langs("你好", "auto", "ja") == ("auto", "ja"))
check("is_mutual 识别", is_mutual(MUTUAL_ZH_JA) is True and is_mutual("ja") is False)

section("A7 缓存读写")
with tempfile.TemporaryDirectory() as td:
    svc = TranslationService(TranslationConfig(cache_enabled=True), Path(td))
    key = svc._cache_key("你好")
    check("未命中返回 None", svc._cache_get(key) is None)
    svc._cache_put(key, "こんにちは")
    check("写入后可命中", svc._cache_get(key) == "こんにちは")
    svc._flush_cache()
    svc2 = TranslationService(TranslationConfig(cache_enabled=True), Path(td))
    check("重启后从文件加载", svc2._cache_get(key) == "こんにちは")
    svc2.clear_cache()
    check("清空后未命中", svc2._cache_get(key) is None)

section("A8 中日判定与译文校验")
check("中文夹一个假名不误判为日语", guess_language("主播好可爱の") == "zh", guess_language("主播好可爱の"))
check("中文夹日文歌名仍判中文", guess_language("初音ミク的歌") == "zh", guess_language("初音ミク的歌"))
check("日语假名占比高判为日语", guess_language("ガンダム見た") == "ja", guess_language("ガンダム見た"))
check("日语敬语句判为日语", guess_language("了解しました") == "ja", guess_language("了解しました"))
check("原样回显被判未翻译", is_untranslated("这也太强了吧", "这也太强了吧", "zh", "ja"))
check("中文结果被判未翻译", is_untranslated("这也是太强了", "这也太强了吧", "zh", "ja"))
check("正常日文译文通过", not is_untranslated("これは強すぎます", "这也太强了吧", "zh", "ja"))
check("日译中正常通过", not is_untranslated("今天天气很好", "今日はいい天気", "ja", "zh"))
check("目标英文却返回中文被判未翻译", is_untranslated("这是很强的", "这也太强了吧", "zh", "en"))
check(
    "译文里的中文表情名不算中文",
    not is_untranslated("This is impressive [鬼魂]", "这也太强了吧[鬼魂]", "zh", "en"),
)
check(
    "提示词变量替换",
    render_prompt("Translate into {target_en}", "ja") == "Translate into Japanese",
    render_prompt("Translate into {target_en}", "ja"),
)


class _FlakyEngine(BaseEngine):
    """第一次故意返回中文（模拟模型回显），严格模式下返回日文。"""

    provider = "flaky"
    needs_key = False
    supports_strict = True

    def __init__(self, cfg):
        super().__init__(cfg)
        self.calls: list[bool] = []

    async def translate(self, session, text, source, target):
        self.calls.append(self.strict)
        return "これは強すぎます" if self.strict else "这也太强了吧"


class _EchoEngine(BaseEngine):
    """没有提示词可调（模拟机器翻译 API），只能原样回显。"""

    provider = "echo"
    needs_key = False

    async def translate(self, session, text, source, target):
        return "这也太强了吧"


section("A9 回显自动重试")
_fcfg = TranslationConfig()
_fcfg.enabled = True
_fcfg.provider = "flaky"
_fcfg.source_lang = "auto"
_fcfg.target_lang = MUTUAL_ZH_JA
_fcfg.cache_enabled = False
_fsvc = TranslationService(_fcfg, Path(tempfile.mkdtemp(prefix="milu_retry_")))
_flaky = _FlakyEngine(_fcfg)
_fsvc._make_engine = lambda: _flaky  # noqa: SLF001
_got: list[str] = []
_retry_errs: list[str] = []
_fsvc.translated.connect(lambda mid, text: _got.append(text))
_fsvc.failed.connect(lambda mid, err: _retry_errs.append(err))
_fsvc.start()
_ev = QEventLoop()
QTimer.singleShot(400, lambda: _fsvc.submit("r1", "这也太强了吧"))
QTimer.singleShot(1800, _ev.quit)
_ev.exec()
_fsvc.stop()
check("重试后拿到日文译文", _got == ["これは強すぎます"], f"{_got} / 失败 {_retry_errs}")
check("确实调用了两次（普通 + 严格）", _flaky.calls == [False, True], str(_flaky.calls))

_ecfg = TranslationConfig()
_ecfg.enabled = True
_ecfg.provider = "echo"
_ecfg.source_lang = "auto"
_ecfg.target_lang = MUTUAL_ZH_JA
_ecfg.cache_enabled = False
_esvc = TranslationService(_ecfg, Path(tempfile.mkdtemp(prefix="milu_echo_")))
_esvc._make_engine = lambda: _EchoEngine(_ecfg)  # noqa: SLF001
_egot: list[str] = []
_efail: list[str] = []
_esvc.translated.connect(lambda mid, text: _egot.append(text))
_esvc.failed.connect(lambda mid, err: _efail.append(err))
_esvc.start()
_ev2 = QEventLoop()
QTimer.singleShot(400, lambda: _esvc.submit("e1", "这也太强了吧"))
QTimer.singleShot(1500, _ev2.quit)
_ev2.exec()
_esvc.stop()
check("不能重试的引擎不展示原文当译文", not _egot and bool(_efail), f"译文 {_egot} / 失败 {_efail}")

# ----------------------------------------------------------------------
# Part B：完整链路真实翻译
# ----------------------------------------------------------------------
section("B 完整链路真实翻译（DeepSeek 中→日）")
cfg = ConfigStore().load()
t = cfg.translation
print(f"  当前配置: enabled={t.enabled}, provider={t.provider}, "
      f"{t.source_lang}→{t.target_lang}, key={'已填写' if t.deepseek_key.strip() else '空'}")

if not t.deepseek_key.strip():
    print("  [SKIP] 未填写 DeepSeek Key，跳过真实请求")
else:
    # 校验：用真实配置的 key 应该通过
    real_engine = DeepSeekEngine(t)
    check("真实配置校验通过", real_engine.validate() is None, str(real_engine.validate() or ""))

    work = TranslationConfig.from_dict if False else None  # noqa: F841
    svc = TranslationService(t, Path(tempfile.gettempdir()) / "milky_tr_test_cache")
    result: dict[str, object] = {}
    loop = QEventLoop()
    finished = [False]

    def on_done(ok: bool, msg: str) -> None:
        result["ok"], result["msg"] = ok, msg
        finished[0] = True
        loop.quit()

    def on_timeout() -> None:
        if not finished[0]:
            result["ok"], result["msg"] = False, "测试超时（30秒）"
        loop.quit()

    svc.test_done.connect(on_done)
    svc.start()
    QTimer.singleShot(30000, on_timeout)
    QTimer.singleShot(300, lambda: svc.test_async("大家好，欢迎来到直播间！"))
    loop.exec()
    svc.stop()

    ok = bool(result.get("ok"))
    msg = str(result.get("msg", ""))
    check("真实翻译请求成功", ok, msg if not ok else f"译文: {msg}")

    section("C submit 队列 + 缓存命中")
    if ok:
        # submit() 会先检查 enabled，当前用户配置总开关是关的，测试时临时打开
        t.enabled = True
        svc2 = TranslationService(t, Path(tempfile.gettempdir()) / "milky_tr_test_cache2")
        got: list[str] = []
        ev2 = QEventLoop()
        done2 = [0]

        def on_translated(mid: str, text: str) -> None:
            got.append(text)
            done2[0] += 1
            if done2[0] >= 2:
                ev2.quit()

        def to2() -> None:
            if done2[0] < 2:
                ev2.quit()

        svc2.translated.connect(on_translated)
        svc2.start()
        QTimer.singleShot(300, lambda: svc2.submit("m1", "早上好"))
        # 第二条等第一条回调后再投，确保命中缓存路径
        def submit_second() -> None:
            if got:
                svc2.submit("m2", "早上好")
            else:
                QTimer.singleShot(200, submit_second)
        QTimer.singleShot(600, submit_second)
        QTimer.singleShot(30000, to2)
        ev2.exec()
        svc2.stop()
        check("submit 返回译文", len(got) >= 1, f"收到 {len(got)} 条回调")
        check("相同文本命中缓存（两条一致）", len(got) >= 2 and got[0] == got[1],
              f"{got[:2]}")
    else:
        print("  [SKIP] 真实请求未成功，跳过队列测试")

section("D 真实中日互译双向请求（DeepSeek）")
if not t.deepseek_key.strip():
    print("  [SKIP] 未填写 DeepSeek Key，跳过")
else:
    import asyncio
    import aiohttp

    async def _both() -> tuple[str, str]:
        engine = DeepSeekEngine(t)
        async with aiohttp.ClientSession() as session:
            s1, t1 = resolve_langs("直播间的大家晚上好", "auto", MUTUAL_ZH_JA)  # type: ignore[misc]
            zh_to_ja = await engine.translate(session, "直播间的大家晚上好", s1, t1)
            s2, t2 = resolve_langs("今日も配信ありがとう！", "auto", MUTUAL_ZH_JA)  # type: ignore[misc]
            ja_to_zh = await engine.translate(session, "今日も配信ありがとう！", s2, t2)
            return zh_to_ja, ja_to_zh

    try:
        ja_res, zh_res = asyncio.run(_both())
        check("中文→日语译文非空", bool(ja_res.strip()), ja_res)
        check("日语→中文译文非空", bool(zh_res.strip()), zh_res)
        check("两个方向结果不同（确实互译）", ja_res.strip() != zh_res.strip())
    except Exception as exc:  # noqa: BLE001
        check("真实互译双向请求", False, str(exc))

section("结果汇总")
print(f"  通过 {_passed} / 失败 {_failed}")
sys.exit(1 if _failed else 0)
