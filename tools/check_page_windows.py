"""Check that the packaged Windows overlay and OBS window actually render all four presets."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path
from uuid import uuid4

from check_explanations import check_explanation, check_gemini_conversations
from check_gift_combos import native_gift_frames
from packaged_windows import PackagedWindows


# Use the row and subtitle elements created by each preset's own renderer.
PRESETS = {
    "gemini": ("#dm-stream > .dm-card[data-dmj-chat]", ".dm-host-translation"),
    "dsh": ("#feed > article.msg[data-dmj-chat]", ".dmj-translation"),
    "claude": ("#feed > li.m.dm[data-dmj-chat]", ".dmj-subtitle"),
    "gpt": ("#chatMessages > article.message[data-dmj-chat]", ".dmj-translation"),
}


# Known UI labels, independent of the translations supplied in the event stream.
# GPT exposes connection status through the signal's accessible label in both windows.
UI_LABELS = {
    "gemini": ("#hud-conn-label", "上游在线", "上流オンライン",
               "B站游戏主播专属弹幕姬 | BiliBili Gaming HUD Overlay",
               "bilibili ゲーム配信用コメント HUD | BiliBili Gaming HUD Overlay"),
    "dsh": ("#linkText", "上游在线", "上流接続中",
            "NIGHTFALL // 弹幕战术终端", "NIGHTFALL // 戦術コメント端末"),
    "claude": ("#hostState", "上游在线", "上流オンライン", "游戏风弹幕姬", "ゲーム風コメント HUD"),
    "gpt": ("#chatSignal", "B 站上游在线", "Bilibili 上流接続中",
            "NEXT PLAY · 游戏弹幕姬", "NEXT PLAY · ゲーム配信コメント"),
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


async def check_page(page, preset: str, role: str, nonce: str, ui_language: str) -> None:
    row_selector, subtitle_selector = PRESETS[preset]
    status_selector, zh_status, ja_status, zh_title, ja_title = UI_LABELS[preset]
    expected_status, expected_title = (ja_status, ja_title) if ui_language == "ja" else (zh_status, zh_title)
    # Use real UI vocabulary as message content. An indiscriminate UI text replacement
    # would corrupt these strings in Japanese mode, including the OBS Chinese subtitle.
    text = "进入直播间"
    translations = {"ja": "ライブ配信を開始します", "zh": "等待连接"}
    subtitle_language = "ja" if role == "overlay" else "zh"
    subtitle = translations[subtitle_language]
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
        const status = document.querySelector({json.dumps(status_selector)});
        const textNodes = row && document.createTreeWalker(row, NodeFilter.SHOW_TEXT);
        let original = false;
        while (textNodes && textNodes.nextNode()) {{
            if (textNodes.currentNode.nodeValue === {json.dumps(text)}) original = true;
        }}
        return {{
            url: location.href, role: window.dmjSurface || '', rows: matches.length, visible, original,
            hostLanguage: window.MilkyLocale?.language, htmlLanguage: document.documentElement.lang,
            title: document.title, status: status?.getAttribute('aria-label') || status?.textContent,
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
                and state.get("hostLanguage") == ui_language
                and state["htmlLanguage"] == ("ja" if ui_language == "ja" else "zh-CN")
                and state["title"] == expected_title and state["status"] == expected_status
                and state["rows"] == 1 and state["visible"] and state["original"]
                and state["subtitles"] == [subtitle]):
            print(f"{preset}/{role}: {ui_language} UI, original chat and {subtitle_language} subtitle", flush=True)
            return
        if asyncio.get_running_loop().time() >= deadline:
            raise RuntimeError(f"{preset}/{role}: expected {ui_language} UI, original chat and "
                               f"{subtitle_language} subtitle at {expected_url}, got {state}")
        await asyncio.sleep(0.15)


async def check_paid_effects(page, *, plain_background: bool) -> None:
    """Probe the actual OBS card, art, replacement and recall paths in the packaged client."""
    result = await page.evaluate("""(async () => {
        const instanceId = 'paid-window-check';
        const dispatch = (type, data, extras = {}) => {
            const now = Date.now();
            const detail = {version:1, instanceId, serverTime:now, receivedAt:now, type, data, ...extras};
            window.dispatchEvent(new CustomEvent('dmj-frame', {detail}));
        };
        const paint = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
        const layers = () => [...document.querySelectorAll('.dmj-effect-layer')];
        const slots = () => [...document.querySelectorAll('.dmj-slot[data-dmj-paid-key]')];
        const matchMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
        const assert = (condition, message) => {
            if (condition) return;
            const bounds = el => [el.tagName, el.id || el.className, el.offsetWidth, el.offsetHeight,
                                  Math.round(el.getBoundingClientRect().top), getComputedStyle(el).overflow];
            const cards = slots().map(el => {
                const path = [];
                for (let p = el; p; p = p.parentElement) path.push(bounds(p));
                return [el.dataset.dmjPaidKey, path];
            });
            throw Error(message + ' ' + JSON.stringify({hidden:document.hidden, reduced:matchMotion(),
                motion:document.documentElement.dataset.dmjEventMotion, cards,
                layers:layers().map(el => [el.dataset.kind, el.dataset.scope, el.dataset.intensity])}));
        };
        await paint();
        assert(!matchMotion() && document.documentElement.dataset.dmjEventMotion === 'standard',
               'expected standard event motion');
        const reset = () => window.dispatchEvent(new Event('dmj-reset'));
        reset();
        dispatch('ready', {}, {online:true});
        const deadline = Date.now() + 5000;
        dispatch('gift', {id:'free', paid:false, count:1, price:1000000}, {noticeEndsAt:deadline});
        await paint();
        assert(slots().some(el => el.getBoundingClientRect().height > 0) && !layers().length,
               'expected a visible free gift without an event layer');
        const sc = {scId:'first', amount:1000, text:'visible paid check'};
        dispatch('sc', sc);
        await paint();
        const first = layers()[0];
        assert(layers().length === 1 && first.childElementCount && first.dataset.kind === 'sc' &&
               first.dataset.intensity === 'celebration', 'high SC did not produce its themed art');
        const scope = first.dataset.scope;
        if (scope === 'card') assert(first.closest('[data-dmj-paid-key]'), 'pure effect escaped its card');
        dispatch('sc', sc);
        dispatch('sc', {scId:'second', amount:1000, text:'waiting paid check'});
        await paint();
        assert(layers()[0] === first, 'repeated or waiting SC replaced the active effect');
        dispatch('sc-delete', {scIds:['first']});
        await paint();
        assert(!layers().length && !document.querySelector('.dmj-fixed').textContent.includes(sc.text),
               'recalled SC or its effect persisted, or rotation celebrated an old SC');
        const gift = (id, count, value) => dispatch('gift', {
            id, source:'OFFICIAL', giftName:'Combo', comboId:'chain', comboCount:count,
            count:1, paid:true, price:value
        }, {noticeEndsAt:deadline, platform:{cmd:'LIVE_OPEN_PLATFORM_SEND_GIFT', data:{open_id:'user'}}});
        const count = '9007199254740993';
        gift('g1', count, 50000);
        await paint();
        assert(layers().length === 1 && layers()[0].dataset.intensity === 'accent', '50 yuan boundary');
        gift('g2', '9007199254740994', 1000000);
        gift('older', count, 1000000);
        await paint();
        const giftSlot = layers()[0];
        assert(giftSlot?.dataset.intensity === 'celebration' &&
               document.querySelector('.dmj-fixed').textContent.includes('9007199254740994'),
               'combo upgrade, exact count or stale delivery handling');
        window.dispatchEvent(new CustomEvent('milky-event-motion', {detail:'off'}));
        dispatch('guard', {id:'gov', level:1}, {noticeEndsAt:deadline});
        await paint();
        assert(!layers().length, 'motion off retained an event layer');
        window.dispatchEvent(new CustomEvent('milky-event-motion', {detail:'standard'}));
        reset();
        dispatch('ready', {}, {online:true, replay:true});
        dispatch('sc', sc, {replay:true});
        await paint();
        assert(!layers().length, 'snapshot replay triggered an effect');
        return scope;
    })()""", motion_preference="no-preference")
    expected = "card" if plain_background else "scene"
    if result != expected:
        raise RuntimeError(f"Expected OBS event scope {expected}, got {result}")

    # Exercise the OS setting separately using the same real WebEngine page and theme.
    reduced = await page.evaluate("""(async () => {
        const paint = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
        await paint();
        const instanceId = 'reduced-motion-check';
        window.dispatchEvent(new Event('dmj-reset'));
        for (const frame of [{type:'ready', online:true}, {type:'sc', data:{
            scId:'reduced', amount:1000, text:'reduced motion SC'
        }}]) {
            const detail = {version:1, instanceId, serverTime:Date.now(), receivedAt:Date.now(), ...frame};
            window.dispatchEvent(new CustomEvent('dmj-frame', {detail}));
        }
        await paint();
        const slot = document.querySelector('.dmj-slot[data-dmj-paid-key]');
        return matchMedia('(prefers-reduced-motion: reduce)').matches &&
            document.documentElement.dataset.dmjEventMotion === 'off' &&
            slot?.getBoundingClientRect().height > 0 && slot.textContent.includes('reduced motion SC') &&
            !document.querySelector('.dmj-effect-layer');
    })()""", motion_preference="reduce")
    if not reduced:
        raise RuntimeError("Expected a visible SC card with animation disabled by reduced motion")



async def check_combo_cards(page, role: str, fixture: dict) -> None:
    """Render native frames through this preset's real subscriber and card templates."""
    script = r"""(async () => {
        const fixture = __FRAMES__;
        const role = window.dmjSurface;
        const instanceId = fixture.local[0].instanceId;
        // Each send schedules the preset and effect callbacks before this frame. Observe
        // the active layer on that frame, including on slower software-rendered runners.
        const paint = () => new Promise(done => requestAnimationFrame(done));
        const reset = () => {
            window.dispatchEvent(new Event('dmj-reset'));
            window.dispatchEvent(new CustomEvent('dmj-frame', {detail:{version:1, instanceId,
                type:'ready', serverTime:Date.now(), online:true}}));
        };
        const send = frame => {
            const now = Date.now();
            // Preserve the native snapshot's sole active OBS notice while rebasing
            // the fixture clock onto this real browser's epoch and effect deadlines.
            const noticeEndsAt = (frame.noticeEndsAt || 0) > frame.receivedAt ? now + 5000 : 0;
            window.dispatchEvent(new CustomEvent('dmj-frame', {detail:{...frame,
                serverTime:now, receivedAt:now, noticeEndsAt}}));
        };
        const check = (ok, message) => { if (!ok) throw Error(role + ': ' + message); };
        reset();
        const live = [];
        const off = window.MilkyDMJ.subscribe({live:m => { if (m.type === 'gift') live.push(m); }});
        const checkCard = (message, count, amount) => {
            const selector = '[data-dmj-paid-key="' + CSS.escape(message.key) + '"]';
            const counts = [...document.querySelectorAll(selector + ' [data-dmj-gift-count]')];
            check(counts.length === 1, 'expected one rendered gift count, got ' + counts.length);
            const node = counts[0], card = node.closest(selector);
            check(node.getBoundingClientRect().height > 0 && node.textContent.trim().endsWith('×' + count),
                  'missing or wrong gift quantity ' + count + ': ' + node.textContent);
            if (message.comboUpdate || message.comboExplicit) {
                check(node.hasAttribute('data-dmj-combo'), 'grouped gift is missing the combo badge');
            }
            const amounts = card.querySelectorAll('[data-dmj-gift-amount]');
            if (amount === null) {
                check(amounts.length === 0, 'unknown accumulated gift value was displayed');
            } else {
                const shown = amounts[0]?.textContent.replaceAll(',', '').match(/[0-9]+(?:\.[0-9]+)?/);
                check(amounts.length === 1 && shown && Number(shown[0]) === amount,
                      'expected accumulated value ' + amount + ': ' + amounts[0]?.textContent);
            }
        };
        try {
            let active;
            for (let i = 0; i < fixture.local.length; i++) {
                const f = fixture.local[i];
                send(f);
                await paint();
                const m = live.at(-1);
                check(live.length === i+1 && m.comboCount === String(i+1) && m.comboHits === i+1 &&
                      m.comboAmount === 30 * (i+1) && m.amount === 30 && m.count === 1 &&
                      JSON.stringify(m.data) === JSON.stringify(f.data) &&
                      JSON.stringify(m.platform) === JSON.stringify(f.platform),
                      'raw fields or normalized local gift totals changed at hit ' + (i+1));
                checkCard(m, String(i+1), 30 * (i+1));
                if (i > 0) check(m.key === live[0].key && m.comboUpdate, 'card group changed');
                if (role === 'obs') {
                    const layers = [...document.querySelectorAll('.dmj-effect-layer')];
                    if (!i) { check(layers.length === 0, 'small gift triggered a paid effect'); continue; }
                    check(layers.length === 1 && layers[0].dataset.intensity === 'accent' &&
                          layers[0].querySelector('.dmj-effect-combo')?.textContent.endsWith('×' + (i+1)),
                          'gift effect at hit ' + (i+1) + ': ' + JSON.stringify({
                              upgrade:m.comboUpgrade, paid:m.paidGift, age:Date.now()-m.receivedAt,
                              mode:document.documentElement.dataset.dmjEventMotion, hidden:document.hidden,
                              layers:layers.map(el => [el.dataset.intensity, el.textContent]),
                              card:[...document.querySelectorAll('.dmj-slot[data-dmj-paid-key]')].map(el => {
                                  const path=[];
                                  for (let p=el; p; p=p.parentElement) {
                                      const b=p.getBoundingClientRect();
                                      path.push([p.className||p.tagName, b.x, b.y, b.width, b.height]);
                                  }
                                  return path;
                              })}));
                    if (i === 2) check(layers[0] === active, 'same-tier update replayed the main effect');
                    active = layers[0];
                }
            }
            const beforeReplay = live.length, lastGift = live.at(-1);
            reset();
            for (const f of fixture.snapshot) send(f);
            await paint();
            checkCard(lastGift, '3', 90);
            check(live.length === beforeReplay && !document.querySelector('.dmj-effect-layer'),
                  'replaying a held gift unexpectedly emitted a live event or motion');

            reset();
            send(fixture.local[0]);
            send(fixture.otherActor);
            await paint();
            const otherKey = live.at(-1).key;
            const paidOrder = () => [...document.querySelectorAll('[data-dmj-paid-key]')]
                .filter(el => el.querySelector('[data-dmj-gift-count]') && el.getBoundingClientRect().height)
                .map(el => el.dataset.dmjPaidKey);
            const order = paidOrder();
            send(fixture.backToA);
            await paint();
            const latest = live.at(-1);
            checkCard(latest, '4', 120);
            if (role === 'overlay') {
                check(order.includes(latest.key) && order.includes(otherKey) &&
                      JSON.stringify(order) === JSON.stringify(paidOrder()), 'A–B–A moved a held list row');
            }
            reset();
            for (const f of fixture.interleavedReplay) send(f);
            await paint();
            checkCard(latest, '4', 120);
            if (role === 'obs') check(!paidOrder().includes(otherKey), 'older B replaced latest A after replay');
            check(!document.querySelector('.dmj-effect-layer'), 'interleaved snapshot played an effect');

            reset();
            const start = live.length;
            for (const f of fixture.pendingOfficial) { send(f); await paint(); }
            const [pending, adopted, followup, separate] = live.slice(start);
            check(pending.key === adopted.key && adopted.comboCount === '2' && followup.key === adopted.key &&
                  followup.comboCount === '3' && separate.key !== adopted.key,
                  'official ID adoption or separation failed');
            checkCard(separate, '1', 30);
            if (role === 'overlay') checkCard(followup, '3', 90);

            reset();
            for (const f of fixture.official) {
                send(f);
                await paint();
                const m = live.at(-1);
                check(m.comboCount === f.data.comboCount && m.comboAmount === null &&
                      m.amount === f.data.price / 1000 && m.count === 1,
                      'official total lost precision or single-gift value became a combo total');
                checkCard(m, f.data.comboCount, null);
            }
        } finally {
            off();
            reset();
        }
        return role;
    })()""".replace("__FRAMES__", json.dumps(fixture, ensure_ascii=True))
    if await page.evaluate(script, motion_preference="no-preference", timeout=20) != role:
        raise RuntimeError(f"Gift combo check reached the wrong window: {role}")


