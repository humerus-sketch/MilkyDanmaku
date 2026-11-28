"""本地 GGUF 模型推理：内置 llama.cpp 的 llama-server 子进程。

用户只需拖入 / 选择一个 .gguf 文件，软件自动拉起随包的 llama-server
（Vulkan 后端，AMD / NVIDIA / Intel 通吃），再通过 OpenAI 兼容接口翻译，
无需安装 Ollama、CUDA 或任何 Python 推理库。

对外只暴露：
- resolve_server(cfg)        找到 llama-server.exe
- LlamaServerManager          单例服务管理（启动 / 复用 / 停止 / 状态）
"""

from __future__ import annotations

import atexit
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from ..config import TranslationConfig, app_home
from ..utils.logger import get_logger

log = get_logger("llama_local")

SERVER_EXE = "llama-server.exe"
# 首次加载 1.8B 模型在 GPU 上通常 3-10s，机械盘 / CPU-only 可能更久
STARTUP_TIMEOUT = 180.0
# 预热：/health 通了只代表模型加载完，第一次真正推理还要编译计算图、
# 分配 KV cache。先跑一次 1 token 的空推理，正式翻译就能立刻出字。
WARMUP_TIMEOUT = 150.0
_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def app_root() -> Path:
    """程序根目录：打包后是 _MEIPASS，开发时是仓库根。"""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", None) or os.path.dirname(sys.executable)
        return Path(base)
    return Path(__file__).resolve().parents[2]


def resolve_server(cfg: TranslationConfig) -> Path | None:
    """按优先级找 llama-server.exe：用户指定 → 内置 assets → exe 同级 assets。"""
    candidates: list[Path] = []
    custom = (getattr(cfg, "local_server_path", "") or "").strip()
    if custom:
        candidates.append(Path(custom))
    candidates.append(app_root() / "assets" / "llama" / SERVER_EXE)
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).parent / "assets" / "llama" / SERVER_EXE)
    for path in candidates:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _health_ok(port: int, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/health", timeout=timeout
        ) as resp:
            return int(getattr(resp, "status", resp.getcode())) == 200
    except Exception:  # noqa: BLE001
        return False


