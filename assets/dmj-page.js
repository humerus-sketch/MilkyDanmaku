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
  function giftAmount(data) {
    const coins = number(data.totalCoin);
    if (coins !== null) return coins / 1000;
    if ([false, 0, '0'].includes(data.paid)) return null;
    const unit = number(data.rPrice) ?? number(data.price);
    const count = number(data.count);
    return unit === null || count === null ? null : unit * count / 1000;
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
    if (f.type === 'gift') amount = giftAmount(d);
    if (f.type === 'guard' && number(d.price) !== null) amount = number(d.price) / 1000;
    const endsAt = number(d.endsAt) || (number(raw.end_time) || 0) * 1000 || null;
    const startsAt = number(d.startsAt) || (number(raw.start_time) || 0) * 1000 || null;
    const translations = record(d.translations);
    return {
      key: JSON.stringify([f.instanceId, ...key]), type: f.type, instanceId: f.instanceId,
      serverTime: f.serverTime, receivedAt: number(f.receivedAt),
      history: f.history === true, replay: f.replay === true, data: d, platform,
      source: text(d.source) || (platform.cmd ? 'OFFICIAL' : ''),
      name: hiddenAuthor ? '' : text(d.name ?? raw.uname ?? profile.uname),
      text: text(d.text), translation: text(d.translation), translations,
      displayTranslation: text(f.displayTranslation), pinToken: chat ? text(f.pinToken) : '',
      avatar: hiddenAuthor ? '' : image(d.avatar ?? raw.uface ?? profile.uface),
      emojiImgUrl: image(d.emojiImgUrl), giftName: text(d.giftName) || text(d.text),
      giftIcon: image(d.giftIcon || raw.gift_icon), guardUnit: text(d.unit ?? raw.guard_unit),
      medalName: !hiddenAuthor && worn ? text(raw.fans_medal_name) : '',
      medalLevel: !hiddenAuthor && worn ? number(raw.fans_medal_level) : null,
      guardLevel: hiddenAuthor ? null : number(d.level ?? raw.guard_level),
      count: number(d.count), amount,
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
  function clear() {
    rows.clear();
    currentStatus = null;
    arrival = 0;
    latestGift = '';
    notify('reset');
  }
  window.addEventListener('dmj-reset', clear);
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
    const previous = rows.get(m.key);
    if (previous && (!previous.history || m.history)) return;
    rows.set(m.key, m);
    if (m.noticeEndsAt > Date.now()) latestGift = m.key;
    while (rows.size > 200) {
      const now = Date.now();
      const [oldest, oldMessage] = Array.from(rows).find(([key, row]) => key !== m.key &&
        !(row.displayEndsAt > now) && !(key === latestGift && row.noticeEndsAt > now)) || rows.entries().next().value;
      rows.delete(oldest);
      if (oldMessage !== m) notify('remove', oldMessage);
    }
    if (rows.has(m.key)) notify('upsert', m, previous || null);
  });
  Object.defineProperty(window, 'MilkyDMJ', {
    value: Object.freeze({
      clear() {
        if (window.dmjSurface === 'overlay') console.debug('milky-preset:clear');
      },
      subscribe(listener) {
        listeners.add(listener);
        if (currentStatus) listener.status?.(currentStatus);
        for (const message of rows.values()) listener.upsert?.(message, null);
        return () => listeners.delete(listener);
      }
    })
  });
})();
