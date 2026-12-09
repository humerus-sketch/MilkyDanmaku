/* One event performance per window. Cards and deadlines are owned by the preset/host. */
(() => {
  'use strict';
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  const obs = window.dmjSurface === 'obs';
  const fresh = new Map();
  let hooks, active, sounding, scheduled = false;
  let selected = window.dmjInitialEventMotion || 'standard', presetMotion = true;

  function mode() {
    return presetMotion && !reduced.matches ? selected : 'off';
  }
  function stopVisual() {
    if (!active) return;
    clearTimeout(active.timer);
    active.layer.remove();
    active = null;
    hooks?.stop?.();
  }
  function stopSound() {
    if (!sounding) return;
    clearTimeout(sounding.timer);
    hooks?.stopSound?.(sounding.message.key);
    sounding = null;
  }
  function cancel() {
    fresh.clear();
    stopVisual();
    stopSound();
  }
  function applyMode() {
    const root = document.documentElement;
    if (!root || root.dataset.dmjEventMotion === mode()) return;
    stopVisual();
    root.dataset.dmjEventMotion = mode();
    hooks?.motion?.(mode());
  }
  reduced.addEventListener('change', applyMode);
  document.addEventListener('DOMContentLoaded', applyMode, {once:true});
  applyMode();
  window.addEventListener('milky-event-motion', ({detail}) => {
    if (!['standard', 'light', 'off'].includes(detail)) return;
    selected = detail;
    applyMode();
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) cancel(); });
  window.addEventListener('pagehide', cancel);
  window.addEventListener('milky-surface-hidden', cancel);

  function cardFor(message) {
    const selector = '[data-dmj-paid-key="' + CSS.escape(message.key) + '"]';
    for (const node of document.querySelectorAll(selector)) {
      if (visibleCard(node)) return node;
    }
    return null;
  }
  function visibleCard(node) {
    if (!node.getClientRects().length || getComputedStyle(node).visibility !== 'visible') return false;
    const box = node.getBoundingClientRect();
    let left = Math.max(0, box.left), right = Math.min(innerWidth, box.right);
    let top = Math.max(0, box.top), bottom = Math.min(innerHeight, box.bottom);
    for (let p = node.parentElement; p && right > left && bottom > top; p = p.parentElement) {
      const css = getComputedStyle(p);
      if (css.overflowX === 'visible' && css.overflowY === 'visible') continue;
      const bounds = p.getBoundingClientRect();
      if (css.overflowX !== 'visible') { left = Math.max(left, bounds.left); right = Math.min(right, bounds.right); }
      if (css.overflowY !== 'visible') { top = Math.max(top, bounds.top); bottom = Math.min(bottom, bounds.bottom); }
    }
    return right > left && bottom > top;
  }
  function deadline(m) {
    return (m.type === 'sc' ? m.displayEndsAt : m.noticeEndsAt) || Infinity;
  }
  function target(card) {
    return (obs && !window.dmjStreamScene) || hooks.cardOnly?.() || mode() === 'light' ? card : hooks.surface;
  }
  function reconcile() {
    if (sounding && (!cardFor(sounding.message) || deadline(sounding.message) <= Date.now())) stopSound();
    if (!active) return;
    const card = cardFor(active.message);
    if (!card || active.until <= Date.now()) { stopVisual(); return; }
    const slot = target(card);
    if (!slot?.isConnected) { stopVisual(); return; }
    const scope = slot === card ? 'card' : 'scene';
    if (active.layer.dataset.scope !== scope) { stopVisual(); return; }
    if (active.layer.parentNode !== slot) {
      if (getComputedStyle(slot).position === 'static') slot.style.position = 'relative';
      slot.append(active.layer);
      // A remounted snapshot card can restart CSS animations. Resume at the original age.
      for (const animation of active.layer.getAnimations({subtree:true})) {
        animation.currentTime = Math.max(0, Date.now() - active.start);
      }
    }
  }
  function priority(m) {
    if (!m.stableEvent || (m.comboUpdate && !m.comboUpgrade)) return 0;
    if (m.type === 'guard') return ({1:5, 2:4, 3:2})[m.guardLevel] || 0;
    if (m.type === 'sc') return m.amount >= 1000 ? 3 : 1;
    if (m.type === 'gift' && m.paidGift) {
      const amount = m.comboAmount ?? m.amount;
      return amount >= 1000 ? 3 : amount >= 50 ? 1 : 0;
    }
    return 0;
  }
  function updateCombo(m) {
    if (!active || active.message.key !== m.key || m.type !== 'gift' || !m.comboGroup) return;
    active.message = m;
    const count = m.comboCount;
    if (!count || (String(count) === '1' && !m.comboUpdate)) return;
    if (!active.counter) {
      active.counter = document.createElement('span');
      active.counter.className = 'dmj-effect-combo';
      active.layer.append(active.counter);
    }
    active.counter.textContent = (m.giftName ? m.giftName + ' ' : '') + '×' + count;
  }
  function show(m, rank, card) {
    const slot = target(card);
    if (!slot?.isConnected || !hooks.play) return;
    const celebration = mode() === 'standard' && (rank === 3 || rank === 5);
    const durationMs = Math.min(celebration ? 1550 : mode() === 'light' ? 600 : 820,
      deadline(m) - Date.now());
    if (durationMs <= 0) return;
    stopVisual();
    const layer = document.createElement('div');
    layer.className = 'dmj-effect-layer';
    layer.dataset.kind = m.type;
    layer.dataset.intensity = celebration ? 'celebration' : 'accent';
    layer.dataset.scope = slot === card ? 'card' : 'scene';
    layer.dataset.key = m.key;
    layer.setAttribute('aria-hidden', 'true');
    if (getComputedStyle(slot).position === 'static') slot.style.position = 'relative';
    slot.append(layer);
    active = {message:m, rank, layer, start:Date.now(), until:Date.now() + durationMs, timer:setTimeout(stopVisual, durationMs)};
    hooks.play({message:m, kind:m.type, intensity:layer.dataset.intensity, durationMs,
      comboUpdate:m.comboUpdate}, layer);
    updateCombo(m);
  }
  function flush() {
    scheduled = false;
    reconcile();
    const batch = [...fresh.values()];
    fresh.clear();
    if (!hooks || document.hidden) return;
    let best, sound;
    const currentGifts = new Map();
    for (const m of batch) {
      const now = Date.now();
      if (deadline(m) <= now || (m.receivedAt != null && now - m.receivedAt > 1000)) continue;
      const card = cardFor(m);
      if (!card) continue;
      if (m.comboGroup) currentGifts.set(m.key, m);
      const rank = priority(m);
      if (rank && (!best || rank >= best.rank)) best = {m, card, rank};
      const audible = m.stableEvent && !m.comboUpdate &&
        (m.type === 'sc' || (m.type === 'guard' && rank) || (m.type === 'gift' && m.paidGift));
      if (audible && (!sound || rank >= sound.rank)) sound = {m, rank};
    }
    if (best && mode() !== 'off' && (!active || best.rank >= active.rank)) {
      // Multiple receipts can arrive before one paint. Preserve the triggered tier
      // while showing the same latest total as the card.
      show(currentGifts.get(best.m.key) || best.m, best.rank, best.card);
    }
    if (!obs && hooks.sound && sound && (!sounding || sound.rank >= sounding.rank)) {
      stopSound();
      hooks.sound(sound.m);
      sounding = {message:sound.m, rank:sound.rank, timer:setTimeout(stopSound, Math.min(1000, deadline(sound.m) - Date.now()))};
    }
  }
  function schedule() {
    if (scheduled) return;
    scheduled = true;
    // Presets fit and scroll their rows for this frame before we inspect the visible card.
    requestAnimationFrame(flush);
  }

  function checkVisibleEffect() { if (active || sounding) schedule(); }
  window.addEventListener('resize', checkVisibleEffect);
  document.addEventListener('scroll', checkVisibleEffect, {capture:true, passive:true});

  window.MilkyDMJ.subscribe({
    reset(detail) { if (detail?.snapshot) schedule(); else cancel(); },
    remove(m) {
      for (const [id, pending] of fresh) if (pending.key === m.key) fresh.delete(id);
      if (m.key === active?.message.key) stopVisual();
      if (m.key === sounding?.message.key) stopSound();
    },
    status(frame) { if (frame.online === false || (frame.transport && !['ready','status','connected'].includes(frame.transport))) cancel(); },
    upsert(m) {
      if (!m.replay && !m.history && !m.quiet) updateCombo(m);
      checkVisibleEffect();
    },
    live(m) {
      if (m.type === 'interaction-end') { cancel(); return; }
      if (hooks && ['gift', 'guard', 'sc'].includes(m.type)) { fresh.set(m.eventKey || m.key, m); schedule(); }
    }
  });

  Object.defineProperty(window, 'MilkyEffects', {value:Object.freeze({
    mount(options) {
      if (!options?.surface) return;
      cancel();
      hooks = options;
      if (!document.getElementById('dmj-effect-style')) {
        const style = document.createElement('style');
        style.id = 'dmj-effect-style';
        style.textContent = `
          .dmj-effect-layer{position:absolute;inset:0;overflow:hidden;pointer-events:none;isolation:isolate}
          .dmj-effect-layer *{pointer-events:none}
          .dmj-effect-layer .dmj-effect-combo{
            position:absolute;inset-block-start:6px;inset-inline-end:8px;z-index:2;
            max-width:calc(100% - 16px);box-sizing:border-box;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;
            padding:2px 8px;border-radius:8px;background:rgba(15,18,28,.85);color:#fff;
            font:700 14px/1.4 system-ui,sans-serif;font-variant-numeric:tabular-nums;
          }`;
        document.head.append(style);
      }
      applyMode();
      hooks.motion?.(mode());
    },
    setPresetMotion(enabled) { presetMotion = enabled !== false; applyMode(); },
    reconcile
  })});
})();
