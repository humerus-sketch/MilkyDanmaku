"""Offline acceptance checks for GitHub Windows packages and the in-app update prompt."""

import hashlib
import io
import json
import os
import sys
import tempfile
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import client_updates as updates
from app.ui.settings_dialog import SettingsDialog


def release_row(version, sha, day, payload=b"Windows ZIP", *, stable=False):
    suffix = "" if stable else f"-test-{sha[:7]}"
    tag = f"v{version}{suffix}"
    name = f"MilkyDanmaku-{version}-windows-x64{suffix}.zip"
    url = f"https://github.com/humerus-sketch/MilkyDanmaku/releases/download/{tag}/{name}"
    return {
        "id": day, "tag_name": tag, "draft": False, "prerelease": not stable,
        "published_at": f"2026-12-{day:02}T12:00:00Z", "target_commitish": sha,
        "assets": [{"name": name, "size": len(payload), "state": "uploaded",
                    "digest": "sha256:" + hashlib.sha256(payload).hexdigest(), "browser_download_url": url}],
    }


def check_release_selection():
    older_version = updates._parse_release(release_row("1.8.7", "e" * 40, 9))
    earlier = updates._parse_release(release_row("1.8.8", "a" * 40, 1))
    current = updates._parse_release(release_row("1.8.8", "b" * 40, 3))
    later = updates._parse_release(release_row("1.8.8", "c" * 40, 4))
    next_version = updates._parse_release(release_row("1.8.10", "d" * 40, 5))
    assert all((older_version, earlier, current, later, next_version))

    stable = updates._parse_release(release_row("1.8.8", current.sha, 7, stable=True))
    assert stable and stable.tag == "v1.8.8" and stable.url.endswith("/v1.8.8/MilkyDanmaku-1.8.8-windows-x64.zip")
    assert updates._select_update([stable], "1.6.41", "", "") == stable
    assert updates._select_update([stable, current], "1.8.8", current.tag, current.sha) is None

    def select(*candidates):
        return updates._select_update(list(candidates), "1.8.8", current.tag, current.sha)

    assert select(current, earlier, older_version) is None
    assert select(older_version) is None
    assert select(current, earlier, later, older_version) == later
    assert select(later, older_version, next_version, current) == next_version
    assert updates._select_update([earlier, later], "1.8.8", "", "") is None
    assert updates._select_update([next_version], "1.8.8", "", "") == next_version
    # A retained local build number also works after its GitHub release has been removed.
    numbered = release_row("1.8.8", "c" * 40, 2)
    numbered["body"] = "Windows x64\n\n<!-- MilkyDanmaku-Windows-Build: 13 -->"
    release = updates._parse_release(numbered)
    assert release and release.build_number == 13
    for serial, expected in [(12, release), (13, None), (14, None)]:
        assert updates._select_update([release], "1.8.8", current.tag, current.sha, serial) == expected
    assert updates._select_update([release], "1.8.8", release.tag, release.sha, 12) is None

    # The published date alone can be out of order after re-running an old workflow.
    old_republished = release_row("1.8.8", "e" * 40, 8)
    old_republished["body"] = "<!-- MilkyDanmaku-Windows-Build: 11 -->"
    new_run = release_row("1.8.8", "f" * 40, 6)
    new_run["body"] = "<!-- MilkyDanmaku-Windows-Build: 13 -->"
    old_numbered = updates._parse_release(old_republished)
    new_numbered = updates._parse_release(new_run)
    assert updates._select_update([old_numbered], "1.8.8", current.tag, current.sha, 12) is None
    assert updates._select_update([old_numbered, new_numbered], "1.8.8", current.tag, current.sha, 12) == new_numbered

    source_only = release_row("1.8.10", "d" * 40, 5)
    source_only["assets"] = []
    assert updates._parse_release(source_only) is None
    untrusted = release_row("1.8.10", "d" * 40, 5)
    untrusted["assets"][0]["browser_download_url"] = "https://example.invalid/update.zip"
    try:
        updates._parse_release(untrusted)
    except updates.UpdateError as error:
        assert error.code == "metadata"
    else:
        raise AssertionError("An asset outside the official release was accepted")


def check_download_integrity(root):
    payload = b"test package"
    release = updates._parse_release(release_row("1.8.8", "a" * 40, 3, payload))
    assert release is not None

    class Response(io.BytesIO):
        def __init__(self, data):
            super().__init__(data)
            self.headers = {"Content-Length": str(len(data))}

    stop = threading.Event()
    target = root / "verified.zip"
    progress = []
    with patch.object(updates, "_open", return_value=Response(payload)):
        updates._download_archive(release, target, stop, progress.append)
    assert progress[-1] == len(payload)
    assert target.read_bytes() == payload
    damaged = bytes([payload[0] ^ 1]) + payload[1:]
    with patch.object(updates, "_open", return_value=Response(damaged)):
        try:
            updates._download_archive(release, root / "damaged.zip", stop, progress.append)
        except updates.UpdateError as error:
            assert error.code == "integrity"
        else:
            raise AssertionError("Corrupted ZIP passed the download integrity check")


