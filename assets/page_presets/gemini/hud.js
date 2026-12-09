
    'use strict';

    const ui = (zh, ja) => window.MilkyLocale?.t(zh, ja) ?? zh;

    /* ========================================================================
       MODULE 1: CONFIGURATION, URL PARAMS & RUNTIME STATE
       ======================================================================== */
    const DEFAULT_CONFIG = {
      theme: 'cyber',       // 'cyber' | 'fantasy' | 'pixel'
      width: 430,           // px
      scale: 1.0,           // 0.8 ~ 1.4
      opacity: 0.84,        // 0.25 ~ 1.0
      max: 40,              // Max rendered DOM nodes
      header: true,         // Show top tactical HUD
      enter: true,          // Show bottom enter/follow/like ticker
      avatar: true,         // Show user avatars
      medal: true,          // Show fans medals
      sound: false,         // Web Audio synthesized SFX (default muted)
      align: 'left',        // 'left' | 'right' | 'full'
      pure: false           // OBS/Client pure transparent mode
    };
    const config = { ...DEFAULT_CONFIG };
    const runtimeState = { dpmTimestamps: [] };
    /**
     * Built-in styled emote pills (Zero external assets required)
     */
    const BUILTIN_EMOTES = {
      '[666]':   { text: '666',   cls: 'bg-amber-500/25 border border-amber-400/80 text-amber-300' },
      '[下饭]':  { text: '下饭',  cls: 'bg-emerald-500/25 border border-emerald-400/80 text-emerald-300', icon: '🍚' },
      '[打call]':{ text: 'CALL',  cls: 'bg-pink-500/25 border border-pink-400/80 text-pink-300', icon: '⚡' },
      '[妙啊]':  { text: '妙啊',  cls: 'bg-cyan-500/25 border border-cyan-400/80 text-cyan-200', icon: '✨' },
      '[doge]':  { text: 'doge',  cls: 'bg-yellow-500/25 border border-yellow-400/80 text-yellow-200', icon: '🐶' },
      '[点赞]':  { text: '赞',    cls: 'bg-rose-500/25 border border-rose-400/80 text-rose-300', icon: '👍' },
      '[问号]':  { text: '???',   cls: 'bg-purple-500/25 border border-purple-400/80 text-purple-200' },
      '[笑哭]':  { text: '笑哭',  cls: 'bg-sky-500/25 border border-sky-400/80 text-sky-200', icon: '😂' },
      '[离谱]':  { text: '离谱',  cls: 'bg-fuchsia-500/25 border border-fuchsia-400/80 text-fuchsia-200' },
      '[牛蛙]':  { text: '牛蛙',  cls: 'bg-orange-500/25 border border-orange-400/80 text-orange-200', icon: '🔥' }
    };

    /* ========================================================================
       MODULE 2: LIGHTWEIGHT WEB AUDIO API SCI-FI SFX ENGINE
       ======================================================================== */
    const SFXEngine = (() => {
      let ctx = null;
      let resuming = false;
      const voices = new Map();
      let currentKey = null;
      function stop(key) {
        if (key != null && key !== currentKey) return;
        currentKey = null;
        for (const [osc, gain] of voices) {
          gain.disconnect();
          osc.stop();
        }
        voices.clear();
      }
      function ensureCtx() {
        if (!ctx) {
          const AC = window.AudioContext || window.webkitAudioContext;
          if (AC) ctx = new AC();
        }
        if (ctx?.state === 'suspended' && !resuming) {
          resuming = true;
          ctx.resume().catch(() => {}).finally(() => { resuming = false; });
        }
        return ctx;
      }

      function playTone(freq, startOffset, duration, type, volume, endFreq) {
        const ac = ctx;
        const t = ac.currentTime + startOffset;
        const osc = ac.createOscillator();
        const gain = ac.createGain();
        osc.type = type;
        osc.frequency.setValueAtTime(freq, t);
        if (endFreq) osc.frequency.exponentialRampToValueAtTime(endFreq, t + duration);
        gain.gain.setValueAtTime(0.001, t);
        gain.gain.linearRampToValueAtTime(volume, t + 0.015);
        gain.gain.exponentialRampToValueAtTime(0.0008, t + duration);
        osc.connect(gain);
        gain.connect(ac.destination);
        voices.set(osc, gain);
        osc.onended = () => {
          osc.disconnect();
          gain.disconnect();
          voices.delete(osc);
        };
        osc.start(t);
        osc.stop(t + duration + 0.02);
      }

      return {
        enable() { try { ensureCtx(); } catch (_) {} },
        stop,
        play(message) {
          if (!config.sound) return;
          const eventType = message.type;
          try {
            stop();
            // Never enqueue tones that would sound much later when the browser unlocks audio.
            if (ensureCtx()?.state !== 'running') return;
            currentKey = message.key;
            const wave = config.theme === 'pixel' ? 'square' : 'triangle';
            if (eventType === 'gift') {
              playTone(740, 0, 0.12, 'sine', 0.05, 1180);
            } else if (eventType === 'sc') {
              playTone(523.25, 0.00, 0.18, wave, 0.055);
              playTone(659.25, 0.07, 0.20, wave, 0.055);
              playTone(1046.5, 0.14, 0.30, 'sine', 0.06);
            } else if (eventType === 'guard') {
              playTone(329.63, 0.00, 0.22, wave, 0.05);
              playTone(440.00, 0.08, 0.24, wave, 0.055);
              playTone(554.37, 0.16, 0.26, wave, 0.055);
              playTone(659.25, 0.24, 0.42, 'sine', 0.065);
            }
          } catch (_) {
            // Silently ignore browser autoplay restrictions
          }
        }
      };
    })();
    /* ========================================================================
       MODULE 4: VISUAL RENDERER & STYLING HELPERS
       ======================================================================== */
    const DOM = {
      hud: document.getElementById('danmaku-hud'),
      topbar: document.getElementById('hud-topbar'),
      scDeck: document.getElementById('sc-pinned-deck'),
      stream: document.getElementById('dm-stream'),
      enterBar: document.getElementById('hud-enter-bar'),
      enterIcon: document.getElementById('enter-icon'),
      enterContent: document.getElementById('enter-content'),
      dpm: document.getElementById('hud-dpm'),
      dpmBar: document.getElementById('hud-dpm-bar'),
      liveBadge: document.getElementById('hud-live-badge'),
      liveDot: document.getElementById('hud-live-dot'),
      liveText: document.getElementById('hud-live-text'),
      connDot: document.getElementById('hud-conn-dot'),
      connLabel: document.getElementById('hud-conn-label'),
      widgetMount: document.getElementById('widget-mount')
    };

    function escapeHtml(str) {
      return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }

    let avatarId = 0;
    /**
     * Deterministic stylized SVG initial badge (used when no avatar URL or onerror)
     */
    function buildAvatarSvgData(name) {
      let hash = 0;
      for (let i = 0; i < name.length; i++) hash = name.charCodeAt(i) + ((hash << 5) - hash);
      const h1 = Math.abs(hash) % 360;
      const h2 = (h1 + 52) % 360;
      const ch = escapeHtml((name.trim().charAt(0) || 'B').toUpperCase());
      const gradId = 'dmj-avatar-gradient-' + ++avatarId;
      return `<svg viewBox="0 0 36 36" class="w-full h-full block">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="hsl(${h1},78%,46%)"/>
            <stop offset="100%" stop-color="hsl(${h2},85%,24%)"/>
          </linearGradient>
        </defs>
        <rect width="36" height="36" fill="url(#${gradId})"/>
        <text x="18" y="23.5" text-anchor="middle" fill="#fff" font-size="15" font-weight="900" font-family="sans-serif">${ch}</text>
      </svg>`;
    }

    function renderAvatarHTML(uname, avatarUrl) {
      const fallbackSvg = buildAvatarSvgData(uname);
      if (avatarUrl) {
        return `<div class="dm-avatar-wrap ${config.avatar ? 'block' : 'hidden'} pt-0.5 shrink-0">
          <div class="dm-avatar w-7 h-7 overflow-hidden bg-slate-900 relative">
            <img src="${escapeHtml(avatarUrl)}" alt="" class="w-full h-full object-cover" onerror="this.style.display='none';this.nextElementSibling.style.display='block';" />
            <div style="display:none" class="w-full h-full">${fallbackSvg}</div>
          </div>
        </div>`;
      }
      return `<div class="dm-avatar-wrap ${config.avatar ? 'block' : 'hidden'} pt-0.5 shrink-0">
        <div class="dm-avatar w-7 h-7 overflow-hidden bg-slate-900">${fallbackSvg}</div>
      </div>`;
    }

    /**
     * Bilibili Official Fans Medal Tier Colors
     * 1-5 绿 | 6-10 青 | 11-15 蓝 | 16-20 紫 | 21-25 粉红 | 26-30 金 | 31+ 辉光赤金 | 未点亮 灰态
     */
    function renderMedalHTML(medal) {
      if (!medal || !medal.name) return '';
      const lv = Number(medal.level || 1);
      const isLit = medal.lighted !== false;
      let bg, lvBg, lvColor = '#ffffff', extraClass = '';

      if (!isLit) {
        bg = 'linear-gradient(90deg, #475569, #64748b)';
        lvBg = '#1e293b';
        lvColor = '#cbd5e1';
      } else if (lv >= 31) {
        bg = 'linear-gradient(90deg, #dc2626, #f59e0b, #fde047)';
        lvBg = '#450a0a';
        lvColor = '#fef08a';
        extraClass = 'medal-radiant';
      } else if (lv >= 26) {
        bg = 'linear-gradient(90deg, #d97706, #facc15)';
        lvBg = '#451a03';
        lvColor = '#fef08a';
      } else if (lv >= 21) {
        bg = 'linear-gradient(90deg, #db2777, #fb7185)';
        lvBg = '#500724';
      } else if (lv >= 16) {
        bg = 'linear-gradient(90deg, #7c3aed, #a855f7)';
        lvBg = '#2e1065';
      } else if (lv >= 11) {
        bg = 'linear-gradient(90deg, #2563eb, #3b82f6)';
        lvBg = '#172554';
      } else if (lv >= 6) {
        bg = 'linear-gradient(90deg, #0891b2, #22d3ee)';
        lvBg = '#083344';
      } else {
        bg = 'linear-gradient(90deg, #059669, #34d399)';
        lvBg = '#022c22';
      }

      return `<span class="dm-medal-wrap ${config.medal ? 'inline-flex' : 'hidden'} dm-medal ${extraClass} items-center text-[10px] font-bold overflow-hidden shrink-0 ${!isLit ? 'opacity-65' : ''}" style="background:${bg};">
        <span class="px-1.5 py-0.5 text-white leading-none">${escapeHtml(medal.name)}</span>
        <span class="px-1 py-0.5 leading-none font-mono" style="background:${lvBg};color:${lvColor};">${lv}</span>
      </span>`;
    }

    /**
     * Identity Role Styling & SVG Badges
     */
    function getIdentityVisual(evt) {
      const themeDefaultAccent = config.theme === 'fantasy' ? '#E2B75B' : (config.theme === 'pixel' ? '#38BDF8' : '#00F0FF');

      if (evt.isAnchor) {
        return {
          accent: '#FF2A85',
          glow: 'rgba(255, 42, 133, 0.35)',
          isVip: true,
          nameCls: 'text-rose-300 font-black',
          badge: `<span class="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-black bg-gradient-to-r from-rose-600 to-pink-500 text-white shadow">${ui('主播', '配信者')}</span>`
        };
      }
      if (evt.guardLevel === 1) {
        return {
          accent: '#EF4444',
          glow: 'rgba(239, 68, 68, 0.42)',
          isVip: true,
          nameCls: 'text-amber-300 font-black',
          badge: `<span class="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-black bg-gradient-to-r from-red-600 via-orange-500 to-amber-400 text-white shadow">${ui('总督', '総督')}</span>`
        };
      }
      if (evt.guardLevel === 2) {
        return {
          accent: '#A855F7',
          glow: 'rgba(168, 85, 247, 0.38)',
          isVip: true,
          nameCls: 'text-purple-300 font-black',
          badge: `<span class="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-black bg-gradient-to-r from-purple-600 to-fuchsia-500 text-white shadow">提督</span>`
        };
      }
      if (evt.guardLevel === 3) {
        return {
          accent: '#38BDF8',
          glow: 'rgba(56, 189, 248, 0.35)',
          isVip: true,
          nameCls: 'text-sky-300 font-bold',
          badge: `<span class="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded text-[10px] font-black bg-gradient-to-r from-sky-600 to-cyan-500 text-white shadow">${ui('舰长', '艦長')}</span>`
        };
      }
      if (evt.isAdmin) {
        return {
          accent: '#10B981',
          glow: 'rgba(16, 185, 129, 0.3)',
          isVip: false,
          nameCls: 'text-emerald-300 font-bold',
          badge: `<span class="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-black bg-emerald-500/25 border border-emerald-400/70 text-emerald-300">${ui('房管', 'モデレーター')}</span>`
        };
      }
      return {
        accent: themeDefaultAccent,
        glow: 'rgba(0, 240, 255, 0.16)',
        isVip: false,
        nameCls: 'text-slate-200 font-bold',
        badge: ''
      };
    }
    /**
     * Bilibili Official 6-Tier Super Chat Color System
     */
    function getSCTierStyle(price) {
      if (price >= 2000) return { tier: 'MYTHIC SC',   border: '#BE123C', headerBg: '#9F1239', bodyBg: 'rgba(76, 5, 25, 0.94)',   bar: '#FB7185', pillBg: '#881337' };
      if (price >= 1000) return { tier: 'LEGEND SC',   border: '#EF4444', headerBg: '#DC2626', bodyBg: 'rgba(69, 10, 10, 0.94)',  bar: '#F87171', pillBg: '#B91C1C' };
      if (price >= 500)  return { tier: 'EPIC SC',     border: '#F97316', headerBg: '#EA580C', bodyBg: 'rgba(67, 20, 7, 0.94)',   bar: '#FB923C', pillBg: '#C2410C' };
      if (price >= 100)  return { tier: 'GOLD SC',     border: '#EAB308', headerBg: '#CA8A04', bodyBg: 'rgba(66, 32, 6, 0.94)',   bar: '#FACC15', pillBg: '#A16207' };
      if (price >= 50)   return { tier: 'CYAN SC',     border: '#06B6D4', headerBg: '#0891B2', bodyBg: 'rgba(8, 51, 68, 0.94)',   bar: '#22D3EE', pillBg: '#0E7490' };
      return                    { tier: 'SUPER CHAT',  border: '#3B82F6', headerBg: '#2563EB', bodyBg: 'rgba(23, 37, 84, 0.94)',  bar: '#60A5FA', pillBg: '#1D4ED8' };
    }
    function recordDpmEvent(stamp) {
      const now = Date.now() + hostClockOffset;
      if (!Number.isFinite(stamp) || stamp <= now - 60000 || stamp > now + 5000) return;
      runtimeState.dpmTimestamps.push(stamp);
      refreshDpmDisplay();
    }

    function refreshDpmDisplay() {
      const cutoff = Date.now() + hostClockOffset - 60000;
      runtimeState.dpmTimestamps = runtimeState.dpmTimestamps.filter(stamp => stamp >= cutoff);
      const dpm = runtimeState.dpmTimestamps.length;
      DOM.dpm.textContent = dpm;
      const pct = Math.min(100, Math.max(0, Math.round((dpm / 80) * 100)));
      DOM.dpmBar.style.width = pct + '%';
    }
    function renderDanmu(evt) {
      const idv = getIdentityVisual(evt);
      const card = document.createElement('div');
      card.className = `dm-card ${idv.isVip ? 'is-vip' : ''} px-3 py-2 flex items-start gap-2.5 shrink-0`;
      card.style.setProperty('--card-accent', idv.accent);
      card.style.setProperty('--card-glow', idv.glow);

      card.innerHTML = `
        ${renderAvatarHTML(evt.uname, evt.avatar)}
        <div class="flex-1 min-w-0">
          <div class="flex flex-wrap items-center gap-1.5 mb-0.5 leading-tight">
            ${idv.badge}
            ${renderMedalHTML(evt.medal)}
            <span class="dm-user-name ${idv.nameCls} truncate max-w-[190px] hud-legible">${escapeHtml(evt.uname)}</span>
          </div>
          <div class="dm-msg-body text-white/95 hud-legible">
            
          </div>
        </div>
      `;
      decorateMessage(card.querySelector(".dm-msg-body"), evt.model);
      return card;
    }
    function renderGift(evt) {
      const data = evt.model.data || {};
      const isHigh = evt.model.paidGift && evt.totalPrice >= 50;
      const card = document.createElement('div');
      card.className = `dm-card dm-gift-card ${isHigh ? 'is-high-value is-vip' : ''} px-3 py-2 flex items-center justify-between gap-2 shrink-0`;
      card.style.setProperty('--card-accent', isHigh ? '#FFB800' : '#FF2A85');
      card.style.setProperty('--card-glow', isHigh ? 'rgba(255, 184, 0, 0.4)' : 'rgba(255, 42, 133, 0.3)');
      if (isHigh) {
        card.style.background = 'linear-gradient(110deg, rgba(66, 32, 6, 0.92), rgba(120, 53, 15, 0.82), rgba(15, 23, 42, 0.92))';
      }

      const giftSvg = isHigh
        ? `<svg class="w-4 h-4 text-amber-300" fill="currentColor" viewBox="0 0 24 24"><path d="M12 2l2.4 7.2H22l-6 4.4 2.3 7.2L12 16.4l-6.3 4.4 2.3-7.2-6-4.4h7.6z"/></svg>`
        : `<svg class="w-4 h-4 text-pink-400" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 8v13m0-13V6a2 2 0 112 2h-2zm0 0V5.5A2.5 2.5 0 109.5 8H12zm-7 4h14M5 12a2 2 0 110-4h14a2 2 0 110 4M5 12v7a2 2 0 002 2h10a2 2 0 002-2v-7"/></svg>`;

      card.innerHTML = `
        <div class="flex items-center gap-2.5 min-w-0">
          <div class="w-7 h-7 rounded flex items-center justify-center shrink-0 ${isHigh ? 'bg-amber-400/20 border border-amber-400/60' : 'bg-pink-500/20 border border-pink-400/50'}">
            ${giftSvg}
          </div>
          <div class="min-w-0 leading-tight">
            <div class="dm-user-name font-black ${isHigh ? 'text-amber-300' : 'text-pink-300'} truncate hud-legible">${escapeHtml(evt.uname)}</div>
            <div class="text-[11.5px] text-slate-200 truncate hud-legible">
              ${ui('投喂', 'ギフト：')} <span class="font-black text-white">${escapeHtml(evt.giftName)}</span>
              ${evt.totalPrice > 0 ? `<span class="text-[10px] text-amber-300/90 ml-1 font-mono">${ui('道具价值 ¥', 'アイテム価値 CN¥')}${money.format(evt.totalPrice)}</span>` : ''}
            </div>
          </div>
        </div>
        <div class="gift-combo-val text-base font-black italic ${isHigh ? 'text-amber-300' : 'text-cyan-300'} shrink-0 hud-legible" style="font-family: var(--dm-font-hud);">
          <span class="gift-quantity">${evt.count == null ? '' : '×' + escapeHtml(evt.count)}</span>
        </div>
      `;
      if (evt.model.giftIcon) addGiftIcon(card, evt.model.giftIcon);
      const summary = [];
      if (evt.model.blindGift) summary.push(ui('盲盒道具', 'ブラインドギフト'));
      if (data.totalFreeCoin != null && String(data.totalFreeCoin) !== '0') summary.push(ui('免费瓜子 ', '無料コイン ') + String(data.totalFreeCoin));
      if (data.comboCount != null || data.comboId) {
        const combo = document.createElement('span');
        combo.className = 'gift-combo-count';
        combo.textContent = data.comboCount == null ? ui('连击', 'コンボ') : ui('连击 ×', 'コンボ ×') + String(data.comboCount);
        card.querySelector('.gift-combo-val').append(combo);
      }
      if (summary.length) {
        const detail = document.createElement('div');
        detail.className = 'text-[10px] text-slate-300';
        detail.textContent = summary.join(' · ');
        card.querySelector('.leading-tight')?.append(detail);
      }
      return card;
    }
    function renderGuard(evt) {

      const map = {
        1: {
          title: ui('总督降临 // EMPEROR GOVERNOR', '総督登場 // EMPEROR GOVERNOR'),
          label: ui('总督', '総督'),
          bg: 'linear-gradient(105deg, rgba(153, 27, 27, 0.96), rgba(217, 119, 6, 0.92), rgba(69, 10, 10, 0.96))',
          border: '#F59E0B',
          tagCls: 'text-amber-200',
          icon: `<svg class="w-6 h-6 text-amber-300" fill="currentColor" viewBox="0 0 24 24"><path d="M5 16L3 5l5.5 5L12 4l3.5 6L21 5l-2 11H5zm14 3c0 .6-.4 1-1 1H6c-.6 0-1-.4-1-1v-1h14v1z"/></svg>`
        },
        2: {
          title: ui('提督登舰 // IMPERIAL ADMIRAL', '提督着任 // IMPERIAL ADMIRAL'),
          label: '提督',
          bg: 'linear-gradient(105deg, rgba(88, 28, 135, 0.95), rgba(162, 28, 175, 0.88), rgba(30, 27, 75, 0.95))',
          border: '#C084FC',
          tagCls: 'text-purple-200',
          icon: `<svg class="w-6 h-6 text-purple-200" fill="currentColor" viewBox="0 0 24 24"><path d="M12 2L4 5v6.09c0 5.05 3.41 9.76 8 10.91 4.59-1.15 8-5.86 8-10.91V5l-8-3zm0 15l-3.5-3.5 1.41-1.41L12 14.17l4.59-4.59L18 11l-6 6z"/></svg>`
        },
        3: {
          title: ui('舰长登舰 // FLEET CAPTAIN', '艦長着任 // FLEET CAPTAIN'),
          label: ui('舰长', '艦長'),
          bg: 'linear-gradient(105deg, rgba(12, 74, 110, 0.95), rgba(2, 132, 199, 0.88), rgba(15, 23, 42, 0.95))',
          border: '#38BDF8',
          tagCls: 'text-sky-200',
          icon: `<svg class="w-6 h-6 text-sky-200" fill="currentColor" viewBox="0 0 24 24"><path d="M12 1L3 5v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V5l-9-4zm0 10.99h7c-.53 4.12-3.28 7.79-7 8.94V12H5V6.3l7-3.11v8.8z"/></svg>`
        }
      };
      const g = map[evt.guardLevel] || {
        title: '大航海', label: '大航海', tagCls: 'text-slate-200', border: '#9bc2d5',
        bg: 'linear-gradient(105deg, #243849, #3a5464, #1d2d3d)',
        icon: '<svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path d="M12 3 4 7v5c0 4 3 7 8 9 5-2 8-5 8-9V7z"/></svg>'
      };

      const card = document.createElement('div');
      card.className = 'dm-card dm-guard-card is-vip px-3.5 py-2.5 shrink-0';
      card.dataset.guardLevel = String(evt.guardLevel ?? '');
      card.style.background = g.bg;
      card.style.borderColor = g.border;
      card.style.setProperty('--card-accent', g.border);
      card.style.setProperty('--card-glow', g.border);

      card.innerHTML = `
        <div class="flex items-center justify-between text-[9.5px] font-black tracking-widest ${g.tagCls} mb-1" style="font-family:var(--dm-font-hud);">
          <span>★ NEW CHALLENGER</span>
          <span>${g.title}</span>
        </div>
        <div class="flex items-center gap-3">
          <div class="w-9 h-9 rounded-lg bg-black/30 border border-white/25 flex items-center justify-center shrink-0">
            ${g.icon}
          </div>
          <div class="min-w-0 flex-1">
            <div class="text-sm font-black text-white truncate hud-legible">${escapeHtml(evt.uname)}</div>
            <div class="text-xs text-white/90 hud-legible">
              ${ui('开通了', '加入：')} <span class="font-black text-amber-300">${g.label}</span>${evt.count != null ? ' ×' + escapeHtml(evt.count) : ''}${escapeHtml(evt.model.guardUnit || '')}${evt.totalPrice != null ? ui(' · ¥', ' · CN¥') + money.format(evt.totalPrice) : ''}
            </div>
          </div>
        </div>
      `;
      const glint = document.createElement('i');
      glint.className = 'gemini-guard-glint';
      glint.setAttribute('aria-hidden', 'true');
      card.append(glint);
      return card;
    }
    function setTheme(theme) {
      if (!['cyber', 'fantasy', 'pixel'].includes(theme)) return;
      config.theme = theme;
      DOM.hud.classList.remove('theme-cyber', 'theme-fantasy', 'theme-pixel');
      DOM.hud.classList.add('theme-' + theme);

      // Update workbench theme cards
      document.querySelectorAll('.theme-card').forEach(card => {
        const active = card.dataset.themeCard === theme;
        card.classList.toggle('border-2', active);
        card.classList.toggle('border-cyan-400', active);
        card.classList.toggle('bg-cyan-950/40', active);
        card.classList.toggle('border', !active);
        card.classList.toggle('border-slate-700', !active);
        card.classList.toggle('bg-slate-800/50', !active);
      });
      saveAppearance();
    }

    function setConfig(patch = {}) {
      if (patch.theme) setTheme(patch.theme);

      if (patch.width !== undefined) {
        config.width = Math.max(260, Math.min(900, Number(patch.width)));
        document.documentElement.style.setProperty('--dm-width', config.width + 'px');
        const lbl = document.getElementById('lbl-width');
        const inp = document.getElementById('inp-width');
        if (lbl) lbl.textContent = config.width + 'px';
        if (inp) inp.value = config.width;
      }

      if (patch.opacity !== undefined) {
        let op = Number(patch.opacity);
        if (op > 1) op = op / 100; // Support both 0.85 and 85
        config.opacity = Math.max(0.1, Math.min(1, op));
        document.documentElement.style.setProperty('--dm-opacity', config.opacity.toFixed(2));
        const pct = Math.round(config.opacity * 100);
        const lbl = document.getElementById('lbl-opacity');
        const inp = document.getElementById('inp-opacity');
        if (lbl) lbl.textContent = pct + '%';
        if (inp) inp.value = pct;
      }

      if (patch.scale !== undefined) {
        config.scale = Math.max(0.7, Math.min(1.6, Number(patch.scale)));
        document.documentElement.style.setProperty('--dm-scale', config.scale.toFixed(2));
        const lbl = document.getElementById('lbl-scale');
        const inp = document.getElementById('inp-scale');
        if (lbl) lbl.textContent = config.scale.toFixed(2) + 'x';
        if (inp) inp.value = Math.round(config.scale * 100);
      }

      if (patch.max !== undefined) {
        config.max = Math.max(10, Math.min(150, Number(patch.max)));
        const lbl = document.getElementById('lbl-max');
        const inp = document.getElementById('inp-max');
        if (lbl) lbl.textContent = config.max + ui(' 条', ' 件');
        if (inp) inp.value = config.max;
      }

      if (patch.header !== undefined) {
        config.header = Boolean(patch.header);
        DOM.topbar.classList.toggle('hidden', !config.header);
        const chk = document.getElementById('chk-header');
        if (chk) chk.checked = config.header;
      }

      if (patch.enter !== undefined) {
        config.enter = Boolean(patch.enter);
        DOM.enterBar.classList.toggle('hidden', !config.enter);
        const chk = document.getElementById('chk-enter');
        if (chk) chk.checked = config.enter;
      }

      if (patch.avatar !== undefined) {
        config.avatar = Boolean(patch.avatar);
        document.querySelectorAll('.dm-avatar-wrap').forEach(el => {
          el.classList.toggle('hidden', !config.avatar);
          el.classList.toggle('block', config.avatar);
        });
        const chk = document.getElementById('chk-avatar');
        if (chk) chk.checked = config.avatar;
      }

      if (patch.medal !== undefined) {
        config.medal = Boolean(patch.medal);
        document.querySelectorAll('.dm-medal-wrap').forEach(el => {
          el.classList.toggle('hidden', !config.medal);
          el.classList.toggle('inline-flex', config.medal);
        });
        const chk = document.getElementById('chk-medal');
        if (chk) chk.checked = config.medal;
      }

      if (patch.sound !== undefined) {
        config.sound = Boolean(patch.sound);
        if (!config.sound) SFXEngine.stop();
        else if (window.dmjSurface !== 'obs') SFXEngine.enable();
        const chk = document.getElementById('chk-sound');
        if (chk) chk.checked = config.sound;
        
      }

      if (patch.align && ['left', 'right', 'full'].includes(patch.align)) {
        config.align = patch.align;
        DOM.hud.classList.toggle('align-full', config.align === 'full');
        DOM.widgetMount.classList.remove('justify-start', 'justify-end', 'justify-center');
        DOM.widgetMount.classList.add(config.align === 'right' ? 'justify-end' : 'justify-start');

        document.querySelectorAll('.align-btn').forEach(btn => {
          const active = btn.dataset.align === config.align;
          btn.className = active
            ? 'align-btn py-1.5 rounded-lg bg-cyan-500/20 border border-cyan-400 text-cyan-300 font-bold cursor-pointer'
            : 'align-btn py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-slate-300 cursor-pointer';
        });
      }

      saveAppearance();
    }
    window.BiliDanmaku = {setConfig, setTheme};
    function showToast(message, isError = false) {
      const root = document.getElementById('toast-root');
      const el = document.createElement('div');
      el.className = `px-4 py-2 rounded-lg text-xs font-bold shadow-2xl border backdrop-blur-md transition-all duration-300 ${
        isError
          ? 'bg-rose-950/90 border-rose-500 text-rose-200'
          : 'bg-slate-900/90 border-cyan-400/70 text-cyan-200'
      }`;
      el.textContent = message;
      root.appendChild(el);
      setTimeout(() => {
        el.style.opacity = '0';
        el.style.transform = 'translateY(-8px)';
        setTimeout(() => el.remove(), 300);
      }, 2400);
    }

    function switchTab(tabName) {
      document.querySelectorAll('.wb-panel').forEach(p => p.classList.add('hidden'));
      document.getElementById('tab-' + tabName).classList.remove('hidden');

      document.querySelectorAll('.wb-tab').forEach(btn => {
        const active = btn.dataset.tab === tabName;
        btn.classList.toggle('text-cyan-400', active);
        btn.classList.toggle('border-cyan-400', active);
        btn.classList.toggle('bg-slate-900/80', active);
        btn.classList.toggle('text-slate-400', !active);
        btn.classList.toggle('border-transparent', !active);
      });
    }

    function toggleSidebar(show) {
      document.getElementById('workbench-sidebar').classList.toggle('hidden', !show);
      document.getElementById('sidebar-open-btn').classList.toggle('hidden', show);
    }

    function setPureMode(enable, interactive = false) {
      config.pure = enable;
      document.documentElement.classList.toggle('pure-mode', enable);
      document.documentElement.classList.toggle('interactive-pure', enable && interactive);
      window.MilkyEffects?.reconcile();
      if (enable && interactive) {
        showToast(ui('已进入纯净模式，鼠标移至右上角可返回工作台', 'クリーンモードに切り替えました。画面右上から操作パネルに戻れます。'));
      }
    }

    function setStageBg(mode) {
      const stage = document.getElementById('preview-stage');
      const canvas = document.getElementById('game-sim-canvas');
      stage.classList.remove('stage-bg-checker', 'stage-bg-black', 'stage-bg-chroma', 'bg-slate-950');
      canvas.style.display = mode === 'game' ? 'block' : 'none';

      if (mode === 'game') stage.classList.add('bg-slate-950');
      if (mode === 'checker') stage.classList.add('stage-bg-checker');
      if (mode === 'black') stage.classList.add('stage-bg-black');
      if (mode === 'chroma') stage.classList.add('stage-bg-chroma');
      window.MilkyEffects?.reconcile();

      document.querySelectorAll('.stage-bg-btn').forEach(btn => {
        const active = btn.dataset.bg === mode;
        btn.classList.toggle('bg-cyan-500', active);
        btn.classList.toggle('text-slate-950', active);
        btn.classList.toggle('font-bold', active);
        btn.classList.toggle('text-slate-300', !active);
        if (!btn.closest('#stage-toolbar')) {
          btn.classList.toggle('bg-slate-800', !active);
        }
      });
    }
    function initGameSimCanvas(streamScene) {
      const canvas = document.getElementById('game-sim-canvas');
      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      let w = 0, h = 0;

      const sparks = Array.from({ length: 55 }, () => ({
        x: Math.random(),
        y: Math.random(),
        vx: (Math.random() - 0.5) * 0.0018,
        vy: -Math.random() * 0.0015 - 0.0004,
        size: Math.random() * 2.2 + 0.8,
        hue: Math.random() > 0.5 ? 190 : 335
      }));

      const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
      const frameInterval = 1000 / 30;
      let frame = null;
      let lastPaint = null;
      let t = 0;

      function schedulePaint() {
        if (frame === null) frame = requestAnimationFrame(renderLoop);
      }

      function resize() {
        w = canvas.clientWidth;
        h = canvas.clientHeight;
        if (!w || !h) return;
        if (canvas.width !== w) canvas.width = w;
        if (canvas.height !== h) canvas.height = h;
        lastPaint = null;
        schedulePaint();
      }

      function renderLoop(now) {
        frame = null;
        if (!w || !h || (!streamScene && document.hidden)) return;
        const elapsed = lastPaint === null ? 0 : now - lastPaint;
        if (lastPaint === null || motion.matches || elapsed >= frameInterval - 1) {
          // Keep the original movement speed on displays with different refresh rates.
          const step = motion.matches ? 0 : Math.min(elapsed, 100) * 0.06;
          lastPaint = now;
          t += 0.014 * step;
          // The idle grid stays cool; warm highlights are reserved for live events.
          const brightnessWave = (Math.sin(t * 0.45) + 1) * 0.28;
          const rBg = Math.round(12 + brightnessWave * 36);
          const gBg = Math.round(22 + brightnessWave * 54);
          const bBg = Math.round(44 + brightnessWave * 78);

          const grad = ctx.createRadialGradient(
            w * (0.45 + Math.sin(t * 0.3) * 0.15),
            h * 0.42,
            25,
            w * 0.5,
            h * 0.5,
            Math.max(w, h) * 0.78
          );
          grad.addColorStop(0, `rgb(${rBg + 28}, ${gBg + 38}, ${bBg + 48})`);
          grad.addColorStop(0.55, `rgb(${rBg}, ${gBg}, ${bBg})`);
          grad.addColorStop(1, '#040710');
          ctx.fillStyle = grad;
          ctx.fillRect(0, 0, w, h);

          // Perspective cyber arena floor
          const horizon = h * 0.54;
          ctx.strokeStyle = `rgba(0, 240, 255, ${0.08 + brightnessWave * 0.06})`;
          ctx.lineWidth = 1;
          for (let i = -9; i <= 9; i++) {
            ctx.beginPath();
            ctx.moveTo(w * 0.5 + i * 32, horizon);
            ctx.lineTo(w * 0.5 + i * 210, h);
            ctx.stroke();
          }
          for (let j = 0; j < 9; j++) {
            const p = (j + (t * 0.8 % 1)) / 9;
            const y = horizon + p * p * (h - horizon);
            ctx.beginPath();
            ctx.moveTo(0, y);
            ctx.lineTo(w, y);
            ctx.stroke();
          }

          // Floating neon embers
          sparks.forEach(s => {
            s.x = (s.x + s.vx * step + 1) % 1;
            s.y = (s.y + s.vy * step + 1) % 1;
            ctx.fillStyle = `hsla(${s.hue}, 95%, 65%, 0.55)`;
            ctx.beginPath();
            ctx.arc(s.x * w, s.y * h, s.size, 0, Math.PI * 2);
            ctx.fill();
          });

          // Moving FPS Reticle / Crosshair
          const cx = w * 0.56 + Math.sin(t * 0.85) * Math.min(110, w * 0.14);
          const cy = h * 0.44 + Math.cos(t * 0.65) * Math.min(48, h * 0.14);
          ctx.strokeStyle = 'rgba(0, 240, 255, 0.45)';
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.arc(cx, cy, 20, 0, Math.PI * 2);
          ctx.moveTo(cx - 32, cy); ctx.lineTo(cx - 10, cy);
          ctx.moveTo(cx + 10, cy); ctx.lineTo(cx + 32, cy);
          ctx.moveTo(cx, cy - 32); ctx.lineTo(cx, cy - 10);
          ctx.moveTo(cx, cy + 10); ctx.lineTo(cx, cy + 32);
          ctx.stroke();

          ctx.fillStyle = 'rgba(255, 42, 133, 0.8)';
          ctx.beginPath();
          ctx.arc(cx, cy, 2.2, 0, Math.PI * 2);
          ctx.fill();
        }
        if (!motion.matches) schedulePaint();
      }

      motion.addEventListener('change', schedulePaint);
      // A cloaked capture window must keep painting for OBS.
      if (!streamScene) document.addEventListener('visibilitychange', resize);
      new ResizeObserver(resize).observe(canvas);
      resize();
    }

