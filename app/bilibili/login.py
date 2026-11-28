"""B 站扫码登录：生成登录二维码、轮询扫码状态、拼装 Cookie。

未登录（访客）连上弹幕服务器后，B 站会把所有观众的昵称替换成「首字 + ***」，
uid 同时置 0，并下发一条 LOG_IN_NOTICE：「为保护用户隐私，未登录无法查看他人昵称」。
要拿到完整昵称，只能改用登录态去取弹幕 token，所以这里提供扫码登录。

两条通道：
- TV 登录码（默认）：手机 App 扫到后弹的是**原生确认框**，不经过 App 内置网页，
  确认链路最短、最不容易卡住；登录成功时服务端直接返回 cookies 列表。
- 网页登录码（兜底）：打开的是 account-h5 网页，部分 App 版本在网页里确认后
  服务端收不到，表现就是「已扫码 → 二维码失效」。
"""

from __future__ import annotations

import hashlib
import http.cookiejar
import json
import time
import urllib.parse
import urllib.request

from ..utils.logger import get_logger

log = get_logger("bili.login")

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

API_QR_GENERATE = "https://passport.bilibili.com/x/passport-login/web/qrcode/generate"
API_QR_POLL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"
API_TV_AUTH = "https://passport.bilibili.com/x/passport-tv-login/qrcode/auth_code"
API_TV_POLL = "https://passport.bilibili.com/x/passport-tv-login/qrcode/poll"
API_SPI = "https://api.bilibili.com/x/frontend/finger/spi"
API_NAV = "https://api.bilibili.com/x/web-interface/nav"

SOURCE = "main-fe-header"

# TV（云视听小电视）登录用的公共 appkey，签名算法：md5(排序后的 query + appsec)
TV_APPKEY = "4409e2ce8ffd12b8"
TV_APPSEC = "59b43e04ad6965f34319062b478f83dd"

# 轮询结果
STATUS_WAIT = "wait"        # 还没扫码
STATUS_SCANNED = "scanned"  # 已扫码，等手机确认
STATUS_EXPIRED = "expired"  # 二维码失效
STATUS_OK = "ok"            # 登录成功

# 二维码类型
KIND_TV = "tv"
KIND_WEB = "web"

# 需要保留的 Cookie 键（SESSDATA 是登录凭证，bili_jct 供写接口用）
_KEEP = ("SESSDATA", "bili_jct", "DedeUserID", "DedeUserID__ckMd5", "sid")


class LoginError(Exception):
    """扫码登录过程中的可展示错误。"""


# 状态码只在变化时记一行日志，出问题时 app.log 里能直接看到服务端到底返回了什么
_last_code: dict[str, int] = {}


def _log_code(tag: str, code: int, message: str = "") -> None:
    if _last_code.get(tag) == code:
        return
    _last_code[tag] = code
    log.info("%s 扫码状态 -> %s %s", tag, code, message or "")


# 全程复用同一个 Cookie 会话：B 站扫码页会下发 b_nut / buvid 等风控 Cookie，
# 生成二维码和轮询状态必须走同一个会话，否则扫码确认后可能会被判成「二维码失效」。
_jar = http.cookiejar.CookieJar()
_open = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_jar)).open


def _headers(cookie: str = "") -> dict:
    headers = {
        "User-Agent": UA,
        "Referer": "https://www.bilibili.com/",
        "Accept": "application/json, text/plain, */*",
    }
    if cookie:
        headers["Cookie"] = cookie.strip()
    return headers


def _request_json(url: str, params: dict | None = None, timeout: int = 12, cookie: str = "") -> dict:
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=_headers(cookie))
    with _open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_json(url: str, params: dict, timeout: int = 12) -> dict:
    body = urllib.parse.urlencode(params).encode("utf-8")
    headers = _headers()
    headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=headers)
    with _open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _md5_sign(params: dict, appsec: str) -> str:
    query = urllib.parse.urlencode(sorted(params.items()))
    return hashlib.md5((query + appsec).encode("utf-8")).hexdigest()


def _tv_request(url: str, params: dict) -> dict:
    signed = dict(params)
    signed["appkey"] = TV_APPKEY
    signed["ts"] = int(time.time())
    signed["sign"] = _md5_sign(signed, TV_APPSEC)
    return _post_json(url, signed)


# ----------------------------------------------------------------------
# TV 登录码
# ----------------------------------------------------------------------
def tv_new_qrcode() -> tuple[str, str]:
    """申请一张 TV 登录码，返回（二维码内容, auth_code）。"""
    data = _tv_request(API_TV_AUTH, {"local_id": "0"})
    if data.get("code") != 0:
        raise LoginError(str(data.get("message") or f"code={data.get('code')}"))
    payload = data.get("data") or {}
    url = str(payload.get("url") or "")
    code = str(payload.get("auth_code") or "")
    if not url or not code:
        raise LoginError("二维码数据为空")
    return url, code


def _cookie_from_payload(payload: dict) -> str:
    """TV 登录成功后服务端直接给 cookies 列表，拼成 Cookie 串。"""
    items = ((payload.get("cookie_info") or {}).get("cookies")) or []
    parts = []
    for item in items:
        name = str(item.get("name") or "")
        value = item.get("value")
        if name and value is not None:
            parts.append(f"{name}={value}")
    return "; ".join(parts)