def check_update_prompt():
    settings = SimpleNamespace(
        _update_state=("idle", "", -1, ""), update_requested=Mock(), install_update_requested=Mock()
    )
    SettingsDialog._update_clicked(settings)
    settings.update_requested.emit.assert_called_once_with()
    settings.install_update_requested.emit.assert_not_called()
    settings._update_state = ("available", "1.8.8", -1, "")
    for accepted in (False, True):
        with patch("app.ui.settings_dialog.QMessageBox") as box:
            install, cancel = object(), object()
            prompt = box.return_value
            prompt.addButton.side_effect = [install, cancel]
            prompt.clickedButton.return_value = install if accepted else cancel
            SettingsDialog._update_clicked(settings)
            prompt.exec.assert_called_once_with()
            prompt.setDefaultButton.assert_called_once_with(cancel)
            if accepted:
                settings.install_update_requested.emit.assert_called_once_with()
            else:
                settings.install_update_requested.emit.assert_not_called()


def check_archive_staging(root):
    from app.services import update_installer as installer

    install = root / "installation"
    internal = install / "_internal"
    (internal / "assets").mkdir(parents=True)
    (internal / "assets" / "windows-update.ps1").write_bytes(b"old helper fixture")
    (install / "MilkyDanmaku.exe").write_bytes(b"old app fixture")
    userdata = install / "userdata"
    userdata.mkdir()
    settings = userdata / "config.json"
    settings.write_bytes(b"keep my settings")
    sha = "a" * 40
    tag = "v1.8.8-test-aaaaaaa"
    contents = {
        "MilkyDanmaku.exe": b"new app fixture",
        "_internal/update-build.json": json.dumps({"version": "1.8.8", "tag": tag, "sha": sha, "build_number": 13}),
        "_internal/assets/windows-update.ps1": b"new helper fixture",
        "_internal/assets/dmj-page.js": b"fixture page",
        "_internal/PySide6/plugins/platforms/qwindows.dll": b"fixture plugin",
    }
    archive = root / "windows.zip"

    def make_archive(extra=()):
        with zipfile.ZipFile(archive, "w") as bundle:
            for name, data in contents.items():
                bundle.writestr(name, data)
            for name in extra:
                bundle.writestr(name, b"")

    def expect_rejection():
        try:
            installer.prepare_update(archive, expected_tag=tag, expected_sha=sha)
        except installer.UpdateInstallError as error:
            assert error.code == "package_invalid"
        else:
            raise AssertionError("Invalid package reached the installation stage")
        assert not list(install.glob(".milky-update-*"))

    with (
        patch.object(installer, "_installation", return_value=install),
        patch.object(installer, "resource_dir", return_value=internal),
    ):
        make_archive()
        prepared = installer.prepare_update(archive, expected_tag=tag, expected_sha=sha, expected_build_number=13)
        try:
            assert prepared.root == install
            assert (prepared.stage / "new" / "MilkyDanmaku.exe").read_bytes() == b"new app fixture"
            assert (prepared.stage / "install.ps1").read_bytes() == b"old helper fixture"
            assert (install / "MilkyDanmaku.exe").read_bytes() == b"old app fixture"
        finally:
            prepared.discard()
        assert not list(install.glob(".milky-update-*"))

        for invalid_path in ("../outside-marker", "userdata/config.json", "_internal/assets/DMJ-PAGE.js"):
            make_archive([invalid_path])
            expect_rejection()
            assert not list(root.rglob("outside-marker"))
            assert settings.read_bytes() == b"keep my settings"
        archive.write_bytes(b"not a ZIP")
        expect_rejection()

        make_archive()
        try:
            installer.prepare_update(archive, expected_tag=tag, expected_sha="b" * 40)
        except installer.UpdateInstallError as error:
            assert error.code == "package_invalid"
        else:
            raise AssertionError("Package with a different commit was accepted")
        assert not list(install.glob(".milky-update-*"))
        try:
            installer.prepare_update(archive, expected_tag=tag, expected_sha=sha, expected_build_number=14)
        except installer.UpdateInstallError as error:
            assert error.code == "package_invalid"
        else:
            raise AssertionError("Release and ZIP build numbers differ")
        assert not list(install.glob(".milky-update-*"))
        assert (install / "MilkyDanmaku.exe").read_bytes() == b"old app fixture"
        assert settings.read_bytes() == b"keep my settings"


if __name__ == "__main__":
    check_release_selection()
    check_update_prompt()
    with tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as tmp:
        root = Path(tmp).resolve()
        check_download_integrity(root)
        check_archive_staging(root)
    print("Windows updater release selection, download integrity, safe staging and user confirmation passed")
