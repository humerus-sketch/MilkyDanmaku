/* Presentation API for DMJ protocol v1. Data and platform retain the server's original fields. */
(() => {
  'use strict';
  if (window.dmjStreamScene) {
    const markScene = () => document.documentElement.classList.add('dmj-stream-scene');
    if (document.documentElement) markScene();
    else document.addEventListener('DOMContentLoaded', markScene, {once: true});
  }
  const listeners = new Set();
  const rows = new Map();
  let currentStatus = null;
  let pinned = null;
  let arrival = 0;
  let latestGift = '';
  let generation = null;
  const combos = new Map();
  const comboReceipts = new Map();

  const record = value => value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  const text = value => typeof value === 'string' ? value : '';
  const id = value => typeof value === 'string' || Number.isSafeInteger(value) ? String(value) : '';
  const number = value => {
    if (typeof value !== 'number' && !(typeof value === 'string' && /^\d+(?:\.\d+)?$/.test(value))) return null;
    const n = Number(value);
    return Number.isFinite(n) && n >= 0 && n <= Number.MAX_SAFE_INTEGER ? n : null;
  };
  function image(value) {
    if (typeof value !== 'string' || value.length > 2048) return '';
    try {
      const url = new URL(value.startsWith('//') ? 'https:' + value : value);
      if (url.username || url.password || !['https:', 'http:'].includes(url.protocol)) return '';
      if (!/(^|\.)(hdslb\.com|biliimg\.com)$/i.test(url.hostname)) return '';
      url.protocol = 'https:';
      return url.href;
    } catch { return ''; }
  }
  function giftAmount(data, raw) {
    const paid = data.paid ?? raw.paid;
    if ([false, 0, '0', 'false'].includes(paid)) return null;
    const coins = number(data.totalCoin);
    if (coins !== null) return coins / 1000;
    if (![true, 1, '1', 'true'].includes(paid)) return null;
    const unit = number(data.rPrice ?? raw.r_price) ?? number(data.price ?? raw.price);
    const count = number(data.count ?? raw.gift_num);
    if (unit === null || count === null) return null;
    const value = number(unit * count);
    return value === null ? null : value / 1000;
  }
  function displayCombo(m, key, count, hits, amount, explicit, upgrade) {
    m.eventKey = m.key;
    m.key = m.comboGroup = key;
    m.comboCount = count;
    m.comboHits = hits;
    m.comboAmount = amount;
    m.comboExplicit = explicit;
    m.comboUpdate = hits > 1;
    m.comboUpgrade = upgrade;
  }
  function trackCombo(m, frame) {
    if (m.type !== 'gift' || m.history) return;
    if ('giftCombo' in frame) {
      const g = record(frame.giftCombo), count = id(g.count);
      if (!id(g.key) || !/^\d{1,64}$/.test(count) || !Number.isSafeInteger(g.hits) || g.hits < 1) return;
      const key = JSON.stringify([m.instanceId, 'gift-combo', g.key]);
      if (rows.get(key)?.comboHits >= g.hits) return false;
      displayCombo(m, key, count, g.hits, number(g.amount), g.explicit === true, g.upgrade === true);
      return;
    }

    // Older hosts and standalone pages may deliver the official cumulative fields directly.
    const d = m.data, raw = record(m.platform.data);
    const actor = id(raw.open_id) || id(d.openId) || id(raw.uid) || id(d.uid);
    const combo = id(d.comboId), count = id(d.comboCount), gift = id(raw.gift_id) || m.giftName;
    if (!m.stableEvent || !m.source || !actor || actor === '0' || !gift || !combo || /^0+$/.test(combo) ||
        !/^\d{1,40}$/.test(count) || /^0+$/.test(count)) return;
    if (comboReceipts.has(m.key)) return false;
    comboReceipts.set(m.key, true);
    if (comboReceipts.size > 512) comboReceipts.delete(comboReceipts.keys().next().value);
    const group = JSON.stringify([m.instanceId, m.source, actor, combo, gift, m.paidGift, m.blindGift]);
    const received = m.receivedAt ?? Date.now(), cached = combos.get(group);
    const prev = cached && received >= cached.last && received - cached.last <= 5000 ? cached : null;
    const qty = BigInt(count), before = prev?.count ?? 0n;
    if (qty <= before) return false;
    const delta = id(d.count), coins = m.paidGift && m.amount !== null ? Math.round(m.amount * 1000) : null;
    let total = prev ? prev.coins : 0;
    if (total === null || !Number.isSafeInteger(coins) || !/^\d{1,40}$/.test(delta) ||
        qty - before !== BigInt(delta) || !Number.isSafeInteger(total + coins)) total = null;
    else total += coins;
    const value = total !== null ? total / 1000 : m.amount;
    const tier = m.paidGift && value >= 1000 ? 2 : m.paidGift && value >= 50 ? 1 : 0;
    const key = prev?.key || JSON.stringify([m.instanceId, 'official-combo', m.key]);
    const hits = (prev?.hits || 0) + 1;
    displayCombo(m, key, count, hits, total === null ? null : total / 1000, true, !!prev && tier > prev.tier);
    combos.delete(group);
    combos.set(group, {key, count:qty, hits, coins:total, tier:Math.max(prev?.tier || 0, tier), last:received});
    if (combos.size > 256) combos.delete(combos.keys().next().value);
  }
  function present(f) {
    const d = record(f.data), platform = record(f.platform), raw = record(platform.data);
    const profile = record(raw.user_info);
    const chat = f.type === 'chat' || f.type === 'chat-mirror';
    const hiddenAuthor = f.type === 'chat-mirror' || f.history === true;
    const scId = id(d.scId ?? raw.message_id);
    const seq = id(d.sequence);
    let key;
    if (chat && seq) key = ['chat', seq];
    else if (f.type === 'sc' && scId) key = ['sc', scId];
    else if (id(d.id)) key = [f.type, id(d.id)];
    else if (chat && f.pinToken) key = ['chat-token', f.pinToken];
    else key = ['arrival', ++arrival];
    const worn = ![false, 0, '0'].includes(raw.fans_medal_wearing_status);
    let amount = null;
    if (f.type === 'sc') amount = number(d.amount);
    if (f.type === 'gift') amount = giftAmount(d, raw);
    if (f.type === 'guard' && number(d.price) !== null) amount = number(d.price) / 1000;
    const endsAt = number(d.endsAt) || (number(raw.end_time) || 0) * 1000 || null;
    const startsAt = number(d.startsAt) || (number(raw.start_time) || 0) * 1000 || null;
    const translations = record(d.translations);
    const source = text(d.source) || (platform.cmd ? 'OFFICIAL' : '');
    const blind = d.blindGift ?? raw.blind_gift;
    const blindGift = blind != null && ![false, 0, '0', 'false'].includes(blind) &&
      !(typeof blind === 'object' && [false, 0, '0', 'false'].includes(blind.status));
    const paid = [true, 1, '1', 'true'].includes(d.paid ?? raw.paid) ||
      (source === 'BLIVECHAT' && d.paid == null && number(d.totalCoin) > 0);
    return {
      key: JSON.stringify([f.instanceId, ...key]), type: f.type, instanceId: f.instanceId,
      serverTime: f.serverTime, receivedAt: number(f.receivedAt),
      history: f.history === true, replay: f.replay === true, data: d, platform,
      source, blindGift, stableEvent: key[0] !== 'arrival', paidGift: f.type === 'gift' && paid && !blindGift,
      comboGroup: null, comboCount: null, comboHits: 0, comboAmount: null, comboExplicit: false,
      comboUpdate: false, comboUpgrade: false,
      name: hiddenAuthor ? '' : text(d.name ?? raw.uname ?? profile.uname),
      text: text(d.text), translation: text(d.translation), translations,
      displayTranslation: text(f.displayTranslation), pinToken: chat ? text(f.pinToken) : '',
      avatar: hiddenAuthor ? '' : image(d.avatar ?? raw.uface ?? profile.uface),
      emojiImgUrl: image(d.emojiImgUrl), giftName: text(d.giftName ?? raw.gift_name) || text(d.text),
      giftIcon: image(d.giftIcon || raw.gift_icon), guardUnit: text(d.unit ?? raw.guard_unit),
      medalName: !hiddenAuthor && worn ? text(raw.fans_medal_name) : '',
      medalLevel: !hiddenAuthor && worn ? number(raw.fans_medal_level) : null,
      guardLevel: hiddenAuthor ? null : number(d.level ?? raw.guard_level),
      count: number(d.count ?? (f.type === 'gift' ? raw.gift_num : null)), amount,
      scId: f.type === 'sc' ? scId : '',
      startsAt, endsAt, displayEndsAt: number(f.displayEndsAt) ?? endsAt,
      noticeEndsAt: number(f.noticeEndsAt)
    };
  }
  function notify(method, ...args) {
    for (const listener of listeners) listener[method]?.(...args);
  }
  window.addEventListener('milky-pin-from-host', ({ detail }) => {
    pinned = detail ? present(detail) : null;
    window.dispatchEvent(new CustomEvent('dmj-pin', { detail: pinned }));
  });
  Object.defineProperty(window, 'MilkyPin', { value: Object.freeze({
    get: () => pinned,
    set(key) {
      if (window.dmjSurface !== 'overlay') return;
      const token = key === null ? '' : rows.get(key)?.pinToken;
      if (key === null || token) console.debug('milky-preset:pin:' + token);
    }
  }) });
  function clear(snapshot = false) {
    combos.clear();
    comboReceipts.clear();
    rows.clear();
    currentStatus = null;
    arrival = 0;
    latestGift = '';
    notify('reset', {snapshot});
  }
  window.addEventListener('dmj-reset', ({detail}) => {
    const next = detail?.generation;
    const snapshot = Number.isSafeInteger(next) && next === generation;
    generation = Number.isSafeInteger(next) ? next : null;
    clear(snapshot);
  });
  window.addEventListener('dmj-frame', event => {
    const frame = event.detail;
    if (frame?.version !== 1 || typeof frame.instanceId !== 'string') return;
    if (frame.type === 'ready' || frame.type === 'status') {
      if (currentStatus && frame.instanceId !== currentStatus.instanceId) clear();
      currentStatus = frame;
      notify('status', frame);
      return;
    }
    if (!currentStatus || frame.instanceId !== currentStatus.instanceId) return;
    if (frame.type === 'sc-delete') {
      const ids = new Set((frame.data?.scIds || []).map(id));
      for (const [key, m] of rows) {
        if (m.type === 'sc' && m.scId && ids.has(m.scId)) {
          rows.delete(key);
          notify('remove', m);
        }
      }
      return;
    }
    const m = present(frame);
    let previous = rows.get(m.key);
    if (previous && (!previous.history || m.history)) return;
    m.quiet = m.history || m.replay || !!previous;
    if (!previous && trackCombo(m, frame) === false) return;
    if (m.comboGroup) previous = rows.get(m.key);
    rows.set(m.key, m);
    if (m.noticeEndsAt > Date.now()) latestGift = m.key;
    while (rows.size > 200) {
      const now = Date.now();
      const [oldest, oldMessage] = Array.from(rows).find(([key, row]) => key !== m.key &&
        !(row.displayEndsAt > now) && !(key === latestGift && row.noticeEndsAt > now)) || rows.entries().next().value;
      rows.delete(oldest);
      if (oldMessage !== m) notify('remove', oldMessage);
    }
    if (rows.has(m.key)) {
      notify('upsert', m, previous || null);
      if (!m.quiet) notify('live', m);
    }
  });
  Object.defineProperty(window, 'MilkyDMJ', {
    value: Object.freeze({
      clear() {
        if (window.dmjSurface === 'overlay') console.debug('milky-preset:clear');
      },
      subscribe(listener) {
        listeners.add(listener);
        if (currentStatus) listener.status?.(currentStatus);
        for (const message of rows.values()) {
          const restored = {...message, replay:true, quiet:true};
          if (message.key !== latestGift && ['gift', 'guard'].includes(message.type)) restored.noticeEndsAt = null;
          listener.upsert?.(restored, null);
        }
        return () => listeners.delete(listener);
      }
    })
  });
})();
