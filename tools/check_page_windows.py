"""Check that the packaged Windows overlay and OBS window actually render all four presets."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path
from uuid import uuid4

from packaged_windows import PackagedWindows


# Use the row and subtitle elements created by each preset's own renderer.
PRESETS = {
    "gemini": ("#dm-stream > .dm-card[data-dmj-chat]", ".dm-host-translation"),
    "dsh": ("#feed > article.msg[data-dmj-chat]", ".dmj-translation"),
    "claude": ("#feed > li.m.dm[data-dmj-chat]", ".dmj-subtitle"),
    "gpt": ("#chatMessages > article.message[data-dmj-chat]", ".dmj-translation"),
}


# Inspect the original artwork before the check injects its first chat.
SCENES = {
    "gemini": "#game-sim-canvas",
    "dsh": "#scene .scene__art",
    "claude": ".stage .scene svg",
    "gpt": "#gameBackdrop .game-art",
}


async def check_idle_scene(page, preset: str, *, plain_background: bool) -> None:
    selector = json.dumps(SCENES[preset])
    probe = f"""(() => {{
        const art = document.querySelector({selector});
        if (window.dmjStreamScene !== {json.dumps(not plain_background)}) return false;
        const visible = art?.checkVisibility({{checkOpacity: true, checkVisibilityCSS: true}});
        if (!window.dmjStreamScene) return !visible;
        if (!visible) return false;
        const rect = art.getBoundingClientRect();
        if (rect.left > 1 || rect.top > 1 || rect.right < innerWidth - 1 || rect.bottom < innerHeight - 1)
            return false;
        if (art instanceof HTMLImageElement) return art.complete && art.naturalWidth > 0;
        if (art instanceof HTMLCanvasElement) {{
            const ctx = art.getContext('2d');
            return !!ctx && ctx.getImageData(art.width >> 1, art.height >> 1, 1, 1).data[3] > 0;
        }}
        return !!art.querySelector('path, rect, polygon');
    }})()"""
    expected = "hidden scene in plain mode" if plain_background else "full-window scene"
    deadline = asyncio.get_running_loop().time() + 8
    while not await page.evaluate(probe):
        if asyncio.get_running_loop().time() >= deadline:
            raise RuntimeError(f"{preset}/obs: expected {expected} before chat ({SCENES[preset]})")
        await asyncio.sleep(0.15)
    print(f"{preset}/obs: {expected} before chat", flush=True)


async def check_page(page, preset: str, role: str, nonce: str) -> None:
    row_selector, subtitle_selector = PRESETS[preset]
    text = f"DMJ chat {preset} {nonce}"
    translations = {"ja": f"日本語 {nonce}", "zh": f"中文 {nonce}"}
    language = "ja" if role == "overlay" else "zh"
    subtitle = translations[language]
    header = {"version": 1, "instanceId": nonce, "serverTime": int(time.time() * 1000)}
    ready = {**header, "type": "ready", "online": True}
    # Model the frames that PageSurface sends to this browser after subtitle selection.
    chat = {**header, "type": "chat", "displayTranslation": subtitle,
            "data": {"id": nonce, "sequence": 1, "text": text, "translations": translations}}
    send = f"""(() => {{
        for (const frame of {json.dumps([ready, chat])})
            window.dispatchEvent(new CustomEvent("dmj-frame", {{detail: frame}}));
        return true;
    }})()"""
    check = f"""(() => {{
        const matches = [...document.querySelectorAll({json.dumps(row_selector)})]
            .filter(node => node.textContent.includes({json.dumps(text)}));
        const row = matches[0];
        const subtitles = row ? [...row.querySelectorAll({json.dumps(subtitle_selector)})] : [];
        const box = row?.getBoundingClientRect();
        const visible = !!box && box.width > 0 && box.height > 0
            && getComputedStyle(row).visibility === 'visible';
        return {{
            url: location.href, role: window.dmjSurface || '', rows: matches.length, visible,
            bridge: typeof window.MilkyDMJ?.subscribe === 'function',
            subtitles: subtitles.map(node => node.innerText.trim())
        }};
    }})()"""
    expected_url = f"milky-preset://{preset}/index.html"
    deadline = asyncio.get_running_loop().time() + 12
    while True:
        # A queued initial host snapshot may clear the first synthetic frame. The same
        # sequence is idempotent and must still produce exactly one row in the DOM.
        await page.evaluate(send)
        state = await page.evaluate(check)
        if page.last_error:
            raise RuntimeError(f"{preset}/{role}: page JavaScript error: {page.last_error}")
        if (state["url"] == expected_url and state["role"] == role and state["bridge"]
                and state["rows"] == 1 and state["visible"] and state["subtitles"] == [subtitle]):
            print(f"{preset}/{role}: visible chat and {language} subtitle", flush=True)
            return
        if asyncio.get_running_loop().time() >= deadline:
            raise RuntimeError(f"{preset}/{role}: expected one visible chat with {language} "
                               f"subtitle at {expected_url}, got {state}")
        await asyncio.sleep(0.15)


async def check_windows(executable: Path, *, landscape: bool, plain_background: bool) -> None:
    for preset in PRESETS:
        print(f"Opening packaged {preset} windows", flush=True)
        try:
            async with asyncio.timeout(60), PackagedWindows(
                executable, preset, landscape=landscape, plain_background=plain_background
            ) as windows:
                pages = await windows.pages()
                await check_idle_scene(pages["obs"], preset, plain_background=plain_background)
                nonce = uuid4().hex[:12]
                async with asyncio.TaskGroup() as group:
                    for role in ("overlay", "obs"):
                        group.create_task(check_page(pages[role], preset, role, nonce))
        except TimeoutError as error:
            raise RuntimeError(f"Timed out checking packaged {preset} windows") from error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--landscape", action="store_true", help="Open the windows at 1024 by 576")
    parser.add_argument("--plain-background", action="store_true", help="Check the native color-key mode")
    args = parser.parse_args()
    asyncio.run(check_windows(args.executable.resolve(strict=True), landscape=args.landscape,
                              plain_background=args.plain_background))
