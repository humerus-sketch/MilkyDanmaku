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
    const button = element('button', 'dmj-chat-action dmj-pin-action', key ? t('置顶', '固定') : t('取消置顶', '固定解除'));
    button.type = 'button';
    button.title = key ? t('在主播窗和 OBS 置顶这条弹幕', '配信者・OBS の両方にこのコメントを固定') : t('取消两窗置顶', '両方の固定を解除');
    button.addEventListener('click', event => {
      event.stopPropagation();
      window.MilkyPin.set(key);
    });
    return button;
  }

  function explanationCards() {
    // Only the native host stores conversations across page reloads. A page keeps
    // its open cards, drafts and scroll positions while the matching chat exists.
    const entries = new Map();
    const tokenOK = token => typeof token === 'string' && /^\d{1,24}$/.test(token);
    const request = (token, action, question) =>
      console.debug('milky-preset:explain:' + JSON.stringify({token, action, question}));
    const buttonFor = token => document.querySelector('.dmj-slot [data-dmj-explain-token="' + token + '"]')
      || document.querySelector('[data-dmj-explain-token="' + token + '"]');

    function buttonState(button, entry) {
      const open = !!entry?.view;
      button.setAttribute('aria-expanded', String(open));
      button.title = open ? t('收起这条弹幕的问答', 'このコメントの解説を閉じる') :
        entry ? t('打开这条弹幕已保存的问答', 'このコメントの解説をもう一度開く') :
          t('请 Gemini 用日语解释这条弹幕', 'Gemini にこのコメントの意味を日本語で聞く');
      button.toggleAttribute('data-has-explanation', !!entry);
    }

    function updateButtons(token) {
      for (const button of document.querySelectorAll('[data-dmj-explain-token="' + token + '"]'))
        buttonState(button, entries.get(token));
    }

    function close(token) {
      const entry = entries.get(token);
      if (!entry?.view) return;
      entry.view.card.remove();
      entry.view = null;
      updateButtons(token);
      buttonFor(token)?.focus({preventScroll:true});
      window.dispatchEvent(new Event('dmj-explanation-layout'));
    }

    function showTurns(entry) {
      const view = entry.view;
      if (!view) return;
      const {turns, pending, error} = entry;
      const log = view.history;
      const newQuestion = turns.length > view.renderedCount;
      view.renderedCount = turns.length;
      const oldScroll = log.scrollTop;
      const blocks = document.createDocumentFragment();
      const messages = turns.length ? turns : [{question:'この配信コメントはどういう意味ですか？', answer:''}];
      messages.forEach(({question, answer}, i) => {
        const turn = element('section', 'dmj-explanation-turn');
        const heading = element('p', 'dmj-explanation-question', question);
        heading.lang = 'ja';
        turn.append(heading, element('hr', 'dmj-explanation-divider'));
        const last = i === messages.length - 1;
        if (answer) {
          const reply = element('p', 'dmj-explanation-answer', answer);
          reply.lang = 'ja';
          turn.append(reply);
        }
        if (last && (pending || error)) {
          const status = element('p', 'dmj-explanation-status', pending ? t('正在等待 Gemini 回答…', 'Gemini の回答を待っています…') : error);
          status.setAttribute('role', pending ? 'status' : 'alert');
          turn.append(status);
        }
        blocks.append(turn);
      });
      log.replaceChildren(blocks);
      // Keep the question and start of a new answer in view. A long reply must
      // not pull someone who is reading an earlier paragraph to the bottom.
      log.scrollTop = oldScroll;
      if (newQuestion) {
        const last = log.lastElementChild;
        log.scrollTop += last.getBoundingClientRect().top - log.getBoundingClientRect().top;
      }
      view.retry.hidden = !error || pending;
      view.send.disabled = pending || !!error || !turns.at(-1)?.answer || !entry.draft.trim();
    }

    function makeView(token, entry) {
      const card = element('aside', 'dmj-explanation-card');
      card.dataset.dmjExplanationToken = token;
      card.setAttribute('aria-label', t('弹幕日语问答', 'コメントの日本語解説'));
      const history = element('div', 'dmj-explanation-history');
      const dismiss = element('button', 'dmj-explanation-close', '×');
      dismiss.type = 'button';
      dismiss.title = t('收起问答', '解説を閉じる');
      dismiss.setAttribute('aria-label', dismiss.title);
      dismiss.addEventListener('click', () => close(token));
      const retry = element('button', 'dmj-explanation-retry', t('重试', '再試行'));
      retry.type = 'button';
      retry.addEventListener('click', event => {
        if (!event.isTrusted || entry.pending || !entry.error) return;
        entry.pending = true;
        showTurns(entry);
        request(token, 'retry');
      });
      const composer = element('div', 'dmj-explanation-composer');
      const input = element('textarea', 'dmj-explanation-input');
      input.rows = 1;
      input.maxLength = 1000;
      input.lang = 'ja';
      input.placeholder = t('用日语追问…', '日本語で追加の質問…');
      input.setAttribute('aria-label', input.placeholder);
      input.value = entry.draft;
      const send = element('button', 'dmj-explanation-send', t('追问', '質問する'));
      send.type = 'button';
      input.addEventListener('input', () => {
        entry.draft = input.value;
        send.disabled = entry.pending || !!entry.error || !entry.turns.at(-1)?.answer || !entry.draft.trim();
      });
      function submit(event) {
        if (!event.isTrusted || send.disabled) return;
        const question = entry.draft.trim();
        input.value = entry.draft = '';
        entry.pending = true;
        send.disabled = true;
        request(token, 'followup', question);
      }
      send.addEventListener('click', submit);
      input.addEventListener('keydown', event => {
        if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
          event.preventDefault();
          submit(event);
        }
      });
      card.addEventListener('keydown', event => {
        if (event.key === 'Escape' && !event.isComposing) {
          event.stopPropagation();
          close(token);
        }
      });
      composer.append(input, send);
      card.append(dismiss, history, retry, composer);
      return {card, history, retry, send, renderedCount:0};
    }

    function buttonForChat(m) {
      const token = m.pinToken;
      const button = element('button', 'dmj-chat-action dmj-explain-action', t('解释', '解説'));
      button.type = 'button';
      if (!tokenOK(token) || !m.text.trim()) {
        button.disabled = true;
        button.title = t('这条弹幕没有可解释的文字或消息标识', 'このコメントには解説できる本文または識別子がありません');
        return button;
      }
      button.dataset.dmjExplainToken = token;
      buttonState(button, entries.get(token));
      button.addEventListener('click', event => {
        event.stopPropagation();
        if (!event.isTrusted) return;
        let entry = entries.get(token);
        if (entry?.view) {
          close(token);
          return;
        }
        if (!entry) {
          entry = {turns:[], pending:true, error:'', draft:'', view:null};
          entries.set(token, entry);
        }
        entry.view = makeView(token, entry);
        button.closest('[data-dmj-chat], .dmj-slot').append(entry.view.card);
        showTurns(entry);
        updateButtons(token);
        window.dispatchEvent(new Event('dmj-explanation-layout'));
        entry.view.card.scrollIntoView({block:'nearest', inline:'nearest'});
        request(token, 'open');
      });
      return button;
    }

    window.addEventListener('milky-explanation-from-host', ({detail}) => {
      if (!tokenOK(detail?.token) || !Array.isArray(detail.turns)) return;
      const entry = entries.get(detail.token);
      if (!entry) return; // The message was cleared, or belongs to a previous page.
      entry.turns = detail.turns;
      entry.pending = detail.pending === true;
      entry.error = typeof detail.error === 'string' ? detail.error : '';
      showTurns(entry);
    });

    return {
      buttonForChat,
      reattach(token, row) {
        const card = entries.get(token)?.view?.card;
        if (card && row && card.parentElement !== row) row.append(card);
      },
      remove(token) {
        entries.get(token)?.view?.card.remove();
        entries.delete(token);
      },
      prune(pinnedToken) {
        for (const token of entries.keys()) {
          if (token !== pinnedToken && !buttonFor(token)) this.remove(token);
        }
      },
      reset() {
        for (const entry of entries.values()) entry.view?.card.remove();
        entries.clear();
      }
    };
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
      .dmj-chat-actions { display:inline-flex; align-items:center; gap:4px; pointer-events:auto; }
      .dmj-chat-action { position:relative; pointer-events:inherit; padding:1px 6px;
        color:inherit; font:inherit; font-size:11px; border:1px solid currentColor;
        background:#1d242a; border-radius:3px; cursor:pointer; line-height:1.4; }
      .dmj-chat-action:disabled { opacity:.6; cursor:default; }
      [data-dmj-chat] { position:relative; }
      :root:not(.dmj-obs) [data-dmj-chat] { pointer-events:auto; }
      [data-dmj-chat] > .dmj-chat-actions { position:absolute; top:2px; right:4px; z-index:3; opacity:0; pointer-events:none; }
      [data-dmj-chat]:hover > .dmj-chat-actions, [data-dmj-chat]:focus-within > .dmj-chat-actions { opacity:1; pointer-events:auto; }
      [data-dmj-chat]:has(> .dmj-explanation-card) { flex-wrap:wrap; }
      [data-dmj-chat]:has([data-has-explanation]) > .dmj-chat-actions { opacity:1; pointer-events:auto; }
      .dmj-explanation-card { position:relative; display:flex; flex-direction:column; gap:6px;
        box-sizing:border-box; flex:0 0 100%; grid-column:1/-1; width:100%; min-width:0; max-width:100%;
        margin:5px 0 0; padding:8px; border:1px solid #65788d; border-inline-start:3px solid var(--accent,var(--dm-accent,#a2c5e7));
        border-radius:5px; background:#16202c; color:#f0f4f8; pointer-events:auto; user-select:text;
        text-align:start; text-shadow:none; letter-spacing:normal; font:normal 13px/1.5 system-ui,sans-serif; }
      .dmj-explanation-history { overflow:auto; max-height:min(28vh,16em); overscroll-behavior:contain; scrollbar-width:thin; }
      .dmj-explanation-turn p { margin:0; white-space:pre-wrap; overflow-wrap:anywhere; font:inherit; color:inherit; }
      .dmj-explanation-turn + .dmj-explanation-turn { margin-top:10px; }
      .dmj-explanation-turn .dmj-explanation-question { font-weight:650; padding-inline-end:26px; }
      .dmj-explanation-divider { border:0; border-top:1px solid #65788d; margin:5px 0; }
      .dmj-explanation-turn .dmj-explanation-status { color:#d2dfec; }
      .dmj-explanation-card button { box-sizing:border-box; display:inline-block; color:#ecf5ff; background:#263649;
        border:1px solid #63778a; border-radius:4px; padding:2px 7px; font:inherit; line-height:1.35; cursor:pointer; }
      .dmj-explanation-card button[hidden] { display:none; }
      .dmj-explanation-card button:disabled { opacity:.5; cursor:default; }
      .dmj-explanation-card .dmj-explanation-close { position:absolute; top:5px; right:6px; z-index:1; }
      .dmj-explanation-retry { align-self:flex-start; }
      .dmj-explanation-composer { display:flex; flex-wrap:wrap; gap:4px; align-items:flex-end; }
      .dmj-explanation-composer textarea { box-sizing:border-box; flex:1 1 8em; min-width:0; max-width:100%; resize:vertical;
        color:#f0f4f8; background:#0c151e; border:1px solid #63778a; border-radius:4px; padding:3px 6px; font:inherit; }
      .dmj-explanation-card :focus-visible { outline:2px solid #b3d9ff; outline-offset:1px; }
      .dmj-obs .dmj-main-only { display:none !important; }
    `;
    document.head.append(style);
    document.documentElement.classList.toggle('dmj-obs', obs);
    const explanations = window.dmjSurface === 'overlay' && window.dmjCanExplain === true ? explanationCards() : null;
    function chatActions(m, pinned) {
      const actions = element('span', 'dmj-chat-actions');
      actions.append(pinButton(pinned ? null : m.key));
      if (explanations) actions.append(explanations.buttonForChat(m));
      return actions;
    }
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
        if (slot === 'pin' && !obs) label.append(chatActions(m, true));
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
      if (slot === 'pin') explanations?.reattach(m.pinToken, node);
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
      const oldPin = pin;
      pin = value;
      show('pin', pin);
      let oldRow;
      for (const row of document.querySelectorAll('[data-dmj-chat]')) {
        row.classList.toggle('dmj-pinned-source', row.dataset.dmjChat === pin?.key);
        if (oldPin && row.dataset.dmjChat === oldPin.key) oldRow = row;
      }
      if (oldPin && oldPin.pinToken !== pin?.pinToken) {
        if (oldRow) explanations?.reattach(oldPin.pinToken, oldRow);
        else explanations?.remove(oldPin.pinToken);
      }
    }
    window.addEventListener('dmj-pin', event => updatePin(event.detail));
    window.MilkyDMJ.subscribe({
      reset(detail) {
        scs.clear(); freshScs.clear(); gift = null;
        if (!detail?.snapshot) { focus = null; nextRotation = 0; explanations?.reset(); }
        else if (explanations) queueMicrotask(() => explanations.prune(pin?.pinToken));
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
        if (m.pinToken && m.pinToken !== pin?.pinToken) explanations?.remove(m.pinToken);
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
          if (!obs) node.append(chatActions(m, false));
          if (pin?.key !== m.key) explanations?.reattach(m.pinToken, node);
        }
      }
    };
  }
  Object.defineProperty(window, 'MilkyMessageSections', {value:Object.freeze({mount, giftSummary, giftCount})});
})();
