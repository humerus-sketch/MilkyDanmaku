"""Install a verified Windows portable release, keeping user data in place."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from ..config import resource_dir

_EXE = "MilkyDanmaku.exe"
_STAGE = re.compile(r"\.milky-update-[a-z0-9_]{8}")
_TAG = re.compile(r"v(\d+\.\d+\.\d+)(?:-test-([0-9a-f]{7}))?")
_CONFIRM = "MILKY_UPDATE_CONFIRM_DIR"
_ROLLBACK = "MILKY_UPDATE_ROLLED_BACK"
_LIMIT = 5 * 1024**3


class UpdateInstallError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _installation() -> Path:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        raise UpdateInstallError("unsupported")
    exe = Path(sys.executable)
    root = exe.parent.resolve(strict=True)
    internal = root / "_internal"
    if (exe.name.lower() != _EXE.lower() or exe.is_symlink()
            or not internal.is_dir() or internal.is_symlink() or os.path.isjunction(internal)
            or resource_dir().resolve(strict=True) != internal):
        raise UpdateInstallError("unsupported")
    # MILU_DANMAKU_HOME may be a relative path. Never replace a runtime containing the user's data.
    home = os.environ.get("MILU_DANMAKU_HOME")
    if home:
        data = Path(home) / "userdata"
        if data.resolve().is_relative_to(internal) or data.absolute().is_relative_to(exe.parent / "_internal"):
            raise UpdateInstallError("install_location")
    return root


def _check_runtime_tree(runtime: Path, cancelled: Callable[[], bool] | None) -> None:
    # Custom junctions in an existing installation can lead to user data on another volume.
    pending = [runtime]
    while pending:
        if cancelled and cancelled():
            raise UpdateInstallError("cancelled")
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
                if entry.is_symlink() or attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise UpdateInstallError("install_location")
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))


def _stage_in(root: Path, stage: Path) -> bool:
    return (stage.parent == root and bool(_STAGE.fullmatch(stage.name))
            and not stage.is_symlink() and not os.path.isjunction(stage)
            and stage.resolve() == stage)


@dataclass
class PreparedUpdate:
    root: Path
    stage: Path
    handed_off: bool = False

    def discard(self) -> None:
        if not self.handed_off and _stage_in(self.root, self.stage):
            shutil.rmtree(self.stage, ignore_errors=True)


def _members(archive: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, tuple[str, ...]]]:
    members = archive.infolist()
    if not members or len(members) > 40000 or sum(i.file_size for i in members) > _LIMIT:
        raise UpdateInstallError("package_invalid")
    result = []
    names = set()
    for info in members:
        raw = info.orig_filename
        parts = tuple(raw.removesuffix("/").split("/"))
        file_type = stat.S_IFMT(info.external_attr >> 16)
        if (file_type not in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG)
                or info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT or info.flag_bits & 1
                or any(not p or p.endswith((" ", ".")) or PureWindowsPath(p).is_reserved()
                       or re.search(r'[<>:"\\|?*\x00-\x1f]', p) for p in parts)):
            raise UpdateInstallError("package_invalid")
        if not (parts[0] == "_internal" or (parts == (_EXE,) and not info.is_dir())):
            raise UpdateInstallError("package_invalid")
        key = tuple(p.casefold() for p in parts)
        if key in names:
            raise UpdateInstallError("package_invalid")
        names.add(key)
        result.append((info, parts))
    required = [(_EXE,), ("_internal", "update-build.json"), ("_internal", "assets", "windows-update.ps1"),
                ("_internal", "assets", "dmj-page.js"), ("_internal", "PySide6", "plugins", "platforms", "qwindows.dll")]
    files = {parts for info, parts in result if not info.is_dir() and info.file_size > 0}
    if not all(path in files for path in required):
        raise UpdateInstallError("package_invalid")
    return result


def _check_identity(bundle: Path, expected_tag: str, expected_sha: str | None, expected_build_number: int) -> None:
    match = _TAG.fullmatch(expected_tag)
    marker = bundle / "_internal" / "update-build.json"
    if not match or marker.stat().st_size > 16 * 1024:
        raise UpdateInstallError("package_invalid")
    with marker.open(encoding="utf-8-sig") as stream:
        data = json.load(stream)
    if not isinstance(data, dict):
        raise UpdateInstallError("package_invalid")
    sha = data.get("sha")
    if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{40}", sha):
        raise UpdateInstallError("package_invalid")
    labels = {expected_tag}
    if not match[2]:
        labels.add(f"{expected_tag}-test-{sha[:7]}")
    if (data.get("version") != match[1] or not isinstance(data.get("tag"), str) or data["tag"] not in labels
            or (match[2] and match[2] != sha[:7]) or (expected_sha and sha != expected_sha)
            or (expected_build_number and (type(data.get("build_number")) is not int
                                           or data["build_number"] != expected_build_number))):
        raise UpdateInstallError("package_invalid")


def prepare_update(archive: Path, *, expected_tag: str, expected_sha: str | None = None,
                   expected_build_number: int = 0, cancelled: Callable[[], bool] | None = None) -> PreparedUpdate:
    """Stage on the installation volume. The caller owns the result until handoff."""
    staged = None
    try:
        root = _installation()
        _check_runtime_tree(root / "_internal", cancelled)
        staged = PreparedUpdate(root, Path(tempfile.mkdtemp(prefix=".milky-update-", dir=root)))
        installed = root / "_internal" / "update-build.json"
        if not installed.is_file():
            installed = root / _EXE
        with installed.open("rb") as source:
            installed_digest = hashlib.file_digest(source, "sha256").hexdigest()
        (staged.stage / "source-build").write_text(installed_digest, encoding="ascii")
        bundle = staged.stage / "new"
        bundle.mkdir()
        with zipfile.ZipFile(archive) as package:
            members = _members(package)
            needed = sum(info.file_size for info, _ in members) + 32 * 1024**2
            if shutil.disk_usage(root).free < needed:
                raise UpdateInstallError("disk_space")
            for info, parts in members:
                if cancelled and cancelled():
                    raise UpdateInstallError("cancelled")
                target = bundle.joinpath(*parts)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with package.open(info) as source, target.open("xb") as output:
                    while chunk := source.read(1024 * 1024):
                        if cancelled and cancelled():
                            raise UpdateInstallError("cancelled")
                        output.write(chunk)
        _check_identity(bundle, expected_tag, expected_sha, expected_build_number)
        # Always run the helper belonging to the currently running, trusted installation.
        shutil.copyfile(resource_dir() / "assets" / "windows-update.ps1", staged.stage / "install.ps1")
        return staged
    except BaseException as exc:
        if staged is not None:
            staged.discard()
        if isinstance(exc, OSError):
            code = "install_failed"
            if exc.errno == errno.ENOSPC:
                code = "disk_space"
            elif isinstance(exc, PermissionError):
                code = "install_location"
            elif isinstance(exc, (NotADirectoryError, FileExistsError, IsADirectoryError)):
                code = "package_invalid"
            raise UpdateInstallError(code) from exc
        if isinstance(exc, (zipfile.BadZipFile, NotImplementedError, UnicodeError, ValueError, RecursionError, EOFError)):
            raise UpdateInstallError("package_invalid") from exc
        raise


def launch_update(prepared: PreparedUpdate) -> None:
    """Return only when the native helper has acquired the install lock and the running PID."""
    if prepared.handed_off:
        raise UpdateInstallError("update_busy")
    stage = prepared.stage
    if prepared.root != _installation() or not _stage_in(prepared.root, stage):
        raise UpdateInstallError("install_location")

    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = os.environ.copy()
    if env.get("MILU_DANMAKU_HOME"):
        env["MILU_DANMAKU_HOME"] = str(Path(env["MILU_DANMAKU_HOME"]).resolve())
    # This is an independent PyInstaller process; do not inherit the previous bootloader's state.
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    process = None
    try:
        process = subprocess.Popen(
            [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
             "-ExecutionPolicy", "RemoteSigned", "-File", str(stage / "install.ps1"), str(os.getpid())],
            env=env, cwd=prepared.root, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if (stage / "busy").exists():
                raise UpdateInstallError("update_busy")
            if (stage / "ready").exists() and process.poll() is None:
                (stage / "go").touch(exist_ok=False)
                prepared.handed_off = True
                return
            if process.poll() is not None:
                break
            time.sleep(0.05)
        raise UpdateInstallError("install_failed")
    except OSError as exc:
        raise UpdateInstallError("install_failed") from exc
    finally:
        if process is not None and not prepared.handed_off and process.poll() is None:
            # The helper cannot enter its switch phase until this process sends 'go' and exits.
            try:
                process.terminate()
                process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass  # Without 'go' the helper exits on its own without changing the installation.


def confirm_updated_startup() -> bool:
    """Acknowledge an operational new client. Report whether the helper had to restore this version."""
    restored = os.environ.pop(_ROLLBACK, "") == "1"
    name = os.environ.pop(_CONFIRM, "")
    if name and sys.platform == "win32" and getattr(sys, "frozen", False):
        root = Path(sys.executable).parent.resolve()
        stage = Path(name)
        if _stage_in(root, stage) and (stage / "go").is_file():
            try:
                (stage / "started").touch(exist_ok=True)
            except OSError:
                pass  # The helper will restore the previous installation if confirmation is unavailable.
    return restored
