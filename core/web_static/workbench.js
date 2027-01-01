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


// ==================== 全平台统一左栏双模式（悬浮 float / 内嵌 dock）+ 顶栏显隐开关 ====================
(function initUnifiedSidebar() {
  const UI_ICONS = {
    sbFloat: '<svg class="ui-ico sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="10" height="16" rx="2"/><path d="M17 7h4M17 12h4M17 17h4"/></svg>',
    sbDock: '<svg class="ui-ico sm" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></svg>',
    sbHide: '<svg class="ui-ico sm" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg>',
  };
  const SB_LABELS = {
    "zh-CN": { float: "悬浮", dock: "内嵌", hide: "隐藏左栏", show: "展开左栏" },
    "en-US": { float: "Float", dock: "Dock", hide: "Hide sidebar", show: "Show sidebar" },
    "ru-RU": { float: "Поверх", dock: "Встр.", hide: "Скрыть панель", show: "Показать панель" },
  };
  const getTxt = () => SB_LABELS[document.documentElement.lang] || SB_LABELS["zh-CN"];

  function boot() {
    const sidebar = document.querySelector(".workbench-sidebar, .sidebar");
    if (!sidebar || document.getElementById("ui-sidebar-edge")) return;

    const MODE_KEY = "scdfe_d_sidebar_mode";
    const HIDDEN_KEY = "scdfe_d_sidebar_hidden";
    let mode = "float";
    let dockHidden = false;
    try {
      mode = localStorage.getItem(MODE_KEY) === "dock" ? "dock" : "float";
      dockHidden = localStorage.getItem(HIDDEN_KEY) === "1";
    } catch (_) {}

    const edge = document.createElement("div");
    edge.id = "ui-sidebar-edge";
    edge.className = "ui-sidebar-edge";
    edge.setAttribute("aria-hidden", "true");
    document.body.appendChild(edge);

    const t0 = getTxt();
    const bar = document.createElement("div");
    bar.id = "ui-sidebar-bar";
    bar.className = "ui-sidebar-bar";
    bar.innerHTML =
      '<div class="ui-sidebar-mode-seg" role="group" aria-label="Sidebar Mode">' +
      `<button type="button" class="ui-sidebar-mode-btn" data-sb-mode="float" title="${t0.float}">${UI_ICONS.sbFloat}<span data-sb-label="float">${t0.float}</span></button>` +
      `<button type="button" class="ui-sidebar-mode-btn" data-sb-mode="dock" title="${t0.dock}">${UI_ICONS.sbDock}<span data-sb-label="dock">${t0.dock}</span></button>` +
      '</div>' +
      `<button type="button" id="ui-sidebar-hide" class="ui-sidebar-hide-btn" title="${t0.hide}" aria-label="${t0.hide}">${UI_ICONS.sbHide}</button>`;
    sidebar.prepend(bar);

    let toggleBtn = document.getElementById("ui-sidebar-toggle");
    const brand = document.querySelector(".workbench-brand, .topbar .brand");
    if (brand && !toggleBtn) {
      toggleBtn = document.createElement("button");
      toggleBtn.id = "ui-sidebar-toggle";
      toggleBtn.type = "button";
      toggleBtn.className = "ui-sidebar-toggle";
      toggleBtn.innerHTML =
        '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></svg>';
      brand.prepend(toggleBtn);
    }

    let hideTimer = null;
    let isPeekOpen = false;
    const cancelHide = () => { if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; } };
    const syncUi = () => {
      const txt = getTxt();
      const fl = bar.querySelector('[data-sb-label="float"]');
      const dl = bar.querySelector('[data-sb-label="dock"]');
      if (fl) fl.textContent = txt.float;
      if (dl) dl.textContent = txt.dock;
      document.documentElement.dataset.sidebarMode = mode;
      document.documentElement.dataset.sidebarHidden = mode === "dock" && dockHidden ? "1" : "0";
      bar.querySelectorAll("[data-sb-mode]").forEach((btn) => {
        const active = btn.dataset.sbMode === mode;
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-pressed", String(active));
      });
      const visible = mode === "dock" ? !dockHidden : isPeekOpen;
      if (toggleBtn) {
        toggleBtn.classList.toggle("is-active", visible);
        toggleBtn.title = visible ? txt.hide : txt.show;
        toggleBtn.setAttribute("aria-expanded", String(visible));
      }
    };
    const persist = () => {
      try { localStorage.setItem(MODE_KEY, mode); localStorage.setItem(HIDDEN_KEY, dockHidden ? "1" : "0"); } catch (_) {}
    };
    const showPeek = () => {
      if (mode !== "float") return;
      cancelHide();
      if (isPeekOpen) return;
      isPeekOpen = true;
      document.body.classList.add("is-sidebar-peek");
      sidebar.classList.add("is-peek");
      syncUi();
    };
    const hidePeekNow = () => {
      cancelHide();
      if (!isPeekOpen) return;
      isPeekOpen = false;
      document.body.classList.remove("is-sidebar-peek");
      sidebar.classList.remove("is-peek");
      syncUi();
    };
    const scheduleHide = () => {
      if (mode !== "float") return;
      cancelHide();
      hideTimer = setTimeout(() => {
        if (mode !== "float" || sidebar.matches(":hover") || edge.matches(":hover")) return;
        hidePeekNow();
      }, 160);
    };

    bar.addEventListener("click", (ev) => {
      const mBtn = ev.target?.closest?.("[data-sb-mode]");
      if (mBtn) {
        ev.stopPropagation();
        mode = mBtn.dataset.sbMode === "dock" ? "dock" : "float";
        if (mode === "dock") { hidePeekNow(); dockHidden = false; } else { dockHidden = false; showPeek(); }
        persist(); syncUi(); window.dispatchEvent(new Event("resize"));
        return;
      }
      if (ev.target?.closest?.("#ui-sidebar-hide")) {
        ev.stopPropagation();
        if (mode === "dock") { dockHidden = true; persist(); syncUi(); window.dispatchEvent(new Event("resize")); }
        else hidePeekNow();
      }
    });
    toggleBtn?.addEventListener("click", (ev) => {
      ev.stopPropagation();
      if (mode === "dock") { dockHidden = !dockHidden; persist(); syncUi(); window.dispatchEvent(new Event("resize")); }
      else if (isPeekOpen) hidePeekNow();
      else showPeek();
    });
    edge.addEventListener("mouseenter", () => { if (mode === "float") showPeek(); });
    edge.addEventListener("click", () => {
      if (mode === "dock" && dockHidden) { dockHidden = false; persist(); syncUi(); window.dispatchEvent(new Event("resize")); }
      else if (mode === "float") showPeek();
    });
    sidebar.addEventListener("mouseenter", () => { if (mode === "float") showPeek(); });
    sidebar.addEventListener("mouseleave", scheduleHide);
    document.addEventListener("mousemove", (ev) => {
      if (mode !== "float" || ev.clientY < 46) return;
      if (ev.clientX <= 14) { showPeek(); return; }
      if (isPeekOpen && ev.clientX > sidebar.getBoundingClientRect().right + 12) scheduleHide();
    }, { passive: true });
    if (typeof MutationObserver === "function") {
      new MutationObserver(syncUi).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
    }
    syncUi();
    // 首帧完成后再释放禁动画标记，杜绝切页时左栏走一遍隐藏/显示过渡流程
    requestAnimationFrame(() => requestAnimationFrame(() => {
      delete document.documentElement.dataset.sbBoot;
    }));
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, { once: true });
  else boot();
})();
