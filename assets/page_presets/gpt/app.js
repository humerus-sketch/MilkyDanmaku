(() => {
  'use strict';

  const t = window.MilkyLocale?.t ?? (zh => zh);
  const uiLocale = t('zh-CN', 'ja-JP');

  const THEMES = {
    acid: { name: t('霓虹竞技', 'ネオンアリーナ'), tag: 'NEON ARENA' },
    ice: { name: t('极夜战术', '極夜タクティクス'), tag: 'FROST TACTICS' },
    violet: { name: t('像素派对', 'ピクセルパーティー'), tag: 'PIXEL PARTY' }
  };
  function makeElement(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = String(text);
    return element;
  }

  function formatTime(timestamp) {
    return new Date(timestamp).toLocaleTimeString(uiLocale, {
      hour: '2-digit', minute: '2-digit', hour12: false
    });
  }

  function renderMessage(m, quiet = false) {
    const kinds = {gift: 'gift', sc: 'superchat', guard: 'captain'};
    const kind = kinds[m.type] || 'normal';
    const article = makeElement('article', 'message');
    article.dataset.kind = kind;
    if (kind !== 'normal') article.classList.add(kind + '-message');
    if (m.type === 'sc' && m.amount >= 1000) article.classList.add('highlight-sc');
    if (quiet || m.history || m.replay || m.quiet || m.comboUpdate ||
        document.documentElement.dataset.dmjEventMotion === 'off') article.classList.add('quiet');
    else if (m.type === 'gift') article.classList.add('gift-arrival');
    if (m.name || m.avatar) {
      const avatar = makeElement('div', 'avatar avatar-lime', Array.from(m.name)[0] || '');
      if (m.avatar) {
        const img = makeElement('img'); img.alt = ''; img.src = m.avatar;
        img.addEventListener('error', () => img.remove(), {once: true});
        avatar.append(img);
      }
      article.append(avatar);
    }
    const body = makeElement('div', 'message-body');
    if (m.type === 'sc') {
      const label = makeElement('div', 'message-label');
      label.append(makeElement('span', '', t('醒目留言', 'スーパーチャット')));
      if (m.amount !== null) label.append(makeElement('strong', 'sc-amount', t('¥', 'CN¥') + m.amount));
      if (m.displayEndsAt) {
        const remaining = makeElement('time', 'sc-remaining');
        remaining.dataset.dmjDeadline = String(m.displayEndsAt);
        label.append(remaining);
      }
      body.append(label);
    }
    const meta = makeElement('div', 'message-meta');
    if (m.medalName) meta.append(makeElement('span', 'fan-badge', [m.medalName, m.medalLevel].filter(Boolean).join(' ')));
    if (m.name) meta.append(makeElement('span', 'username', m.name));
    if (m.history || m.type === 'chat-mirror') meta.append(makeElement('span', 'fan-badge', m.history ? t('回补', '履歴') : t('跨房', '他ルーム')));
    if (m.serverTime > 0) {
      const time = makeElement('time', 'message-time', formatTime(m.serverTime));
      time.dateTime = new Date(m.serverTime).toISOString();
      meta.append(time);
    }
    if (meta.childElementCount) body.append(meta);
    const line = makeElement('div', 'message-text');
    const raw = m.platform.data || {};
    const labels = {'live-start':t('直播开始', '配信開始'), 'live-end':t('直播结束', '配信終了'), 'interaction-end':t('互动场次结束', '交流セッション終了'),
      'room-enter':t('进入直播间', '入室'), 'platform-event':m.platform.cmd || t('平台事件', 'プラットフォームイベント')};
    if (m.type === 'gift') {
      if (m.giftIcon) {
        const img = makeElement('img', 'dmj-emote'); img.src = m.giftIcon; img.alt = ''; line.append(img);
      }
      line.append(document.createTextNode(t('送出 ', 'ギフト：')), makeElement('strong', 'gift-name', m.giftName || t('礼物', 'ギフト')));
      const gift = window.MilkyMessageSections.giftSummary(m);
      const quantity = window.MilkyMessageSections.giftCount(gift, 'gift-count');
      if (quantity) line.append(' ', quantity);
      if (Number.isFinite(gift.amount)) {
        const label = gift.combo ? t(' · 累计价值 ¥', ' · 合計価値 CN¥') : t(' · 道具价值 ¥', ' · アイテム価値 CN¥');
        const amount = makeElement('span', '', label + gift.amount);
        amount.dataset.dmjGiftAmount = '';
        line.append(amount);
      }
      if (m.blindGift) line.append(document.createTextNode(t(' · 盲盒', ' · ミステリーボックス')));
    } else if (m.type === 'guard') {
      const rank = ({1:t('总督', '総督'),2:'提督',3:t('舰长', '艦長')})[m.guardLevel] || '大航海';
      article.dataset.rank = ({1:'governor', 2:'admiral', 3:'captain'})[m.guardLevel] || 'unknown';
      line.append(document.createTextNode(t('开通 ', '艦隊加入：')), makeElement('strong', 'guard-nameplate', rank));
      line.append(document.createTextNode((m.count === null ? '' : ' ×' + m.count + m.guardUnit) +
        (m.amount === null ? '' : t(' · ¥', ' · CN¥') + m.amount)));
    } else if (m.type === 'like') {
      line.textContent = t('点赞', 'いいね') + (m.count === null ? '' : ' ×' + m.count);
    } else if (m.emojiImgUrl) {
      const img = makeElement('img', 'dmj-emote'); img.src = m.emojiImgUrl; img.alt = m.text || t('表情', '絵文字');
      img.addEventListener('error', () => img.replaceWith(document.createTextNode(img.alt)), {once:true});
      line.append(img);
    } else {
      line.textContent = m.text || [labels[m.type], raw.title].filter(Boolean).join(' · ');
    }
    body.append(line);
    if (m.displayTranslation && m.displayTranslation !== m.text) {
      body.append(makeElement('div', 'dmj-translation', m.displayTranslation));
    }
    article.append(body);
    return article;
  }
  function fitMessageList(list) {
    const cards = Array.from(list.children).filter(node => node.classList.contains('message') && !node.classList.contains('dmj-pinned-source'));
    // While a streamer reads or types, keep that row in the scrollable feed.
    // Fitting the newest rows here could hide the card as its answer grows.
    if (list.querySelector('.dmj-explanation-card')) {
      list.classList.add('single-message-overflow');
      for (const card of cards) {
        if (card.hidden && card.querySelector('.dmj-explanation-card')) card.hidden = false;
      }
      const visible = cards.filter(card => !card.hidden).length;
      list.dataset.visibleCount = String(visible);
      return visible;
    }
    cards.forEach(card => { card.hidden = false; });
    list.classList.remove('single-message-overflow');
    const styles = window.getComputedStyle(list);
    const availableHeight = Math.max(0, list.clientHeight - (parseFloat(styles.paddingTop) || 0) - (parseFloat(styles.paddingBottom) || 0));
    const gap = parseFloat(styles.rowGap) || 0;
    const heights = cards.map(card => card.offsetHeight);
    let visibleCount = 0;
    let usedHeight = 0;
    let exhausted = false;
    for (let index = cards.length - 1; index >= 0; index -= 1) {
      const requiredHeight = heights[index] + (visibleCount > 0 ? gap : 0);
      if (visibleCount === 0) {
        visibleCount = 1;
        usedHeight = heights[index];
        if (usedHeight > availableHeight) {
          list.classList.add('single-message-overflow');
          exhausted = true;
        }
      } else if (exhausted || usedHeight + requiredHeight > availableHeight) {
        cards[index].hidden = true;
        exhausted = true;
      } else {
        visibleCount += 1;
        usedHeight += requiredHeight;
      }
    }
    list.dataset.visibleCount = String(visibleCount);
    list.scrollTop = 0;
    return visibleCount;
  }

  function init() {
    const byId = id => document.getElementById(id);
    const chatList = byId('chatMessages');
    if (!chatList) return;
    const sections = window.MilkyMessageSections.mount(chatList, renderMessage);

    function finishEntry(event) {
      if (event.animationName === 'message-in') event.target.classList.add('quiet');
      if (['frontier-gift-edge', 'frontier-gift-glint'].includes(event.animationName)) {
        event.target.classList.remove('gift-arrival');
      }
    }
    document.addEventListener('animationend', finishEntry);
    document.addEventListener('animationcancel', finishEntry);
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const defaults = {
      theme: 'acid', fontSize: 17, opacity: 84, spacing: 10,
      showAvatar: true, showBadge: true, showTime: false,
      motionEnabled: true
    };
    let settings = { ...defaults };
    const nodes = new Map();
    const counts = {chat:0,gift:0,sc:0,guard:0};
    const activity = new Map();
    let toastTimer = null, fitFrame = null, visibleCount = 0;
    function fitMessages() {
      fitFrame = null;
      visibleCount = fitMessageList(chatList);
      updateCounts();
    }

    function scheduleFitMessages() {
      if (fitFrame === null) fitFrame = window.requestAnimationFrame(fitMessages);
    }

    function clamp(value, min, max, fallback) {
      const number = Number(value);
      return Number.isFinite(number) ? Math.min(max, Math.max(min, number)) : fallback;
    }

    function readPreferences(saved) {
      if (!saved || typeof saved !== 'object') return;
      settings = {...defaults};
      if (Object.hasOwn(THEMES, saved.theme)) settings.theme = saved.theme;
      for (const [key, min, max] of [['fontSize',14,24],['opacity',30,100],['spacing',6,18]]) {
        if (Number.isFinite(saved[key])) settings[key] = clamp(saved[key], min, max, defaults[key]);
      }
      for (const key of ['showAvatar','showBadge','showTime','motionEnabled']) {
        if (typeof saved[key] === 'boolean') settings[key] = saved[key];
      }
    }
    readPreferences(window.MilkyPreferences?.get());
    function saveSettings() { window.MilkyPreferences?.set({...settings}); }
    window.addEventListener('dmj-preferences', e => { readPreferences(e.detail); applySettings(); });

    function showToast(text) {
      const toast = byId('toast');
      if (!toast) return;
      window.clearTimeout(toastTimer);
      toast.textContent = text;
      toast.hidden = false;
      toast.classList.add('show', 'is-visible');
      toastTimer = window.setTimeout(() => {
        toast.classList.remove('show', 'is-visible');
        toast.hidden = true;
      }, 3300);
    }

    function applySettings() {
      document.body.dataset.theme = settings.theme;
      document.documentElement.style.setProperty('--chat-font', `${settings.fontSize}px`);
      document.documentElement.style.setProperty('--bubble-opacity', String(settings.opacity / 100));
      document.documentElement.style.setProperty('--message-gap', `${settings.spacing}px`);
      document.body.classList.toggle('hide-avatars', !settings.showAvatar);
      document.body.classList.toggle('hide-badges', !settings.showBadge);
      document.body.classList.toggle('show-timestamps', settings.showTime);
      document.body.classList.toggle('reduce-motion', !settings.motionEnabled);
      window.MilkyEffects?.setPresetMotion(settings.motionEnabled);

      [['fontSize', 'px'], ['opacity', '%'], ['spacing', 'px']].forEach(([key, suffix]) => {
        const input = byId(key);
        if (input) {
          input.value = String(settings[key]);
          const min = Number(input.min);
          const max = Number(input.max);
          input.style.setProperty('--range-fill', `${((settings[key] - min) / (max - min) * 100).toFixed(1)}%`);
        }
        if (byId(`${key}Value`)) byId(`${key}Value`).textContent = `${settings[key]}${suffix}`;
      });
      ['showAvatar', 'showBadge', 'showTime', 'motionEnabled'].forEach(key => {
        if (byId(key)) byId(key).checked = settings[key];
      });
      document.querySelectorAll('.theme-card[data-theme]').forEach(button => {
        const selected = button.dataset.theme === settings.theme;
        button.setAttribute('aria-pressed', String(selected));
        button.classList.toggle('active', selected);
        button.classList.toggle('is-active', selected);
      });
      if (byId('currentThemeLabel')) byId('currentThemeLabel').textContent = THEMES[settings.theme].name;
      if (byId('themeTag')) byId('themeTag').textContent = THEMES[settings.theme].tag;
      scheduleFitMessages();
    }
    function updateCounts() {
      if (byId('emptyChat')) byId('emptyChat').hidden = nodes.size > 0;
      for (const type of Object.keys(counts)) byId('count-' + type).textContent = counts[type];
    }
    let activityFrame = 0;
    function renderActivity() {
      activityFrame = 0;
      let likes = 0, entries = 0, receivedLike = false;
      for (const item of activity.values()) {
        if (item.type === 'room-enter') entries++;
        else {
          receivedLike = true;
          if (Number.isFinite(item.count)) likes += item.count;
        }
      }
      byId('activitySummary').textContent = [
        receivedLike ? (likes > 0 ? t('近况点赞 ', '最近のいいね ') + likes : t('收到点赞', 'いいねを受信')) : '',
        entries > 0 ? t('进场 ', '入室 ') + entries : ''
      ].filter(Boolean).join(' · ');
    }
    function scheduleActivity() {
      if (!activityFrame) activityFrame = window.requestAnimationFrame(renderActivity);
    }
    function remove(m) {
      if (activity.delete(m.key)) { scheduleActivity(); return; }
      const node = nodes.get(m.key);
      if (!node) return;
      if (Object.hasOwn(counts, node.dataset.event)) counts[node.dataset.event]--;
      node.remove();
      nodes.delete(m.key);
      updateCounts();
      scheduleFitMessages();
    }
    function setStatus(s) {
      const label = byId('connectionInfo').querySelector('div span');
      const transportDown = s.transport && !['ready', 'status', 'connected'].includes(s.transport);
      const states = {
        connecting: t('正在连接 DMJ', 'DMJ に接続中'),
        waiting_ready: t('等待 DMJ 就绪', 'DMJ の準備待ち'),
        reconnecting: t('正在重连 DMJ', 'DMJ に再接続中'),
        no_token: t('请填写接收令牌', '受信用トークンを入力してください'),
        stopped: t('DMJ 已断开', 'DMJ 切断済み'),
        error: t('DMJ 连接失败', 'DMJ 接続失敗')
      };
      const status = transportDown ? (states[s.transport] || t('DMJ 未连接', 'DMJ 未接続')) :
        s.online === true ? t('B 站上游在线', 'Bilibili 上流接続中') : s.online === false ? t('B 站上游离线', 'Bilibili 上流オフライン') : t('等待上游状态', '上流の状態を確認中');
      label.textContent = status;
      const indicator = byId('chatSignal');
      indicator.dataset.state = transportDown ? 'waiting' : s.online === true ? 'online' : s.online === false ? 'offline' : 'waiting';
      indicator.setAttribute('aria-label', status);
      indicator.title = status;
      byId('connectionInfo').classList.toggle('dmj-online', !transportDown && s.online === true);
    }
    function reset() {
      chatList.replaceChildren();
      nodes.clear();
      activity.clear();
      if (activityFrame) window.cancelAnimationFrame(activityFrame);
      renderActivity();
      for (const k of Object.keys(counts)) counts[k] = 0;
      byId('connectionInfo').querySelector('div span').textContent = t('等待连接', '接続待ち');
      byId('connectionInfo').classList.remove('dmj-online');
      const indicator = byId('chatSignal');
      indicator.dataset.state = 'waiting';
      indicator.setAttribute('aria-label', t('等待连接', '接続待ち'));
      indicator.title = t('等待连接', '接続待ち');
      updateCounts();
    }
    function upsert(m, previous) {
      if (m.type === 'like' || m.type === 'room-enter') {
        activity.set(m.key, m);
        if (activity.size > 40) activity.delete(activity.keys().next().value);
        scheduleActivity();
        return;
      }
      if (sections.isNotice(m)) return;
      const old = nodes.get(m.key);
      const card = renderMessage(m, Boolean(old || previous));
      sections.decorate(m, card);
      if (old) old.replaceWith(card);
      else chatList.append(card);
      nodes.set(m.key, card);
      const type = m.type === 'chat-mirror' ? 'chat' : m.type;
      card.dataset.event = type;
      if (!old && Object.hasOwn(counts, type)) counts[type]++;
      while (nodes.size > 40) {
        const [key, node] = nodes.entries().next().value;
        if (Object.hasOwn(counts, node.dataset.event)) counts[node.dataset.event]--;
        node.remove(); nodes.delete(key);
      }
      updateCounts();
      scheduleFitMessages();
    }

    document.querySelectorAll('.theme-card[data-theme]').forEach(button => {
      button.addEventListener('click', event => {
        event.preventDefault();
        if (!Object.prototype.hasOwnProperty.call(THEMES, button.dataset.theme)) return;
        settings.theme = button.dataset.theme;
        applySettings();
        saveSettings();
      });
    });

    [['fontSize', 14, 24], ['opacity', 30, 100], ['spacing', 6, 18]].forEach(([key, min, max]) => {
      byId(key)?.addEventListener('input', event => {
        settings[key] = clamp(event.target.value, min, max, defaults[key]);
        applySettings();
        saveSettings();
      });
    });
    ['showAvatar', 'showBadge', 'showTime', 'motionEnabled'].forEach(key => {
      byId(key)?.addEventListener('change', event => {
        settings[key] = event.target.checked;
        applySettings();
        saveSettings();
      });
    });
    byId('resetSettings')?.addEventListener('click', event => {
      event.preventDefault();
      settings = { ...defaults };
      applySettings();
      saveSettings();
      showToast(t('已恢复默认外观设置', '外観を初期設定に戻しました'));
    });

    byId('previewToggle')?.addEventListener('click', event => {
      event.preventDefault();
      const stage = byId('previewStage');
      if (!stage) return;
      const transparent = stage.classList.toggle('stage-transparent');
      byId('previewToggle').setAttribute('aria-pressed', String(transparent));
      window.MilkyEffects?.reconcile();
      if (byId('previewModeText')) byId('previewModeText').textContent = transparent ? t('透明预览', '透過プレビュー') : t('游戏画面', 'ゲーム画面');
    });

    function syncFullscreenButton() {
      const expanded = Boolean(document.fullscreenElement) || document.body.classList.contains('stage-expanded');
      byId('fullscreenButton')?.setAttribute('aria-pressed', String(expanded));
      byId('fullscreenButton')?.setAttribute('aria-label', expanded ? t('退出全屏预览', '全画面表示を終了') : t('全屏预览', '全画面プレビュー'));
      scheduleFitMessages();
    }

    byId('fullscreenButton')?.addEventListener('click', async event => {
      event.preventDefault();
      const stage = byId('previewStage');
      if (!stage) return;
      if (document.fullscreenElement && document.exitFullscreen) {
        try { await document.exitFullscreen(); } catch (_) {}
      } else if (document.body.classList.contains('stage-expanded')) {
        document.body.classList.remove('stage-expanded');
      } else {
        try {
          if (!stage.requestFullscreen) throw new Error('Fullscreen unavailable');
          await stage.requestFullscreen();
        } catch (_) {
          document.body.classList.add('stage-expanded');
          showToast(t('已展开预览，按 Esc 返回', 'プレビューを拡大しました。Esc で戻れます'));
        }
      }
      syncFullscreenButton();
    });
    window.addEventListener('dmj-pin', scheduleFitMessages);
    window.addEventListener('dmj-explanation-layout', fitMessages);
    document.addEventListener('fullscreenchange', syncFullscreenButton);
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape') {
        document.body.classList.remove('stage-expanded');
        syncFullscreenButton();
      }
    });

    function openHelp() {
      const dialog = byId('helpDialog');
      if (!dialog) return;
      if (typeof dialog.showModal === 'function') {
        if (!dialog.open) dialog.showModal();
      } else {
        dialog.hidden = false;
        dialog.setAttribute('open', '');
      }
    }
    function closeDialog(dialog) {
      if (!dialog) return;
      if (typeof dialog.close === 'function') dialog.close();
      else {
        dialog.removeAttribute('open');
        dialog.hidden = true;
      }
    }
    ['helpButton', 'navHelp', 'connectionInfo'].forEach(id => {
      byId(id)?.addEventListener('click', event => { event.preventDefault(); openHelp(); });
    });
    document.querySelectorAll('[data-close-dialog]').forEach(button => {
      button.addEventListener('click', () => closeDialog(button.closest('dialog') || byId('helpDialog')));
    });
    byId('helpDialog')?.addEventListener('click', event => {
      if (event.target === byId('helpDialog')) closeDialog(byId('helpDialog'));
    });

    function scrollBehavior() {
      return settings.motionEnabled && !reducedMotion.matches ? 'smooth' : 'instant';
    }
    function focusSection(id) {
      const target = byId(id);
      if (!target) return;
      target.scrollIntoView({ behavior: scrollBehavior(), block: 'center' });
      if (!target.matches('input, button, select, textarea, [tabindex]')) target.setAttribute('tabindex', '-1');
      target.focus({ preventScroll: true });
    }
    byId('navThemes')?.addEventListener('click', event => { event.preventDefault(); focusSection('appearanceSettings'); });
    byId('navStudio')?.addEventListener('click', event => {
      event.preventDefault();
      window.scrollTo({ top: 0, behavior: scrollBehavior() });
    });

    if (typeof ResizeObserver === 'function') {
      let lastObservedSize = '';
      const observer = new ResizeObserver(entries => {
        const bounds = entries[0].contentRect;
        const size = `${bounds.width.toFixed(2)}:${bounds.height.toFixed(2)}`;
        if (size !== lastObservedSize) {
          lastObservedSize = size;
          scheduleFitMessages();
        }
      });
      observer.observe(chatList);
    } else {
      window.addEventListener('resize', scheduleFitMessages);
    }

    if (window.dmjSurface === 'obs') {
      document.documentElement.classList.add('obs');
      if (window.dmjStreamScene) document.body.append(byId('gameBackdrop'));
      document.body.append(byId('chatOverlay'));
    }
    window.MilkyEffects?.mount({
      surface: byId(window.dmjSurface === 'obs' ? 'gameBackdrop' : 'previewStage'),
      cardOnly: () => byId('previewStage').classList.contains('stage-transparent'),
      play(effect, layer) {
        const outline = makeElement('div', 'frontier-signal');
        outline.dataset.kind = effect.kind;
        outline.dataset.intensity = effect.intensity;
        outline.style.setProperty('--signal-time', effect.durationMs + 'ms');
        layer.append(outline);
      }
    });
    applySettings();
    reset();
    syncFullscreenButton();
    window.MilkyDMJ.subscribe({reset, status:setStatus, upsert, remove});
    scheduleFitMessages();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, {once:true});
  else init();
})();
