"""本地 GGUF 模型翻译自检：启动内置 llama-server，实测中→日 / 日→中。

用法：python tools/llama_local_check.py ["模型路径"]
默认用 Hy-MT2 的下载路径。
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import TranslationConfig  # noqa: E402
from app.translate.emote_protect import mask_emotes, restore_emotes  # noqa: E402
from app.translate.llama_local import MANAGER, resolve_server  # noqa: E402

DEFAULT_MODEL = r"I:\Programs\local_models\hymt2\Hy-MT2-1.8B-StreamRevise-v4-Q4_K_M.gguf"
EN = {"zh": "Chinese", "ja": "Japanese", "en": "English"}


def translate(base: str, text: str, target: str) -> tuple[str, float]:
    payload = {
        "model": "local",
        "messages": [
            {
                "role": "system",
                "content": f"Translate the following segment into {EN.get(target, target)}, "
                "without additional explanation.",
            },
            {"role": "user", "content": text},
        ],
        "temperature": 0.2,
        "max_tokens": 512,
        "stream": False,
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        base + "/v1/chat/completions",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    start = time.time()
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.load(resp)
    cost = time.time() - start
    return (data["choices"][0]["message"]["content"] or "").strip(), cost


def main() -> int:
    model = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODEL
    cfg = TranslationConfig()
    cfg.local_model_path = model
    cfg.local_n_gpu_layers = 99
    cfg.local_n_ctx = 2048
    cfg.local_n_threads = 0

    print("模型:", model)
    print("文件存在:", os.path.isfile(model))
    server = resolve_server(cfg)
    print("推理程序:", server)
    if not server:
        print("FAIL: 未找到 llama-server.exe")
        return 1

    t0 = time.time()
    try:
        base = MANAGER.ensure_started(cfg)
    except Exception as exc:  # noqa: BLE001
        print("FAIL 启动:", exc)
        return 1
    print(f"服务就绪: {base}  用时 {time.time() - t0:.1f}s")

    # 检查 GPU 是否生效
    log_path = MANAGER.log_path
    if log_path and log_path.is_file():
        text = log_path.read_text("utf-8", errors="ignore")
        gpu_hits = [ln for ln in text.splitlines() if "offloaded" in ln.lower() or "vulkan" in ln.lower()]
        print("--- GPU 相关日志 ---")
        for line in gpu_hits[-6:]:
            print(" ", line.strip())

    cases = [
        ("大家好，欢迎来到直播间！", "ja"),
        ("今日の配信もよろしくお願いします", "zh"),
    ]
    ok = True
    for text, target in cases:
        try:
            out, cost = translate(base, text, target)
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL 翻译 [{text}] -> {target}: {exc}")
            ok = False
            continue
        print(f"[{target}] {text}  ->  {out}   ({cost:.2f}s)")

    # 表情保护：模型应原样保留 [[E0]] / [[E1]]，还原后仍是原占位符
    src = "[鬼魂]这也太强了吧[doge]"
    masked, used = mask_emotes(src, ["[鬼魂]", "[doge]"])
    print(f"表情保护: {src}  ->  送翻 {masked}")
    try:
        out, cost = translate(base, masked, "ja")
        restored = restore_emotes(out, used)
        print(f"[ja] {masked}  ->  {out}   ({cost:.2f}s)")
        print(f"还原后: {restored}")
        emote_ok = "[鬼魂]" in restored and "[doge]" in restored
        if not emote_ok:
            print("FAIL 表情没还原完整")
        ok = ok and emote_ok
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL 表情保护翻译: {exc}")
        ok = False

    MANAGER.stop()
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
