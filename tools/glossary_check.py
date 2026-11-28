"""术语库 + 本地模型预热自检。

覆盖三块：
1. 术语挑选：方向过滤、只挑命中、用户条目优先于内置、条数上限；
2. 提示词注入：本地模型单条 user 消息 / Ollama system 消息 / 自定义提示词下的取舍；
3. 缓存键与配置持久化；外加预热请求打到桩服务器、设置页表格增删同步。
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MILU_DANMAKU_HOME"] = tempfile.mkdtemp(prefix="milu_gloss_")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from app.config import AppConfig, ConfigStore, TranslationConfig  # noqa: E402
from app.i18n import set_language, tr  # noqa: E402
from app.translate import glossary as G  # noqa: E402
from app.translate import llama_local  # noqa: E402
from app.translate.local_engine import LlamaLocalEngine, OllamaEngine  # noqa: E402
from app.translate.manager import TranslationService  # noqa: E402
from app.ui.avatar import AvatarLoader  # noqa: E402
from app.ui.settings_dialog import SettingsDialog  # noqa: E402

ok = 0
fail = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global ok, fail
    if cond:
        ok += 1
        print(f"  ✓ {name}")
    else:
        fail += 1
        print(f"  ✗ {name}  {detail}")


def make_cfg() -> TranslationConfig:
    return TranslationConfig()


def section(title: str) -> None:
    print(f"\n[{title}]")


# ---------------------------------------------------------------- 术语挑选
def test_pick_terms() -> None:
    section("术语挑选")
    hit = G.pick_terms("主播好可爱", "zh", "ja")
    check("命中内置术语（主播→配信者）", ("主播", "配信者") in hit, str(hit))

    none = G.pick_terms("今天天气不错", "zh", "ja")
    check("没出现就不塞术语", none == [], str(none))

    ja = G.pick_terms("配信者が可愛い", "ja", "zh")
    check("反向命中也生效（配信者→主播）", ("配信者", "主播") in ja, str(ja))

    cross = G.pick_terms("主播好可爱", "zh", "en")
    check("内置术语只对中日生效，不会串到英文", cross == [], str(cross))

    user = [
        G.GlossaryEntry("Milu", "ミル", "zh", "ja"),
        G.GlossaryEntry("Milu", "Milu", "zh", "en"),
    ]
    zh_ja = G.pick_terms("Milu 来了", "zh", "ja", user)
    check("按方向挑用户条目（中→日）", zh_ja == [("Milu", "ミル")], str(zh_ja))
    zh_en = G.pick_terms("Milu 来了", "zh", "en", user)
    check("按方向挑用户条目（中→英）", zh_en == [("Milu", "Milu")], str(zh_en))

    any_dir = [G.GlossaryEntry("小白Orz", "シロOrz")]
    check(
        "通用条目两个方向都生效",
        G.pick_terms("小白Orz 好强", "zh", "ja", any_dir) == [("小白Orz", "シロOrz")]
        and G.pick_terms("小白Orz 好强", "ja", "zh", any_dir) == [("小白Orz", "シロOrz")],
    )

    off = [G.GlossaryEntry("Milu", "ミル", enabled=False)]
    check("停用的条目不参与", G.pick_terms("Milu 来了", "zh", "ja", off) == [])

    override = [G.GlossaryEntry("主播", "Vtuber")]
    pairs = G.pick_terms("主播好可爱", "zh", "ja", override)
    check(
        "用户条目覆盖内置同名词",
        pairs.count(("主播", "Vtuber")) == 1 and all(a != "主播" or b == "Vtuber" for a, b in pairs),
        str(pairs),
    )

    many = [G.GlossaryEntry(f"词{i}", f"語{i}") for i in range(40)]
    text = " ".join(f"词{i}" for i in range(40))
    capped = G.pick_terms(text, "zh", "ja", many)
    check("单句术语有上限", len(capped) == G.MAX_TERMS, str(len(capped)))


def test_format_and_parse() -> None:
    section("格式与导入导出")
    zh_block = G.format_terms_block([("主播", "配信者")], "zh")
    check("中文原文用中文句式", zh_block.startswith("参考下面的翻译："), zh_block)

    ja_block = G.format_terms_block([("配信", "直播")], "ja")
    check("非中文原文用英文句式", ja_block.startswith("Reference the following"), ja_block)
    check("空列表不生成块", G.format_terms_block([], "zh") == "")

    text = "\n".join(
        [
            "source\ttarget\tdirection\tnote",
            "Milu\tミル\tzh>ja\t主播名",
            "粉落とし,粉落,ja>zh,昵称",
            "小白Orz=シロOrz",
            "",
            "# 注释",
            "只有原文",
        ]
    )
    entries = G.parse_glossary_text(text)
    check("导入跳过表头/空行/注释/残缺行", len(entries) == 3, str([e.source for e in entries]))
    check("Tab 分隔解析", entries[0].source == "Milu" and entries[0].src_lang == "zh")
    check("逗号分隔解析", entries[1].target == "粉落" and entries[1].dst_lang == "zh")
    check("等号写法解析为通用", entries[2].source == "小白Orz" and entries[2].src_lang == "")

    tsv = G.format_glossary_tsv(entries)
    check("导出带表头", tsv.splitlines()[0] == "source\ttarget\tdirection\tnote")
    check("导出条数一致", len(tsv.strip().splitlines()) == 4, tsv)
    check("导出可再次导入", len(G.parse_glossary_text(tsv)) == 3)

    bad = G.entries_from([{"source": "x"}, "junk", {"source": "a", "target": "b"}])
    check("脏数据被过滤", len(bad) == 1 and bad[0].source == "a")


# ---------------------------------------------------------------- 提示词注入
def test_engine_prompt() -> None:
    section("提示词注入")
    cfg = make_cfg()
    cfg.glossary = [G.GlossaryEntry("Milu", "ミル", "zh", "ja").to_dict()]

    local = LlamaLocalEngine(cfg)
    messages = local._messages("主播 Milu 好可爱", "ja", "zh")
    body = messages[0]["content"]
    check("本地模型只发一条 user 消息", len(messages) == 1 and messages[0]["role"] == "user")
    check("本地译文带内置术语", "主播 翻译成 配信者" in body, body)
    check("本地译文带自定义术语", "Milu 翻译成 ミル" in body, body)

    quiet = local._messages("今天心情不错", "ja", "zh")[0]["content"]
    check("没命中时不带术语块", "参考下面的翻译" not in quiet, quiet)

    ollama = OllamaEngine(cfg)
    sys_msg = ollama._messages("主播 Milu 好可爱", "ja", "zh")[0]["content"]
    check("Ollama 走 system 提示词", sys_msg.startswith("参考下面的翻译："), sys_msg[:40])

    cfg.prompt = "把这句话翻译成日语。"
    custom = local._messages("主播好可爱", "ja", "zh")[0]["content"]
    check("自定义提示词下不塞内置术语", "主播 翻译成 配信者" not in custom, custom)
    custom2 = local._messages("Milu 来了", "ja", "zh")[0]["content"]
    check("自定义提示词下仍保留术语库", "Milu 翻译成 ミル" in custom2, custom2)

    cfg.prompt = ""
    cfg.glossary_enabled = False
    disabled = local._messages("Milu 来了", "ja", "zh")[0]["content"]
    check("关掉术语库后自定义条目失效", "Milu 翻译成 ミル" not in disabled, disabled)


# ---------------------------------------------------------------- 缓存与配置
def test_cache_and_config() -> None:
    section("缓存键与配置")
    cfg = make_cfg()
    service = TranslationService(cfg, Path(tempfile.mkdtemp(prefix="milu_cache_")))

    base = service._cache_key("主播好可爱", "zh", "ja")
    check("缓存键带术语指纹", "|g" in base, base)

    cfg.glossary = [G.GlossaryEntry("主播", "Vtuber").to_dict()]
    changed = service._cache_key("主播好可爱", "zh", "ja")
    check("改术语库后缓存键变化", changed != base, f"{base} -> {changed}")

    again = TranslationService(cfg, Path(tempfile.mkdtemp(prefix="milu_cache_")))._cache_key(
        "主播好可爱", "zh", "ja"
    )
    check("同样术语配置键稳定", again == changed)

    cfg.glossary_enabled = False
    off_sig = G.glossary_signature(cfg)
    cfg.glossary_enabled = True
    on_sig = G.glossary_signature(cfg)
    check("开关术语库会改变指纹", off_sig != on_sig, f"{off_sig} vs {on_sig}")

    app_cfg = AppConfig()
    app_cfg.translation.glossary = [G.GlossaryEntry("Milu", "ミル", "zh", "ja", "备注").to_dict()]
    restored = AppConfig.from_dict(app_cfg.to_dict())
    check(
        "配置读写保留术语库",
        restored.translation.glossary[0]["target"] == "ミル"
        and restored.translation.glossary[0]["note"] == "备注",
    )


# ---------------------------------------------------------------- 预热
class _StubHandler(BaseHTTPRequestHandler):
    payloads: list[tuple[str, dict]] = []

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            body = {}
        type(self).payloads.append((self.path, body))
        data = json.dumps({"choices": [{"message": {"content": "你"}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args) -> None:  # 静音
        return


def test_warmup() -> None:
    section("本地模型预热")
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        cost = llama_local._warmup_request(base, timeout=5)
        check("预热请求返回耗时", cost >= 0, str(cost))
        path, body = _StubHandler.payloads[-1]
        check("打到 chat/completions", path == "/v1/chat/completions", path)
        check("只生成 1 个 token", body.get("max_tokens") == 1, str(body.get("max_tokens")))
        check("关闭流式与采样", body.get("stream") is False and body.get("temperature") == 0.0)
    finally:
        server.shutdown()
        server.server_close()

    cfg = TranslationConfig()
    cfg.local_model_path = "X:/not/a/real/model.gguf"
    manager = llama_local.LlamaServerManager()
    check("初次使用需要预热", manager.needs_warmup(cfg))
    with manager._lock:
        manager._warmed = manager._signature_of(cfg)
    check("预热完成后不再重复", not manager.needs_warmup(cfg))
    cfg.local_n_ctx = 4096
    check("改上下文后需要重新预热", manager.needs_warmup(cfg))
    manager.stop()


# ---------------------------------------------------------------- 界面
def test_settings_ui() -> None:
    section("设置页术语库")
    set_language("zh")
    cfg = AppConfig()
    cfg.translation.glossary = [
        G.GlossaryEntry("Milu", "ミル", "zh", "ja", "主播名").to_dict(),
        G.GlossaryEntry("粉落とし", "粉落", "ja", "zh").to_dict(),
    ]
    store = ConfigStore(Path(tempfile.mkdtemp(prefix="milu_gloss_ui_")))
    dialog = SettingsDialog(cfg, store, AvatarLoader())
    dialog.tabs.setCurrentIndex(4)
    app.processEvents()

    check("存在术语库标签页", dialog.tabs.tabText(4) == tr("tab.glossary"), dialog.tabs.tabText(4))
    check("表格按配置渲染行", dialog.gloss_table.rowCount() == 2, str(dialog.gloss_table.rowCount()))
    check(
        "方向下拉回显正确",
        dialog.gloss_table.cellWidget(0, 2).currentText() == tr("gloss.dir_zh_ja"),
        dialog.gloss_table.cellWidget(0, 2).currentText(),
    )
    check("计数文案", "2" in dialog.gloss_count_label.text(), dialog.gloss_count_label.text())

    dialog._add_gloss_row()
    row = dialog.gloss_table.rowCount() - 1
    dialog.gloss_table.item(row, 0).setText("小白Orz")
    dialog.gloss_table.item(row, 1).setText("シロOrz")
    dialog.gloss_table.cellWidget(row, 2).setCurrentIndex(1)
    app.processEvents()
    saved = dialog.cfg.translation.glossary
    check("编辑后写回配置", len(saved) == 3 and saved[-1]["source"] == "小白Orz", str(saved))
    check("方向写回配置", saved[-1]["src_lang"] == "zh" and saved[-1]["dst_lang"] == "ja")

    flag = dialog.gloss_table.item(row, 4)
    flag.setCheckState(Qt.Unchecked)
    app.processEvents()
    check("取消勾选写回 enabled", dialog.cfg.translation.glossary[-1]["enabled"] is False)

    dialog.gloss_table.selectRow(0)
    dialog._remove_gloss_rows()
    app.processEvents()
    check("删除选中行", dialog.gloss_table.rowCount() == 2, str(dialog.gloss_table.rowCount()))
    check("删除后配置同步", len(dialog.cfg.translation.glossary) == 2)

    dialog.gloss_enabled_box.setChecked(False)
    check("开关写回配置", dialog.cfg.translation.glossary_enabled is False)

    dialog._load_builtin_glossary()
    app.processEvents()
    builtin_count = len(dialog.cfg.translation.glossary)
    check("可载入内置术语", builtin_count > 2, str(builtin_count))
    dialog._load_builtin_glossary()
    app.processEvents()
    check("重复载入不产生副本", len(dialog.cfg.translation.glossary) == builtin_count)

    dialog.close()


def main() -> None:
    started = time.time()
    test_pick_terms()
    test_format_and_parse()
    test_engine_prompt()
    test_cache_and_config()
    test_warmup()
    test_settings_ui()
    print(f"\n通过 {ok} 项，失败 {fail} 项，耗时 {time.time() - started:.1f}s")
    sys.exit(0 if fail == 0 else 1)


if __name__ == "__main__":
    main()