// Native host supplies one ordered view of both live frames and recovered chat.
const cards = new Map();
const pinned = new Map();
let sections;
let applyingSettings = false;
let tickerKey = null;
let likeBurst = null;
let lastTickerMotion = -Infinity;
let hostClockOffset = 0;
const money = new Intl.NumberFormat(ui('zh-CN', 'ja-JP'), { maximumFractionDigits: 3 });
const labels = {
  'chat': ui('弹幕', 'コメント'), 'chat-mirror': ui('跨房弹幕', '他ルームのコメント'), 'gift': ui('礼物', 'ギフト'), 'guard': '大航海',
  'sc': ui('醒目留言', 'スーパーチャット'), 'sc-delete': ui('撤回醒目留言', 'SC の取り消し'), 'like': ui('点赞', 'いいね'), 'room-enter': ui('进房', '入室'),
  'live-start': ui('开播', '配信開始'), 'live-end': ui('下播', '配信終了'), 'interaction-end': ui('互动结束', '交流終了'), 'platform-event': ui('平台事件', 'プラットフォームイベント')
};

function saveAppearance() {
  if (applyingSettings) return;
  const saved = {};
  for (const key of Object.keys(DEFAULT_CONFIG)) {
    if (key !== 'pure') saved[key] = config[key];
  }
  window.MilkyPreferences?.set(saved);
}
function loadAppearance(saved) {
  if (!saved || typeof saved !== 'object') return;
  applyingSettings = true;
  try {
    const patch = {};
    if (['cyber', 'fantasy', 'pixel'].includes(saved.theme)) patch.theme = saved.theme;
    if (['left', 'right', 'full'].includes(saved.align)) patch.align = saved.align;
    for (const key of ['width', 'scale', 'opacity', 'max']) {
      if (Number.isFinite(saved[key])) patch[key] = saved[key];
    }
    for (const key of ['header', 'enter', 'avatar', 'medal', 'sound']) {
      if (typeof saved[key] === 'boolean') patch[key] = saved[key];
    }
    setConfig(patch);
  } finally { applyingSettings = false; }
}

