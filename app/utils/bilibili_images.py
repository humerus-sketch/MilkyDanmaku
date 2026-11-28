"""Normalize links to the Bilibili image CDN."""

from urllib.parse import urlsplit, urlunsplit


_IMAGE_HOSTS = frozenset(("i0.hdslb.com", "i1.hdslb.com", "i2.hdslb.com"))


def bilibili_image_url(value: object, *, allow_http: bool = True) -> str:
    if not isinstance(value, str) or not value or len(value) > 2048 or "\\" in value:
        return ""
    if any(ch.isspace() or ord(ch) < 0x21 or ord(ch) == 0x7F for ch in value):
        return ""
    if value.startswith("//"):
        value = "https:" + value
    try:
        parts = urlsplit(value)
        host = parts.hostname
        port = parts.port
    except ValueError:
        return ""
    if (
        host not in _IMAGE_HOSTS
        or parts.username is not None
        or parts.password is not None
        or not parts.path.strip("/")
    ):
        return ""
    if parts.scheme == "https" and port in (None, 443):
        return urlunsplit(("https", host, parts.path, parts.query, ""))
    if allow_http and parts.scheme == "http" and port in (None, 80):
        return urlunsplit(("https", host, parts.path, parts.query, ""))
    return ""
