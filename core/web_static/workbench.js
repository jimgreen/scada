(function () {
  "use strict";
  function syncCrossServiceLinks() {
    const scheme = location.protocol === "https:" ? "https:" : "http:";
    const host = location.hostname || "127.0.0.1";
    const hostPart = host.includes(":") && !host.startsWith("[") ? `[${host}]` : host;
    const targets = [
      ["#jump-portal-link", "8981", "/"],
      ["#dk-jump-portal-node", "8981", "/"],
      ["#jump-manual-link", "8981", "/manual"],
    ];
    for (const [selector, fallbackPort, fallbackPath] of targets) {
      const node = document.querySelector(selector);
      if (!node) continue;
      let port = fallbackPort;
      let path = fallbackPath;
      try {
        const raw = node.getAttribute("href");
        if (raw) {
          const parsed = new URL(raw, location.origin);
          if (parsed.port) port = parsed.port;
          if (parsed.pathname) path = parsed.pathname + parsed.search + parsed.hash;
        }
      } catch (_) {}
      node.href = `${scheme}//${hostPart}:${port}${path}`;
    }
  }
  syncCrossServiceLinks();
  async function refreshHealth() {
    const status = document.querySelector("#connection");
    try {
      const response = await fetch("/api/health");
      if (!response.ok) throw new Error("health");
      const result = await response.json();
      if (result.status !== "ok") throw new Error("health");
      status.textContent = "Web 已连接";
      status.classList.add("ok");
      status.classList.remove("error", "bad");
    } catch (_) {
      status.textContent = "Web 连接失败";
      status.classList.remove("ok");
      status.classList.add("error");
    }
  }
  refreshHealth();
  setInterval(() => { if (!document.hidden) refreshHealth(); }, 15000);
})();