function imageURL(raw) {
  if (typeof raw !== 'string' || !raw) return '';
  try {
    const url = new URL(raw.startsWith('//') ? 'https:' + raw : raw);
    return /^(http|https):$/.test(url.protocol) && !url.username && !url.password ? url.href : '';
  } catch (_) { return ''; }
}
function addTextWithEmotes(parent, value) {
  const text = String(value || '');
  for (const part of text.split(/(\[[^\]\r\n]{1,20}\])/g)) {
    const emote = Object.hasOwn(BUILTIN_EMOTES, part) && BUILTIN_EMOTES[part];
    if (!emote) { parent.append(document.createTextNode(part)); continue; }
    const badge = document.createElement('span');
    badge.className = 'dm-emote-pill ' + emote.cls;
    badge.textContent = (emote.icon || '') + emote.text;
    parent.append(badge);
  }
}
function decorateMessage(body, m) {
  const url = imageURL(m.emojiImgUrl);
  if (url) {
    const img = document.createElement('img');
    img.className = 'dm-host-emote';
    img.alt = m.text || ui('表情', 'スタンプ');
    img.onerror = () => img.replaceWith(document.createTextNode(img.alt));
    img.src = url;
    body.append(img);
  } else {
    addTextWithEmotes(body, m.text);
  }
  const candidate = m.displayTranslation;
  if (typeof candidate === 'string' && candidate && candidate !== m.text) {
    const el = document.createElement('div');
    el.className = 'dm-host-translation';
    el.textContent = candidate;
    body.append(el);
  }
}
function addGiftIcon(card, source) {
  const url = imageURL(source);
  const glyph = card.querySelector('svg');
  if (!url || !glyph) return;
  const img = document.createElement('img');
  img.alt = ''; img.className = 'dm-host-gift-icon';
  img.onload = () => glyph.replaceWith(img);
  img.src = url;
}
function numerical(v) {
  if (typeof v !== 'number' && !(typeof v === 'string' && /^[0-9]+(?:\.[0-9]+)?$/.test(v))) return null;
  const n = Number(v);
  return Number.isFinite(n) && n >= 0 ? n : null;
}

