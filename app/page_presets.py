"""Discover packaged web pages and install versioned page ZIPs in the client data directory."""

from __future__ import annotations

import json
import logging
import re
import shutil
import stat
import tempfile
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PRESET_ID = "gemini"
BUILTIN_IDS = (DEFAULT_PRESET_ID, "dsh", "claude", "gpt")
_BUILTIN_ROOT = Path(__file__).resolve().parent.parent / "assets" / "page_presets"
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.I)
_MAX_FILES = 4096
_MAX_BYTES = 256 * 1024 * 1024
_MAX_MANIFEST = 64 * 1024
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class PagePreset:
    id: str
    name: str
    root: Path
    entry: Path
    builtin: bool


def _parts(value: str) -> tuple[str, ...]:
    if len(value) > 4096 or value.count("/") >= 64:
        raise ValueError("页面资源路径过长")
    parts = tuple(value.split("/"))
    for part in parts:
        if (
            not part or len(part) > 255 or part in (".", "..") or part.endswith((" ", "."))
            or any(ord(c) < 32 or c in '<>:"\\|?*' for c in part)
            or _DEVICE.fullmatch(part.split(".", 1)[0].rstrip(" "))
        ):
            raise ValueError("页面资源路径无效")
    return parts


def _is_link(path: Path) -> bool:
    metadata = path.lstat()
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def read_page_preset(root: Path, *, builtin: bool = False) -> PagePreset:
    """Validate a page directory and return its absolute entry path."""
    root = Path(root).absolute()
    manifest = root / "manifest.json"
    if _is_link(root) or _is_link(manifest) or not manifest.is_file():
        raise ValueError("页面清单必须是本地普通文件")
    with manifest.open("rb") as stream:
        content = stream.read(_MAX_MANIFEST + 1)
    if len(content) > _MAX_MANIFEST:
        raise ValueError("页面清单太大")
    try:
        data = json.loads(content.decode("utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("页面清单需要有效的 UTF-8 JSON 对象") from exc
    if not isinstance(data, dict) or type(data.get("schemaVersion")) is not int or data["schemaVersion"] != 1:
        raise ValueError("不支持的页面预设格式")
    preset_id, name, entry = (data.get(key) for key in ("id", "name", "entry"))
    if not isinstance(preset_id, str) or not _ID.fullmatch(preset_id) or _DEVICE.fullmatch(preset_id):
        raise ValueError("页面预设 ID 无效")
    if not isinstance(name, str) or not name.strip() or any(not c.isprintable() for c in name):
        raise ValueError("页面预设名称无效")
    if not isinstance(entry, str):
        raise ValueError("页面预设缺少 HTML 入口")
    entry_path = root
    for part in _parts(entry):
        entry_path /= part
        if _is_link(entry_path):
            raise ValueError("页面入口不可经过链接")
    if entry_path.suffix.lower() not in {".htm", ".html"} or not entry_path.is_file():
        raise ValueError("页面预设需要本地 HTML 入口")
    return PagePreset(preset_id, name.strip(), root, entry_path, builtin)


def resolve_page_preset(preset_id: str, user_home: Path) -> PagePreset | None:
    if not isinstance(preset_id, str) or not _ID.fullmatch(preset_id) or _DEVICE.fullmatch(preset_id):
        return None
    builtin = preset_id in BUILTIN_IDS
    base = _BUILTIN_ROOT if builtin else Path(user_home) / "page_presets"
    try:
        if not base.is_dir() or _is_link(base):
            return None
        preset = read_page_preset(base / preset_id, builtin=builtin)
        return preset if preset.id == preset_id else None
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        _LOG.warning("跳过无效页面预设 %s: %s", preset_id, exc)
        return None


def list_page_presets(user_home: Path) -> list[PagePreset]:
    """Available built-ins in display order, followed by installed user presets."""
    base = Path(user_home) / "page_presets"
    ids = list(BUILTIN_IDS)
    if base.is_dir() and not _is_link(base):
        ids.extend(sorted(p.name for p in base.iterdir() if p.name not in BUILTIN_IDS and _ID.fullmatch(p.name)))
    return [preset for key in ids if (preset := resolve_page_preset(key, user_home)) is not None]


def _unpack(archive: zipfile.ZipFile, staging: Path) -> None:
    members = archive.infolist()
    if len(members) > _MAX_FILES or sum(item.file_size for item in members) > _MAX_BYTES:
        raise ValueError("页面包超出文件数或大小限制")
    paths: dict[tuple[str, ...], tuple[tuple[str, ...], bool]] = {}
    for item in members:
        if item.orig_filename != item.filename or "\0" in item.orig_filename or "\\" in item.orig_filename:
            raise ValueError("页面包文件名无效")
        directory = item.is_dir()
        parts = _parts(item.filename[:-1] if directory else item.filename)
        mode = stat.S_IFMT(item.external_attr >> 16)
        if item.flag_bits & 1 or item.external_attr & 0x400 or mode not in (0, stat.S_IFDIR if directory else stat.S_IFREG):
            raise ValueError("页面包包含加密文件、链接或特殊文件")
        for i in range(1, len(parts) + 1):
            prefix = parts[:i]
            key = tuple(p.casefold() for p in prefix)
            kind = directory or i < len(parts)
            known = paths.get(key)
            if known is not None and (known != (prefix, kind) or not kind):
                raise ValueError("页面包包含同名资源或文件与目录冲突")
            paths[key] = (prefix, kind)
        target = staging.joinpath(*parts)
        if directory:
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, length=65536)


def import_page_preset(archive: Path, user_home: Path) -> PagePreset:
    """Install one ZIP atomically. Existing and built-in presets are never replaced."""
    archive = Path(archive)
    if archive.stat().st_size > _MAX_BYTES:
        raise ValueError("页面 ZIP 超出大小限制")
    base = (Path(user_home) / "page_presets").absolute()
    base.mkdir(parents=True, exist_ok=True)
    if _is_link(base):
        raise ValueError("页面预设目录不能是链接")
    with tempfile.TemporaryDirectory(prefix=".import-", dir=base) as temp:
        staging = Path(temp) / "content"
        staging.mkdir()
        try:
            with zipfile.ZipFile(archive) as bundle:
                _unpack(bundle, staging)
        except (zipfile.BadZipFile, NotImplementedError, EOFError, zlib.error) as exc:
            raise ValueError("无法读取页面 ZIP") from exc
        candidate = read_page_preset(staging)
        destination = base / candidate.id
        if candidate.id in BUILTIN_IDS or destination.exists() or destination.is_symlink():
            raise ValueError(f"页面预设 ID 已存在：{candidate.id}")
        try:
            staging.rename(destination)
        except OSError as exc:
            if destination.exists():
                raise ValueError(f"页面预设 ID 已存在：{candidate.id}") from exc
            raise
        return PagePreset(candidate.id, candidate.name, destination, destination / candidate.entry.relative_to(staging), False)
