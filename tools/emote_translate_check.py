"""「表情 / 表情包不翻译」自检。

A. 占位符保护与还原（含模型改写标记、吞标记的兜底）
B. 翻译链路：引擎只看到保护标记，译文里还原成原占位符；纯表情不翻译
C. 渲染：译文行的表情按图片绘制，不再露出 `[鬼魂]` 字面文字
"""

from __future__ import annotations

import asyncio
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from app.config import AppConfig, TranslationConfig
from app.models import KIND_DANMAKU, DanmakuMessage, Emote
from app.translate.emote_protect import (
    has_translatable_text,
    mask_emotes,
    restore_emotes,
)
from app.translate.manager import TranslationService
from app.ui.renderer import render_item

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


EMOTES = {
    "[鬼魂]": Emote(key="[鬼魂]", url="http://x/1.png", width=20, height=20, unique="emoji_1"),
    "[doge]": Emote(key="[doge]", url="http://x/2.png", width=20, height=20, unique="emoji_2"),
    "[大笑]": Emote(key="[大笑]", url="http://x/3.png", width=150, height=150, unique="room_3"),
}

# ----------------------------------------------------------------------
section("A1 表情占位符保护 mask_emotes")
masked, used = mask_emotes("[鬼魂]这也太强了吧", EMOTES)
check("开头表情被替换", "[[E0]]" in masked and "[鬼魂]" not in masked, repr(masked))
check("记录顺序正确", used == ["[鬼魂]"], repr(used))

masked, used = mask_emotes("这[doge]也太[鬼魂]强了", EMOTES)
check("句中多个表情按顺序编号", "[[E0]]" in masked and "[[E1]]" in masked, repr(masked))
check("顺序为 doge → 鬼魂", used == ["[doge]", "[鬼魂]"], repr(used))

masked, used = mask_emotes("普通文字没有表情", EMOTES)
check("无表情时原样返回", masked == "普通文字没有表情" and used == [], repr(masked))

masked, used = mask_emotes("[不在列表]也保留", EMOTES)
check("不认识的中括号不动", "[不在列表]" in masked and not used, repr(masked))

masked, used = mask_emotes("[鬼魂][doge]", EMOTES)
check("纯表情无可翻内容", len(used) == 2 and not has_translatable_text(masked), repr(masked))
check("未解析到图的表情也算纯表情", not has_translatable_text("[未知表情]"))
check("纯 emoji 无可翻内容", not has_translatable_text("😀😀🎉"))
check("纯标点无可翻内容", not has_translatable_text("？？？……"))
check("表情后带文字仍要翻", has_translatable_text("[[E0]]说得好"))

section("A2 译文还原 restore_emotes")
check("标准标记还原", restore_emotes("[[E0]] これは強い", ["[鬼魂]"]) == "[鬼魂] これは強い")
check("单括号也能还原", "[鬼魂]" in restore_emotes("[E0] これは強い", ["[鬼魂]"]))
check("全角括号也能还原", "[鬼魂]" in restore_emotes("【E0】これは強い", ["[鬼魂]"]))
check("带空格也能还原", "[鬼魂]" in restore_emotes("[[ E0 ]] これは強い", ["[鬼魂]"]))
check(
    "顺序错乱按编号还原",
    restore_emotes("[[E1]]x[[E0]]", ["[doge]", "[鬼魂]"]) == "[鬼魂]x[doge]",
)
check(
    "标记被吞时补在末尾",
    restore_emotes("これは強い", ["[鬼魂]"]) == "これは強い[鬼魂]",
)
check("无表情时不做改动", restore_emotes("これは強い", []) == "これは強い")

# ----------------------------------------------------------------------
section("B1 翻译链路（假引擎，不发真实请求）")


class FakeEngine:
    """模拟翻译引擎：把标记原样保留，便于验证链路。"""

    def __init__(self) -> None:
        self.seen: list[str] = []

    def validate(self) -> str | None:
        return None

    async def translate(self, session, text: str, source: str, target: str) -> str:
        self.seen.append(text)
        # 英文译文 + 原样保留的保护标记（模拟真实翻译结果）
        tokens = "".join(re.findall(r"\[\[E\d+\]\]", text))
        return "This is impressive " + tokens


