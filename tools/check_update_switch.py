"""Exercise the real Windows update helper in a disposable GitHub Actions installation."""

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


HELPER = Path(__file__).resolve().parents[1] / "assets" / "windows-update.ps1"

# A separate executable for each version lets us verify both halves of the bundle.
# Record what actually launched and which runtime it saw before acknowledging startup.
HOST = r'''
using System;
using System.IO;
using System.Diagnostics;
using System.Threading;

class Fixture {
#if OLD
    const string Version = "old";
#else
    const string Version = "new";
#endif
    static void Mark(string path, string value) {
        File.WriteAllText(path + ".tmp", value);
        File.Move(path + ".tmp", path);
    }
    static int Main(string[] args) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string runtime = File.ReadAllText(Path.Combine(root, "_internal", "version"));
        if (args.Length == 1 && args[0] == "owner") {
            Mark(Path.Combine(root, "owner-ready"), Version + "/" + runtime);
            for (int i = 0; i < 1200 && !File.Exists(Path.Combine(root, "release-owner")); ++i)
                Thread.Sleep(50);
            return 0;
        }
        string stage = Environment.GetEnvironmentVariable("MILKY_UPDATE_CONFIRM_DIR");
        string rolledBack = Environment.GetEnvironmentVariable("MILKY_UPDATE_ROLLED_BACK");
        if (stage != null && rolledBack == null) {
            Mark(Path.Combine(root, "candidate.pid"), Process.GetCurrentProcess().Id.ToString());
            Mark(Path.Combine(root, "candidate-seen"), Version + "/" + runtime);
            if (File.Exists(Path.Combine(root, "fail-startup"))) return 1;
            Mark(Path.Combine(stage, "started"), "1");
            // Stay alive until the helper has observed the startup acknowledgement.
            for (int i = 0; i < 1200 && !File.Exists(Path.Combine(root, "end-fixture")); ++i)
                Thread.Sleep(50);
        } else if (stage == null && rolledBack == "1") {
            Mark(Path.Combine(root, "restored.pid"), Process.GetCurrentProcess().Id.ToString());
            Mark(Path.Combine(root, "restored-seen"), Version + "/" + runtime);
        } else {
            return 2;
        }
        return 0;
    }
}
'''


def wait_for_file(path, process=None, timeout=15):
    deadline = time.monotonic() + timeout
    while not path.is_file():
        if process is not None and process.poll() is not None:
            raise AssertionError(f"{process.args[0]} exited with {process.returncode} before {path.name}")
        if time.monotonic() >= deadline:
            raise AssertionError(f"Timed out waiting for {path}")
        time.sleep(0.05)


def wait_for_exit(pid_file, powershell):
    if pid_file.is_file():
        pid = int(pid_file.read_text())
        # An already exited fixture needs no handle. If it is still alive, wait for
        # Windows to release its mapped executable before TemporaryDirectory removes it.
        command = (f"$p = Get-Process -Id {pid} -ErrorAction SilentlyContinue; "
                   "if ($p -and -not $p.WaitForExit(12000)) { exit 1 }; exit 0")
        subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
                       check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)


def build_hosts(work, system_root):
    compiler = system_root / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    source = work / "Fixture.cs"
    source.write_text(HOST, encoding="ascii")
    for version in ("old", "new"):
        command = [str(compiler), "/nologo", "/target:winexe", f"/out:{work / (version + '.exe')}"]
        if version == "old":
            command.append("/define:OLD")
        subprocess.run([*command, str(source)], cwd=work, check=True, timeout=30)


