"""Inspect the packaged client's WebEngine pages on the Windows CI runner."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp


class Page:
    def __init__(self, session, websocket_url, origin):
        self.session = session
        self.websocket_url = websocket_url
        self.origin = origin
        self.last_error = ""

    async def evaluate(self, expression, *, motion_preference=None, timeout=5):
        async with asyncio.timeout(timeout), self.session.ws_connect(self.websocket_url, origin=self.origin) as ws:
            await ws.send_json({"id": 0, "method": "Runtime.enable"})
            if motion_preference is not None:
                await ws.send_json({"id": 2, "method": "Emulation.setEmulatedMedia", "params": {
                    "features": [{"name": "prefers-reduced-motion", "value": motion_preference}]
                }})
                while True:
                    override = await ws.receive_json()
                    if override.get("id") == 2:
                        if "error" in override:
                            raise RuntimeError(override["error"])
                        break
            await ws.send_json({"id": 1, "method": "Runtime.evaluate", "params": {
                "expression": expression, "returnByValue": True, "awaitPromise": True,
            }})
            async for message in ws:
                if message.type != aiohttp.WSMsgType.TEXT:
                    continue
                reply = message.json()
                if reply.get("method") == "Runtime.exceptionThrown":
                    details = reply["params"]["exceptionDetails"]
                    self.last_error = details.get("exception", {}).get("description") or details.get("text", "")
                elif reply.get("method") == "Runtime.consoleAPICalled" and reply["params"].get("type") == "error":
                    self.last_error = " ".join(str(a.get("value", a.get("description", "")))
                                               for a in reply["params"].get("args", []))
                if reply.get("id") != 1:
                    continue
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                result = reply["result"]
                if "exceptionDetails" in result:
                    raise RuntimeError(f"{result['exceptionDetails']}; page error: {self.last_error}")
                return result["result"].get("value")
            raise aiohttp.ClientConnectionError("WebEngine closed the debug connection")

    async def click(self, selector):
        """Deliver real pointer input, including the hover that reveals row actions."""
        target = f"document.querySelector({json.dumps(selector)})"
        async with asyncio.timeout(6), self.session.ws_connect(self.websocket_url, origin=self.origin) as ws:
            async def mouse(kind, x, y):
                params = {"type": kind, "x": x, "y": y}
                if kind != "mouseMoved":
                    params.update(button="left", buttons=int(kind == "mousePressed"), clickCount=1)
                await ws.send_json({"id": 1, "method": "Input.dispatchMouseEvent", "params": params})
                reply = await ws.receive_json()
                if reply.get("id") != 1 or "error" in reply:
                    raise RuntimeError(f"CDP mouse input failed for {selector}: {reply}")

            for _ in range(25):
                point = await self.evaluate(f"""(() => {{
                    const button = {target};
                    if (!button || button.disabled) return null;
                    button.scrollIntoView({{block:'nearest', inline:'nearest'}});
                    const r = button.getBoundingClientRect();
                    return r.width && r.height ? [r.x + r.width / 2, r.y + r.height / 2] : null;
                }})()""")
                if point:
                    await mouse("mouseMoved", *point)
                    if await self.evaluate(f"{target}?.contains(document.elementFromPoint({point[0]}, {point[1]}))"):
                        await mouse("mousePressed", *point)
                        await mouse("mouseReleased", *point)
                        return
                await asyncio.sleep(0.05)
        raise RuntimeError(f"Could not reach packaged page button with the mouse: {selector}")


class PackagedWindows:
    def __init__(self, executable, preset, *, language="zh", landscape=False, plain_background=False, arguments=()):
        self.arguments = arguments
        self.language = language
        self.landscape = landscape
        self.plain_background = plain_background
        self.executable = Path(executable).resolve(strict=True)
        self.preset = preset
        self.session = None
        self.process = None

    async def __aenter__(self):
        self.temp = tempfile.TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP"), ignore_cleanup_errors=True)
        try:
            user_data = Path(self.temp.name) / "userdata"
            user_data.mkdir()
            self.log = user_data / "app.log"
            config = {"appearance": {"stream_window": True},
                      "ui": {"page_preset": self.preset, "language": self.language},
                      "behavior": {"hotkeys_enabled": False, "tray_enabled": False},
                      "feed": {"url": "ws://127.0.0.1/dmj/v1/events", "token": "", "binding_room": ""}}
            if self.landscape:
                config["window"] = {"width": 1024, "height": 576, "click_through": True}
            if self.plain_background:
                config["appearance"].update(stream_scene=False, stream_bg="#00ff00")
            (user_data / "config.json").write_text(json.dumps(config), encoding="utf-8")
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            self.origin = f"http://127.0.0.1:{port}"
            env = {**os.environ, "MILU_DANMAKU_HOME": self.temp.name,
                   "QTWEBENGINE_REMOTE_DEBUGGING": f"127.0.0.1:{port}",
                   "QTWEBENGINE_CHROMIUM_FLAGS": f"--remote-allow-origins={self.origin}"}
            self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4), trust_env=False)
            self.process = subprocess.Popen([str(self.executable), *self.arguments], cwd=self.temp.name, env=env)
        except BaseException:
            await self.__aexit__(None, None, None)
            raise
        return self

    async def pages(self):
        expected = {"overlay", "obs"}
        expected_url = f"milky-preset://{self.preset}/index.html"
        last = "Waiting for Qt WebEngine"
        try:
            async with asyncio.timeout(40):
                while self.process.poll() is None:
                    try:
                        async with self.session.get(self.origin + "/json/list", allow_redirects=False) as response:
                            response.raise_for_status()
                            targets = await response.json()
                        pages = {}
                        last = "Targets: " + ", ".join(t.get("url", "") for t in targets)
                        for target in targets:
                            if target.get("type") != "page" or target.get("url") != expected_url:
                                continue
                            # Reuse only the target path. All inspection stays on our runner's loopback port.
                            url = urlsplit(target["webSocketDebuggerUrl"])
                            if not url.path.startswith("/devtools/page/"):
                                continue
                            page = Page(self.session, "ws" + self.origin[4:] + url.path, self.origin)
                            role = await page.evaluate("document.readyState === 'complete' && "
                                                      "document.querySelector('.dmj-fixed') && window.dmjSurface")
                            if role in expected:
                                pages[role] = page
                            elif page.last_error:
                                last += "; " + page.last_error[:500]
                        if pages.keys() == expected:
                            return pages
                        last += f"; initialized roles: {sorted(pages)}"
                    except (aiohttp.ClientError, TimeoutError) as error:
                        last = str(error)
                    await asyncio.sleep(0.25)
        except TimeoutError:
            pass
        raise RuntimeError(f"{self.preset}: page startup failed (process={self.process.poll()}); {last}")

    async def __aexit__(self, exc_type, exc, traceback):
        try:
            if self.process is not None and self.process.poll() is None:
                subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, check=False, timeout=10)
                self.process.wait(timeout=5)
            if exc_type is not None and self.log.is_file():
                print(self.log.read_text(encoding="utf-8", errors="replace")[-4000:], file=sys.stderr)
        finally:
            if self.session is not None:
                await self.session.close()
            self.temp.cleanup()