function renderSuperChat(m) {
  const style = getSCTierStyle(m.amount);
  const card = document.createElement('article');
  card.className = 'dm-card dm-sc-card is-vip shrink-0';
  card.style.background = style.bodyBg;
  card.style.borderColor = style.border;
  card.style.setProperty('--card-accent', style.border);
  card.style.setProperty('--card-glow', style.border);
  card.innerHTML = '<div class="dm-sc-head flex items-center justify-between gap-2 px-3 py-1.5 text-white"><span class="text-[10px] font-black tracking-widest"></span><strong class="dm-user-name flex-1 truncate hud-legible"></strong><b></b></div><div class="dm-msg-body px-3 py-2.5 text-white hud-legible"></div>';
  const head = card.firstElementChild;
  head.style.backgroundColor = style.headerBg;
  head.children[0].textContent = style.tier;
  head.children[1].textContent = m.name || '';
  head.children[2].textContent = numerical(m.amount) == null ? '' : ui('¥', 'CN¥') + money.format(m.amount);
  decorateMessage(card.lastElementChild, m);
  if (m.displayEndsAt) {
    const time = document.createElement('time');
    time.dataset.dmjDeadline = m.displayEndsAt;
    head.append(time);
  }
  if (window.dmjSurface !== 'obs' && m.endsAt && m.startsAt && m.endsAt > m.startsAt) {
    const track = document.createElement('div');
    track.className = 'w-full h-1 bg-black/50';
    const bar = document.createElement('div');
    bar.className = 'dm-sc-progress h-full';
    bar.style.background = style.bar;
    track.append(bar); card.append(track);
  }
  return card;
}
function refreshPins() {
  DOM.scDeck.replaceChildren();
  const now = Date.now();
  for (const [key, m] of pinned) {
    if (m.displayEndsAt && m.displayEndsAt <= now) { erase(key); continue; }
    const style = getSCTierStyle(m.amount);
    const bar = cards.get(key)?.el.querySelector('.dm-sc-progress');
    if (bar) bar.style.width = Math.max(0, Math.min(100, 100 * (m.displayEndsAt - now) / (m.endsAt - m.startsAt))) + '%';
    const pill = document.createElement('span');
    pill.className = 'rounded px-2 py-1 text-[10px] text-white border shrink-0';
    pill.style.borderColor = style.border;
    pill.style.background = style.pillBg;
    const parts = [m.name, numerical(m.amount) == null ? '' : ui('¥', 'CN¥') + money.format(m.amount)];
    if (m.displayEndsAt) parts.push(Math.max(0, Math.ceil((m.displayEndsAt - now) / 1000)) + 's');
    pill.textContent = parts.filter(Boolean).join(' · ') || style.tier;
    pill.title = m.text || '';
    DOM.scDeck.append(pill);
  }
  DOM.scDeck.classList.toggle('hidden', !pinned.size);
}
function eventNotice(m) {
  const node = document.createElement('div');
  node.className = 'dm-card px-3 py-2 text-xs hud-legible';
  const title = m.platform?.data?.title;
  const type = labels[m.type] || m.type;
  const detail = m.type === 'platform-event' ? m.platform?.cmd : title;
  node.textContent = detail ? type + ' · ' + detail : type;
  return node;
}
function writeTicker(m, previous) {
  const quiet = Boolean(previous || m.quiet || m.replay || m.history);
  const now = performance.now();
  const parts = [m.name, m.type === 'like' ? ui('点赞', 'いいね') : ui('进入直播间', '入室')];
  if (m.type === 'like' && m.count != null) parts.push('×' + m.count);
  // Collapse a short live like burst without attributing the total to its last sender.
  if (m.type === 'like' && !quiet && Number.isSafeInteger(m.count) && m.count > 0) {
    if (likeBurst && now - likeBurst.start < 750 && Number.isSafeInteger(likeBurst.count + m.count)) {
      likeBurst.count += m.count;
      parts.splice(0, parts.length, ui('直播间点赞', '配信へのいいね'), '×' + likeBurst.count);
    } else {
      likeBurst = {start: now, count: m.count};
    }
  } else {
    likeBurst = null;
  }
  tickerKey = m.key;
  DOM.enterContent.textContent = parts.filter(Boolean).join(' ');
  if (quiet || document.documentElement.dataset.dmjEventMotion === 'off') {
    DOM.enterContent.classList.remove('ticker-swap');
  } else if (now - lastTickerMotion > 750) {
    lastTickerMotion = now;
    DOM.enterContent.classList.remove('ticker-swap');
    void DOM.enterContent.offsetWidth;
    DOM.enterContent.classList.add('ticker-swap');
  }
}
function setLive(value) {
  DOM.liveText.textContent = value == null ? ui('直播状态未知', '配信状態不明') : value ? 'LIVE' : ui('已下播', '配信終了');
  DOM.liveBadge.style.opacity = value == null ? '.7' : '1';
  DOM.liveDot.classList.toggle('animate-live-dot', value === true);
  DOM.liveDot.style.backgroundColor = value === true ? '#f43f5e' : '#94a3b8';
}
function erase(key) {
  cards.get(key)?.el.remove();
  cards.delete(key);
  pinned.delete(key);
  if (tickerKey === key) { DOM.enterContent.textContent = ''; tickerKey = null; }
}
function remove(m) {
  if (!m) return;
  const key = typeof m === 'string' ? m : m.key;
  erase(key);
  refreshPins();
}
function reset() {
  cards.clear(); pinned.clear(); DOM.stream.replaceChildren();
  DOM.scDeck.replaceChildren(); DOM.scDeck.classList.add('hidden');
  tickerKey = null;
  likeBurst = null;
  lastTickerMotion = -Infinity;
  DOM.enterContent.classList.remove('ticker-swap');
  DOM.enterContent.textContent = ui('等待弹幕…', 'コメント待機中…');
  runtimeState.dpmTimestamps.length = 0; refreshDpmDisplay();
  setLive(null);
  DOM.connLabel.textContent = ui('等待连接', '接続待機中');
  DOM.connDot.style.backgroundColor = '#94a3b8';
  document.getElementById('source-state').textContent = ui('等待连接', '接続待機中');
  document.getElementById('source-scene').textContent = '—';
  document.getElementById('source-event').textContent = '—';
}
function status(s) {
  const transportLabels = {no_token:ui('等待接收令牌', '受信トークン待ち'), connecting:ui('正在连接 DMJ', 'DMJ に接続中'), waiting_ready:ui('等待 DMJ 就绪', 'DMJ の準備待ち'),
    reconnecting:ui('正在重连 DMJ', 'DMJ に再接続中'), error:ui('DMJ 连接异常', 'DMJ 接続エラー'), stopped:ui('DMJ 已断开', 'DMJ 切断')};
  const local = Object.hasOwn(transportLabels, s.transport) ? transportLabels[s.transport] : '';
  const label = local || (s.online ? ui('上游在线', '上流オンライン') : ui('上游离线', '上流オフライン'));
  DOM.connLabel.textContent = label;
  DOM.connDot.style.backgroundColor = !local && s.online ? '#34d399' : '#f59e0b';
  document.getElementById('source-state').textContent = local || ui('DMJ 已连接 · ', 'DMJ 接続済み · ') + label;
  document.getElementById('source-scene').textContent = s.instanceId || '—';
  if (!local && !s.replay && Number.isFinite(s.serverTime)) hostClockOffset = s.serverTime - Date.now();
}
function writeCard(m, card) {
  const old = cards.get(m.key);
  if (old) {
    old.el.replaceWith(card);
  } else {
    DOM.stream.append(card);
  }
  card.dataset.key = m.key;
  cards.set(m.key, {m, el:card});
  while (DOM.stream.children.length > config.max) {
    const first = DOM.stream.firstElementChild;
    const key = first.dataset.key;
    first.remove(); cards.delete(key);
  }
  DOM.stream.scrollTop = DOM.stream.scrollHeight;
}

