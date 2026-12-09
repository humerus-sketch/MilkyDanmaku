"""配置管理：数据类定义、持久化、多方案（Profile）管理。"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

APP_DIR_NAME = "MilkyDanmaku"
LEGACY_DIR_NAMES = ("MiluDanmaku",)


def app_home() -> Path:
    """配置与缓存目录。支持通过环境变量 MILU_DANMAKU_HOME 覆盖（便携模式）。"""
    env = os.environ.get("MILU_DANMAKU_HOME")
    if env:
        path = Path(env)
    else:
        base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
        path = Path(base) / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    _migrate_legacy(path)
    return path


def _migrate_legacy(target: Path) -> None:
    """迁移旧版（Milu 弹幕助手）的方案与翻译缓存。

    旧版的 config.json 不迁移：里面可能残留测试用的房间号，
    新版本首次启动会重新引导填写，避免误连到别人的直播间。
    """
    userdata = target / "userdata"
    if (userdata / "config.json").exists():
        return
    base = target.parent
    for name in LEGACY_DIR_NAMES:
        legacy = base / name / "userdata"
        if not (legacy / "config.json").exists():
            continue
        try:
            userdata.mkdir(parents=True, exist_ok=True)
            for pattern in ("profiles.json", "translation_cache.json"):
                src = legacy / pattern
                if src.exists() and not (userdata / pattern).exists():
                    (userdata / pattern).write_bytes(src.read_bytes())
        except Exception:  # noqa: BLE001 - 迁移失败不影响启动
            pass
        return


def parse_room_id(text: Any) -> int:
    """从房间号 / 直播间链接 / 空格分隔的内容中提取房间号。"""
    if isinstance(text, int):
        return text
    raw = str(text or "").strip()
    if not raw:
        return 0
    match = re.search(r"live\.bilibili\.com/(?:h5/|blanc/)?(\d+)", raw)
    if match is None:
        match = re.search(r"(\d{1,12})", raw)
    if match is None:
        return 0
    try:
        return int(match.group(1))
    except ValueError:
        return 0


def user_data_dir() -> Path:
    path = app_home() / "userdata"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_dir() -> Path:
    """打包后资源目录（PyInstaller 单文件模式下指向解包目录）。"""
    import sys

    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base)
    return Path(__file__).resolve().parent.parent


# ----------------------------------------------------------------------
# 配置段
# ----------------------------------------------------------------------
@dataclass
class ConnectionConfig:
    room_id: int = 0
    auto_connect: bool = True
    auto_reconnect: bool = True
    reconnect_max_delay: int = 30
    cookie: str = ""  # 可选：提升接口稳定性
    only_this_room: bool = True  # 只显示本房间内容，过滤跨房广播


DEFAULT_FEED_HOST = "vnpayapi.yldyd.xyz"
DEFAULT_FEED_URL = f"ws://{DEFAULT_FEED_HOST}/dmj/v1/events"
DEFAULT_FEED_TOKEN = ""
_LEGACY_DEFAULT_FEED_URL = f"wss://{DEFAULT_FEED_HOST}/dmj/v1/events"
_FEED_DEFAULT_MIGRATED = "feed_default_migrated"
_BUBBLE_DEFAULT_MIGRATED = "bubble_default_migrated"
_BUBBLE_PALETTE_MIGRATED = "bubble_palette_migrated"
_LEGACY_BUBBLE_COLOR = "#20242C"
# 仅用于识别旧版写入的内置令牌。
_LEGACY_FEED_TOKEN_SHA256 = "da8bc126f93c73476f69ae999996212b3c7fa0af1075b8446a512d28a75e4e0e"

# 临时隐藏推流窗的方式，见 AppearanceConfig.stream_hide_mode
STREAM_HIDE_CLOAK = "cloak"
STREAM_HIDE_GHOST = "ghost"
STREAM_HIDE_CLOSE = "close"
STREAM_HIDE_MODES = (STREAM_HIDE_CLOAK, STREAM_HIDE_GHOST, STREAM_HIDE_CLOSE)


@dataclass
class ExternalFeedConfig:
    """DMJ 连接设置，由当前配置持久化。"""

    url: str = DEFAULT_FEED_URL
    token: str = field(default=DEFAULT_FEED_TOKEN, repr=False)
    max_delay: int = 30
    token_user_supplied: bool = False
    binding_room: str = ""  # 绑定凭据按服务地址和房间保存在系统凭据库。

@dataclass
class WindowConfig:
    x: int = -1
    y: int = -1
    width: int = 560
    height: int = 760
    opacity: int = 100  # 窗口整体不透明度 20-100
    always_on_top: bool = True
    # 默认进编辑模式：新用户第一次打开就能拖能点，配好位置再按 F9 切穿透。
    # 反过来（默认穿透）会出现「窗口在但完全点不动」，很难自己发现原因。
    click_through: bool = False
    show_in_taskbar: bool = False
    # 顶部专用拖动条：开启后只有窗口顶上这条能拖，弹幕区纯浏览。
    # 关掉就退回旧行为（整窗任意位置都能拖），适合习惯随手拖的人。
    drag_bar: bool = True



@dataclass
class AppearanceConfig:
    font_family: str = "Microsoft YaHei UI"
    font_size: int = 22
    name_font_scale: int = 82  # 百分比
    trans_font_scale: int = 88

    avatar_size: int = 40
    show_avatar: bool = True
    show_username: bool = True
    show_time: bool = False
    show_medal: bool = True
    show_user_level: bool = False  # 默认关闭：只保留粉丝牌本体
    medal_scale: int = 100  # 粉丝牌相对字号的比例（%）
    medal_color: str = "#5C94FC"  # 普通粉丝牌固定底色，不随发送者变化
    guard_effect: bool = True  # 舰长/提督/总督胶囊的动态特效（流光、弧光、呼吸）
    show_emotes: bool = True  # 弹幕里的表情 / 房间专属表情包按图片显示
    stream_window: bool = False
    stream_scene: bool = True        # 推流窗口显示预设场景，关闭后使用 stream_bg
    # 隐藏推流窗时怎么藏。不能真的 hide()：窗口一旦不可见，Windows 就不再更新
    # 它的合成表面，OBS 会停在最后一帧。
    #   cloak —— DWM 层隐藏（DWMWA_CLOAK）：屏幕上完全不呈现，但窗口仍在「可见」
    #            状态持续重绘，窗口 DC 照常刷新，采集不会断。
    #   ghost —— 只把整窗不透明度压到 1%：也在刷新，但亮背景上能隐约看出一个方块。
    #   close —— 彻底收掉（旧行为，OBS 会停帧）。
    stream_hide_mode: str = STREAM_HIDE_CLOAK
    stream_x: int = -1
    stream_y: int = -1
    stream_bg: str = "#000000"      # 推流窗口底色（必须不透明，否则 OBS 抓不到）

    text_color: str = "#FFFFFF"
    name_color: str = "#FFD25F"
    trans_color: str = "#7FD8FF"
    gift_color: str = "#FF9BD2"
    sc_color: str = "#FFC94D"
    guard_color: str = "#8FE3FF"
    system_color: str = "#B8B8B8"

    outline_enabled: bool = True
    outline_color: str = "#000000"
    outline_width: int = 3
    shadow_enabled: bool = True
    shadow_color: str = "#000000"
    shadow_offset: int = 2
    shadow_alpha: int = 170

    # 普通弹幕的正文和译文共用气泡。
    bubble_enabled: bool = True
    bubble_color: str = "#CBD6FF"
    bubble_opacity: int = 90
    bubble_radius: int = 14
    bubble_style: str = "swoosh"  # 默认柔和圆角（旧配置兼容字段）
    bubble_tail: bool = True
    # 像素字体：内置 Zpix 点阵字，字号自动吸附到 12 的倍数并关闭文字抗锯齿
    pixel_font: bool = False
    # 大航海专属气泡色：按发送者 guard_level 取色，与粉丝牌图标同色系
    bubble_color_captain: str = "#3A6FCF"  # 舰长（亮蓝）
    bubble_color_admiral: str = "#7548C8"  # 提督（亮紫）
    bubble_color_governor: str = "#B0741E"  # 总督（亮金棕）

    bg_enabled: bool = True
    bg_color: str = "#000000"
    bg_opacity: int = 45
    # 礼物 / 醒目留言 / 上舰这类付费条目共用一档不透明度，比普通弹幕更实一些
    paid_bg_opacity: int = 85
    # 付费条目款式：glow=色晕渐变 / card=原生色卡 / glass=玻璃卡片 / bar=极简侧带 / classic=经典左侧细条
    paid_style: str = "glow"
    paid_entry_effect: bool = True
    item_radius: int = 12
    item_padding: int = 9
    item_spacing: int = 8
    line_spacing: int = 4
    content_margin: int = 12  # 列表与窗口边缘的间距
    # 悬浮窗里用滚轮往回翻历史弹幕（翻到保留条数的最旧一条为止；Ctrl+滚轮仍是调字号）
    wheel_history: bool = True

    max_items: int = 12
    scroll_speed: int = 260  # 像素/秒，越大越快
    animate: bool = True
    fade_top: bool = True
    align_right: bool = False


@dataclass
class TranslationConfig:
    enabled: bool = False
    mode: str = "api"  # api | local
    provider: str = "google"  # google | deepl | baidu | youdao | ollama | openai
    source_lang: str = "auto"
    # 非分窗模式才用这个目标语言；分窗模式按原文语言自动判向（见 split_windows）。
    target_lang: str = "zh_ja"
    # 译文按语言分派到不同窗口（一条弹幕只翻一次）：
    #   日语弹幕 → 中文译文：两个窗口都显示（主窗看懂 + 观众也跟着看懂）
    #   中文 / 英文弹幕 → 日文译文：只进本地主窗，观众端只留原文
    # 关掉则回到「两个窗口完全一致、都显示同一份译文」。
    split_windows: bool = True
    speak_japanese: bool = False
    show_original: bool = True
    keep_emotes: bool = True  # 表情 / 表情包占位符不送去翻译，翻完原样还原
    only_when_needed: bool = True  # 目标语言已相同时跳过
    max_chars: int = 220
    concurrency: int = 3
    timeout: int = 15
    cache_enabled: bool = True

    # DeepL
    deepl_key: str = ""
    deepl_free: bool = True
    # 百度
    baidu_appid: str = ""
    baidu_key: str = ""
    # 有道
    youdao_appid: str = ""
    youdao_key: str = ""
    # Google 自定义镜像
    google_endpoint: str = ""

    # 本地模型 / OpenAI 兼容
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    openai_base_url: str = "http://127.0.0.1:1234/v1"
    openai_key: str = "not-needed"
    openai_model: str = "local-model"

    # DeepSeek（OpenAI 兼容协议）
    deepseek_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-chat"

    # 内置本地模型（GGUF / llama.cpp，Vulkan 后端，拖入即用）
    local_model_path: str = ""      # .gguf 文件路径
    local_server_path: str = ""     # llama-server.exe，留空用随包内置
    local_n_gpu_layers: int = 99    # 卸载到 GPU 的层数，99=全部；0=纯 CPU
    local_n_ctx: int = 2048          # 上下文长度
    local_n_threads: int = 0         # CPU 线程数，0=自动
    local_terms: bool = True         # 附带内置直播术语（主播→配信者 等），减少误译
    local_prewarm: bool = True       # 启动软件时预热本地模型，首句翻译不用等加载

    # 术语库：用户自定义固定译法，每条 {source,target,src_lang,dst_lang,note,enabled}
    glossary: list[dict[str, Any]] = field(default_factory=list)
    glossary_enabled: bool = True

    temperature: float = 0.2
    prompt: str = ""  # 留空使用内置提示词


@dataclass
class BehaviorConfig:
    hotkeys_enabled: bool = True
    hotkey_click_through: str = "F9"
    hotkey_visible: str = "F10"
    hotkey_settings: str = "F11"
    hotkey_clear: str = "F12"
    # 推流窗单独一个键：直播时它盖在最前面，要能随手藏起来又随手叫回来
    hotkey_stream: str = "F8"

    show_gifts: bool = True
    show_super_chat: bool = True
    show_guard: bool = True
    show_enter: bool = False

    block_keywords: str = ""  # 逗号分隔，命中则丢弃
    block_users: str = ""  # 逗号分隔
    min_user_level: int = 0
    max_length: int = 300

    tray_enabled: bool = True
    start_minimized: bool = False


@dataclass
class UIConfig:
    page_preset: str = "gemini"
    page_event_modes: dict[str, str] = field(default_factory=dict)
    page_zoom: int = 100
    language: str = "zh"  # zh | ja
    first_run: bool = True


@dataclass
class AppConfig:
    connection: ConnectionConfig = field(default_factory=ConnectionConfig)
    feed: ExternalFeedConfig = field(default_factory=ExternalFeedConfig)
    window: WindowConfig = field(default_factory=WindowConfig)
    appearance: AppearanceConfig = field(default_factory=AppearanceConfig)
    translation: TranslationConfig = field(default_factory=TranslationConfig)
    behavior: BehaviorConfig = field(default_factory=BehaviorConfig)
    ui: UIConfig = field(default_factory=UIConfig)

    # ------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AppConfig":
        cfg = cls()
        if not isinstance(data, dict):
            return cfg
        _apply_dict(cfg, data)
        modes = cfg.ui.page_event_modes
        cfg.ui.page_event_modes = {
            key: value for key, value in modes.items()
            if isinstance(key, str) and value in ("standard", "light", "off")
        } if isinstance(modes, dict) else {}
        cfg.appearance.bubble_style = normalize_bubble_style(cfg.appearance.bubble_style)
        cfg.appearance.stream_hide_mode = normalize_stream_hide_mode(
            cfg.appearance.stream_hide_mode
        )
        return cfg

    def clone(self) -> "AppConfig":
        return AppConfig.from_dict(self.to_dict())


def _apply_dict(obj: Any, data: dict[str, Any]) -> None:
    """把 dict 中合法的字段写回数据类（容错：忽略未知字段，自动补全缺失字段）。"""
    if not is_dataclass(obj):
        return
    for f in fields(obj):
        if f.name not in data:
            continue
        value = data[f.name]
        current = getattr(obj, f.name)
        if is_dataclass(current):
            if isinstance(value, dict):
                _apply_dict(current, value)
            continue
        if value is None:
            continue
        try:
            if isinstance(current, bool):
                setattr(obj, f.name, bool(value))
            elif isinstance(current, int) and not isinstance(value, bool):
                setattr(obj, f.name, int(value))
            elif isinstance(current, float):
                number = float(value)
                if math.isfinite(number):
                    setattr(obj, f.name, number)
            elif isinstance(current, str):
                setattr(obj, f.name, str(value))
            else:
                setattr(obj, f.name, value)
        except (OverflowError, TypeError, ValueError):
            continue


# ----------------------------------------------------------------------
# 预设文件：导出给别的机器 / 别人用，导入后直接改掉设置里的数值
# ----------------------------------------------------------------------
PRESET_FORMAT = "milky-preset"
PRESET_VERSION = 1
# 只导出「可以分享」的部分：房间号 / Cookie / 翻译密钥一律不进预设文件
PRESET_SECTIONS = ("appearance", "window")
# 别人的屏幕位置别照搬（窗口会跑到对方屏幕外）
PRESET_OMIT: dict[str, tuple[str, ...]] = {"window": ("x", "y")}
_SCALAR_LIMIT = 1_000_000


def preset_payload(cfg: AppConfig) -> dict[str, Any]:
    """把当前配置打包成预设文件的内容（JSON 可序列化）。"""
    from . import __version__

    sections: dict[str, Any] = {}
    for name in PRESET_SECTIONS:
        data = asdict(getattr(cfg, name))
        for key in PRESET_OMIT.get(name, ()):
            data.pop(key, None)
        sections[name] = data
    return {
        "format": PRESET_FORMAT,
        "format_version": PRESET_VERSION,
        "app": "Milky弹幕姬",
        "app_version": __version__,
        "note": "外观与窗口尺寸预设（不含房间号 / Cookie / 翻译密钥）",
        "sections": sections,
    }


def _coerce(current: Any, value: Any) -> tuple[bool, Any]:
    """按当前字段的类型转换预设里的值，转不了就放弃。"""
    if value is None:
        return False, None
    try:
        if isinstance(current, bool):
            if isinstance(value, str):
                return True, value.strip().lower() in ("1", "true", "yes", "on", "是", "はい")
            return True, bool(value)
        if isinstance(current, int) and not isinstance(value, bool):
            number = int(round(float(value)))
            return True, max(-_SCALAR_LIMIT, min(_SCALAR_LIMIT, number))
        if isinstance(current, float):
            number = float(value)
            if not math.isfinite(number):
                return False, None
            return True, max(-_SCALAR_LIMIT, min(_SCALAR_LIMIT, number))
        if isinstance(current, str):
            return True, str(value)
    except (OverflowError, TypeError, ValueError):
        return False, None
    return False, None


def normalize_bubble_style(value: Any) -> str:
    """把款式名收敛成当前存在的款式；已下线或认不出的落回默认款。"""
    legacy_names = {
        "swoosh", "neko", "sticker", "tuck", "px_frame", "px_dotted",
        "px_capsule", "px_title", "px_dark", "px_tag", "px_blue", "px_blue_tag",
    }
    name = str(value or "").strip()
    return name if name in legacy_names else AppearanceConfig.bubble_style


def _is_legacy_feed_token(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    token = value.strip()
    if not token.isascii():
        return False
    return hashlib.sha256(token.encode("ascii")).hexdigest() == _LEGACY_FEED_TOKEN_SHA256


def normalize_stream_hide_mode(value: Any) -> str:
    """推流窗的隐藏方式，认不出的落回「系统隐藏」（隐身效果最彻底的一档）。"""
    name = str(value or "").strip().lower()
    return name if name in STREAM_HIDE_MODES else STREAM_HIDE_CLOAK


def apply_preset(cfg: AppConfig, payload: Any) -> tuple[int, list[str]]:
    """把预设写进配置（就地改），返回 (写入项数, 跳过的字段)。

    容错：不认识的字段、类型不对的值都跳过，不影响其余设置；
    文件明显不是预设（格式标错 / 没有可用的段）时抛 ValueError。
    """
    if not isinstance(payload, dict):
        raise ValueError("root")
    fmt = payload.get("format")
    if fmt not in (None, PRESET_FORMAT):
        raise ValueError("format")
    sections = payload.get("sections")
    if not isinstance(sections, dict):
        # 兼容手写文件：顶层直接写 {"appearance": {...}}
        sections = {k: v for k, v in payload.items() if isinstance(v, dict)}
    if not sections:
        raise ValueError("empty")

    applied = 0
    skipped: list[str] = []
    for name, values in sections.items():
        if name not in PRESET_SECTIONS or not isinstance(values, dict):
            skipped.append(str(name))
            continue
        target = getattr(cfg, name)
        valid = {f.name for f in fields(target)}
        for key, value in values.items():
            if key not in valid or key in PRESET_OMIT.get(name, ()):
                skipped.append(f"{name}.{key}")
                continue
            if name == "appearance" and key == "bubble_style":
                # 旧预设里可能存着已下线的款式：收敛到当前有效的款式，
                # 而不是整项跳过（否则用户看到的是"导入后款式没变"）
                value = normalize_bubble_style(value)
            ok, converted = _coerce(getattr(target, key), value)
            if not ok:
                skipped.append(f"{name}.{key}")
                continue
            setattr(target, key, converted)
            applied += 1
    if not applied:
        raise ValueError("empty")
    return applied, skipped


# ----------------------------------------------------------------------
# 方案存储
# ----------------------------------------------------------------------
DEFAULT_PROFILE_ZH = "默认方案"
DEFAULT_PROFILE_JA = "デフォルト"


class ConfigStore:
    """配置读写 + 多套方案管理。"""

    def __init__(self, home: Path | None = None) -> None:
        self.home = Path(home) if home else user_data_dir()
        self.home.mkdir(parents=True, exist_ok=True)
        self.config_path = self.home / "config.json"
        self.profiles_path = self.home / "profiles.json"
        self._profiles: dict[str, dict[str, Any]] = {}
        self._active: str = ""
        self.load_profiles()

    # ---------------- 当前配置 ----------------
    def load(self) -> AppConfig:
        raw: dict[str, Any] = {}
        if self.config_path.exists():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            except Exception:
                raw = {}
        migrated = False
        appearance = raw.get("appearance") if isinstance(raw, dict) else None
        if isinstance(appearance, dict) and raw.get(_BUBBLE_DEFAULT_MIGRATED) is not True:
            if appearance.get("bubble_style") == "px_frame":
                appearance["bubble_style"] = normalize_bubble_style("")
            raw[_BUBBLE_DEFAULT_MIGRATED] = True
            migrated = True
        if isinstance(appearance, dict) and raw.get(_BUBBLE_PALETTE_MIGRATED) is not True:
            color = appearance.get("bubble_color")
            if (
                isinstance(color, str)
                and color.strip().upper() == _LEGACY_BUBBLE_COLOR
                and normalize_bubble_style(appearance.get("bubble_style")) == AppearanceConfig.bubble_style
            ):
                appearance["bubble_color"] = AppearanceConfig.bubble_color
            raw[_BUBBLE_PALETTE_MIGRATED] = True
            migrated = True

        feed = raw.get("feed") if isinstance(raw, dict) else None
        if isinstance(feed, dict) and raw.get(_FEED_DEFAULT_MIGRATED) is not True:
            saved_url = feed.get("url")
            if isinstance(saved_url, str) and saved_url.strip() == _LEGACY_DEFAULT_FEED_URL:
                feed["url"] = DEFAULT_FEED_URL
            raw[_FEED_DEFAULT_MIGRATED] = True
            migrated = True

        cfg = AppConfig.from_dict(raw)
        if (
            isinstance(feed, dict)
            and feed.get("token_user_supplied") is not True
            and _is_legacy_feed_token(feed.get("token"))
        ):
            cfg.feed.token = ""
            cfg.feed.token_user_supplied = False
            feed["token"] = ""
            migrated = True
        if migrated:
            try:
                _atomic_write(self.config_path, json.dumps(raw, ensure_ascii=False, indent=2))
            except OSError:
                pass
        return cfg

    def save(self, cfg: AppConfig) -> bool:
        try:
            payload = cfg.to_dict()
            payload[_FEED_DEFAULT_MIGRATED] = True
            payload[_BUBBLE_DEFAULT_MIGRATED] = True
            payload[_BUBBLE_PALETTE_MIGRATED] = True
            _atomic_write(self.config_path, json.dumps(payload, ensure_ascii=False, indent=2))
        except Exception:
            return False
        return True

    # ---------------- 方案 ----------------
    def load_profiles(self) -> None:
        if not self.profiles_path.exists():
            self._profiles = {}
            self._active = ""
            return
        try:
            data = json.loads(self.profiles_path.read_text(encoding="utf-8"))
            profiles = data.get("profiles", {}) or {}
            self._profiles = {
                name: profile for name, profile in profiles.items() if isinstance(profile, dict)
            }
            self._active = data.get("active", "") or ""
        except (AttributeError, OSError, ValueError):
            self._profiles = {}
            self._active = ""
            return

        migrated = False
        for profile in self._profiles.values():
            if "feed" in profile:
                profile.pop("feed")
                migrated = True
        if migrated:
            try:
                self._flush_profiles()
            except OSError:
                pass

    def _flush_profiles(self) -> None:
        payload = {"active": self._active, "profiles": self._profiles}
        _atomic_write(self.profiles_path, json.dumps(payload, ensure_ascii=False, indent=2))

    def profile_names(self) -> list[str]:
        return list(self._profiles.keys())

    @property
    def active_profile(self) -> str:
        return self._active

    def save_profile(self, name: str, cfg: AppConfig) -> None:
        name = (name or "").strip()
        if not name:
            return
        profile = cfg.to_dict()
        profile.pop("feed")
        self._profiles[name] = profile
        self._active = name
        self._flush_profiles()

    def load_profile(self, name: str) -> AppConfig | None:
        data = self._profiles.get(name)
        if data is None:
            return None
        self._active = name
        self._flush_profiles()
        return AppConfig.from_dict(copy.deepcopy(data))

    def delete_profile(self, name: str) -> None:
        if name in self._profiles:
            del self._profiles[name]
            if self._active == name:
                self._active = ""
            self._flush_profiles()

    def rename_profile(self, old: str, new: str) -> bool:
        new = (new or "").strip()
        if not new or new in self._profiles or old not in self._profiles:
            return False
        self._profiles[new] = self._profiles.pop(old)
        if self._active == old:
            self._active = new
        self._flush_profiles()
        return True


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


# ----------------------------------------------------------------------
# 便捷读取
# ----------------------------------------------------------------------
def default_font_family() -> str:
    import sys

    if sys.platform.startswith("win"):
        return "Microsoft YaHei UI"
    if sys.platform == "darwin":
        return "PingFang SC"
    return "Noto Sans CJK SC"
