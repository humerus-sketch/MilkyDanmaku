"""DMJ 房间申请与本机私密凭据。同步入口由客户端的后台线程调用。"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sys
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import aiohttp
from PySide6.QtCore import QLockFile, QStandardPaths

from .dmj_feed import DmjFeedError, dmj_events_url

_TOKEN = re.compile(r"[A-Za-z0-9_-]{43,128}")
_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")
_STATUSES = {"pending", "approved", "revoked"}


class BindingError(Exception):
    """固定错误码可供界面翻译，不包含请求体、响应原文或凭据。"""

    def __init__(self, code: str, retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


@dataclass(frozen=True)
class Binding:
    id: str
    room_id: str
    status: str
    receiver_token: str = field(default="", repr=False)
    application_token: str = field(default="", repr=False)


# 服务已发回申请令牌，但私库第二次写入失败时，本次进程可重试保存而无需再 POST。
_unsaved_applications: dict[str, Binding] = {}


def _scope(url: str, room_id: str | int) -> tuple[str, str, str]:
    room = str(room_id).strip()
    if not re.fullmatch(r"[1-9][0-9]{0,18}", room) or int(room) > (1 << 63) - 1:
        raise BindingError("invalid_room")
    try:
        parts = urlsplit(dmj_events_url(url))
    except (DmjFeedError, ValueError):
        raise BindingError("invalid_url") from None
    scheme = "https" if parts.scheme == "wss" else "http"
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    if parts.port is not None and parts.port != (443 if scheme == "https" else 80):
        host += f":{parts.port}"
    endpoint = urlunsplit((scheme, host, "/dmj/v1/bindings", "", ""))
    service = "MilkyDanmaku/DMJ/" + hashlib.sha256(f"{endpoint}\0{room}".encode()).hexdigest()
    return endpoint, room, service


def _system_vault():
    # 只选操作系统私库，避免 keyring 的可选明文后端。
    try:
        if sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring
            backend = WinVaultKeyring()
            backend.persist = "local machine"
        elif sys.platform == "darwin":
            from keyring.backends.macOS import Keyring
            backend = Keyring()
        else:
            from keyring.backends.SecretService import Keyring
            backend = Keyring()
        return backend
    except Exception:
        raise BindingError("storage") from None


def _stored(vault, service: str, room: str) -> Binding | None:
    if service in _unsaved_applications:
        record = _unsaved_applications[service]
        _save(vault, service, room, record)
        _unsaved_applications.pop(service, None)
        return record
    try:
        data = vault.get_password(service, room)
        if data is None or data == "{}":
            return None
        record = Binding(**json.loads(data))
        if (record.room_id != room or not _ID.fullmatch(record.id)
                or record.status not in _STATUSES | {"unavailable"}
                or (record.status in ("approved", "pending") and not _TOKEN.fullmatch(record.application_token))
                or (record.receiver_token and not _TOKEN.fullmatch(record.receiver_token))):
            raise ValueError
        return record
    except Exception:
        raise BindingError("storage") from None


def _save(vault, service: str, room: str, record: Binding | None) -> None:
    # 新申请先校验可写性；公开提交只返回一次 applicationToken。
    try:
        if record is not None and record.status in ("revoked", "unavailable"):
            if vault.get_password(service, room) is not None:
                vault.delete_password(service, room)
        value = json.dumps(asdict(record)) if record is not None else "{}"
        vault.set_password(service, room, value)
    except Exception:
        raise BindingError("storage") from None


@contextmanager
def _operation_lock(service: str):
    # 不同进程也须串行，防止一台电脑重复创建或让过期查询覆盖新申请。
    try:
        root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
        directory = Path(root) / "MilkyDanmaku" / "bindings"
        directory.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(directory / (service.rsplit("/", 1)[1] + ".lock")))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            if lock.error() == QLockFile.LockError.LockFailedError:
                raise BindingError("busy", retryable=True)
            raise BindingError("storage")
    except OSError:
        raise BindingError("storage") from None
    try:
        yield
    finally:
        lock.unlock()


def load_binding(url: str, room_id: str | int) -> Binding | None:
    _, room, service = _scope(url, room_id)
    with _operation_lock(service):
        return _stored(_system_vault(), service, room)


async def _exchange(endpoint: str, room: str, previous: Binding | None, anchor: str = "") -> Binding:
    submitting = previous is None
    headers = {"Accept": "application/json", "User-Agent": "MilkyDanmaku/dmj-v1"}
    if previous:
        headers["Authorization"] = "Bearer " + previous.application_token
    try:
        async with aiohttp.ClientSession(headers=headers, timeout=aiohttp.ClientTimeout(total=10),
                                         trust_env=False, cookie_jar=aiohttp.DummyCookieJar()) as session:
            request = (session.post(endpoint, json={"roomId": room, "anchorCode": anchor}, allow_redirects=False)
                       if submitting else session.get(endpoint + "/" + previous.id, allow_redirects=False))
            async with request as response:
                status = response.status
                raw = bytearray()
                async for chunk in response.content.iter_chunked(4096):
                    if len(raw) + len(chunk) > 16384:
                        raise BindingError("submission_unknown" if submitting else "protocol")
                    raw.extend(chunk)
    except (aiohttp.ClientError, OSError, asyncio.TimeoutError):
        raise BindingError("submission_unknown" if submitting else "network", retryable=not submitting) from None
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeError, RecursionError):
        payload = None
    if status != (201 if submitting else 200):
        code = payload.get("error") if isinstance(payload, dict) else None
        if status == 429:
            raise BindingError("rate_limited", retryable=not submitting)
        if status in (408, 425) or status >= 500:
            raise BindingError("submission_unknown" if submitting else "unavailable", retryable=not submitting)
        if status == 404 and code == "APPLICATION_NOT_FOUND" and not submitting:
            raise BindingError("not_found")
        if status == 401 and code == "APPLICATION_TOKEN_REQUIRED" and not submitting:
            raise BindingError("unauthorized")
        raise BindingError("protocol")
    invalid = "submission_unknown" if submitting else "protocol"
    if not isinstance(payload, dict) or payload.get("roomId") != room:
        raise BindingError(invalid)
    ident, state = payload.get("id"), payload.get("status")
    if not isinstance(ident, str) or not _ID.fullmatch(ident) or (previous and ident != previous.id):
        raise BindingError(invalid)
    if not isinstance(state, str) or state not in _STATUSES or (submitting and state != "pending"):
        raise BindingError(invalid)
    application = payload.get("applicationToken") if submitting else previous.application_token
    if not isinstance(application, str) or not _TOKEN.fullmatch(application):
        raise BindingError(invalid)
    receiver = payload.get("receiverToken")
    ready = payload.get("receiverTokenReady", bool(receiver))
    if (type(ready) is not bool or (not ready and receiver is not None)
            or (ready and (state != "approved" or not isinstance(receiver, str) or not _TOKEN.fullmatch(receiver)))):
        raise BindingError(invalid)
    return Binding(ident, room, state, receiver or "", "" if state == "revoked" else application)


def _refresh_saved(endpoint: str, room: str, service: str, vault, saved: Binding) -> Binding:
    if saved.status in ("revoked", "unavailable"):
        return saved
    try:
        record = asyncio.run(_exchange(endpoint, room, saved))
    except BindingError as error:
        if error.code in ("not_found", "unauthorized"):
            _save(vault, service, room, Binding(saved.id, room, "unavailable"))
        raise
    if record != saved:
        _save(vault, service, room, record)
    return record


def _legacy_application(endpoint: str, room: str) -> Binding | None:
    # 旧格式没有记录服务地址，仅在用户明确查询原试点主机时按房间恢复。
    if sys.platform != "win32" or endpoint not in (
        "http://vnpayapi.yldyd.xyz/dmj/v1/bindings", "https://vnpayapi.yldyd.xyz/dmj/v1/bindings"
    ):
        return None
    try:
        from win32ctypes.pywin32 import win32cred
        prefix = f"DMJ/test/room/{room}/"
        credentials = win32cred.CredEnumerate(prefix + "*", 0)
    except ImportError:
        return None
    except Exception as exc:
        if getattr(exc, "winerror", None) == 1168:  # ERROR_NOT_FOUND
            return None
        raise BindingError("storage") from None

    candidate = None
    for item in credentials:
        name = item["TargetName"]
        if item["Type"] != win32cred.CRED_TYPE_GENERIC or not name.startswith(prefix):
            continue
        ident, _, role = name[len(prefix):].partition("/")
        if role != "application" or not _ID.fullmatch(ident):
            continue
        if candidate is not None:
            raise BindingError("ambiguous")
        try:
            blob = item["CredentialBlob"]
            token = blob.decode("utf-16-le") if isinstance(blob, bytes) else blob
            if not isinstance(token, str) or not _TOKEN.fullmatch(token):
                raise ValueError
        except (UnicodeError, ValueError):
            raise BindingError("storage") from None
        candidate = Binding(ident, room, "pending", application_token=token)
    return candidate


def apply_binding(url: str, room_id: str | int, anchor_code: str) -> Binding:
    endpoint, room, service = _scope(url, room_id)
    with _operation_lock(service):
        vault = _system_vault()
        record = _stored(vault, service, room)
        if record is not None and record.status in ("pending", "approved"):
            return _refresh_saved(endpoint, room, service, vault, record)
        if not isinstance(anchor_code, str) or not re.fullmatch(r"[!-~]{1,255}", anchor_code):
            raise BindingError("invalid_anchor")
        _save(vault, service, room, None)
        record = asyncio.run(_exchange(endpoint, room, None, anchor_code))
        _unsaved_applications[service] = record
        _save(vault, service, room, record)
        _unsaved_applications.pop(service, None)
        return record


def refresh_binding(url: str, room_id: str | int, *, recover_local: bool = False) -> Binding:
    endpoint, room, service = _scope(url, room_id)
    with _operation_lock(service):
        vault = _system_vault()
        saved = _stored(vault, service, room)
        if saved is not None:
            return _refresh_saved(endpoint, room, service, vault, saved)
        candidate = _legacy_application(endpoint, room) if recover_local else None
        if candidate is None:
            raise BindingError("not_found")
        # 管理员机器保存的旧接收令牌不参与恢复；一律按申请令牌向原服务领取。
        record = asyncio.run(_exchange(endpoint, room, candidate))
        _save(vault, service, room, record)
        return record