function cardFields(m) {
  const mirror = m.type === 'chat-mirror';
  const profile = mirror ? {} : (m.platform?.data || {});
  const present = !(m.history || mirror);
  return {model:m, uname:present ? (m.name || '') : '', avatar:present ? imageURL(m.avatar) : '',
    count:m.count, giftName:m.giftName || ui('礼物', 'ギフト'), totalPrice:numerical(m.amount), guardLevel:present ? m.guardLevel : null,
    isAdmin:present && [true,1].includes(profile.is_admin), isAnchor:present && [true,1].includes(profile.is_anchor),
    medal:present && m.medalName && m.medalLevel ? {name:m.medalName,level:m.medalLevel} : null};
}

function renderCard(m) {
  if (m.type === 'sc') return renderSuperChat(m);
  const event = cardFields(m);
  if (m.type === 'gift') return renderGift(event);
  if (m.type === 'guard') return renderGuard(event);
  if (m.type === 'chat' || m.type === 'chat-mirror') {
    const card = renderDanmu(event);
    if (m.history || m.type === 'chat-mirror') card.querySelector('.dm-avatar-wrap')?.remove();
    return card;
  }
  return eventNotice(m);
}

function applyCardMotion(card, m, quiet) {
  if (quiet || m.quiet || m.history || m.replay || m.comboUpdate) card.classList.add('dmj-quiet');
  if (m.comboUpdate && !m.history && !m.replay && !m.quiet) {
    const count = m.data?.comboCount != null ? '.gift-combo-count' : '.gift-quantity';
    card.querySelector(count)?.classList.add('gemini-combo-update');
  }
}