def tv_poll_qrcode(auth_code: str) -> tuple[str, str]:
    data = _tv_request(API_TV_POLL, {"auth_code": auth_code, "local_id": "0"})
    code = int(data.get("code") or 0)
    _log_code("TV", code, str(data.get("message") or ""))
    if code == 0:
        cookie = _cookie_from_payload(data.get("data") or {})
        if "SESSDATA=" not in cookie:
            raise LoginError("登录成功但未拿到 SESSDATA")
        buvid = _buvid3()
        if buvid:
            cookie = f"{cookie}; buvid3={buvid}"
        return STATUS_OK, cookie
    if code == 86039:
        return STATUS_WAIT, ""  # 二维码已生成、尚未在手机上确认
    if code == 86090:
        return STATUS_SCANNED, ""
    if code == 86038:
        return STATUS_EXPIRED, ""
    raise LoginError(str(data.get("message") or f"未预期的状态 code={code}"))


# ----------------------------------------------------------------------
# 网页登录码
# ----------------------------------------------------------------------
def web_new_qrcode() -> tuple[str, str]:
    data = _request_json(API_QR_GENERATE, {"source": SOURCE})
    if data.get("code") != 0:
        raise LoginError(data.get("message") or f"code={data.get('code')}")
    payload = data.get("data") or {}
    url = str(payload.get("url") or "")
    key = str(payload.get("qrcode_key") or "")
    if not url or not key:
        raise LoginError("二维码数据为空")
    return url, key


def cookie_from_url(url: str) -> str:
    """网页登录成功后 B 站会把 Cookie 拼在回调地址上，从中提取。"""
    if not url:
        return ""
    query = urllib.parse.urlsplit(url).query
    params = urllib.parse.parse_qs(query)
    parts: list[str] = []
    for key in _KEEP:
        values = params.get(key) or []
        if values and values[0]:
            parts.append(f"{key}={values[0]}")
    return "; ".join(parts)


def _buvid3() -> str:
    try:
        data = _request_json(API_SPI, timeout=8)
        return str((data.get("data") or {}).get("b_3") or "")
    except Exception:  # noqa: BLE001
        return ""


def web_poll_qrcode(qrcode_key: str) -> tuple[str, str]:
    data = _request_json(API_QR_POLL, {"qrcode_key": qrcode_key, "source": SOURCE})
    payload = data.get("data") or {}
    if not payload:
        raise LoginError(str(data.get("message") or f"code={data.get('code')}"))
    code = int(payload.get("code") or 0)
    _log_code("网页", code, str(payload.get("message") or ""))
    if code == 0:
        cookie = cookie_from_url(str(payload.get("url") or ""))
        if not cookie:
            raise LoginError("登录成功但未拿到 Cookie")
        buvid = _buvid3()
        if buvid:
            cookie = f"{cookie}; buvid3={buvid}"
        return STATUS_OK, cookie
    if code == 86101:
        return STATUS_WAIT, ""
    if code == 86090:
        return STATUS_SCANNED, ""
    if code == 86038:
        return STATUS_EXPIRED, ""
    raise LoginError(str(payload.get("message") or f"未预期的状态 code={code}"))


# ----------------------------------------------------------------------
# 统一入口：dialog 只认「二维码内容 + 会话键」，具体走哪条通道由这里决定
# ----------------------------------------------------------------------
def new_qrcode(prefer_tv: bool = True) -> tuple[str, str]:
    """申请二维码。默认 TV 码，TV 接口不可用时自动退回网页码。"""
    if prefer_tv:
        try:
            url, auth_code = tv_new_qrcode()
            return url, f"{KIND_TV}:{auth_code}"
        except Exception as exc:  # noqa: BLE001
            log.warning("TV 登录码申请失败，改用网页码: %s", exc)
    url, key = web_new_qrcode()
    return url, f"{KIND_WEB}:{key}"


def qr_kind(token: str) -> str:
    return token.split(":", 1)[0] if ":" in token else KIND_WEB


def poll_qrcode(token: str) -> tuple[str, str]:
    """查询扫码状态，返回（状态, Cookie）；Cookie 只在 STATUS_OK 时非空。"""
    kind, _, key = token.partition(":")
    if kind == KIND_TV:
        return tv_poll_qrcode(key)
    return web_poll_qrcode(key)


def fetch_account(cookie: str) -> dict:
    """用拿到的 Cookie 查一次账号信息，确认登录态真的生效了。"""
    data = _request_json(API_NAV, timeout=10, cookie=cookie)
    payload = data.get("data") or {}
    if data.get("code") != 0 or not payload.get("isLogin"):
        raise LoginError("Cookie 未生效（账号未登录）")
    return {
        "uname": str(payload.get("uname") or ""),
        "mid": int(payload.get("mid") or 0),
    }


def looks_logged_in(cookie: str) -> bool:
    """粗判 Cookie 里有没有登录凭证，用于界面上给出提示。"""
    return "SESSDATA=" in (cookie or "")