async def check_windows(executable: Path, *, landscape: bool, plain_background: bool) -> None:
    combos = native_gift_frames()
    check_gemini_conversations()
    for preset in PRESETS:
        for ui_language in ("zh", "ja"):
            print(f"Opening packaged {preset} windows with {ui_language} UI", flush=True)
            try:
                async with asyncio.timeout(60), PackagedWindows(
                    executable, preset, language=ui_language, landscape=landscape,
                    plain_background=plain_background,
                ) as windows:
                    pages = await windows.pages()
                    if ui_language == "zh":
                        await check_idle_scene(pages["obs"], preset, plain_background=plain_background)
                    nonce = uuid4().hex[:12]
                    async with asyncio.TaskGroup() as group:
                        for role in ("overlay", "obs"):
                            group.create_task(check_page(pages[role], preset, role, nonce, ui_language))
                    await check_explanation(pages, preset, ui_language)
                    async with asyncio.TaskGroup() as group:
                        for role in ("overlay", "obs"):
                            group.create_task(check_combo_cards(pages[role], role, combos))
                    if ui_language == "zh":
                        await check_paid_effects(pages["obs"], plain_background=plain_background)
            except TimeoutError as error:
                raise RuntimeError(f"Timed out checking packaged {preset} windows with {ui_language} UI") from error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--landscape", action="store_true", help="Open the windows at 1024 by 576")
    parser.add_argument("--plain-background", action="store_true", help="Check the native color-key mode")
    args = parser.parse_args()
    asyncio.run(check_windows(args.executable.resolve(strict=True), landscape=args.landscape,
                              plain_background=args.plain_background))