function upsert(m, previous) {
  if (!m || !m.key) return;
  if (!m.history && !m.replay && Number.isFinite(m.serverTime)) hostClockOffset = m.serverTime - Date.now();
  document.getElementById('source-event').textContent = (labels[m.type] || m.type) + (m.history ? ui(' · 历史', ' · 履歴') : '');
  if (m.type === 'sc-delete') {
    for (const id of m.data?.scIds || []) {
      for (const [key, item] of pinned) if (String(item.scId) === String(id)) erase(key);
    }
    refreshPins(); return;
  }
  if (m.type === 'like' || m.type === 'room-enter') { writeTicker(m, previous); return; }
  if (sections.isNotice(m)) return;
  if (m.type === 'sc' && m.displayEndsAt && m.displayEndsAt <= Date.now()) { remove(m); return; }
  const card = renderCard(m);
  applyCardMotion(card, m, Boolean(previous));
  if (m.type === 'sc') {
    pinned.set(m.key, m);
    while (pinned.size > config.max) pinned.delete(pinned.keys().next().value);
    refreshPins();
  }
  if ((m.type === 'chat' || m.type === 'chat-mirror') && !previous && !m.history && !m.replay && !m.quiet) recordDpmEvent(m.serverTime);
  if (m.type === 'live-start' || m.type === 'live-end') setLive(m.type === 'live-start');
  sections.decorate(m, card);
  writeCard(m, card);
}