def check_switch(work, powershell, *, fail):
    root = work / ("rollback fixture" if fail else "success fixture")
    stage = root / ".milky-update-fixture1"
    new = stage / "new"
    exe = root / "MilkyDanmaku.exe"
    data = root / "userdata" / "config.json"
    for location, version in ((root, "old"), (new, "new")):
        internal = location / "_internal"
        internal.mkdir(parents=True)
        (internal / "version").write_text(version, encoding="ascii")
        shutil.copyfile(work / (version + ".exe"), location / exe.name)
    data.parent.mkdir()
    data.write_bytes(b"keep user data")
    if fail:
        (root / "fail-startup").touch()
    shutil.copyfile(HELPER, stage / "install.ps1")
    (stage / "source-build").write_text(hashlib.sha256(exe.read_bytes()).hexdigest(), encoding="ascii")
    helper = None
    owner = subprocess.Popen([str(exe), "owner"], cwd=root)
    try:
        wait_for_file(root / "owner-ready", owner)
        assert (root / "owner-ready").read_text() == "old/old"
        helper = subprocess.Popen([
            str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
            "-ExecutionPolicy", "RemoteSigned", "-File", str(stage / "install.ps1"), str(owner.pid),
        ], cwd=root, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            wait_for_file(stage / "ready", helper)
        except AssertionError as error:
            details = []
            for name in ("busy", "error"):
                status = stage / name
                if status.is_file():
                    message = status.read_text(encoding="utf-8-sig", errors="replace").strip()[:2000]
                    details.append(f"{name}={message}")
            raise AssertionError(f"{error}; helper status: {', '.join(details) or 'no status file'}") from error
        (stage / "go").touch()
        time.sleep(0.7)  # Let the helper consume 'go' while the simulated client holds its executable.
        assert owner.poll() is None and helper.poll() is None and not (stage / "old").exists()
        assert exe.read_bytes() == (work / "old.exe").read_bytes()
        assert (root / "_internal" / "version").read_text() == "old"
        assert not (root / "candidate-seen").exists()
        (root / "release-owner").touch()
        assert owner.wait(timeout=10) == 0
        wait_for_file(root / "candidate-seen")
        assert (root / "candidate-seen").read_text() == "new/new"
        assert helper.wait(timeout=35) == 0
        if fail:
            wait_for_file(root / "restored-seen")
            assert (root / "restored-seen").read_text() == "old/old"
        else:
            assert not (root / "restored-seen").exists()
        expected = "old" if fail else "new"
        assert exe.read_bytes() == (work / (expected + ".exe")).read_bytes()
        assert (root / "_internal" / "version").read_text() == expected
        assert data.read_bytes() == b"keep user data"
        assert not stage.exists()
    finally:
        (root / "release-owner").touch(exist_ok=True)
        (root / "end-fixture").touch(exist_ok=True)
        if helper is not None and helper.poll() is None:
            helper.kill()
            helper.wait(timeout=10)
        if owner.poll() is None:
            owner.wait(timeout=10)
        wait_for_exit(root / "candidate.pid", powershell)
        wait_for_exit(root / "restored.pid", powershell)


def check_packaged_confirmation(work):
    # Use an independent tree so neither startup nor cleanup can change the artifact.
    bundle = HELPER.parents[1] / "dist" / "MilkyDanmaku"
    install = work / "packaged client"
    shutil.copytree(bundle, install, copy_function=shutil.copyfile)
    marker = json.loads((install / "_internal" / "update-build.json").read_text(encoding="utf-8-sig"))
    stage = install / ".milky-update-realtest"
    stage.mkdir()
    (stage / "go").touch()

    home = work / "packaged userdata"
    userdata = home / "userdata"
    userdata.mkdir(parents=True)
    config = {"appearance": {"stream_window": False},
              "behavior": {"hotkeys_enabled": False, "tray_enabled": False},
              "feed": {"url": "ws://127.0.0.1/dmj/v1/events", "binding_room": "", "token": ""}}
    (userdata / "config.json").write_text(json.dumps(config), encoding="utf-8")
    kept = userdata / "user-data-check.txt"
    kept.write_bytes(b"keep user data")
    env = {**os.environ, "MILU_DANMAKU_HOME": str(home), "MILKY_UPDATE_CONFIRM_DIR": str(stage),
           "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    env.pop("MILKY_UPDATE_ROLLED_BACK", None)
    app = subprocess.Popen([str(install / "MilkyDanmaku.exe")], cwd=install, env=env)
    try:
        # Only the running packaged client can acknowledge this stage, from its Qt event loop.
        wait_for_file(stage / "started", app, timeout=60)
        assert app.poll() is None and kept.read_bytes() == b"keep user data"
        assert f" v{marker['version']} " in (userdata / "app.log").read_text(encoding="utf-8")
    finally:
        if app.poll() is None:
            try:
                subprocess.run(["taskkill", "/PID", str(app.pid), "/T", "/F"], check=False,
                               timeout=15, stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
            finally:
                if app.poll() is None:
                    app.kill()
                app.wait(timeout=10)


@contextmanager
def fixture_directory():
    temporary = tempfile.TemporaryDirectory(prefix="milky-update-ci-", dir=os.environ["RUNNER_TEMP"])
    try:
        yield Path(temporary.name)
    finally:
        # Windows may briefly retain mapped extension modules after the process tree has exited.
        deadline = time.monotonic() + 30
        while True:
            try:
                temporary.cleanup()
                break
            except PermissionError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.5)


if __name__ == "__main__":
    if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("This fixture requires a disposable GitHub Actions Windows runner.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=("helper", "packaged", "all"), default="all")
    phase = parser.parse_args().phase
    with fixture_directory() as work:
        if phase in ("helper", "all"):
            system = Path(os.environ["SystemRoot"])
            powershell = system / "System32/WindowsPowerShell/v1.0/powershell.exe"
            build_hosts(work, system)
            check_switch(work, powershell, fail=False)
            check_switch(work, powershell, fail=True)
            print("Windows update handoff, rollback and user-data preservation passed", flush=True)
        if phase in ("packaged", "all"):
            check_packaged_confirmation(work)
            print("Packaged client startup confirmation passed", flush=True)
