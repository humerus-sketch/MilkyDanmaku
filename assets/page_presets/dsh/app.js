(() => {
  'use strict';

  const t = window.MilkyLocale?.t ?? (zh => zh);
  const uiLocale = t('zh-CN', 'ja-JP');

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const defaults = { streamer: '', room: '', title: '', theme: 'acid', showMission: true, showSquad: true, showScene: true, effects: true };
  const labels = {
    chat: t('弹幕', 'コメント'), 'chat-mirror': t('跨房弹幕', '他ルームのコメント'), gift: t('礼物', 'ギフト'), sc: t('醒目留言', 'スーパーチャット'), guard: '大航海',
    like: t('点赞', 'いいね'), 'room-enter': t('进入直播间', '入室'), 'live-start': t('开播', '配信開始'), 'live-end': t('下播', '配信終了'),
    'interaction-end': t('互动场次结束', '交流セッション終了'), 'platform-event': t('平台事件', 'プラットフォームイベント')
  };
  const guardNames = { 1: t('总督', '総督'), 2: '提督', 3: t('舰长', '艦長') };
  const guardStyles = { 1: 'governor', 2: 'admiral', 3: 'captain' };
  const feed = $('#feed');
  const records = new Map();
  const live = { room: '', title: '', streamer: '', label: '', source: '', sessionStart: 0, online: null };
  const state = { consoleCloseTimer: null, lastFocusedElement: null };
  const money = new Intl.NumberFormat(uiLocale, { style: 'currency', currency: 'CNY', minimumFractionDigits: 0, maximumFractionDigits: 3 });
  let config = { ...defaults };
  let isObs = window.dmjSurface === 'obs';
  let refreshId = 0;
  let followTail = false;
  let scrollAnchor = null;
  let scrollOffset = 0;
  let sections;

  function element(tag, className, value) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined && value !== null) node.textContent = String(value);
    return node;
  }

  function picture(url, cls, alt) {
    if (!url) return null;
    try {
      const imageUrl = new URL(url);
      if (imageUrl.protocol !== 'https:' || !/(^|\.)(hdslb\.com|biliimg\.com)$/i.test(imageUrl.hostname)) return null;
      const image = element('img', cls);
      image.alt = alt;
      image.src = imageUrl.href;
      image.referrerPolicy = 'no-referrer';
      image.addEventListener('error', () => image.remove(), { once: true });
      return image;
    } catch { return null; }
  }

  function appendIf(parent, child) {
    if (child) parent.append(child);
  }

  function metadata(m) {
    const meta = element('div', 'msg__meta');
    if (m.type !== 'chat-mirror') {
      appendIf(meta, picture(m.avatar, 'dmj-avatar', ''));
      if (m.name) meta.append(element('b', 'msg__name', m.name));
      if (guardNames[m.guardLevel]) meta.append(element('span', 'badge badge--' + guardStyles[m.guardLevel], guardNames[m.guardLevel]));
      if (m.medalName) {
        const medal = element('span', 'medal');
        medal.append(element('b', '', m.medalName));
        if (m.medalLevel) medal.append(element('span', '', m.medalLevel));
        meta.append(medal);
      }
    } else {
      meta.append(element('b', 'msg__name', labels[m.type]));
    }
    const when = new Date(m.serverTime);
    if (m.serverTime != null && Number.isFinite(when.getTime())) {
      const time = element('time', 'msg__time', when.toLocaleTimeString(uiLocale, { hour12: false }));
      time.dateTime = when.toISOString();
      meta.append(time);
    }
    return meta;
  }

  function eventText(m) {
    switch (m.type) {
      case 'gift': return m.giftName || t('礼物', 'ギフト');
      case 'guard': return (guardNames[m.guardLevel] || '大航海') + (m.count != null ? ' ×' + m.count + m.guardUnit : '');
      case 'like': return (m.text || t('点赞', 'いいね')) + (m.count != null ? ' ×' + m.count : '');
      case 'live-start':
      case 'live-end': return m.data.title || m.platform?.data?.title || '';
      case 'platform-event': return m.text || m.platform?.cmd || m.data.command || '';
      default: return m.text || '';
    }
  }

  function card(m, animate) {
    const isChat = m.type === 'chat' || m.type === 'chat-mirror';
    const isSc = m.type === 'sc';
    const gift = m.type === 'gift' ? window.MilkyMessageSections.giftSummary(m) : null;
    const row = element('article', isChat ? 'msg' : (isSc ? 'event event--sc' : 'event event--gift'));
    row.dataset.event = m.type;
    if (m.type === 'guard') row.dataset.rank = guardStyles[m.guardLevel] || 'unknown';
    if (animate && !m.history && !m.replay && !m.quiet && !m.comboUpdate &&
        document.documentElement.dataset.dmjEventMotion !== 'off' && config.effects) {
      row.classList.add('is-enter');
      if (m.type === 'gift') row.classList.add('gift-arrival');
    }
    if (isSc) {
      const price = element('div', 'sc__price');
      price.append(element('small', '', 'SC'));
      if (Number.isFinite(m.amount)) price.append(element('b', '', money.format(m.amount)));
      row.append(price);
    } else {
      const icon = element('div', isChat ? 'msg__level' : 'event__icon');
      const image = m.type === 'gift' ? picture(m.giftIcon, 'dmj-gift-icon', '') : null;
      if (image) icon.append(image);
      else if (m.type === 'gift') icon.innerHTML = GIFT_ICON;
      else if (m.type === 'guard') {
        const insignia = element('span', 'reinforcement-mark');
        insignia.setAttribute('aria-hidden', 'true');
        const chevrons = ({ captain: 1, admiral: 2, governor: 3 })[row.dataset.rank] || 0;
        if (chevrons) {
          for (let i = 0; i < chevrons; i++) insignia.append(element('i'));
        } else insignia.textContent = '◇';
        icon.append(insignia);
      }
      else icon.append(element('small', '', isChat ? 'DM' : (labels[m.type] || '').slice(0, 2)));
      row.append(icon);
    }
    const body = element('div', isChat ? 'msg__body' : 'event__main');
    if (!isChat) body.append(element('div', 'event__kicker', labels[m.type] || m.type));
    body.append(metadata(m));
    const line = element('p', isChat ? 'msg__text' : 'event__line', eventText(m));
    if (m.type === 'gift' && m.blindGift) line.append(document.createTextNode(t(' · 盲盒', ' · ミステリーボックス')));
    if (gift) {
      const quantity = window.MilkyMessageSections.giftCount(gift, gift.combo ? 'combo-meter' : '');
      if (quantity) {
        // Only the decorative meter is capped. The visible quantity remains exact.
        if (gift.combo) quantity.style.setProperty('--ticks', String(gift.count).length > 1 ? 6 : Math.min(6, Number(gift.count)));
        line.append(' ', quantity);
      }
    }
    appendIf(line, picture(m.emojiImgUrl, 'dmj-emote', t('表情', '絵文字')));
    body.append(line);
    const translation = m.displayTranslation;
    if (translation && translation !== m.text) body.append(element('p', 'dmj-translation', translation));
    if (isSc && m.displayEndsAt) {
      const countdown = element('small', 'dmj-remaining');
      countdown.dataset.dmjDeadline = String(m.displayEndsAt);
      body.append(countdown);
    }
    row.append(body);
    const amount = gift ? gift.amount : m.amount;
    if (!isSc && Number.isFinite(amount)) {
      const value = element('div', 'event__value');
      const formatted = element('b', '', money.format(amount));
      if (gift) formatted.dataset.dmjGiftAmount = '';
      const label = gift?.combo ? t('累计价值', '合計価値') : t('价值', 'アイテム価値');
      value.append(element('small', '', label), formatted);
      row.append(value);
    }
    return row;
  }

  function captureScroll() {
    if (refreshId) return;
    followTail = !feed.querySelector('.dmj-explanation-card') && feed.scrollHeight - feed.scrollTop - feed.clientHeight < 32;
    scrollAnchor = followTail ? null : Array.from(feed.children).find(child => child.offsetTop + child.offsetHeight >= feed.scrollTop);
    scrollOffset = scrollAnchor ? scrollAnchor.offsetTop - feed.scrollTop : 0;
  }

  function upsert(m, previous) {
    if (m.type === 'sc' && m.displayEndsAt && m.displayEndsAt <= Date.now()) { remove(m); return; }
    captureScroll();
    const existing = records.get(m.key);
    const activity = m.type === 'like' || m.type === 'room-enter';
    const node = sections.isNotice(m) || activity ? null : card(m, !existing && !previous);
    if (node) {
      sections.decorate(m, node);
      if (existing?.node) existing.node.replaceWith(node);
      else feed.append(node);
      if (scrollAnchor && scrollAnchor === existing?.node) scrollAnchor = node;
    }
    records.set(m.key, { m, node });
    if (!m.history) {
      const raw = m.platform?.data || {};
      if (m.data.roomId || raw.room_id) live.room = String(m.data.roomId || raw.room_id);
      if (m.source) live.source = m.source;
      if (m.type === 'live-start' || m.type === 'live-end') {
        live.label = m.type === 'live-start' ? t('已开播', '配信中') : t('已下播', '配信終了');
        if (m.data.title || raw.title) live.title = String(m.data.title || raw.title);
        if (m.name) live.streamer = m.name;
      }
    }
    scheduleRefresh();
  }

  function remove(m) {
    const existing = records.get(m.key);
    if (!existing) return;
    captureScroll();
    existing.node?.remove();
    records.delete(m.key);
    scheduleRefresh();
  }

  function reset() {
    if (refreshId) cancelAnimationFrame(refreshId);
    refreshId = 0;
    records.clear();
    feed.replaceChildren();
    Object.assign(live, { room: '', title: '', streamer: '', label: '', source: '', sessionStart: 0, online: null });
    showStatus(null);
    followTail = true;
    scrollAnchor = null;
    scheduleRefresh();
  }

  function showStatus(frame) {
    const transport = {
      no_token: t('未配置令牌', 'トークン未設定'),
      connecting: t('连接中', '接続中'),
      waiting_ready: t('等待就绪', '準備待ち'),
      reconnecting: t('正在重连', '再接続中'),
      stopped: t('已断开', '切断済み'),
      error: t('连接失败', '接続失敗')
    }[frame?.transport];
    const ready = Boolean(frame && !frame.transport);
    const online = ready ? frame.online : null;
    live.online = online;
    live.sessionStart = ready ? frame.connectedSince : 0;
    const value = transport || (online === true ? t('上游在线', '上流接続中') : online === false ? t('上游离线', '上流オフライン') : t('等待连接', '接続待ち'));
    for (const id of ['linkText', 'footState', 'liveLabel', 'radarState', 'signalState', 'bridgeState'])
      document.getElementById(id).textContent = value;
    $('#linkSub').textContent = ready ? 'DMJ CONNECTED' : 'DMJ v1';
    $('#radarInfo').textContent = ready ? t('DMJ 已连接', 'DMJ 接続済み') : 'DMJ v1';
    $('#bridgeDot').className = 'status-dot ' + (online ? 'status-dot--live' : 'is-warn');
    tickClock();
  }

  function updateSidebars(ordered) {
    const items = ordered.map(x => x.m);
    const chats = items.filter(m => m.type === 'chat' || m.type === 'chat-mirror').length;
    const support = items.filter(m => ['gift', 'guard', 'sc'].includes(m.type));
    $('#likeCount').textContent = items.reduce((sum, m) => sum + (m.type === 'like' && Number.isFinite(m.count) ? m.count : 0), 0).toLocaleString(uiLocale);
    $('#totalComms').textContent = chats.toLocaleString(uiLocale);
    $('#crewValue').textContent = items.filter(m => m.type === 'guard').length.toLocaleString(uiLocale);
    $('#msgCount').textContent = $('#listSize').textContent = items.length.toLocaleString(uiLocale);
    const last = items[items.length - 1];
    const lastLabel = last ? (labels[last.type] || last.type) : t('等待直播间事件', '配信イベントを待機中');
    $('#lastEvent').textContent = lastLabel;
    const entries = items.filter(m => m.type === 'room-enter').length;
    const activity = [];
    if (items.some(m => m.type === 'like')) {
      activity.push($('#likeCount').textContent === '0' ? t('收到点赞', 'いいねを受信') : t('列表内点赞 ', '表示中のいいね ') + $('#likeCount').textContent);
    }
    if (entries) activity.push(t('进场 ', '入室 ') + entries);
    $('#ticker').textContent = [lastLabel, ...activity].join(' · ');
    const mix = $('#mix');
    mix.replaceChildren();
    const categories = [
      [labels.chat, chats],
      [t('支援', '応援'), support.length],
      [t('其他事件', 'その他のイベント'), items.length - chats - support.length]
    ];
    for (const [label, count] of categories) {
      const group = element('div', 'sidequest');
      const header = element('div', 'sidequest__row');
      header.append(element('span', '', label), element('b', '', count));
      const track = element('div', 'progress progress--slim');
      const bar = element('i');
      bar.style.width = (items.length ? 100 * count / items.length : 0) + '%';
      track.append(bar);
      group.append(header, track);
      mix.append(group);
    }
    const list = $('#supportList');
    list.replaceChildren();
    const recent = support.slice(-3).reverse();
    if (!recent.length) list.append(element('p', 'dmj-empty', t('等待礼物、醒目留言或上舰', 'ギフト・スーパーチャット・艦隊加入を待機中')));
    recent.forEach((m, i) => {
      const row = element('div', i ? 'squad__row' : 'squad__row squad__row--first');
      const avatar = element('span', 'squad__avatar', (m.name || '·').slice(0,1));
      const face = picture(m.avatar, 'dmj-avatar', '');
      if (face) avatar.replaceChildren(face);
      const info = element('div', 'squad__info');
      const name = element('div', 'squad__name');
      name.append(element('b', '', m.name || labels[m.type]));
      const gift = m.type === 'gift' ? window.MilkyMessageSections.giftSummary(m) : null;
      const item = element('small', '', m.giftName || labels[m.type]);
      if (gift?.combo) item.append(' ', t('连击 ×', 'コンボ ×') + gift.count);
      info.append(name, item);
      row.append(element('span','squad__rank', String(i + 1).padStart(2,'0')), avatar, info);
      const amount = gift ? gift.amount : m.amount;
      if (Number.isFinite(amount)) row.append(element('span','squad__score', money.format(amount)));
      list.append(row);
    });
    updateTitle();
  }

  function scheduleRefresh() {
    if (refreshId) return;
    refreshId = requestAnimationFrame(() => {
      refreshId = 0;
      const ordered = Array.from(records.values());
      while (ordered.length > 150) {
        const oldest = ordered.shift();
        oldest.node?.remove();
        records.delete(oldest.m.key);
      }
      if (followTail) feed.scrollTop = feed.scrollHeight;
      else if (scrollAnchor?.isConnected) feed.scrollTop = scrollAnchor.offsetTop - scrollOffset;
      updateSidebars(ordered);
      tickClock();
    });
  }

  function updateTitle() {
    const name = config.streamer || live.streamer || t('战术终端', '戦術端末');
    $('#brandName').replaceChildren(document.createTextNode(name + ' '), element('span', '', 'NIGHTFALL'));
    $('#roomLabel').textContent = 'ROOM / ' + (live.room || config.room || '—');
    $('#streamTitle').textContent = config.title || live.title || t('弹幕通讯', 'コメント通信');
    $('#liveState').textContent = live.label || 'DMJ v1';
    $('#sourceName').textContent = live.source || '—';
  }

  function readConfig(saved = window.MilkyPreferences?.get()) {
    try {
      if (!saved || typeof saved !== 'object') return;
      for (const [key, fallback] of Object.entries(defaults)) {
        if (typeof saved[key] === typeof fallback) config[key] = saved[key];
      }
      if (!['acid', 'pink', 'cyan'].includes(config.theme)) config.theme = 'acid';
    } catch { /* session settings still work without browser storage */ }
  }

  function applyConfig() {
    document.documentElement.dataset.theme = config.theme;
    document.body.classList.toggle('no-scene', !config.showScene);
    document.body.classList.toggle('fx-off', !config.effects);
    window.MilkyEffects?.setPresetMotion(config.effects);
    window.MilkyEffects?.reconcile();
    document.body.classList.toggle('hide-mission', !config.showMission);
    document.body.classList.toggle('hide-squad', !config.showSquad);
    $$('[data-toggle]').forEach(button => button.setAttribute('aria-pressed', String(config[button.dataset.toggle])));
    $$('.swatch').forEach(button => button.setAttribute('aria-pressed', String(config.theme === button.dataset.theme)));
    $('#nameInput').value = config.streamer;
    $('#titleInput').value = config.title;
    $('#roomInput').value = config.room;
    updateTitle();
  }

  function saveConfig() {
    window.MilkyPreferences?.set({ ...config });
  }

  function tickClock() {
    const now = new Date();
    $('#clockMain').textContent = pad2(now.getHours()) + ':' + pad2(now.getMinutes());
    $('#clockSeconds').textContent = ':' + pad2(now.getSeconds());
    $('#elapsed').textContent = live.sessionStart ? formatElapsed((now.getTime() - live.sessionStart) / 1000) : '--:--:--';
  }

  /* Original NIGHTFALL artwork, drawer and canvas scale. */
  function pad2(value) {
    return String(value).padStart(2, '0');
  }

  function formatElapsed(seconds) {
    const safe = Math.max(0, Math.floor(seconds));
    return `${pad2(Math.floor(safe / 3600))}:${pad2(Math.floor((safe % 3600) / 60))}:${pad2(safe % 60)}`;
  }

  const GIFT_ICON = `
    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M3.8 9.4h16.4v10.1H3.8V9.4Z" stroke="currentColor" stroke-width="1.2"/>
      <path d="M2.8 5.6h18.4v3.8H2.8V5.6Zm9.2 0V19.5" stroke="currentColor" stroke-width="1.2"/>
      <path d="M12 5.6c-2 0-5.2-.7-5.2-2.6 0-1.9 3-2 4.4.2L12 5.6Zm0 0c2 0 5.2-.7 5.2-2.6 0-1.9-3-2-4.4.2L12 5.6Z" stroke="currentColor" stroke-width="1.2"/>
    </svg>`;

  function openConsole() {
    if (isObs) return;

    const consoleEl = $('#console');
    const scrim = $('#scrim');
    const trigger = $('#settingsToggle');
    if (!consoleEl || !scrim) return;

    if (state.consoleCloseTimer) {
      clearTimeout(state.consoleCloseTimer);
      state.consoleCloseTimer = null;
    }

    state.lastFocusedElement = document.activeElement;
    scrim.hidden = false;
    consoleEl.hidden = false;
    document.body.classList.add('console-open');
    if (trigger) trigger.setAttribute('aria-expanded', 'true');

    requestAnimationFrame(() => {
      scrim.classList.add('is-open');
      consoleEl.classList.add('is-open');
      const closeButton = $('#consoleClose');
      if (closeButton) closeButton.focus({ preventScroll: true });
    });
  }

  function closeConsole() {
    const consoleEl = $('#console');
    const scrim = $('#scrim');
    const trigger = $('#settingsToggle');
    if (!consoleEl || !scrim) return;

    scrim.classList.remove('is-open');
    consoleEl.classList.remove('is-open');
    document.body.classList.remove('console-open');
    if (trigger) trigger.setAttribute('aria-expanded', 'false');

    state.consoleCloseTimer = window.setTimeout(() => {
      consoleEl.hidden = true;
      scrim.hidden = true;
      state.consoleCloseTimer = null;
      if (state.lastFocusedElement && typeof state.lastFocusedElement.focus === 'function') {
        state.lastFocusedElement.focus({ preventScroll: true });
      }
    }, 380);
  }

  function trapConsoleFocus(event) {
    if (event.key !== 'Tab') return;
    const consoleEl = $('#console');
    if (!consoleEl || consoleEl.hidden) return;

    const focusable = $$('button, input, [href], select, textarea, [tabindex]:not([tabindex="-1"])', consoleEl)
      .filter((element) => !element.disabled && !element.hidden && element.offsetParent !== null);

    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];

    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function fitStage() {
    const { innerWidth: width, innerHeight: height } = window;
    if (!width || !height) return;
    const scale = Math.min(width / 1920, height / 1080);
    document.documentElement.style.setProperty('--stage-scale', String(scale));
    if (isObs && window.dmjStreamScene) {
      // Keep the artwork's eclipsed sun (x=1205) in frame when portrait capture crops the skyline.
      const visibleWidth = Math.min(1920, 1080 * width / height);
      const left = Math.min(1920 - visibleWidth, Math.max(0, 1205 - visibleWidth / 2));
      $('#scene .scene__art').setAttribute('viewBox', [left, 0, visibleWidth, 1080].join(' '));
    }
  }

  $('#settingsToggle').addEventListener('click', openConsole);
  $('#consoleClose').addEventListener('click', closeConsole);
  $('#scrim').addEventListener('click', closeConsole);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && document.body.classList.contains('console-open')) closeConsole();
    trapConsoleFocus(event);
  });
  $$('[data-toggle]').forEach(button => button.addEventListener('click', () => {
    config[button.dataset.toggle] = !config[button.dataset.toggle]; applyConfig(); saveConfig();
  }));
  $$('.swatch').forEach(button => button.addEventListener('click', () => {
    config.theme = button.dataset.theme; applyConfig(); saveConfig();
  }));
  for (const [id,key] of [['nameInput','streamer'], ['titleInput','title'], ['roomInput','room']]) {
    document.getElementById(id).addEventListener('input', event => {
      config[key] = event.target.value; updateTitle(); saveConfig();
    });
  }
  window.addEventListener('dmj-preferences', event => { readConfig(event.detail); applyConfig(); });
  feed.addEventListener('scroll', () => feed.classList.toggle('is-scrolled', feed.scrollTop > 4), { passive:true });
  window.addEventListener('resize', fitStage, { passive: true });
  function setSurface() {
    isObs = window.dmjSurface === 'obs';
    document.body.classList.toggle('is-obs', isObs);
    $('#surface').textContent = isObs ? 'OBS' : t('主播端', '配信者側');
  }
  function subscribe() {
    if (!window.MilkyDMJ) return;
    setSurface();
    window.MilkyEffects?.mount({
      surface: $('#scene'),
      cardOnly: () => !isObs && !config.showScene,
      play(effect, layer) {
        const signal = element('div', 'tactical-signal');
        signal.dataset.kind = effect.kind;
        signal.dataset.intensity = effect.intensity;
        signal.style.setProperty('--signal-time', effect.durationMs + 'ms');
        layer.append(signal);
      }
    });
    window.MilkyEffects?.setPresetMotion(config.effects);
    sections = window.MilkyMessageSections.mount(feed, (m, quiet) => card(m, !quiet));
    window.MilkyDMJ.subscribe({ reset, status: showStatus, upsert, remove });
  }
  function finishEntry(event) {
    if (['event-in', 'msg-in'].includes(event.animationName)) event.target.classList.remove('is-enter');
    if (['event-sheen', 'tactical-glint'].includes(event.animationName)) event.target.classList.remove('gift-arrival');
  }
  document.addEventListener('animationend', finishEntry);
  document.addEventListener('animationcancel', finishEntry);
  readConfig(); applyConfig(); setSurface(); fitStage(); reset();
  if (window.MilkyDMJ) subscribe();
  else window.addEventListener('DOMContentLoaded', subscribe, { once:true });
  window.setInterval(tickClock, 1000);
})();
