/* Client hints are diagnostic claims, never authentication or server trace IDs. */
(() => {
  'use strict';
  const nativeFetch = window.fetch.bind(window);
  // Bind this page to the database it loaded. A different tab may switch the
  // server later; its token must never be adopted by an already open editor.
  const databaseReady = nativeFetch('/api/database').then(r => r.ok ? r.json() : null).catch(() => null);
  window.scadaDatabaseReady = databaseReady;
  /** 生成兼容非 HTTPS 局域网 HTTP 环境的标准 RFC4122 v4 UUID（三层兜底）。 */
  const safeRandomUUID = () => {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return crypto.randomUUID();
    }
    const bytes = new Uint8Array(16);
    if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
      crypto.getRandomValues(bytes);
    } else {
      for (let i = 0; i < 16; i += 1) bytes[i] = Math.floor(Math.random() * 256);
    }
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (value) => value.toString(16).padStart(2, '0')).join('');
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  };
  if (typeof window.safeRandomUUID !== 'function') {
    window.safeRandomUUID = safeRandomUUID;
  }
  const id = () => safeRandomUUID();
  const tab = id();
  let gesture = {label: '页面脚本', at: 0};
  const mark = (event) => {
    const target = event.submitter || event.target?.closest?.('button, [role="button"], input[type="submit"]');
    if (!target) return;
    // IDs and button labels only: never collect input values or form content.
    const label = target.id || target.getAttribute('aria-label') || target.textContent?.trim() || '表单提交';
    gesture = {label: label.replace(/\s+/g, ' ').slice(0, 100), at: performance.now()};
  };
  document.addEventListener('click', mark, true);
  document.addEventListener('submit', mark, true);
  window.fetch = (input, init) => {
    const request = input instanceof Request ? input : null;
    const url = new URL(request ? request.url : input, location.href);
    const method = String(init?.method || request?.method || 'GET').toUpperCase();
    if (url.origin !== location.origin || ['GET', 'HEAD', 'OPTIONS'].includes(method)) {
      return nativeFetch(input, init);
    }
    const headers = new Headers(init?.headers || request?.headers);
    headers.set('X-Scada-Tab', tab);
    headers.set('X-Scada-Request', id());
    const action = performance.now() - gesture.at < 10000 ? gesture.label : '页面脚本';
    // HTTP header values are bytes; encode CJK labels explicitly.
    headers.set('X-Scada-Action', encodeURIComponent(action));
    return databaseReady.then(database => {
      if (database?.token && url.pathname.startsWith('/api/')) headers.set('X-Scada-Database', database.token);
      return nativeFetch(input, {...init, headers});
    });
  };
})();