def _warmup_request(base_url: str, timeout: float = WARMUP_TIMEOUT) -> float:
    """跑一次只出 1 个 token 的推理，把权重、计算图、KV cache 全部预热。

    返回耗时（秒）。用标准库而不是 aiohttp，方便在工作线程里直接调用。
    """
    payload = {
        "model": "local",
        "messages": [{"role": "user", "content": "你好"}],
        "max_tokens": 1,
        "temperature": 0.0,
        "stream": False,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{base_url}/v1/chat/completions",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    started = time.time()
    with urllib.request.urlopen(request, timeout=timeout) as resp:
        resp.read()
    return time.time() - started


class LlamaServerManager:
    """管理唯一的 llama-server 进程。线程安全，随参数变化自动重启。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._proc: subprocess.Popen | None = None
        self._port = 0
        self._signature: tuple | None = None
        self._warmed: tuple | None = None
        self._last_error = ""
        self._log_path: Path | None = None
        atexit.register(self.stop)

    # ---------------- 查询 ----------------
    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    @property
    def last_error(self) -> str:
        return self._last_error

    @property
    def log_path(self) -> Path | None:
        return self._log_path

    def is_ready(self) -> bool:
        with self._lock:
            return (
                self._proc is not None
                and self._proc.poll() is None
                and self._port > 0
            )

    def status_text(self) -> str:
        with self._lock:
            if self._proc is None:
                return "未启动"
            code = self._proc.poll()
            if code is not None:
                return f"已退出（code={code}）"
            return f"运行中 · 127.0.0.1:{self._port}"

    # ---------------- 启动 / 复用 ----------------
    @staticmethod
    def _signature_of(cfg: TranslationConfig) -> tuple:
        return (
            (getattr(cfg, "local_model_path", "") or "").strip(),
            int(getattr(cfg, "local_n_ctx", 2048) or 2048),
            int(getattr(cfg, "local_n_threads", 0) or 0),
            int(getattr(cfg, "local_n_gpu_layers", 99) or 0),
            (getattr(cfg, "local_server_path", "") or "").strip(),
        )

    def ensure_started(self, cfg: TranslationConfig) -> str:
        """确保服务就绪并返回 base_url；失败抛 RuntimeError（消息可直接展示）。"""
        with self._lock:
            model = (getattr(cfg, "local_model_path", "") or "").strip()
            if not model:
                raise RuntimeError("未选择本地模型文件（.gguf）")
            model_path = Path(model)
            if not model_path.is_file():
                raise RuntimeError(f"模型文件不存在：{model}")
            server = resolve_server(cfg)
            if server is None:
                raise RuntimeError(
                    "未找到 llama-server 推理程序（应随包在 assets/llama/ 下）"
                )

            signature = self._signature_of(cfg)
            if self._proc is not None and self._proc.poll() is None:
                if signature == self._signature and _health_ok(self._port):
                    return self.base_url
                self._stop_locked()

            self._start_locked(cfg, server, model_path, signature)
            return self.base_url

    def _log_dir(self) -> Path:
        path = app_home() / "logs"
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return path

    def _start_locked(
        self,
        cfg: TranslationConfig,
        server: Path,
        model_path: Path,
        signature: tuple,
    ) -> None:
        port = _free_port()
        threads = int(getattr(cfg, "local_n_threads", 0) or 0)
        if threads <= 0:
            threads = max(1, (os.cpu_count() or 4) - 1)
        ctx = max(512, int(getattr(cfg, "local_n_ctx", 2048) or 2048))
        ngl = max(0, int(getattr(cfg, "local_n_gpu_layers", 99) or 0))

        cmd = [
            str(server),
            "-m", str(model_path),
            "--host", "127.0.0.1",
            "--port", str(port),
            "-c", str(ctx),
            "-t", str(threads),
        ]
        if ngl > 0:
            # 不硬设层数：让 llama.cpp 按当前空闲显存自动决定卸载多少层。
            # 硬设 -ngl 99 会中止自动适配（日志见 fit_params ... abort），
            # 显存不足时反而整个回退 CPU。
            cmd += ["--fit", "on"]
        else:
            cmd += ["-ngl", "0"]
        cmd += [
            "-np", "1",          # 单槽串行：显存紧张时更稳，翻译有队列兜底
            "--jinja",           # 启用 GGUF 内置 chat template
            "--no-webui",        # 不需要网页界面，省资源
        ]
        self._log_path = self._log_dir() / "llama-server.log"
        log.info("启动 llama-server: %s", " ".join(cmd))

        try:
            with open(self._log_path, "ab") as log_file:
                log_file.write(
                    f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} start =====\n".encode(
                        "utf-8"
                    )
                )
                proc = subprocess.Popen(
                    cmd,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    cwd=str(server.parent),
                    creationflags=_CREATE_NO_WINDOW,
                )
        except Exception as exc:  # noqa: BLE001
            self._last_error = f"无法启动 llama-server：{exc}"
            raise RuntimeError(self._last_error) from exc

        self._proc = proc
        self._port = port
        self._signature = signature

        deadline = time.time() + STARTUP_TIMEOUT
        while time.time() < deadline:
            if proc.poll() is not None:
                tail = self._tail_log()
                self._last_error = tail or f"llama-server 已退出（code={proc.returncode}）"
                self._proc = None
                self._port = 0
                raise RuntimeError(f"llama-server 启动失败：{self._last_error}")
            if _health_ok(port):
                log.info("llama-server 就绪，端口 %s", port)
                self._last_error = ""
                return
            time.sleep(0.5)

        self._stop_locked()
        self._last_error = "llama-server 启动超时（模型较大时首次加载较慢，可重试）"
        raise RuntimeError(self._last_error)

    def _tail_log(self, limit: int = 1200) -> str:
        if not self._log_path or not self._log_path.is_file():
            return ""
        try:
            data = self._log_path.read_bytes()[-limit:]
            return data.decode("utf-8", "ignore").strip()
        except OSError:
            return ""

    # ---------------- 停止 ----------------
    def _stop_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._port = 0
        self._signature = None
        self._warmed = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:  # noqa: BLE001
            pass

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def is_warmed(self) -> bool:
        with self._lock:
            return self._warmed is not None and self._warmed == self._signature

    def needs_warmup(self, cfg: TranslationConfig) -> bool:
        """按目标配置判断是否还需要预热（换了模型 / 改了上下文都算需要）。"""
        wanted = self._signature_of(cfg)
        with self._lock:
            return self._warmed is None or self._warmed != wanted

    def warmup(self, cfg: TranslationConfig) -> str:
        """启动服务并跑一次空推理；同一套参数只预热一次。

        返回可展示的状态文案；启动或预热失败抛 RuntimeError。
        """
        base = self.ensure_started(cfg)
        with self._lock:
            if self._warmed is not None and self._warmed == self._signature:
                return "已预热"
            signature = self._signature
        try:
            cost = _warmup_request(base)
        except Exception as exc:  # noqa: BLE001
            self._last_error = f"预热失败：{exc}"
            log.warning("本地模型预热失败：%s", exc)
            raise RuntimeError(self._last_error) from exc
        with self._lock:
            if self._signature == signature:
                self._warmed = signature
        log.info("本地模型预热完成，首次推理耗时 %.2fs", cost)
        return f"预热完成（{cost:.1f}s）"

    def restart_with(self, cfg: TranslationConfig) -> str:
        """强制按新配置重启（设置保存后调用）。"""
        with self._lock:
            self._stop_locked()
        return self.ensure_started(cfg)


MANAGER = LlamaServerManager()