function playTacticalEffect(effect, layer) {
  const art = document.createElement('div');
  art.className = 'gemini-reaction';
  art.dataset.skin = config.theme;
  art.dataset.align = config.align;
  art.style.setProperty('--gemini-effect-time', effect.durationMs + 'ms');
  const append = name => {
    const piece = document.createElement('i');
    piece.className = 'gemini-' + name;
    art.append(piece);
  };
  if (effect.kind === 'guard') {
    art.dataset.rank = String(effect.message.guardLevel ?? '');
    for (const corner of ['nw', 'ne', 'sw', 'se']) append('corner ' + corner);
    append('crest');
  } else {
    append(effect.kind === 'sc' ? 'grid-ray' : 'gift-ray');
    append('edge-mark');
  }
  layer.append(art);
}

function boot() {
  loadAppearance(window.MilkyPreferences?.get());
  document.getElementById('lbl-max').textContent = config.max + ui(' 条', ' 件');
  const obs = window.dmjSurface === 'obs';
  const streamScene = obs && window.dmjStreamScene === true;
  setPureMode(obs);
  if (!obs && window.innerWidth < 760) toggleSidebar(false);
  if (!obs || streamScene) initGameSimCanvas(streamScene);
  reset();
  sections = window.MilkyMessageSections.mount(DOM.stream, (m, quiet) => {
    const card = renderCard(m);
    applyCardMotion(card, m, quiet);
    return card;
  });
  window.MilkyDMJ.subscribe({reset, status, upsert, remove});
  window.MilkyEffects.mount({
    surface: DOM.widgetMount,
    cardOnly: () => !obs && (config.pure || document.getElementById('game-sim-canvas').style.display === 'none'),
    play: playTacticalEffect,
    sound: message => { if (!obs) SFXEngine.play(message); },
    stopSound: SFXEngine.stop
  });
  setInterval(() => { refreshDpmDisplay(); refreshPins(); }, 1000);
  window.addEventListener('dmj-preferences', event => loadAppearance(event.detail));
}
boot();

