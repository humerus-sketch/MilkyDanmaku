"""B 站接口访问：房间解析、弹幕服务器信息、WBI 签名、buvid。"""

from __future__ import annotations

import functools
import hashlib
import re
import time
import urllib.parse
from typing import Any

from ..utils.logger import get_logger

log = get_logger("bili.auth")

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

API_ROOM_INIT = "https://api.live.bilibili.com/room/v1/Room/room_init"
API_ROOM_INFO = "https://api.live.bilibili.com/xlive/web-room/v1/index/getInfoByRoom"
API_DANMU_INFO = "https://api.live.bilibili.com/xlive/web-room/v1/index/getDanmuInfo"
API_NAV = "https://api.bilibili.com/x/web-interface/nav"
API_SPI = "https://api.bilibili.com/x/frontend/finger/spi"
API_CARD = "https://api.bilibili.com/x/web-interface/card"

REFERER = "https://live.bilibili.com/"


class BiliApiError(Exception):
    """接口返回错误码。"""

    def __init__(self, message: str, code: int = -1) -> None:
        super().__init__(message)
        self.code = code


def describe_error(exc: Exception) -> str:
    """把接口错误码翻译成用户能看懂的提示。"""
    from ..i18n import tr

    if isinstance(exc, BiliApiError):
        if exc.code == 60004:
            return tr("err.room_not_exist")
        if exc.code in (-352, -412, 412):
            return tr("err.risk")
        if exc.code in (19002000, 19002001):
            return tr("err.banned")
        return str(exc) or f"error {exc.code}"
    return tr("err.network", msg=str(exc) or exc.__class__.__name__)


# 这些错误重连也不会变好：房间号错了 / 被封 / 被风控
NON_RETRYABLE_CODES = {60004, 19002000, 19002001, -352, -412, 412}


def is_retryable(exc: Exception) -> bool:
    if isinstance(exc, BiliApiError):
        return exc.code not in NON_RETRYABLE_CODES
    return True


def base_headers(cookie: str = "") -> dict[str, str]:
    headers = {
        "User-Agent": UA,
        "Referer": REFERER,
        "Origin": "https://live.bilibili.com",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,ja;q=0.8,en;q=0.7",
    }
    if cookie:
        headers["Cookie"] = cookie.strip()
    return headers


# ----------------------------------------------------------------------
# WBI 签名
# ----------------------------------------------------------------------
_MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]


def _mixin_key(orig: str) -> str:
    return "".join(orig[i] for i in _MIXIN_KEY_ENC_TAB if i < len(orig))[:32]


class WbiSigner:
    """缓存 img_key / sub_key，按需刷新（有效期约 1 小时）。"""

    def __init__(self) -> None:
        self._img_key = ""
        self._sub_key = ""
        self._fetched_at = 0.0

    async def _fetch_keys(self, session, cookie: str) -> None:
        async with session.get(API_NAV, headers=base_headers(cookie), timeout=10) as resp:
            data = await resp.json(content_type=None)
        wbi = (data.get("data") or {}).get("wbi_img") or {}
        img_url = wbi.get("img_url", "")
        sub_url = wbi.get("sub_url", "")
        self._img_key = img_url.rsplit("/", 1)[-1].split(".")[0]
        self._sub_key = sub_url.rsplit("/", 1)[-1].split(".")[0]
        self._fetched_at = time.time()
        if not self._img_key or not self._sub_key:
            raise BiliApiError("无法获取 WBI 密钥（bilibili nav 接口异常）")

    async def sign(self, session, params: dict[str, Any], cookie: str = "") -> dict[str, Any]:
        if not self._img_key or time.time() - self._fetched_at > 3600:
            await self._fetch_keys(session, cookie)
        mixin = _mixin_key(self._img_key + self._sub_key)
        signed = dict(params)
        signed["wts"] = int(time.time())
        signed = {
            key: "".join(ch for ch in str(value) if ch not in "!'()*")
            for key, value in sorted(signed.items())
        }
        query = urllib.parse.urlencode(signed)
        signed["w_rid"] = hashlib.md5((query + mixin).encode()).hexdigest()
        return signed