cfg = TranslationConfig()
cfg.enabled = True
cfg.provider = "fake"
cfg.source_lang = "auto"
cfg.target_lang = "en"
# 这个用例验证「中文→英文」的链路，关掉分窗（分窗会按原文语言判向成 中→日）
cfg.split_windows = False
cfg.only_when_needed = True
cfg.cache_enabled = False
svc = TranslationService(cfg, Path(tempfile.mkdtemp(prefix="milu_emote_")))
fake = FakeEngine()
svc._make_engine = lambda: fake  # noqa: SLF001


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


svc.start()
wait(400)

results: list[tuple[str, str]] = []
svc.translated.connect(lambda mid, text: results.append((mid, text)))


svc.submit("m1", "[鬼魂]这也太强了吧", EMOTES)
wait(900)
check("引擎收到了保护标记", fake.seen and "[[E0]]" in fake.seen[0], repr(fake.seen))
check("引擎没收到方括号表情", fake.seen and "[鬼魂]" not in fake.seen[0], repr(fake.seen))
check("译文还原成原占位符", bool(results) and "[鬼魂]" in results[-1][1], repr(results[-1:]))

before = len(results)
svc.submit("m2", "[doge]", EMOTES)
wait(700)
check("纯表情弹幕不翻译", len(results) == before, f"results={len(results)}")

before = len(results)
svc.submit("m2b", "😀😀🎉", EMOTES)
svc.submit("m2c", "[未知表情]", EMOTES)
wait(700)
check("纯 emoji / 未知表情也不翻译", len(results) == before, f"results={len(results)}")

# 即使关掉「已是目标语言跳过」，纯表情也一律不翻
cfg.only_when_needed = False
before = len(results)
svc.submit("m2d", "[大笑]！", EMOTES)
wait(700)
check("关掉跳过选项后纯表情仍不翻", len(results) == before, f"results={len(results)}")
cfg.only_when_needed = True

results.clear()
fake.seen.clear()
cfg.keep_emotes = False
svc.submit("m3", "[鬼魂]这也太强了吧", EMOTES)
wait(900)
check("关闭开关后表情照常送翻", fake.seen and "[鬼魂]" in fake.seen[0], repr(fake.seen))
cfg.keep_emotes = True
svc.stop()

# ----------------------------------------------------------------------
section("C1 译文行渲染表情图")
app_cfg = AppConfig()
app_cfg.appearance.show_emotes = True
app_cfg.appearance.show_avatar = False
emote_pm = {}
for key, emote in EMOTES.items():
    pm = QPixmap(emote.width, emote.height)
    pm.fill(QColor("#E5484D"))
    emote_pm[key] = pm


def make_msg(translated: str) -> DanmakuMessage:
    return DanmakuMessage(
        kind=KIND_DANMAKU,
        username="",
        content="[鬼魂]这也太强了吧",
        emotes=dict(EMOTES),
        translated=translated,
        translate_state=2,
    )


item_img = render_item(make_msg("[鬼魂] これは強い"), app_cfg, 420, None, 1.0, emote_pm)
item_txt = render_item(make_msg("[鬼魂] これは強い"), app_cfg, 420, None, 1.0, {})
check("译文行渲染成功", item_img is not None and item_img.pixmap.width() > 0)
check(
    "表情按图片绘制（比字面 [鬼魂] 更窄）",
    item_img is not None and item_txt is not None and item_img.pixmap.width() < item_txt.pixmap.width(),
    f"img={item_img.pixmap.width() if item_img else 0} text={item_txt.pixmap.width() if item_txt else 0}",
)

# 译文行里的表情图必须真的画出来：取表情图中心附近的像素比对颜色
if item_img is not None:
    image = item_img.pixmap.toImage()
    dpr = max(1, int(round(item_img.pixmap.devicePixelRatio())))
    target = QColor("#E5484D").rgb()
    hits = 0
    for x in range(image.width()):
        for y in range(image.height()):
            if image.pixel(x, y) == target:
                hits += 1
    check("译文行里确实画出了表情像素", hits > 50, f"hits={hits}")

print(f"\n通过 {_passed} 项，失败 {_failed} 项")
sys.exit(1 if _failed else 0)
