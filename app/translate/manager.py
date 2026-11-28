"""翻译调度服务：异步队列、并发控制、缓存、去重。"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections import OrderedDict
from pathlib import Path
import aiohttp
from PySide6.QtCore import QObject, Signal

from ..config import TranslationConfig
from ..utils.logger import get_logger
from .api_engine import API_ENGINES
from .base import (
    BaseEngine,
    TranslationError,
    guess_language,
    is_untranslated,
    resolve_langs,
    should_translate,
)
from .emote_protect import has_translatable_text, mask_emotes, restore_emotes
from .glossary import glossary_signature
from .local_engine import LOCAL_ENGINES

log = get_logger("translate")

ALL_ENGINES: dict[str, type[BaseEngine]] = {**API_ENGINES, **LOCAL_ENGINES}


class TranslationService(QObject):
    """跨线程翻译服务：GUI 线程 submit()，工作线程异步请求，信号回传结果。"""

    translated = Signal(str, str)  # msg_id, 译文
    # 带目标语言的版本：窗口分派要看这条译文是哪个语言（中文译文只进推流窗，
    # 日文译文只进本地主窗）。旧信号保留给自检脚本，行为不变。
    translated_for = Signal(str, str, str)  # msg_id, 译文, 目标语言
    failed = Signal(str, str)  # msg_id, 错误
    pending_changed = Signal(int)  # 队列长度
    cache_changed = Signal(int)  # 缓存条数
    test_done = Signal(bool, str)  # 成功?, 结果/错误

    CACHE_FILE = "translation_cache.json"

    def __init__(self, cfg: TranslationConfig, cache_dir: Path, parent: QObject | None = None):
        super().__init__(parent)
        self._cfg = cfg
        self._cache_dir = Path(cache_dir)
        self._cache: OrderedDict[str, str] = OrderedDict()
        self._cache_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue | None = None
        self._workers: list[asyncio.Task] = []
        self._inflight: dict[str, list[str]] = {}
        self._stop = threading.Event()
        self._session: aiohttp.ClientSession | None = None
        self._pending = 0
        self._dropped = 0
        self._cache_dirty = False
        self._load_cache()

    # ------------------------------------------------------------------
    # 生命周期
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="translation", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        loop = self._loop
        if loop is not None:
            try:
                loop.call_soon_threadsafe(lambda: [t.cancel() for t in self._workers])
                loop.call_soon_threadsafe(loop.stop)
            except RuntimeError:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)
        self._flush_cache()

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._queue = asyncio.Queue()
        loop.create_task(self._session_holder())
        self._spawn_workers()
        try:
            loop.run_forever()
        except Exception:  # noqa: BLE001
            log.debug("翻译线程结束", exc_info=True)
        finally:
            try:
                loop.run_until_complete(self._shutdown())
            except Exception:  # noqa: BLE001
                pass
            loop.close()
            self._loop = None

    async def _session_holder(self) -> None:
        self._session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=None, sock_connect=10),
            headers={"User-Agent": "MilkyDanmaku/1.1"},
        )

    async def _shutdown(self) -> None:
        if self._session:
            await self._session.close()
            self._session = None

    def _spawn_workers(self) -> None:
        count = max(1, min(8, int(self._cfg.concurrency)))
        self._workers = [asyncio.ensure_future(self._worker()) for _ in range(count)]

    def _restart_workers(self) -> None:
        for task in self._workers:
            task.cancel()
        self._workers = []
        self._spawn_workers()

    # ------------------------------------------------------------------
    # 配置
    def update_config(self, cfg: TranslationConfig) -> None:
        old_conc = self._cfg.concurrency
        self._cfg = cfg
        loop = self._loop
        if loop is not None and old_conc != cfg.concurrency:
            loop.call_soon_threadsafe(self._restart_workers)

    def _plan(self, text: str) -> tuple[str, str] | None:
        """这条弹幕该翻成什么语言，返回 (source, target)；None 表示不翻。

        分窗模式按原文语言定方向，一条弹幕只翻一次：
          日语          → 中文（主窗能看懂 + 推流窗给观众）
          中文 / 英文等 → 日语（主窗给日语观众看的那一侧）
        非分窗模式沿用配置里的目标语言（中日互译时按文本语言自动判向）。
        """
        if not getattr(self._cfg, "split_windows", False):
            return resolve_langs(text, self._cfg.source_lang, self._cfg.target_lang)
        source = guess_language(text)
        if source == "unknown":
            return None
        target = "zh" if source == "ja" else "ja"
        if source == target:
            return None
        return source, target

    @property
    def cache_size(self) -> int:
        with self._cache_lock:
            return len(self._cache)

    # ------------------------------------------------------------------
    # 提交翻译
    def submit(self, msg_id: str, text: str, emotes: object = None) -> None:
        """GUI 线程调用。命中缓存时立即返回结果。

        emotes 为这条弹幕的表情占位符（msg.emotes 或键列表）。开启「表情不翻译」
        时先把 `[鬼魂]` 这类占位符换成保护标记，翻完再还原，表情图不会丢。
        """
        if not self._cfg.enabled:
            return
        text = (text or "").strip()
        if not text or len(text) > max(10, self._cfg.max_chars):
            return
        # 表情占位符先摘掉再判语言：`[鬼魂]` 里的汉字会把纯英文弹幕误判成中文
        if self._cfg.keep_emotes:
            masked, used = mask_emotes(text, emotes)
        else:
            masked, used = text, []
        # 纯表情 / 纯 emoji / 纯标点弹幕没有可翻内容，原行已经有表情图，不必再生成译文行
        if not has_translatable_text(masked):
            return
        # 每条弹幕只翻一个方向：方向由原文语言决定（见 _plan）
        plan = self._plan(masked)
        if plan is None:
            return
        source, target = plan
        if self._cfg.only_when_needed and not should_translate(masked, target):
            return
        key = self._cache_key(text, source, target, used=used)
        cached = self._cache_get(key)
        if cached is not None:
            self._emit(msg_id, cached, target)
            return
        # 弹幕风暴时无上限入队会让翻译线程和 GUI 回调越积越多，
        # 页面越卡越慢。超出上限的条目直接跳过（它们很快就会被挤出屏幕）。
        pending_limit = max(8, min(32, int(self._cfg.concurrency) * 4))
        if self._pending >= pending_limit:
            self._dropped += 1
            return
        loop = self._loop
        if loop is None or self._queue is None:
            return
        self._pending += 1
        self.pending_changed.emit(self._pending)
        loop.call_soon_threadsafe(self._enqueue, msg_id, text, masked, used, source, target)

    def _emit(self, msg_id: str, text: str, target: str) -> None:
        """回传译文：旧信号（无语言）+ 带语言的新信号，后者决定进哪个窗口。"""
        self.translated.emit(msg_id, text)
        self.translated_for.emit(msg_id, text, target)

    def _enqueue(
        self,
        msg_id: str,
        text: str,
        masked: str,
        used: list[str],
        source: str,
        target: str,
    ) -> None:
        if self._queue is not None:
            self._queue.put_nowait((msg_id, text, masked, used, source, target))

    async def _worker(self) -> None:
        while True:
            try:
                msg_id, text, masked, used, source, target = await self._queue.get()
            except asyncio.CancelledError:
                return
            try:
                await self._handle(msg_id, text, masked, used, source, target)
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                log.debug("翻译任务异常: %s", exc)
            finally:
                self._pending = max(0, self._pending - 1)
                self.pending_changed.emit(self._pending)
                self._queue.task_done()

    async def _handle(
        self,
        msg_id: str,
        text: str,
        masked: str,
        used: list[str],
        source: str,
        target: str,
    ) -> None:
        key = self._cache_key(text, source, target, used=used)
        cached = self._cache_get(key)
        if cached is not None:
            self._emit(msg_id, cached, target)
            return

        # 相同文本正在请求中 -> 合并等待
        if key in self._inflight:
            self._inflight[key].append(msg_id)
            return
        self._inflight[key] = [msg_id]

        engine = self._make_engine()
        try:
            if engine is None:
                raise TranslationError("翻译引擎未配置")
            if self._session is None:
                raise TranslationError("翻译服务尚未就绪")
            result = await engine.translate(self._session, masked, source, target)
            # 保护标记换回表情占位符，译文行才能照常显示表情 / 表情包图片
            result = restore_emotes((result or "").strip(), used).strip()
            # 中日互译最常见的失败是「中文原文直接返回中文」，其次是模型返回空内容。
            # 先校验再重试一次，仍然不合格就不展示，免得观众把原文当译文看。
            if not result or is_untranslated(result, masked, source, target):
                if result:
                    log.debug("译文疑似未翻译：%r -> %r", masked, result)
                retried = await self._retry_strict(engine, masked, used, source, target)
                if retried is None:
                    raise TranslationError(
                        "译文为空" if not result
                        else "模型没有翻译成目标语言（可换模型或留空提示词）"
                    )
                result = retried
        except TranslationError as exc:
            for mid in self._inflight.pop(key, []):
                self.failed.emit(mid, str(exc))
            return
        except asyncio.CancelledError:
            self._inflight.pop(key, None)
            raise
        except Exception as exc:  # noqa: BLE001
            for mid in self._inflight.pop(key, []):
                self.failed.emit(mid, str(exc))
            return

        self._cache_put(key, result)
        for mid in self._inflight.pop(key, []):
            self._emit(mid, result, target)

    async def _retry_strict(
        self,
        engine: BaseEngine,
        masked: str,
        used: list[str],
        source: str,
        target: str,
    ) -> str | None:
        """用「严格模式」重试一次；不支持提示词或仍不合格时返回 None。"""
        if not getattr(engine, "supports_strict", False) or self._session is None:
            return None
        try:
            engine.strict = True
            retry = await engine.translate(self._session, masked, source, target)
        except Exception as exc:  # noqa: BLE001
            log.debug("严格模式重试失败: %s", exc)
            return None
        finally:
            engine.strict = False
        retry = restore_emotes((retry or "").strip(), used).strip()
        if not retry or is_untranslated(retry, masked, source, target):
            return None
        return retry

    def _make_engine(self) -> BaseEngine | None:
        cls = ALL_ENGINES.get(self._cfg.provider)
        if cls is None:
            return None
        engine = cls(self._cfg)
        return engine

    # ------------------------------------------------------------------
    # 测试
    def test_async(self, text: str) -> None:
        loop = self._loop
        if loop is None:
            self.test_done.emit(False, "翻译服务未启动")
            return
        loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._test(text)))

    async def _test(self, text: str) -> None:
        engine = self._make_engine()
        if engine is None:
            self.test_done.emit(False, "翻译引擎未配置")
            return
        problem = engine.validate()
        if problem:
            self.test_done.emit(False, problem)
            return
        if self._session is None:
            self.test_done.emit(False, "翻译服务尚未就绪")
            return
        # 和真实弹幕用同一套判向逻辑，测试通过就等于实际链路能翻
        direction = self._plan(text)
        if direction is None:
            self.test_done.emit(False, "这段文本没有可翻的内容（或已是目标语言）")
            return
        source, target = direction
        try:
            result = await engine.translate(self._session, text, source, target)
            if is_untranslated(result, text, source, target):
                retried = await self._retry_strict(engine, text, [], source, target)
                if retried is None:
                    self.test_done.emit(False, "模型没有翻译成目标语言（可换模型或留空提示词）")
                    return
                result = retried
            self.test_done.emit(True, result)
        except TranslationError as exc:
            self.test_done.emit(False, str(exc))
        except Exception as exc:  # noqa: BLE001
            self.test_done.emit(False, str(exc))

    # ------------------------------------------------------------------
    # 缓存
    def _cache_key(
        self,
        text: str,
        source: str | None = None,
        target: str | None = None,
        used: list[str] | None = None,
    ) -> str:
        src = self._cfg.source_lang if source is None else source
        tgt = self._cfg.target_lang if target is None else target
        key = f"{self._cfg.provider}|{src}|{tgt}|{text}"
        # 同一句话带不同表情时还原结果不同，把表情签名并进键里避免串味
        if used:
            key += "|" + ",".join(used)
        # 术语库改动后必须重新翻译，否则会命中改词前的旧译文
        sig = glossary_signature(self._cfg)
        if sig:
            key += "|g" + sig
        return key

    def _cache_get(self, key: str) -> str | None:
        if not self._cfg.cache_enabled:
            return None
        with self._cache_lock:
            value = self._cache.get(key)
            if value is not None:
                self._cache.move_to_end(key)
            return value

    def _cache_put(self, key: str, value: str) -> None:
        if not self._cfg.cache_enabled:
            return
        with self._cache_lock:
            self._cache[key] = value
            self._cache.move_to_end(key)
            while len(self._cache) > 5000:
                self._cache.popitem(last=False)
            size = len(self._cache)
        self._cache_dirty = True
        self.cache_changed.emit(size)

    def _cache_path(self) -> Path:
        return self._cache_dir / self.CACHE_FILE

    def _load_cache(self) -> None:
        path = self._cache_path()
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                with self._cache_lock:
                    for key, value in list(data.items())[-5000:]:
                        if isinstance(key, str) and isinstance(value, str):
                            self._cache[key] = value
        except Exception:  # noqa: BLE001
            log.debug("读取翻译缓存失败")

    def _flush_cache(self) -> None:
        if not self._cache_dirty:
            return
        try:
            with self._cache_lock:
                data = dict(list(self._cache.items())[-3000:])
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            self._cache_path().write_text(
                json.dumps(data, ensure_ascii=False), encoding="utf-8"
            )
            self._cache_dirty = False
        except Exception:  # noqa: BLE001
            log.debug("写入翻译缓存失败")

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._cache.clear()
        self._cache_dirty = True
        self._flush_cache()
        self.cache_changed.emit(0)


def describe_engine(provider: str) -> str:
    labels: dict[str, str] = {
        "google": "Google Translate",
        "deepl": "DeepL",
        "baidu": "百度翻译 / Baidu",
        "youdao": "有道翻译 / Youdao",
        "ollama": "Ollama (Local)",
        "openai": "OpenAI Compatible (Local)",
        "deepseek": "DeepSeek API",
        "llama_local": "本地模型 · llama.cpp (GGUF)",
    }
    return labels.get(provider, provider)


__all__ = ["TranslationService", "ALL_ENGINES", "describe_engine", "TranslationError", "time"]