# ----------------------------------------------------------------------
# 接口
# ----------------------------------------------------------------------
async def fetch_buvid(session, cookie: str = "") -> str:
    """获取 buvid3，用于 WSS 鉴权与接口风控。"""
    match = re.search(r"buvid3=([^;]+)", cookie or "")
    if match:
        return match.group(1)
    try:
        async with session.get(API_SPI, headers=base_headers(cookie), timeout=10) as resp:
            data = await resp.json(content_type=None)
        value = (data.get("data") or {}).get("b_3", "")
        if value:
            return value
    except Exception as exc:  # noqa: BLE001
        log.warning("获取 buvid3 失败: %s", exc)
    # 兜底：本地生成一个符合格式的 buvid3
    seed = hashlib.md5(str(time.time()).encode()).hexdigest().upper()
    return f"{seed}-{int(time.time())}0000"


async def resolve_room(session, room_id: int, cookie: str = "") -> dict[str, Any]:
    """短号 / 真实号 -> 真实房间信息。"""
    params = {"id": room_id}
    async with session.get(
        API_ROOM_INIT, params=params, headers=base_headers(cookie), timeout=12
    ) as resp:
        data = await resp.json(content_type=None)
    if data.get("code") != 0:
        raise BiliApiError(data.get("message") or "房间不存在", int(data.get("code", -1)))
    info = data.get("data") or {}
    real_id = int(info.get("room_id") or room_id)
    result = {
        "room_id": real_id,
        "short_id": int(info.get("short_id") or 0),
        "uid": int(info.get("uid") or 0),
        "live_status": int(info.get("live_status") or 0),
        "title": "",
        "uname": "",
        "popularity": 0,
    }
    try:
        async with session.get(
            API_ROOM_INFO,
            params={"room_id": real_id},
            headers=base_headers(cookie),
            timeout=12,
        ) as resp:
            detail = await resp.json(content_type=None)
        d = detail.get("data") or {}
        room_info = d.get("room_info") or {}
        anchor = ((d.get("anchor_info") or {}).get("base_info")) or {}
        result["title"] = room_info.get("title", "") or ""
        result["uname"] = anchor.get("uname", "") or ""
        result["live_status"] = int(room_info.get("live_status", result["live_status"]) or 0)
        result["popularity"] = int(room_info.get("online", 0) or 0)
    except Exception as exc:  # noqa: BLE001
        log.debug("获取房间详情失败: %s", exc)
    return result


async def fetch_danmu_info(
    session, room_id: int, cookie: str = "", signer: WbiSigner | None = None
) -> dict[str, Any]:
    """获取弹幕服务器地址与鉴权 token。"""
    params = {"id": room_id, "type": 0, "web_location": "444.8"}
    headers = base_headers(cookie)
    query: dict[str, Any] = params
    if signer is not None:
        try:
            query = await signer.sign(session, params, cookie)
        except Exception as exc:  # noqa: BLE001
            log.warning("WBI 签名失败，尝试直接请求: %s", exc)
            query = params
    async with session.get(API_DANMU_INFO, params=query, headers=headers, timeout=12) as resp:
        data = await resp.json(content_type=None)
    if data.get("code") != 0:
        raise BiliApiError(data.get("message") or "获取弹幕服务器失败", int(data.get("code", -1)))
    payload = data.get("data") or {}
    hosts = payload.get("host_list") or []
    if not hosts:
        raise BiliApiError("弹幕服务器列表为空")
    return {
        "token": payload.get("token", ""),
        "hosts": hosts,
        "host": hosts[0].get("host", ""),
    }


async def fetch_user_card(session, uid: int, cookie: str = "") -> dict[str, Any]:
    """查询用户信息（用于补全头像）。"""
    try:
        async with session.get(
            API_CARD,
            params={"mid": uid, "photo": "true"},
            headers=base_headers(cookie),
            timeout=8,
        ) as resp:
            data = await resp.json(content_type=None)
        card = (data.get("data") or {}).get("card") or {}
        return {"name": card.get("name", ""), "face": card.get("face", "")}
    except Exception:  # noqa: BLE001
        return {}


@functools.lru_cache(maxsize=1)
def _noop() -> None:  # pragma: no cover - 占位，避免未使用告警
    return None
