"""User-initiated updates from the official Windows release channel."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
import threading
from collections.abc import Callable
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from queue import Empty, SimpleQueue
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PySide6.QtCore import QObject, QTimer, Signal

from .. import __version__
from ..config import resource_dir
from .update_installer import UpdateInstallError, launch_update, prepare_update


_REPO = "humerus-sketch/MilkyDanmaku"
_API = f"https://api.github.com/repos/{_REPO}/releases"
_WEB = f"https://github.com/{_REPO}/releases/download"
_TAG = re.compile(r"v([0-9]{1,8}\.[0-9]{1,8}\.[0-9]{1,8})(?:-test-([a-f0-9]{7}))?")
_FULL_SHA = re.compile(r"[a-f0-9]{40}")
_BUILD_NUMBER = re.compile(r"^<!-- MilkyDanmaku-Windows-Build: ([1-9][0-9]{0,17}) -->\r?$", re.MULTILINE)
_CDN = {"release-assets.githubusercontent.com", "objects.githubusercontent.com", "github-releases.githubusercontent.com"}
_CHUNK = 256 * 1024
_MAX_PAGE = 16 * 1024 * 1024


class UpdateError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Release:
    tag: str
    version: str
    sha: str
    published: datetime
    release_id: int
    url: str
    size: int
    sha256: str
    build_number: int = 0

    @property
    def order(self) -> tuple:
        return tuple(map(int, self.version.split("."))), self.published, self.release_id


def _parse_release(row: dict) -> Release | None:
    if not isinstance(row, dict) or row.get("draft") is not False:
        return None
    tag = row.get("tag_name")
    match = _TAG.fullmatch(tag) if isinstance(tag, str) else None
    if not match or not isinstance(row.get("assets"), list):
        return None
    version, short = match.groups()
    target = row.get("target_commitish")
    sha = target if isinstance(target, str) and _FULL_SHA.fullmatch(target) else ""
    if short and sha and not sha.startswith(short):
        return None
    prefix = f"MilkyDanmaku-{version}-windows-x64"
    names = {f"{prefix}-test-{short}.zip"} if short else {f"{prefix}.zip"}
    if not short:
        # A stable release can promote the ZIP from a test build. When the release
        # target is a branch, verify its short SHA against the tag after listing.
        promoted = re.compile(re.escape(prefix) + r"-test-([a-f0-9]{7})\.zip")
        for entry in row["assets"]:
            filename = entry.get("name") if isinstance(entry, dict) else None
            suffix = promoted.fullmatch(filename) if isinstance(filename, str) else None
            if suffix and (not sha or sha.startswith(suffix[1])):
                names.add(filename)
    assets = [a for a in row["assets"] if isinstance(a, dict) and isinstance(a.get("name"), str)
              and a["name"] in names and a.get("state") == "uploaded"]
    if not assets:
        return None
    if len(assets) != 1:
        raise UpdateError("metadata")
    asset = assets[0]
    url = f"{_WEB}/{tag}/{asset['name']}"
    digest, size = asset.get("digest"), asset.get("size")
    if (asset.get("browser_download_url") != url or type(size) is not int or not 0 < size <= 2**31
            or not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)):
        raise UpdateError("metadata")
    try:
        published = datetime.fromisoformat(row["published_at"].replace("Z", "+00:00"))
    except (AttributeError, KeyError, ValueError):
        raise UpdateError("metadata") from None
    release_id = row.get("id")
    if published.tzinfo is None or type(release_id) is not int or release_id <= 0:
        raise UpdateError("metadata")
    notes = row.get("body")
    serial = _BUILD_NUMBER.search(notes) if isinstance(notes, str) else None
    return Release(tag, version, sha, published, release_id, url, size, digest[7:], int(serial[1]) if serial else 0)


def _select_update(releases: list[Release], version: str, installed_tag: str, installed_sha: str,
                   installed_build_number: int = 0) -> Release | None:
    if not releases:
        return None
    highest_version = max(r.order[0] for r in releases)
    current_version = tuple(map(int, version.split(".")))
    if highest_version < current_version:
        return None
    series = [r for r in releases if r.order[0] == highest_version]
    # A promotion of the same SHA inherits that build's serial even if its
    # release notes were written by hand.
    numbers: dict[str, int] = {}
    for r in series:
        if r.sha:
            numbers[r.sha] = max(numbers.get(r.sha, 0), r.build_number)
    if highest_version == current_version:
        if not installed_sha:
            return None
        current_number = max(installed_build_number, numbers.get(installed_sha, 0))
        previous = [r.order for r in series if r.sha == installed_sha or (not r.sha and r.tag == installed_tag)]
        previous_order = max(previous, default=None)

        def newer(r: Release) -> bool:
            if not r.sha or r.sha == installed_sha:
                return False
            number = numbers.get(r.sha, 0)
            if number and current_number:
                return number > current_number
            return previous_order is not None and r.order > previous_order

        series = [r for r in series if newer(r)]
    if not series:
        return None
    newest_number = max(numbers.get(r.sha, 0) for r in series)
    # Older numbered builds never shadow a later build that was published first.
    return max((r for r in series if numbers.get(r.sha, 0) in (0, newest_number)), key=lambda r: r.order)


def _installed_identity() -> tuple[str, str, int]:
    try:
        identity = json.loads((resource_dir() / "update-build.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return "", "", 0
    if not isinstance(identity, dict) or identity.get("version") != __version__:
        return "", "", 0
    tag, sha = identity.get("tag"), identity.get("sha")
    if not isinstance(sha, str) or not _FULL_SHA.fullmatch(sha):
        return "", "", 0
    if tag not in (f"v{__version__}", f"v{__version__}-test-{sha[:7]}"):
        return "", "", 0
    number = identity.get("build_number")
    return tag, sha, number if type(number) is int and number > 0 else 0


class _AssetRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlsplit(newurl)
        if (urlsplit(req.full_url).hostname == "api.github.com" or parts.scheme != "https"
                or parts.hostname not in _CDN or parts.username is not None or parts.port not in (None, 443)):
            raise UpdateError("metadata")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, accept: str):
    request = Request(url, headers={"User-Agent": f"MilkyDanmaku/{__version__}",
                                    "Accept": accept, "Accept-Encoding": "identity"})
    try:
        return build_opener(_AssetRedirect()).open(request, timeout=20)
    except HTTPError as exc:
        limited = exc.code == 429 or (exc.code == 403 and (
            exc.headers.get("X-RateLimit-Remaining") == "0" or exc.headers.get("Retry-After") is not None))
        exc.close()
        raise UpdateError("rate" if limited else "network") from None
    except (HTTPException, OSError, ValueError):
        raise UpdateError("network") from None


def _check_cancel(cancel: threading.Event) -> None:
    if cancel.is_set():
        raise CancelledError()


def _check_releases(cancel: threading.Event, installed_tag: str, installed_sha: str,
                    installed_build_number: int) -> Release | None:
    releases: list[Release] = []
    invalid_versions: list[tuple[int, ...]] = []
    page = 1
    while True:
        _check_cancel(cancel)
        with _open(f"{_API}?per_page=100&page={page}", "application/vnd.github+json") as response:
            body = response.read(_MAX_PAGE + 1)
        if len(body) > _MAX_PAGE:
            raise UpdateError("metadata")
        try:
            rows = json.loads(body)
        except (ValueError, RecursionError):
            raise UpdateError("metadata") from None
        if not isinstance(rows, list):
            raise UpdateError("metadata")
        for row in rows:
            try:
                item = _parse_release(row)
            except UpdateError:
                # An old or partially uploaded asset must not block a verified update.
                invalid_tag = _TAG.fullmatch(row["tag_name"])
                invalid_versions.append(tuple(map(int, invalid_tag[1].split("."))))
                continue
            if item:
                releases.append(item)
        if len(rows) < 100:
            break
        page += 1
    if not releases:
        raise UpdateError("metadata" if invalid_versions else "unavailable")
    version = max(r.order[0] for r in releases)
    installed_version = tuple(map(int, __version__.split(".")))
    if version < installed_version:
        if any(v > installed_version for v in invalid_versions):
            raise UpdateError("metadata")
        return None
    resolved = []
    for r in releases:
        if r.order[0] != version:
            continue
        if not r.sha:
            # Stable tags may target "main". Ask GitHub for the commit of the
            # tag itself, never the moving branch head or the tag object's ID.
            _check_cancel(cancel)
            with _open(f"https://api.github.com/repos/{_REPO}/commits/{r.tag}", "application/vnd.github.sha") as response:
                sha = response.read(128).strip().decode("ascii", "replace")
            promoted = "-test-" in r.url.rsplit("/", 1)[1]
            if not _FULL_SHA.fullmatch(sha) or (promoted and not r.url.endswith(f"-{sha[:7]}.zip")):
                raise UpdateError("metadata")
            r = replace(r, sha=sha)
        resolved.append(r)
    candidate = _select_update(resolved, __version__, installed_tag, installed_sha, installed_build_number)
    if candidate is None and any(v > installed_version for v in invalid_versions):
        raise UpdateError("metadata")
    return candidate


def _download_archive(release: Release, path: Path, cancel: threading.Event, progress: Callable[[int], None]) -> None:
    digest = hashlib.sha256()
    received = 0
    last_percent = -1
    if shutil.disk_usage(path.parent).free < release.size:
        raise UpdateError("disk_space")
    with _open(release.url, "application/octet-stream") as response, path.open("xb") as output:
        length = response.headers.get("Content-Length")
        if length is not None and length != str(release.size):
            raise UpdateError("integrity")
        while True:
            _check_cancel(cancel)
            try:
                block = response.read1(_CHUNK)  # Return after one socket read so cancellation can interrupt a slow transfer.
            except (HTTPException, OSError):
                raise UpdateError("network") from None
            if not block:
                break
            received += len(block)
            if received > release.size:
                raise UpdateError("integrity")
            output.write(block)
            digest.update(block)
            percent = 100 * received // release.size
            if percent != last_percent:
                progress(received)
                last_percent = percent
    if received != release.size or digest.hexdigest() != release.sha256:
        raise UpdateError("integrity")


_RESTART = object()


class _InstallGate:
    """The last cancel check and the transfer to the installer must be atomic."""

    def __init__(self):
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.installing = False

    def cancel(self) -> bool:
        with self.lock:
            if self.installing:
                return False
            self.cancelled.set()
            return True

    def begin_install(self) -> None:
        with self.lock:
            _check_cancel(self.cancelled)
            self.installing = True


def _install_release(release: Release, gate: _InstallGate, events: SimpleQueue):
    _check_cancel(gate.cancelled)
    prepared = None
    try:
        with tempfile.TemporaryDirectory(prefix="MilkyDanmaku-update-") as temporary:
            archive = Path(temporary) / "update.zip"
            _download_archive(release, archive, gate.cancelled, lambda count: events.put(("downloading", count)))
            _check_cancel(gate.cancelled)
            events.put(("preparing", release.size))
            prepared = prepare_update(archive, expected_tag=release.tag, expected_sha=release.sha or None,
                                      expected_build_number=release.build_number, cancelled=gate.cancelled.is_set)
        gate.begin_install()
        events.put(("installing", release.size))
        launch_update(prepared)
        return _RESTART
    finally:
        if prepared is not None:
            prepared.discard()  # The helper owns the staged files after a successful handoff.


class ClientUpdates(QObject):
    changed = Signal(str, object)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.state = "idle"
        self.payload: dict = {}
        self._release: Release | None = None
        self._future: Future | None = None
        self._events: SimpleQueue = SimpleQueue()
        self._gate = _InstallGate()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="milky-update")
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._poll)
        self._closed = False

    def _set(self, state: str, **extra) -> None:
        details = {}
        if self._release:
            details = {"version": self._release.version, "tag": self._release.tag, "size": self._release.size}
        self.state, self.payload = state, {**details, **extra}
        self.changed.emit(state, dict(self.payload))

    def check(self) -> None:
        if self._closed or self._future or self.state == "restart":
            return
        self._release = None
        self._gate = _InstallGate()
        self._future = self._executor.submit(_check_releases, self._gate.cancelled, *_installed_identity())
        self._timer.start()
        self._set("checking")

    def download(self) -> None:
        if self._closed or self._future or self.state == "restart" or not self._release:
            return
        self._gate = _InstallGate()
        self._events = SimpleQueue()
        self._future = self._executor.submit(_install_release, self._release, self._gate, self._events)
        self._timer.start()
        self._set("downloading", received=0)

    def _poll(self) -> None:
        future = self._future
        if future is None:
            return
        # Coalesce UI updates while keeping every byte of the archive verification.
        progress = None
        while True:
            try:
                progress = self._events.get_nowait()
            except Empty:
                break
        if progress is not None:
            self._set(progress[0], received=progress[1])
        if self._future is not future or not future.done():
            return
        self._future = None
        self._timer.stop()
        try:
            result = future.result()
        except (UpdateError, UpdateInstallError) as exc:
            if exc.code in ("unavailable", "cancelled"):
                self._set(exc.code)
            else:
                self._set("error", code=exc.code)
        except CancelledError:
            self._set("cancelled")
        except (URLError, TimeoutError, HTTPException):
            self._set("error", code="network")
        except OSError:
            self._set("error", code="disk" if self._release else "network")
        except Exception:
            self._set("error", code="install" if self._release else "metadata")
        else:
            if result is _RESTART:
                self._set("restart")
            elif result is None:
                self._set("current")
            else:
                self._release = result
                self._set("available")

    def _stop(self) -> None:
        self._timer.stop()
        future, self._future = self._future, None
        self._events = SimpleQueue()
        if future:
            future.cancel()

    def cancel(self) -> None:
        if not self._closed and self._future and self._gate.cancel():
            self._stop()
            self._set("cancelled")

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._gate.cancel()
            self._stop()
            self._executor.shutdown(wait=False, cancel_futures=True)
