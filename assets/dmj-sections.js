/* Shared fixed sections for the four built-in page layouts. */
(() => {
  'use strict';
  const isChat = m => m.type === 'chat' || m.type === 'chat-mirror';
  const isPaid = m => ['sc', 'gift', 'guard'].includes(m.type);
  const obs = window.dmjSurface === 'obs';
  const t = window.MilkyLocale.t;

  function element(tag, cls, value) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (value != null) node.textContent = value;
    return node;
  }

  function giftSummary(m) {
    // A first ordinary batch already has a stable group key so its next receipt can update it.
    const combo = Boolean(m.comboGroup && (m.comboHits > 1 || m.comboExplicit));
    return {combo, count: m.comboCount ?? m.count, amount: combo ? m.comboAmount : m.amount};
  }

  function giftCount(gift, className) {
    if (gift.count == null) return null;
    const label = gift.combo ? t('连击 ×', 'コンボ ×') : '×';
    const node = element('span', className, label + gift.count);
    node.dataset.dmjGiftCount = '';
    if (gift.combo) node.dataset.dmjCombo = '';
    return node;
  }

  function pinButton(key) {
    const button = element('button', 'dmj-pin-action', key ? t('置顶', '固定') : t('取消置顶', '固定解除'));
    button.type = 'button';
    button.title = key ? t('在主播窗和 OBS 置顶这条弹幕', '配信者・OBS の両方にこのコメントを固定') : t('取消两窗置顶', '両方の固定を解除');
    button.addEventListener('click', event => {
      event.stopPropagation();
      window.MilkyPin.set(key);
    });
    return button;
  }

  function mount(before, renderCard) {
    const style = element('style');
    style.textContent = `
      .dmj-fixed { position:relative; display:flex; flex-direction:column; gap:3px;
        flex:0 1 auto; max-height:55%; min-height:0; overflow:hidden; }
      .dmj-fixed:empty, .dmj-pinned-source { display:none !important; }
      .dmj-fixed > .dmj-slot { position:relative; min-height:0; overflow:auto; scrollbar-width:thin; }
      .dmj-fixed li { list-style:none; }
      .dmj-fixed .dmj-fixed-label { display:flex; align-items:center; gap:8px; margin:0; padding:2px 6px;
        color:var(--accent,var(--dm-accent,var(--ink,#e0e9ed))); background:rgba(26,28,35,.94);
        font:inherit; font-size:.8em; line-height:1.3; }
      .dmj-pin-action { position:relative; pointer-events:auto; padding:1px 6px;
        color:inherit; font:inherit; font-size:11px; border:1px solid currentColor;
        background:#1d242a; border-radius:3px; cursor:pointer; line-height:1.4; }
      [data-dmj-chat] { position:relative; }
      :root:not(.dmj-obs) [data-dmj-chat] { pointer-events:auto; }
      [data-dmj-chat] > .dmj-pin-action { position:absolute; top:2px; right:4px; z-index:3; opacity:0; }
      [data-dmj-chat]:hover > .dmj-pin-action, [data-dmj-chat]:focus-within > .dmj-pin-action { opacity:1; }
      .dmj-obs .dmj-main-only { display:none !important; }
    `;
    document.head.append(style);
    document.documentElement.classList.toggle('dmj-obs', obs);
    const deck = element('section', 'dmj-fixed');
    deck.setAttribute('aria-label', t('置顶和互动消息', '固定コメントと配信通知'));
    before.before(deck);
    const slots = new Map();
    const scs = new Map();
    const freshScs = new Set();
    let pin = window.MilkyPin.get(), gift = null, focus = null, nextRotation = 0;
    let timer = 0, pending = false;

    function show(slot, m, others = 0) {
      const previous = slots.get(slot);
      if (!m) {
        previous?.node.remove();
        slots.delete(slot);
        return;
      }
      if (previous?.message === m && previous.others === others) return;
      const sameCombo = slot === 'gift' && m.comboGroup && previous?.message.key === m.key;
      const node = sameCombo ? previous.node : element('div', 'dmj-slot');
      if (slot === 'pin' || others > 0) {
        const label = element('div', 'dmj-fixed-label', slot === 'pin' ? t('置顶弹幕', '固定コメント') : t('醒目留言 +', 'スーパーチャット +') + others);
        if (slot === 'pin' && !obs) label.append(pinButton(null));
        node.append(label);
      }
      if (isPaid(m)) node.dataset.dmjPaidKey = m.key;
      const quiet = slot === 'pin' || m.quiet || m.history || m.replay ||
        (slot === 'sc' && (!freshScs.has(m.key) || previous?.message.key === m.key));
      const card = renderCard(m, quiet);
      if (sameCombo) previous.card.replaceWith(card);
      else {
        node.append(card);
        if (previous) previous.node.replaceWith(node);
        else {
          const next = slot === 'pin' ? deck.firstChild : slot === 'sc' ? slots.get('gift')?.node : null;
          deck.insertBefore(node, next || null);
        }
      }
      slots.set(slot, {node, card, message:m, others});
    }

    function tick() {
      clearTimeout(timer);
      const now = Date.now();
      if (gift && gift.noticeEndsAt <= now) gift = null;
      for (const [key, sc] of scs)
        if (sc.displayEndsAt && sc.displayEndsAt <= now) scs.delete(key);
      if (!scs.has(focus)) {
        focus = scs.keys().next().value;
        nextRotation = 0;
      }
      if (!obs || scs.size < 2) nextRotation = 0;
      else if (!nextRotation) nextRotation = now + 6000;
      else if (now >= nextRotation) {
        const keys = [...scs.keys()];
        focus = keys[(keys.indexOf(focus) + 1) % keys.length];
        nextRotation = now + 6000;
      }
      show('sc', obs && scs.get(focus), scs.size - 1);
      show('gift', obs && gift);
      freshScs.clear();
      window.MilkyEffects?.reconcile();
      const deadlines = [...document.querySelectorAll('[data-dmj-deadline]')];
      for (const clock of deadlines) {
        const seconds = Math.max(0, Math.ceil((Number(clock.dataset.dmjDeadline) - now) / 1000));
        clock.textContent = Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
      }
      const next = Math.min(gift?.noticeEndsAt || Infinity, nextRotation || Infinity,
        ...[...scs.values()].map(sc => sc.displayEndsAt || Infinity),
        deadlines.length ? now + 1000 : Infinity);
      if (Number.isFinite(next)) timer = setTimeout(tick, Math.min(2147483647, Math.max(1, next - now)));
    }

    function schedule() {
      // One snapshot is reset + all rows in one script. Keep the current rotation
      // until its replacement rows, and their countdown elements, have arrived.
      if (pending) return;
      pending = true;
      queueMicrotask(() => { pending = false; tick(); });
    }

    function updatePin(value) {
      pin = value;
      show('pin', pin);
      for (const row of document.querySelectorAll('[data-dmj-chat]'))
        row.classList.toggle('dmj-pinned-source', row.dataset.dmjChat === pin?.key);
    }
    window.addEventListener('dmj-pin', event => updatePin(event.detail));
    window.MilkyDMJ.subscribe({
      reset(detail) {
        scs.clear(); freshScs.clear(); gift = null;
        if (!detail?.snapshot) { focus = null; nextRotation = 0; }
        schedule();
      },
      upsert(m) {
        if (!isPaid(m)) return;
        if (m.type === 'sc') {
          scs.set(m.key, m);
          if (!m.quiet && !m.replay) freshScs.add(m.key);
        }
        else if (obs && m.noticeEndsAt > Date.now()) gift = m;
        schedule();
      },
      remove(m) {
        const hadSc = scs.delete(m.key);
        freshScs.delete(m.key);
        if (gift?.key === m.key) gift = null;
        if (hadSc || isPaid(m)) schedule();
      }
    });
    updatePin(pin);
    return {
      isNotice: m => obs && isPaid(m),
      decorate(m, node) {
        if (isPaid(m)) node.dataset.dmjPaidKey = m.key;
        if (isChat(m)) {
          node.dataset.dmjChat = m.key;
          node.classList.toggle('dmj-pinned-source', pin?.key === m.key);
          if (!obs) node.append(pinButton(m.key));
        }
      }
    };
  }
  Object.defineProperty(window, 'MilkyMessageSections', {value:Object.freeze({mount, giftSummary, giftCount})});
})();
