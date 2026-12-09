/* The host selects one UI language per page. Chat and subtitles are separate DMJ fields. */
(() => {
  'use strict';
  const language = window.dmjLanguage === 'ja' ? 'ja' : 'zh';
  const t = (chinese, japanese) => language === 'ja' ? japanese : chinese;
  Object.defineProperty(window, 'MilkyLocale', {value:Object.freeze({language, t})});

  const attributes = ['title', 'placeholder', 'aria-label', 'alt', 'content'];
  const selector = ['[data-i18n-ja]', ...attributes.map(a => '[data-i18n-ja-' + a + ']')].join(',');
  function localize(node) {
    const label = node.getAttribute('data-i18n-ja');
    if (label !== null && node.childElementCount === 0 && node.textContent !== label) node.textContent = label;
    for (const attr of attributes) {
      const value = node.getAttribute('data-i18n-ja-' + attr);
      if (value !== null) node.setAttribute(attr, value);
    }
  }
  function initialize() {
    document.documentElement.lang = language === 'ja' ? 'ja' : 'zh-CN';
    if (language !== 'ja') return;
    document.querySelectorAll(selector).forEach(localize);
    // Only opt-in UI labels are translated. Never inspect or rewrite message text.
    const observer = new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) {
        if (node.nodeType !== Node.ELEMENT_NODE) continue;
        if (node.matches(selector)) localize(node);
        if (node.childElementCount) node.querySelectorAll(selector).forEach(localize);
      }
    });
    observer.observe(document.documentElement, {subtree:true, childList:true});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initialize, {once:true});
  else initialize();
})();
