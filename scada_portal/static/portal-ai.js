"use strict";

/**
 * 南极秦岭站 SCADA AI 运维助手工作台（DeepSeek + 受控 Agent Harness）。
 *
 * 核心能力：
 * 1. 多人独立并发隔离：为每个浏览器生成持久 X-AI-Client-Id，服务端 >=50 人同时交互互不冲突；
 * 2. 窗口大小与布局可调：居中态支持顶栏拖拽移动、8 方向拉伸缩放与双击最大化；停靠态支持左缘调宽；
 * 3. 100% 跟随主画面 14 套主题：全部复用 ui-theme.css 变量并通过 MutationObserver 同步主题态；
 * 4. 左侧历史指令栏：关键词/时间/状态筛选、悬停删除、右键菜单（查看/编辑重发/单删/批删/清空）、滑动指示器；
 * 5. 日志 / 独立结果直览页 / 分屏三态：支持中间拖拽分屏、上一份/下一份、打印/另存 PDF、导出与结果全屏；
 * 6. 指令排队与实时插队（Steer）：运行中继续发送自动入队，支持拖拽/上下移排序、插入当前、撤回编辑、删除与安全中止。
 */
(() => {
  const $ = (sel, root = document) => root.querySelector(sel);
  const tr = (text) => (window.ScadaI18n?.translateText ? window.ScadaI18n.translateText(text) : text);

  const PREF_KEY = "scada.ai.ui.v2";
  const CLIENT_ID_KEY = "scada.ai.client.id.v1";

  /** 生成兼容非 HTTPS 局域网 HTTP 环境的标准 RFC4122 v4 UUID（三层兜底）。 */
  function safeRandomUUID() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return crypto.randomUUID();
    }
    const bytes = new Uint8Array(16);
    if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
      crypto.getRandomValues(bytes);
    } else {
      for (let i = 0; i < 16; i += 1) bytes[i] = Math.floor(Math.random() * 256);
    }
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  }

  /** 兼容非 HTTPS 局域网 HTTP 与模态 dialog（Top Layer）的统一剪贴板写入。 */
  async function safeCopyText(value) {
    const text = String(value == null ? "" : value);
    if (typeof navigator !== "undefined" && navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try {
        await navigator.clipboard.writeText(text);
        return;
      } catch {
        /* 非安全上下文或剪贴板权限受限时回退至同步选区复制 */
      }
    }
    const openDialogs = document.querySelectorAll("dialog[open]");
    const host = openDialogs.length ? openDialogs[openDialogs.length - 1] : document.body;
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.top = "0";
    textarea.style.left = "-9999px";
    textarea.style.opacity = "0";
    textarea.style.pointerEvents = "none";
    host.append(textarea);
    textarea.focus({ preventScroll: true });
    textarea.select();
    let copied = false;
    const onCopy = (event) => {
      if (event.clipboardData) {
        event.clipboardData.setData("text/plain", text);
        event.preventDefault();
        copied = true;
      }
    };
    document.addEventListener("copy", onCopy);
    try {
      copied = document.execCommand("copy") || copied;
    } catch {
      /* 忽略同步复制异常 */
    }
    document.removeEventListener("copy", onCopy);
    textarea.remove();
    if (!copied) {
      throw new Error("浏览器拒绝访问剪贴板，请使用 Ctrl+C 复制");
    }
  }

  function getClientId() {
    try {
      let cid = localStorage.getItem(CLIENT_ID_KEY);
      if (cid && /^[A-Za-z0-9._-]{8,64}$/.test(cid)) return cid;
      const rand = safeRandomUUID().replace(/-/g, "").slice(0, 20);
      cid = `u_${rand}`;
      localStorage.setItem(CLIENT_ID_KEY, cid);
      return cid;
    } catch {
      return `u_${Date.now().toString(36)}`;
    }
  }
  const CLIENT_ID = getClientId();

  const loadUiPrefs = () => {
    try {
      return JSON.parse(localStorage.getItem(PREF_KEY) || "{}") || {};
    } catch {
      return {};
    }
  };
  const saveUiPrefs = (patch) => {
    try {
      const next = { ...loadUiPrefs(), ...patch };
      localStorage.setItem(PREF_KEY, JSON.stringify(next));
    } catch {
      /* ignore */
    }
  };

  function esc(str) {
    return String(str == null ? "" : str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function highlightEsc(str, keyword) {
    const raw = String(str == null ? "" : str);
    const kw = String(keyword || "").trim();
    if (!kw) return esc(raw);
    const lowRaw = raw.toLowerCase();
    const lowKw = kw.toLowerCase();
    let out = "";
    let pos = 0;
    let idx;
    while ((idx = lowRaw.indexOf(lowKw, pos)) !== -1) {
      out += esc(raw.slice(pos, idx));
      out += `<mark>${esc(raw.slice(idx, idx + kw.length))}</mark>`;
      pos = idx + kw.length;
    }
    out += esc(raw.slice(pos));
    return out;
  }

  function fmtTimeShort(ms) {
    if (!ms) return "—";
    const d = new Date(ms);
    if (Number.isNaN(d.getTime())) return "—";
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
    if (d.toDateString() === now.toDateString()) return hm;
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${hm}`;
  }

  function fmtDuration(ms) {
    if (ms == null || ms < 0) return "";
    if (ms < 1000) return `${Math.round(ms)}ms`;
    return `${(ms / 1000).toFixed(1)}s`;
  }

  /** 安全轻量 Markdown 渲染器（零外部依赖，先转义再格式化，防 XSS）。 */
  function renderMarkdown(rawText) {
    const src = String(rawText || "").replace(/\r\n/g, "\n");
    if (!src.trim()) return "";

    const codeBlocks = [];
    const safeSrc = src.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_, lang, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(`<pre class="ai-pre"><code>${esc(code.replace(/\n$/, ""))}</code></pre>`);
      return `\u0000CODEBLOCK_${idx}\u0000`;
    });

    const formatInline = (line) => {
      let s = esc(line);
      s = s.replace(/`([^`]+)`/g, '<code class="ai-code">$1</code>');
      s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
      s = s.replace(/\*([^*]+)\*/g, "<em>$1</em>");
      return s;
    };

    const lines = safeSrc.split("\n");
    const html = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      const trim = line.trim();
      if (!trim) {
        i += 1;
        continue;
      }
      if (/^---+$/.test(trim)) {
        html.push('<hr style="border:0;border-top:1px solid var(--border-color);margin:8px 0;" />');
        i += 1;
        continue;
      }
      if (/^\u0000CODEBLOCK_(\d+)\u0000$/.test(trim)) {
        html.push(trim);
        i += 1;
        continue;
      }
      const hm = /^(#{1,4})\s+(.*)$/.exec(trim);
      if (hm) {
        const lvl = Math.min(4, hm[1].length + 1);
        html.push(`<h${lvl} class="ai-md-h">${formatInline(hm[2])}</h${lvl}>`);
        i += 1;
        continue;
      }
      if (trim.startsWith(">")) {
        const qLines = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          qLines.push(formatInline(lines[i].trim().replace(/^>\s?/, "")));
          i += 1;
        }
        html.push(`<blockquote class="ai-md-quote">${qLines.join("<br/>")}</blockquote>`);
        continue;
      }
      if (trim.includes("|") && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1].trim())) {
        const parseCells = (row) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
        const heads = parseCells(line);
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim().includes("|") && !lines[i].trim().startsWith("#")) {
          rows.push(parseCells(lines[i]));
          i += 1;
        }
        const ths = heads.map((h) => `<th>${formatInline(h)}</th>`).join("");
        const trs = rows
          .map((r) => `<tr>${heads.map((_, ci) => `<td>${formatInline(r[ci] ?? "")}</td>`).join("")}</tr>`)
          .join("");
        html.push(`<div class="ai-table-wrap"><table class="ai-md-table"><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></div>`);
        continue;
      }
      if (/^[-*•]\s+/.test(trim) || /^\d+\.\s+/.test(trim)) {
        const ordered = /^\d+\.\s+/.test(trim);
        const tag = ordered ? "ol" : "ul";
        const items = [];
        while (i < lines.length) {
          const t2 = lines[i].trim();
          const matched = ordered ? /^\d+\.\s+(.*)$/.exec(t2) : /^[-*•]\s+(.*)$/.exec(t2);
          if (!matched) break;
          items.push(`<li>${formatInline(matched[1])}</li>`);
          i += 1;
        }
        html.push(`<${tag} class="ai-md-list">${items.join("")}</${tag}>`);
        continue;
      }
      const pLines = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        !/^(#{1,4}\s|>|[-*•]\s|\d+\.\s|---+$|\u0000CODEBLOCK_)/.test(lines[i].trim()) &&
        !(lines[i].includes("|") && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1].trim()))
      ) {
        pLines.push(formatInline(lines[i].trim()));
        i += 1;
      }
      html.push(`<p class="ai-md-p">${pLines.join("<br/>")}</p>`);
    }

    return html.join("").replace(/\u0000CODEBLOCK_(\d+)\u0000/g, (_, idx) => codeBlocks[Number(idx)] || "");
  }

  const VIEW_LABELS = {
    home: "系统首页",
    cockpit: "极地管控",
    dispatch: "运行态势",
    energyflow: "全景流向",
    scene3d: "3D 站区",
    statistics: "统计报表",
    analytics: "专项分析",
    powerflow: "潮流图",
    devices: "设备图",
    alarms: "告警中心",
    comm: "通信图",
    logs: "运行日志",
  };

  const QUICK_PROMPTS = [
    { id: "patrol", label: "全站巡检", prompt: "请执行一次全站实时值班巡检，汇总发用电功率、绿电占比、储能 SOC、储氢压力、未确认告警和气象实测状态，给出重点关注项。" },
    { id: "alarms", label: "告警排障", prompt: "请排查当前活动告警与 RTU 通信状态，区分单机越限与批量通信异常，并给出排查建议和直达跳转按钮。" },
    { id: "wind", label: "风机劣化", prompt: "请分析近 24 小时 11 台风机功率曲线性能比（PR）与劣化预警情况，结合当前风速/气象识别重点异常风机并给出定位按钮。" },
    { id: "comm", label: "通信丢包", prompt: "请核查各 RTU 在线态、通道错帧与近 14 天核心设备组采样完整率，找出存在丢包或低完整率的日期与设备组。" },
    { id: "stats", label: "今日发电", prompt: "请复盘今日全站发电量、用电量、绿电占比、峰值负荷与节油量，并与去年同期对比说明变化。" },
    { id: "current", label: "当前页诊断", prompt: "__CURRENT_CTX__" },
  ];

  const prefs = loadUiPrefs();
  const aiState = {
    open: false,
    docked: Boolean(prefs.docked),
    maximized: Boolean(prefs.maximized),
    sidebarCollapsed: Boolean(prefs.sidebarCollapsed),
    tab: ["log", "result", "split"].includes(prefs.tab) ? prefs.tab : "log",
    resultFullscreen: false,
    settingsOpen: false,

    // 几何与分屏比例
    winRect: prefs.winRect || null, // { left, top, width, height }
    dockWidth: Number(prefs.dockWidth) || 580,
    sidebarWidth: Number(prefs.sidebarWidth) || 240,
    splitPct: Number(prefs.splitPct) || 44,

    // 运行态与队列
    streaming: false,
    activeReqId: "",
    activeStartedMs: 0,
    abortCtrl: null,
    queue: [], // [{ id, text }]
    queueCollapsed: false,
    queueDragId: null,

    // 输入框历史翻查（↑/↓）
    inputHistIdx: -1,
    inputDraft: "",

    // 后端数据
    config: null,
    sessions: [],
    activeSessionId: prefs.sessionId || "",
    messages: [],
    historyItems: [], // 按时间倒序（最新在前）
    selectedReqId: "",
    filters: { keyword: "", time: "all", status: "all" },
  };

  function apiHeaders(extra = {}) {
    return { "X-AI-Client-Id": CLIENT_ID, ...extra };
  }

  async function fetchJson(url, opts = {}) {
    const headers = apiHeaders(opts.headers || {});
    const resp = await fetch(url, { ...opts, headers });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || `HTTP ${resp.status}`);
    }
    return data;
  }

  function getPortalContext() {
    if (window.ScadaPortalBridge?.getContext) {
      return window.ScadaPortalBridge.getContext();
    }
    return { view: "home", selectedDevice: null, controlUnlocked: false, lang: "zh-CN" };
  }

  function updateContextBadge() {
    const el = $("#ai-ctx-badge");
    if (!el) return;
    const ctx = getPortalContext();
    const vName = tr(VIEW_LABELS[ctx.view] || ctx.view || "home");
    if (ctx.selectedDevice?.table_name) {
      const dLabel = ctx.selectedDevice.name || `${ctx.selectedDevice.table_name}#${ctx.selectedDevice.idx}`;
      el.textContent = `${vName} · ${dLabel}`;
    } else {
      el.textContent = vName;
    }
  }

  function updateHeaderStatusDot() {
    const btn = $("#portal-ai-btn");
    const modeEl = $("#ai-mode-pill");
    const cfg = aiState.config;
    if (!cfg) return;
    const isDeepSeek = cfg.effective_mode === "deepseek";
    if (btn) {
      btn.classList.toggle("is-ai-online", isDeepSeek);
      btn.classList.toggle("is-ai-offline", !isDeepSeek);
    }
    if (modeEl) {
      modeEl.textContent = isDeepSeek ? cfg.model : tr("离线巡检");
      modeEl.className = `ai-mode-pill ${isDeepSeek ? "ok" : "info"}`;
    }
  }

  // =========================================================================
  // 内置高危不可逆确认弹窗（遵循安全红线：默认聚焦取消项）
  // =========================================================================
  let confirmResolver = null;
  function showConfirm({ title, desc, okText = "确认删除", danger = true }) {
    const overlay = $("#ai-confirm-modal");
    const titleEl = $("#ai-confirm-title");
    const descEl = $("#ai-confirm-desc");
    const cancelBtn = $("#ai-confirm-cancel");
    const okBtn = $("#ai-confirm-ok");
    if (!overlay || !cancelBtn || !okBtn) {
      return Promise.resolve(false);
    }
    if (titleEl) titleEl.textContent = tr(title || "确认操作");
    if (descEl) descEl.textContent = desc || "";
    okBtn.textContent = tr(okText);
    okBtn.className = `btn ${danger ? "danger" : "primary"} xs`;
    overlay.hidden = false;
    setTimeout(() => cancelBtn.focus(), 10);
    return new Promise((resolve) => {
      confirmResolver = resolve;
    });
  }

  function closeConfirm(result) {
    const overlay = $("#ai-confirm-modal");
    if (overlay) overlay.hidden = true;
    const fn = confirmResolver;
    confirmResolver = null;
    if (fn) fn(Boolean(result));
  }

  // =========================================================================
  // 窗口几何（尺寸/位置调节、最大化、停靠调宽、历史栏调宽、分屏调宽）
  // =========================================================================
  function clampWinRect(rect) {
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const minW = Math.min(460, vw - 20);
    const minH = Math.min(360, vh - 20);
    const width = Math.max(minW, Math.min(vw - 16, Number(rect.width) || 1040));
    const height = Math.max(minH, Math.min(vh - 16, Number(rect.height) || 760));
    const left = Math.max(8, Math.min(vw - width - 8, Number(rect.left) || Math.round((vw - width) / 2)));
    const top = Math.max(8, Math.min(vh - height - 8, Number(rect.top) || Math.round((vh - height) / 2)));
    return { left, top, width, height };
  }

  function applyWindowLayout() {
    const modal = $("#ai-assistant-modal");
    const win = $("#ai-window");
    const shell = $("#ai-body-shell");
    const sb = $("#ai-hist-sidebar");
    const stage = $("#ai-stage-body");
    if (!modal || !win) return;

    modal.classList.toggle("is-docked", aiState.docked);
    modal.style.setProperty("--ai-dock-w", `${Math.max(360, Math.min(window.innerWidth - 40, aiState.dockWidth))}px`);

    win.classList.toggle("is-maximized", !aiState.docked && aiState.maximized);
    win.classList.toggle("is-result-full", aiState.resultFullscreen);

    if (!aiState.docked && !aiState.maximized && aiState.winRect) {
      const r = clampWinRect(aiState.winRect);
      aiState.winRect = r;
      win.classList.add("is-custom-pos");
      win.style.left = `${r.left}px`;
      win.style.top = `${r.top}px`;
      win.style.width = `${r.width}px`;
      win.style.height = `${r.height}px`;
    } else if (!aiState.docked && !aiState.maximized) {
      win.classList.remove("is-custom-pos");
      win.style.left = "";
      win.style.top = "";
      win.style.width = "";
      win.style.height = "";
    }

    if (shell) {
      shell.classList.toggle("sb-collapsed", aiState.sidebarCollapsed);
    }
    if (sb) {
      sb.style.setProperty("--ai-sb-w", `${Math.max(175, Math.min(420, aiState.sidebarWidth))}px`);
    }
    if (stage) {
      stage.dataset.mode = aiState.resultFullscreen ? "result" : aiState.tab;
      stage.style.setProperty("--ai-split-pct", `${Math.max(24, Math.min(76, aiState.splitPct))}%`);
    }

    $("#ai-dock-btn")?.classList.toggle("active", aiState.docked);
    $("#ai-max-btn")?.classList.toggle("active", !aiState.docked && aiState.maximized);
    $("#ai-sidebar-toggle")?.classList.toggle("active", !aiState.sidebarCollapsed);
    $("#ai-res-full")?.classList.toggle("active", aiState.resultFullscreen);

    document.querySelectorAll(".ai-stage-tab").forEach((btn) => {
      const active = btn.dataset.tab === (aiState.resultFullscreen ? "result" : aiState.tab);
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });

    requestAnimationFrame(updateSidebarIndicator);
  }

  function setDocked(docked) {
    aiState.docked = Boolean(docked);
    if (aiState.docked) aiState.resultFullscreen = false;
    saveUiPrefs({ docked: aiState.docked });
    applyWindowLayout();
  }

  function setMaximized(maxed) {
    if (aiState.docked) setDocked(false);
    aiState.maximized = Boolean(maxed);
    saveUiPrefs({ maximized: aiState.maximized });
    applyWindowLayout();
  }

  function switchTab(tab) {
    if (!["log", "result", "split"].includes(tab)) return;
    aiState.tab = tab;
    if (tab !== "result") aiState.resultFullscreen = false;
    saveUiPrefs({ tab });
    applyWindowLayout();
    if (tab === "result" || tab === "split") {
      renderResultPane();
    }
  }

  function bindWindowInteractions() {
    const win = $("#ai-window");
    const head = $("#ai-head");
    const modal = $("#ai-assistant-modal");
    if (!win || !head || !modal) return;

    // 1. 居中态顶栏拖拽移动 + 双击最大化
    head.addEventListener("dblclick", (e) => {
      if (e.target.closest("button, select, input")) return;
      if (aiState.docked) return;
      setMaximized(!aiState.maximized);
    });

    head.addEventListener("mousedown", (e) => {
      if (e.button !== 0 || aiState.docked || aiState.maximized) return;
      if (e.target.closest("button, select, input")) return;
      e.preventDefault();
      const rect = win.getBoundingClientRect();
      const startX = e.clientX;
      const startY = e.clientY;
      const origLeft = rect.left;
      const origTop = rect.top;
      const origW = rect.width;
      const origH = rect.height;
      win.classList.add("is-moving");

      const onMove = (ev) => {
        aiState.winRect = clampWinRect({
          left: origLeft + (ev.clientX - startX),
          top: origTop + (ev.clientY - startY),
          width: origW,
          height: origH,
        });
        applyWindowLayout();
      };
      const onUp = () => {
        win.classList.remove("is-moving");
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
        if (aiState.winRect) saveUiPrefs({ winRect: aiState.winRect });
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });

    // 2. 居中态 8 方向自由缩放
    win.querySelectorAll(".ai-resize-handle").forEach((handle) => {
      handle.addEventListener("mousedown", (e) => {
        if (e.button !== 0 || aiState.docked || aiState.maximized) return;
        e.preventDefault();
        e.stopPropagation();
        const dir = handle.dataset.resize || "se";
        const rect = win.getBoundingClientRect();
        const startX = e.clientX;
        const startY = e.clientY;
        const orig = { left: rect.left, top: rect.top, width: rect.width, height: rect.height };

        const onMove = (ev) => {
          const dx = ev.clientX - startX;
          const dy = ev.clientY - startY;
          const vw = window.innerWidth;
          const vh = window.innerHeight;
          const minW = Math.min(460, vw - 20);
          const minH = Math.min(360, vh - 20);
          let { left, top, width, height } = orig;

          if (dir.includes("e")) {
            width = Math.max(minW, Math.min(vw - left - 8, orig.width + dx));
          }
          if (dir.includes("s")) {
            height = Math.max(minH, Math.min(vh - top - 8, orig.height + dy));
          }
          if (dir.includes("w")) {
            const maxLeft = orig.left + orig.width - minW;
            left = Math.max(8, Math.min(maxLeft, orig.left + dx));
            width = orig.width + (orig.left - left);
          }
          if (dir.includes("n")) {
            const maxTop = orig.top + orig.height - minH;
            top = Math.max(8, Math.min(maxTop, orig.top + dy));
            height = orig.height + (orig.top - top);
          }
          aiState.winRect = { left, top, width, height };
          applyWindowLayout();
        };
        const onUp = () => {
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          if (aiState.winRect) saveUiPrefs({ winRect: aiState.winRect });
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });
    });

    // 3. 停靠态左缘拖拽调宽（双击复位 580px）
    const dockResizer = $("#ai-dock-resizer");
    if (dockResizer) {
      dockResizer.addEventListener("dblclick", () => {
        aiState.dockWidth = 580;
        saveUiPrefs({ dockWidth: 580 });
        applyWindowLayout();
      });
      dockResizer.addEventListener("mousedown", (e) => {
        if (e.button !== 0 || !aiState.docked) return;
        e.preventDefault();
        dockResizer.classList.add("is-dragging");
        const onMove = (ev) => {
          aiState.dockWidth = Math.max(360, Math.min(window.innerWidth - 40, window.innerWidth - ev.clientX));
          applyWindowLayout();
        };
        const onUp = () => {
          dockResizer.classList.remove("is-dragging");
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          saveUiPrefs({ dockWidth: aiState.dockWidth });
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });
    }

    // 4. 左侧历史指令栏右缘拖拽调宽（双击复位 240px）
    const sbResizer = $("#ai-sb-resizer");
    const sb = $("#ai-hist-sidebar");
    if (sbResizer && sb) {
      sbResizer.addEventListener("dblclick", () => {
        aiState.sidebarWidth = 240;
        saveUiPrefs({ sidebarWidth: 240 });
        applyWindowLayout();
      });
      sbResizer.addEventListener("mousedown", (e) => {
        if (e.button !== 0) return;
        e.preventDefault();
        sb.classList.add("is-resizing");
        sbResizer.classList.add("is-dragging");
        const startX = e.clientX;
        const origW = sb.getBoundingClientRect().width;
        const onMove = (ev) => {
          aiState.sidebarWidth = Math.max(175, Math.min(420, origW + (ev.clientX - startX)));
          applyWindowLayout();
        };
        const onUp = () => {
          sb.classList.remove("is-resizing");
          sbResizer.classList.remove("is-dragging");
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          saveUiPrefs({ sidebarWidth: aiState.sidebarWidth });
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });
    }

    // 5. 分屏中间拖拽条（双击复位 44%）
    const splitResizer = $("#ai-split-resizer");
    const stageBody = $("#ai-stage-body");
    if (splitResizer && stageBody) {
      splitResizer.addEventListener("dblclick", () => {
        aiState.splitPct = 44;
        saveUiPrefs({ splitPct: 44 });
        applyWindowLayout();
      });
      splitResizer.addEventListener("mousedown", (e) => {
        if (e.button !== 0 || aiState.tab !== "split") return;
        e.preventDefault();
        splitResizer.classList.add("is-dragging");
        const onMove = (ev) => {
          const rect = stageBody.getBoundingClientRect();
          if (rect.width <= 0) return;
          const pct = ((ev.clientX - rect.left) / rect.width) * 100;
          aiState.splitPct = Math.max(24, Math.min(76, Math.round(pct * 10) / 10));
          applyWindowLayout();
        };
        const onUp = () => {
          splitResizer.classList.remove("is-dragging");
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
          saveUiPrefs({ splitPct: aiState.splitPct });
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });
    }

    // 浏览器视口尺寸改变时自动钳制居中窗位置
    window.addEventListener("resize", () => {
      if (aiState.open) applyWindowLayout();
    });
  }

  // =========================================================================
  // 配置与会话加载
  // =========================================================================
  async function loadConfig() {
    try {
      const cfg = await fetchJson("/api/ai/config");
      aiState.config = cfg;
      updateHeaderStatusDot();
      const modelSel = $("#ai-model-select");
      if (modelSel) {
        const curVal = modelSel.value;
        modelSel.innerHTML = (cfg.available_models || [])
          .map((m) => `<option value="${esc(m.id)}">${esc(tr(m.label))}</option>`)
          .join("");
        modelSel.value = curVal && Array.from(modelSel.options).some((o) => o.value === curVal) ? curVal : cfg.model || "deepseek-chat";
      }
      const baseInp = $("#ai-cfg-base");
      const keyInp = $("#ai-cfg-key");
      const modelInp = $("#ai-cfg-model");
      const stepsInp = $("#ai-cfg-steps");
      const ctrlChk = $("#ai-cfg-allow-ctrl");
      const keyHint = $("#ai-cfg-key-status");
      if (baseInp) baseInp.value = cfg.base_url || "https://api.deepseek.com";
      if (keyInp) {
        keyInp.value = "";
        keyInp.placeholder = cfg.has_api_key ? `${cfg.api_key_masked}（留空保持不变）` : "sk-...";
      }
      if (modelInp) modelInp.value = cfg.model || "deepseek-chat";
      if (stepsInp) stepsInp.value = String(cfg.max_steps || 8);
      if (ctrlChk) ctrlChk.checked = Boolean(cfg.allow_control);
      if (keyHint) {
        keyHint.textContent = cfg.has_api_key
          ? `${tr("已配置")} (${cfg.api_key_masked})`
          : tr("未配置（当前走离线巡检 Harness）");
      }
    } catch (err) {
      console.warn("Load AI config failed:", err);
    }
  }

  async function loadSessions(selectId = "") {
    try {
      const res = await fetchJson("/api/ai/sessions?limit=40");
      aiState.sessions = res.sessions || [];
      const sel = $("#ai-session-select");
      if (sel) {
        if (!aiState.sessions.length) {
          sel.innerHTML = `<option value="">${esc(tr("新运维会话"))}</option>`;
        } else {
          sel.innerHTML = aiState.sessions
            .map((s) => `<option value="${esc(s.session_id)}">${esc(s.title)} (${s.msg_count})</option>`)
            .join("");
        }
        const target = selectId || aiState.activeSessionId;
        if (target && aiState.sessions.some((s) => s.session_id === target)) {
          aiState.activeSessionId = target;
          sel.value = target;
        } else if (aiState.sessions.length && !selectId) {
          aiState.activeSessionId = aiState.sessions[0].session_id;
          sel.value = aiState.activeSessionId;
        } else {
          aiState.activeSessionId = "";
        }
        saveUiPrefs({ sessionId: aiState.activeSessionId });
      }
    } catch (err) {
      console.warn("Load AI sessions failed:", err);
    }
  }

  async function loadMessages(sessionId) {
    if (!sessionId) {
      aiState.messages = [];
      renderMessages();
      return;
    }
    try {
      const res = await fetchJson(`/api/ai/sessions/${encodeURIComponent(sessionId)}/messages`);
      aiState.messages = res.messages || [];
      renderMessages();
    } catch {
      aiState.messages = [];
      renderMessages();
    }
  }

  // =========================================================================
  // 左侧历史指令栏（查询 / 筛选 / 选中 / 滑动条 / 删除 / 右键菜单）
  // =========================================================================
  async function loadHistory(keepSelection = true) {
    try {
      const res = await fetchJson("/api/ai/history?limit=150");
      const items = Array.isArray(res.items) ? res.items : [];
      // 若当前有运行中的本地占位条目，合并保持在最顶部
      const workingLocal = aiState.historyItems.filter((x) => x._localWorking && x.req_id === aiState.activeReqId);
      const merged = [...workingLocal, ...items.filter((x) => !workingLocal.some((w) => w.req_id === x.req_id))];
      aiState.historyItems = merged;
      if (!keepSelection || !aiState.selectedReqId || !aiState.historyItems.some((x) => x.req_id === aiState.selectedReqId)) {
        aiState.selectedReqId = aiState.historyItems[0]?.req_id || "";
      }
      renderHistoryList();
      renderResultPane();
    } catch (err) {
      console.warn("Load AI command history failed:", err);
    }
  }

  function getFilteredHistory() {
    const kw = (aiState.filters.keyword || "").trim().toLowerCase();
    const tf = aiState.filters.time || "all";
    const sf = aiState.filters.status || "all";
    const now = Date.now();
    let cutoff = 0;
    if (tf === "today") {
      const d = new Date();
      d.setHours(0, 0, 0, 0);
      cutoff = d.getTime();
    } else if (tf === "24h") {
      cutoff = now - 86400 * 1000;
    } else if (tf === "7d") {
      cutoff = now - 7 * 86400 * 1000;
    } else if (tf === "30d") {
      cutoff = now - 30 * 86400 * 1000;
    }

    return aiState.historyItems.filter((it) => {
      if (sf !== "all" && (it.status || "done") !== sf) return false;
      if (cutoff && (it.created_ms || 0) < cutoff) return false;
      if (kw) {
        const hay = [it.prompt || "", ...(it.steers || []), (it.content || "").slice(0, 500)].join(" ").toLowerCase();
        if (!hay.includes(kw)) return false;
      }
      return true;
    });
  }

  function updateSidebarIndicator() {
    const listEl = $("#ai-hist-list");
    const ind = $("#ai-sb-indicator");
    if (!listEl || !ind) return;
    const activeEl = listEl.querySelector(".ai-hist-item.active");
    if (!activeEl) {
      ind.style.opacity = "0";
      return;
    }
    ind.style.opacity = "1";
    ind.style.height = `${Math.max(18, activeEl.offsetHeight - 10)}px`;
    ind.style.transform = `translateY(${activeEl.offsetTop + 5}px)`;
  }

  function renderHistoryList() {
    const listEl = $("#ai-hist-list");
    const countEl = $("#ai-hist-count");
    const resetBtn = $("#ai-hist-reset-btn");
    if (!listEl) return;

    const filtered = getFilteredHistory();
    const hasFilter = Boolean(aiState.filters.keyword.trim() || aiState.filters.time !== "all" || aiState.filters.status !== "all");
    if (resetBtn) resetBtn.hidden = !hasFilter;
    if (countEl) {
      countEl.textContent = hasFilter ? `${filtered.length}/${aiState.historyItems.length}` : String(aiState.historyItems.length);
    }

    // 保留指示器元素
    const indHtml = '<div class="ai-sb-indicator" id="ai-sb-indicator" aria-hidden="true"></div>';
    if (!filtered.length) {
      listEl.innerHTML = `${indHtml}<div class="ai-hist-empty">—</div>`;
      return;
    }

    const kw = aiState.filters.keyword.trim();
    const rowsHtml = filtered
      .map((it) => {
        const isActive = it.req_id === aiState.selectedReqId;
        const st = it.status || "done";
        const isWorking = st === "working";
        const steers = Array.isArray(it.steers) ? it.steers : [];
        const steersHtml = steers.length
          ? `<div class="ai-hist-steers">${steers
              .map((s) => `<div class="ai-hist-steer-line" title="${esc(s)}">↳ ${highlightEsc(s, kw)}</div>`)
              .join("")}</div>`
          : "";
        const delBtn = isWorking
          ? ""
          : `<button type="button" class="ai-hist-del" data-hist-del="${esc(it.req_id)}" title="${esc(tr("删除该条历史"))}" aria-label="${esc(tr("删除该条历史"))}">×</button>`;
        return (
          `<div class="ai-hist-item${isActive ? " active" : ""}" role="option" aria-selected="${isActive ? "true" : "false"}" data-req-id="${esc(it.req_id)}">` +
          `<div class="ai-hist-item-top">` +
          `<span class="ai-st-dot ${esc(st)}"></span>` +
          `<span class="ai-hist-prompt" title="${esc(it.prompt)}">${highlightEsc(it.prompt, kw)}</span>` +
          `</div>` +
          `<div class="ai-hist-meta">` +
          `<span>${esc(fmtTimeShort(it.created_ms))}</span>` +
          (it.trace?.length ? `<span>· ${it.trace.length}T</span>` : "") +
          (steers.length ? `<span>· +${steers.length}</span>` : "") +
          `</div>` +
          steersHtml +
          delBtn +
          `</div>`
        );
      })
      .join("");

    listEl.innerHTML = indHtml + rowsHtml;

    listEl.querySelectorAll(".ai-hist-item").forEach((el) => {
      const rid = el.dataset.reqId;
      el.addEventListener("click", (e) => {
        if (e.target.closest(".ai-hist-del")) return;
        selectHistoryItem(rid, { autoOpenResult: aiState.tab === "log" ? false : true });
      });
      el.addEventListener("dblclick", () => {
        selectHistoryItem(rid, { autoOpenResult: true });
      });
      el.addEventListener("contextmenu", (e) => {
        e.preventDefault();
        openHistoryContextMenu(e.clientX, e.clientY, rid);
      });
    });

    listEl.querySelectorAll("[data-hist-del]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        confirmDeleteHistory([btn.dataset.histDel]);
      });
    });

    requestAnimationFrame(updateSidebarIndicator);
  }

  async function selectHistoryItem(reqId, { autoOpenResult = false } = {}) {
    if (!reqId) return;
    aiState.selectedReqId = reqId;
    renderHistoryList();
    renderResultPane();
    const item = aiState.historyItems.find((x) => x.req_id === reqId);
    if (item && item.session_id && item.session_id !== aiState.activeSessionId && !aiState.streaming) {
      aiState.activeSessionId = item.session_id;
      const sel = $("#ai-session-select");
      if (sel && Array.from(sel.options).some((o) => o.value === item.session_id)) {
        sel.value = item.session_id;
      }
      saveUiPrefs({ sessionId: aiState.activeSessionId });
      await loadMessages(aiState.activeSessionId);
    }
    if (autoOpenResult && aiState.tab === "log") {
      switchTab("result");
    }
  }

  function closeContextMenu() {
    const menu = $("#ai-ctx-menu");
    if (menu) menu.hidden = true;
  }

  function openHistoryContextMenu(x, y, reqId) {
    const menu = $("#ai-ctx-menu");
    if (!menu) return;
    const item = aiState.historyItems.find((it) => it.req_id === reqId);
    if (!item) return;
    const filtered = getFilteredHistory().filter((it) => it.status !== "working");
    const isWorking = item.status === "working";
    const hasFilter = Boolean(aiState.filters.keyword.trim() || aiState.filters.time !== "all" || aiState.filters.status !== "all");

    const entries = [
      `<button type="button" class="ai-ctx-item" data-ctx-act="view">${esc(tr("查看结果"))}</button>`,
      `<button type="button" class="ai-ctx-item" data-ctx-act="edit">${esc(tr("填入编辑重发"))}</button>`,
      `<div class="ai-ctx-sep"></div>`,
    ];
    if (!isWorking) {
      entries.push(`<button type="button" class="ai-ctx-item danger" data-ctx-act="delete">${esc(tr("删除该条历史"))}</button>`);
    }
    if (hasFilter && filtered.length) {
      entries.push(`<button type="button" class="ai-ctx-item danger" data-ctx-act="delete-filtered">${esc(tr("删除当前筛选"))} (${filtered.length})</button>`);
    }
    entries.push(`<button type="button" class="ai-ctx-item danger" data-ctx-act="clear-all">${esc(tr("清空全部历史"))}</button>`);

    menu.innerHTML = entries.join("");
    menu.hidden = false;
    const mw = menu.offsetWidth || 180;
    const mh = menu.offsetHeight || 160;
    const left = Math.max(8, Math.min(window.innerWidth - mw - 8, x));
    const top = Math.max(8, Math.min(window.innerHeight - mh - 8, y));
    menu.style.left = `${left}px`;
    menu.style.top = `${top}px`;

    menu.querySelectorAll("[data-ctx-act]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const act = btn.dataset.ctxAct;
        closeContextMenu();
        if (act === "view") {
          await selectHistoryItem(reqId, { autoOpenResult: true });
        } else if (act === "edit") {
          const inp = $("#ai-input");
          if (inp) {
            inp.value = item.prompt || "";
            inp.focus();
          }
        } else if (act === "delete") {
          await confirmDeleteHistory([reqId]);
        } else if (act === "delete-filtered") {
          await confirmDeleteHistory(filtered.map((f) => f.req_id));
        } else if (act === "clear-all") {
          await confirmClearHistory();
        }
      });
    });
  }

  async function confirmDeleteHistory(reqIds) {
    const clean = (reqIds || []).filter(Boolean);
    if (!clean.length) return;
    const ok = await showConfirm({
      title: "删除历史指令",
      desc: clean.length === 1
        ? `确定删除该条历史指令及其输出结果吗？此操作不可撤销。`
        : `确定批量删除选中的 ${clean.length} 条历史指令及结果吗？运行中的任务将被自动保留，其余不可恢复。`,
      okText: "确认删除",
      danger: true,
    });
    if (!ok) return;
    try {
      if (clean.length === 1) {
        await fetchJson(`/api/ai/history/${encodeURIComponent(clean[0])}`, { method: "DELETE" });
      } else {
        await fetchJson("/api/ai/history/delete-batch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ req_ids: clean }),
        });
      }
      const delSet = new Set(clean);
      aiState.historyItems = aiState.historyItems.filter((it) => !delSet.has(it.req_id));
      if (delSet.has(aiState.selectedReqId)) {
        aiState.selectedReqId = aiState.historyItems[0]?.req_id || "";
      }
      renderHistoryList();
      renderResultPane();
      await loadHistory(true);
      await loadSessions(aiState.activeSessionId);
      if (aiState.activeSessionId) await loadMessages(aiState.activeSessionId);
      window.ScadaExtras?.toast?.(tr("已删除历史指令"), "info");
    } catch (err) {
      window.ScadaExtras?.toast?.(err.message || tr("删除失败"), "danger");
    }
  }

  async function confirmClearHistory() {
    if (!aiState.historyItems.length) return;
    const ok = await showConfirm({
      title: "清空历史指令",
      desc: `确定清空您的全部 ${aiState.historyItems.length} 条历史指令与会话记录吗？（不影响其他值班员的独立会话，当前执行中任务自动保留）`,
      okText: "清空全部历史",
      danger: true,
    });
    if (!ok) return;
    try {
      await fetchJson("/api/ai/history/clear", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
      });
      aiState.historyItems = aiState.historyItems.filter((it) => it.status === "working");
      aiState.selectedReqId = aiState.historyItems[0]?.req_id || "";
      renderHistoryList();
      renderResultPane();
      await loadHistory(false);
      await loadSessions("");
      await loadMessages(aiState.activeSessionId);
      window.ScadaExtras?.toast?.(tr("已清空历史指令"), "info");
    } catch (err) {
      window.ScadaExtras?.toast?.(err.message || tr("清空失败"), "danger");
    }
  }

  // =========================================================================
  // 独立结果直览页（上下份切换 / 打印另存 PDF / 导出 MD / 结果全屏）
  // =========================================================================
  function getResultCandidates() {
    const filtered = getFilteredHistory();
    return filtered.length ? filtered : aiState.historyItems;
  }

  function renderResultPane() {
    const emptyEl = $("#ai-result-empty");
    const docEl = $("#ai-result-doc");
    const idxEl = $("#ai-res-index");
    const prevBtn = $("#ai-res-prev");
    const nextBtn = $("#ai-res-next");
    if (!emptyEl || !docEl) return;

    const list = getResultCandidates();
    if (!list.length) {
      emptyEl.hidden = false;
      docEl.hidden = true;
      if (idxEl) idxEl.textContent = "—";
      if (prevBtn) prevBtn.disabled = true;
      if (nextBtn) nextBtn.disabled = true;
      return;
    }

    let curIdx = list.findIndex((x) => x.req_id === aiState.selectedReqId);
    if (curIdx < 0) {
      curIdx = 0;
      aiState.selectedReqId = list[0].req_id;
    }
    const item = list[curIdx];

    if (idxEl) idxEl.textContent = `${curIdx + 1} / ${list.length}`;
    if (prevBtn) prevBtn.disabled = curIdx <= 0;
    if (nextBtn) nextBtn.disabled = curIdx >= list.length - 1;

    emptyEl.hidden = true;
    docEl.hidden = false;

    const dot = $("#ai-res-status-dot");
    const titleEl = $("#ai-res-title");
    const metaEl = $("#ai-res-meta");
    const steersEl = $("#ai-res-steers");
    const bodyEl = $("#ai-res-body");
    const actEl = $("#ai-res-actions");

    if (dot) dot.className = `ai-res-status-dot ${item.status || "done"}`;
    if (titleEl) {
      titleEl.textContent = item.prompt || "—";
      titleEl.title = item.prompt || "";
    }
    if (metaEl) {
      const chips = [
        fmtTimeShort(item.created_ms),
        item.model || "offline-harness",
        item.trace?.length ? `${item.trace.length} Tools` : "",
      ].filter(Boolean);
      metaEl.innerHTML = chips.map((c) => `<span class="ai-res-chip">${esc(c)}</span>`).join("");
    }
    if (steersEl) {
      const steers = Array.isArray(item.steers) ? item.steers : [];
      if (steers.length) {
        steersEl.hidden = false;
        steersEl.innerHTML = steers.map((s) => `<div>↳ ${esc(s)}</div>`).join("");
      } else {
        steersEl.hidden = true;
        steersEl.innerHTML = "";
      }
    }
    if (bodyEl) {
      bodyEl.innerHTML =
        renderReasoningHtml(item.reasoning, false) +
        renderTraceHtml(item.trace) +
        renderApprovalsHtml(item.approvals) +
        `<div class="ai-md-body">${renderMarkdown(item.content || "")}${item.status === "working" ? '<span class="ai-cursor"></span>' : ""}</div>`;
      bindDynamicEvents(bodyEl);
    }
    if (actEl) {
      const acts = Array.isArray(item.ui_actions) ? item.ui_actions : [];
      if (acts.length) {
        actEl.hidden = false;
        actEl.innerHTML = renderUiActionsHtml(acts);
        bindDynamicEvents(actEl);
      } else {
        actEl.hidden = true;
        actEl.innerHTML = "";
      }
    }
  }

  function stepResult(delta) {
    const list = getResultCandidates();
    if (!list.length) return;
    let idx = list.findIndex((x) => x.req_id === aiState.selectedReqId);
    if (idx < 0) idx = 0;
    const nextIdx = Math.max(0, Math.min(list.length - 1, idx + delta));
    if (nextIdx !== idx) {
      selectHistoryItem(list[nextIdx].req_id, { autoOpenResult: false });
    }
  }

  function printCurrentResult() {
    const list = getResultCandidates();
    const item = list.find((x) => x.req_id === aiState.selectedReqId) || list[0];
    if (!item) {
      window.ScadaExtras?.toast?.(tr("暂无可打印的结果"), "info");
      return;
    }
    const cs = getComputedStyle(document.documentElement);
    const accent = cs.getPropertyValue("--accent").trim() || "#0ea5e9";
    const win = window.open("", "_blank", "width=900,height=720");
    if (!win) return;
    const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${esc(item.prompt || "AI 巡检结果")}</title>
<style>
  @page { size: A4; margin: 14mm; }
  body { font-family: "Microsoft YaHei", "PingFang SC", sans-serif; color: #0f172a; font-size: 12.5px; line-height: 1.6; }
  h1 { font-size: 16px; border-bottom: 2px solid ${accent}; padding-bottom: 6px; margin: 0 0 10px; }
  .meta { color: #475569; font-size: 11px; margin-bottom: 12px; }
  table { width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 11.5px; }
  th, td { border: 1px solid #cbd5e1; padding: 5px 8px; text-align: left; vertical-align: middle; }
  th { background: #f1f5f9; }
  blockquote { border-left: 3px solid ${accent}; margin: 8px 0; padding: 4px 10px; background: #f8fafc; color: #334155; }
  pre { background: #f8fafc; border: 1px solid #cbd5e1; padding: 8px; border-radius: 5px; overflow-x: auto; font-size: 11px; }
  code { font-family: Consolas, monospace; background: #f1f5f9; padding: 0 4px; border-radius: 3px; }
</style></head><body>
<h1>${esc(item.prompt || "AI 巡检结果")}</h1>
<div class="meta">时间：${esc(new Date(item.created_ms || Date.now()).toLocaleString())} ｜ 模型：${esc(item.model || "offline-harness")}</div>
${renderMarkdown(item.content || "")}
</body></html>`;
    win.document.open();
    win.document.write(html);
    win.document.close();
    setTimeout(() => win.print(), 200);
  }

  function exportCurrentResultMarkdown() {
    const list = getResultCandidates();
    const item = list.find((x) => x.req_id === aiState.selectedReqId) || list[0];
    if (!item) {
      window.ScadaExtras?.toast?.(tr("暂无可导出的结果"), "info");
      return;
    }
    const lines = [
      `# ${item.prompt || "SCADA AI 运维结果"}`,
      "",
      `- 时间：${new Date(item.created_ms || Date.now()).toLocaleString()}`,
      `- 模型：${item.model || "offline-harness"}`,
      item.steers?.length ? `- 实时补充指令：${item.steers.join("；")}` : "",
      "",
      item.content || "",
    ].filter((x) => x !== null);
    const content = lines.join("\n");
    const filename = `qinling-ai-result-${new Date().toISOString().slice(0, 10)}.md`;
    if (typeof window.scadaExportFile === "function") {
      window.scadaExportFile({ title: "导出 AI 分析结果", filename, content, mime: "text/markdown;charset=utf-8" });
      return;
    }
    const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  // =========================================================================
  // 日志流与结构化步骤卡片渲染
  // =========================================================================
  function renderTraceHtml(trace) {
    if (!Array.isArray(trace) || !trace.length) return "";
    const rows = trace
      .map((t) => {
        const badgeCls = t.pending_approval ? "warn" : t.ok ? "ok" : "danger";
        const badgeTxt = t.pending_approval ? tr("待审批") : t.ok ? "OK" : tr("失败");
        const argsStr = t.args && Object.keys(t.args).length ? JSON.stringify(t.args) : "";
        return (
          `<div class="ai-trace-item">` +
          `<span class="ai-trace-badge ${badgeCls}">${esc(badgeTxt)}</span>` +
          `<code class="ai-trace-tool">${esc(t.tool)}</code>` +
          (argsStr ? `<span class="ai-trace-args" title="${esc(argsStr)}">${esc(argsStr.slice(0, 80))}</span>` : "") +
          `<span class="ai-trace-ms">${t.ms != null ? `${t.ms} ms` : ""}</span>` +
          `</div>`
        );
      })
      .join("");
    return (
      `<details class="ai-trace-box">` +
      `<summary>${esc(tr("Harness 工具轨迹"))} · ${trace.length}</summary>` +
      `<div class="ai-trace-list">${rows}</div>` +
      `</details>`
    );
  }

  function renderReasoningHtml(reasoning, openByDefault = false) {
    if (!reasoning || !reasoning.trim()) return "";
    return (
      `<details class="ai-reason-box"${openByDefault ? " open" : ""}>` +
      `<summary>${esc(tr("深度思考过程"))} (${reasoning.length})</summary>` +
      `<div class="ai-reason-body">${esc(reasoning).replace(/\n/g, "<br/>")}</div>` +
      `</details>`
    );
  }

  function renderUiActionsHtml(actions) {
    if (!Array.isArray(actions) || !actions.length) return "";
    const uniq = [];
    const seen = new Set();
    for (const a of actions) {
      const k = `${a.action}:${a.view || ""}:${a.table_name || ""}:${a.idx ?? ""}`;
      if (seen.has(k)) continue;
      seen.add(k);
      uniq.push(a);
    }
    return (
      `<div class="ai-ui-actions">` +
      uniq
        .map(
          (a) =>
            `<button type="button" class="ai-action-chip" data-ai-nav='${esc(JSON.stringify(a))}'>` +
            `<span>${esc(tr(a.label || a.view || "查看"))}</span><span aria-hidden="true">↗</span>` +
            `</button>`
        )
        .join("") +
      `</div>`
    );
  }

  function renderApprovalsHtml(approvals) {
    if (!Array.isArray(approvals) || !approvals.length) return "";
    return approvals
      .map((ap) => {
        const isHigh = ap.risk_level === "high";
        const status = ap.status || "pending";
        const previewJson = ap.preview ? JSON.stringify(ap.preview, null, 2) : "";
        let foot = "";
        if (status === "pending") {
          foot =
            `<div class="ai-appr-btns">` +
            `<button type="button" class="btn secondary xs" data-appr-id="${esc(ap.approval_id)}" data-appr-dec="reject">${esc(tr("拒绝"))}</button>` +
            `<button type="button" class="btn ${isHigh ? "danger" : "primary"} xs" data-appr-id="${esc(ap.approval_id)}" data-appr-dec="approve">${esc(tr(isHigh ? "批准执行（高危）" : "批准执行"))}</button>` +
            `</div>`;
        } else {
          const stTxt = status === "approved" ? tr("已批准执行") : status === "rejected" ? tr("已拒绝") : tr("已过期");
          foot = `<div class="ai-appr-done ${status}">${esc(stTxt)}</div>`;
        }
        return (
          `<div class="ai-appr-card ${isHigh ? "high" : "medium"} status-${esc(status)}">` +
          `<div class="ai-appr-head">` +
          `<span class="ai-appr-tag">${esc(isHigh ? tr("高危控调审批") : tr("运维操作确认"))}</span>` +
          `<code class="ai-appr-tool">${esc(ap.tool_name)}</code>` +
          `</div>` +
          `<div class="ai-appr-summary">${esc(ap.summary)}</div>` +
          (previewJson ? `<details class="ai-appr-prev"><summary>${esc(tr("参数与预检详情"))}</summary><pre class="ai-pre"><code>${esc(previewJson.slice(0, 1200))}</code></pre></details>` : "") +
          foot +
          `</div>`
        );
      })
      .join("");
  }

  function renderStepCardHtml(m) {
    const st = m.status || "done";
    const iconTxt = st === "done" ? "✓" : st === "working" ? "…" : st === "cancelled" ? "■" : "×";
    const stLabel =
      st === "working"
        ? m._stageLabel || tr("处理中")
        : st === "cancelled"
        ? tr("已中止")
        : st === "error"
        ? tr("失败")
        : tr("已完成");
    const ackPill = m._acked ? `<span class="ai-ack-pill">✓ 已达后端</span>` : "";
    const elapsed = m._elapsedMs != null ? `<span class="ai-step-elapsed">${esc(fmtDuration(m._elapsedMs))}</span>` : "";
    const steers = Array.isArray(m.steers) ? m.steers : [];
    const steersHtml = steers.length
      ? `<div class="ai-step-steers">${steers.map((s) => `<div class="ai-step-steer-chip">↳ ${esc(s)}</div>`).join("")}</div>`
      : "";
    return (
      `<div class="ai-step-card">` +
      `<div class="ai-step-row">` +
      `<span class="ai-step-icon ${esc(st)}">${iconTxt}</span>` +
      `<span class="ai-step-label">${esc(stLabel)}</span>` +
      ackPill +
      (m.trace?.length ? `<span class="ai-res-chip">${m.trace.length} Tools</span>` : "") +
      elapsed +
      `</div>` +
      steersHtml +
      `</div>`
    );
  }

  function renderBubbleFootHtml(m) {
    const rid = m.req_id || "";
    const canRetry = m.prompt && (m.status === "error" || m.status === "cancelled");
    return (
      `<div class="ai-bubble-foot">` +
      (rid ? `<button type="button" class="ai-mini-btn" data-open-result="${esc(rid)}">${esc(tr("查看结果"))}</button>` : "") +
      `<button type="button" class="ai-mini-btn" data-copy-content="1">${esc(tr("复制"))}</button>` +
      (canRetry ? `<button type="button" class="ai-mini-btn" data-retry-prompt="${esc(m.prompt)}">${esc(tr("重试"))}</button>` : "") +
      `</div>`
    );
  }

  function renderAssistantBubbleInner(m, isLiveStreaming = false) {
    return (
      renderStepCardHtml(m) +
      renderReasoningHtml(m.reasoning, Boolean(isLiveStreaming && !m.content)) +
      renderTraceHtml(m.trace) +
      renderApprovalsHtml(m.approvals) +
      `<div class="ai-md-body">${renderMarkdown(m.content)}${isLiveStreaming ? '<span class="ai-cursor"></span>' : ""}</div>` +
      renderUiActionsHtml(m.ui_actions) +
      (!isLiveStreaming ? renderBubbleFootHtml(m) : "")
    );
  }

  function renderMessages() {
    const listEl = $("#ai-msg-list");
    if (!listEl) return;
    if (!aiState.messages.length) {
      listEl.innerHTML =
        `<div class="ai-empty-state">` +
        `<div class="ai-empty-head">` +
        `<span class="ai-empty-logo">AI</span>` +
        `<div><strong>${esc(tr("秦岭站 SCADA 智能运维副驾"))}</strong><small>DeepSeek · Agent Harness · 29 MCP Tools</small></div>` +
        `</div>` +
        `<div class="ai-empty-grid">` +
        QUICK_PROMPTS.map(
          (q) =>
            `<button type="button" class="ai-starter-card" data-quick-id="${esc(q.id)}">` +
            `<strong>${esc(tr(q.label))}</strong>` +
            `</button>`
        ).join("") +
        `</div>` +
        `</div>`;
      bindDynamicEvents(listEl);
      return;
    }

    listEl.innerHTML = aiState.messages
      .map((m) => {
        if (m.role === "user") {
          return `<div class="ai-msg user"><div class="ai-bubble user">${esc(m.content).replace(/\n/g, "<br/>")}</div></div>`;
        }
        return (
          `<div class="ai-msg assistant" data-msg-id="${esc(m.id || "")}" data-req-id="${esc(m.req_id || "")}">` +
          `<div class="ai-bubble assistant">${renderAssistantBubbleInner(m, false)}</div>` +
          `</div>`
        );
      })
      .join("");
    bindDynamicEvents(listEl);
    listEl.scrollTop = listEl.scrollHeight;
  }

  function bindDynamicEvents(root) {
    root.querySelectorAll("[data-quick-id]").forEach((btn) => {
      btn.addEventListener("click", () => triggerQuickPrompt(btn.dataset.quickId));
    });
    root.querySelectorAll("[data-ai-nav]").forEach((btn) => {
      btn.addEventListener("click", () => {
        try {
          executeUiAction(JSON.parse(btn.dataset.aiNav || "{}"));
        } catch {
          /* ignore */
        }
      });
    });
    root.querySelectorAll("[data-appr-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        handleApprovalClick(btn.dataset.apprId, btn.dataset.apprDec, btn);
      });
    });
    root.querySelectorAll("[data-open-result]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectHistoryItem(btn.dataset.openResult, { autoOpenResult: true });
      });
    });
    root.querySelectorAll("[data-copy-content]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const bubble = btn.closest(".ai-bubble.assistant");
        const txt = bubble?.querySelector(".ai-md-body")?.innerText || "";
        if (!txt) return;
        try {
          await safeCopyText(txt);
          btn.textContent = tr("已复制");
          setTimeout(() => { btn.textContent = tr("复制"); }, 1200);
        } catch {
          /* ignore */
        }
      });
    });
    root.querySelectorAll("[data-retry-prompt]").forEach((btn) => {
      btn.addEventListener("click", () => {
        submitOrQueueCommand(btn.dataset.retryPrompt || "");
      });
    });
  }

  function executeUiAction(act) {
    const bridge = window.ScadaPortalBridge;
    if (!bridge || !act) return;
    if (act.action === "view" && act.view) bridge.navigate(act.view);
    else if (act.action === "device" && act.table_name && act.idx != null) bridge.openDevice(act.table_name, Number(act.idx));
    else if (act.action === "weather") bridge.openWeather();
    else if (act.action === "monthly_archive") bridge.openMonthlyArchive();
    if (!aiState.docked) setDocked(true);
  }

  async function handleApprovalClick(approvalId, decision, btnEl) {
    if (!approvalId || !decision) return;
    const card = btnEl?.closest(".ai-appr-card");
    const btns = card ? card.querySelectorAll("button") : [];
    btns.forEach((b) => { b.disabled = true; });
    try {
      const ctx = getPortalContext();
      const res = await fetchJson("/api/ai/approve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          approval_id: approvalId,
          decision,
          operator: "值班员",
          control_unlocked: Boolean(ctx.controlUnlocked),
        }),
      });
      for (const m of aiState.messages) {
        if (Array.isArray(m.approvals)) {
          for (const ap of m.approvals) {
            if (ap.approval_id === approvalId) {
              ap.status = res.approval?.status || (decision === "approve" ? "approved" : "rejected");
            }
          }
        }
      }
      if (aiState.activeSessionId) await loadMessages(aiState.activeSessionId);
      else renderMessages();
      await loadHistory(true);
      if (decision === "approve") {
        window.ScadaPortalBridge?.refresh?.();
        window.ScadaExtras?.toast?.(tr("审批操作已执行并记录审计"), "ok");
      } else {
        window.ScadaExtras?.toast?.(tr("已拒绝该操作"), "info");
      }
    } catch (err) {
      btns.forEach((b) => { b.disabled = false; });
      window.ScadaExtras?.toast?.(err.message || tr("审批执行失败"), "danger");
    }
  }

  // =========================================================================
  // 等候指令序列（排队 / 拖拽与上下移排序 / 插入当前 / 撤回编辑 / 删除）
  // =========================================================================
  function enqueueCommand(text) {
    const clean = String(text || "").trim();
    if (!clean) return;
    aiState.queue.push({ id: `q_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`, text: clean });
    aiState.queueCollapsed = false;
    renderQueuePanel();
  }

  function moveQueueItem(index, delta) {
    const target = index + delta;
    if (index < 0 || target < 0 || index >= aiState.queue.length || target >= aiState.queue.length) return;
    const [item] = aiState.queue.splice(index, 1);
    aiState.queue.splice(target, 0, item);
    renderQueuePanel();
  }

  function removeQueueItem(id) {
    aiState.queue = aiState.queue.filter((x) => x.id !== id);
    renderQueuePanel();
  }

  function recallQueueItemToInput(id) {
    const idx = aiState.queue.findIndex((x) => x.id === id);
    if (idx < 0) return;
    const [item] = aiState.queue.splice(idx, 1);
    renderQueuePanel();
    const inp = $("#ai-input");
    if (inp) {
      inp.value = item.text;
      inp.focus();
    }
  }

  async function steerCommandNow(text, fromQueueId = "") {
    const clean = String(text || "").trim();
    if (!clean) return;
    if (fromQueueId) removeQueueItem(fromQueueId);

    if (!aiState.streaming || !aiState.activeReqId) {
      await runStreamCommand(clean);
      return;
    }

    try {
      const res = await fetchJson("/api/ai/steer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: clean, req_id: aiState.activeReqId }),
      });
      if (res.injected) {
        window.ScadaExtras?.toast?.(`${tr("插入当前")}: ${clean.slice(0, 28)}`, "ok");
      } else {
        // 恰好刚完成，顺次立即作为新任务执行
        enqueueCommand(clean);
        drainQueue();
      }
    } catch (err) {
      window.ScadaExtras?.toast?.(err.message || tr("插入指令失败"), "danger");
    }
  }

  function renderQueuePanel() {
    const panel = $("#ai-queue-panel");
    const badge = $("#ai-queue-badge");
    const listEl = $("#ai-queue-list");
    const toggleBtn = $("#ai-queue-toggle");
    if (!panel || !listEl) return;

    if (!aiState.queue.length) {
      panel.hidden = true;
      listEl.innerHTML = "";
      return;
    }
    panel.hidden = false;
    panel.classList.toggle("is-collapsed", aiState.queueCollapsed);
    if (toggleBtn) toggleBtn.setAttribute("aria-expanded", aiState.queueCollapsed ? "false" : "true");
    if (badge) badge.textContent = String(aiState.queue.length);

    listEl.innerHTML = aiState.queue
      .map((item, idx) => {
        return (
          `<div class="ai-queue-item" draggable="true" data-qid="${esc(item.id)}" data-qidx="${idx}">` +
          `<span class="ai-queue-idx">${idx + 1}</span>` +
          `<span class="ai-queue-text" title="${esc(item.text)}">${esc(item.text)}</span>` +
          `<div class="ai-queue-ops">` +
          `<button type="button" class="ai-q-btn steer" data-q-steer="${esc(item.id)}" title="${esc(tr("插入当前"))}">↳ ${esc(tr("插入当前"))}</button>` +
          `<button type="button" class="ai-q-btn" data-q-up="${idx}" ${idx === 0 ? "disabled" : ""} title="上移">↑</button>` +
          `<button type="button" class="ai-q-btn" data-q-down="${idx}" ${idx === aiState.queue.length - 1 ? "disabled" : ""} title="下移">↓</button>` +
          `<button type="button" class="ai-q-btn" data-q-edit="${esc(item.id)}" title="${esc(tr("撤回编辑"))}">✎</button>` +
          `<button type="button" class="ai-q-btn danger" data-q-del="${esc(item.id)}" title="删除">×</button>` +
          `</div>` +
          `</div>`
        );
      })
      .join("");

    // 绑定拖拽重排与操作按钮
    listEl.querySelectorAll(".ai-queue-item").forEach((row) => {
      const qid = row.dataset.qid;
      row.addEventListener("dragstart", () => {
        aiState.queueDragId = qid;
        row.classList.add("is-dragging");
      });
      row.addEventListener("dragend", () => {
        aiState.queueDragId = null;
        row.classList.remove("is-dragging");
        listEl.querySelectorAll(".is-drop-over").forEach((x) => x.classList.remove("is-drop-over"));
      });
      row.addEventListener("dragover", (e) => {
        e.preventDefault();
        row.classList.add("is-drop-over");
      });
      row.addEventListener("dragleave", () => row.classList.remove("is-drop-over"));
      row.addEventListener("drop", (e) => {
        e.preventDefault();
        row.classList.remove("is-drop-over");
        if (!aiState.queueDragId || aiState.queueDragId === qid) return;
        const fromIdx = aiState.queue.findIndex((x) => x.id === aiState.queueDragId);
        const toIdx = aiState.queue.findIndex((x) => x.id === qid);
        if (fromIdx >= 0 && toIdx >= 0) {
          const [moved] = aiState.queue.splice(fromIdx, 1);
          aiState.queue.splice(toIdx, 0, moved);
          renderQueuePanel();
        }
      });
    });

    listEl.querySelectorAll("[data-q-steer]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = aiState.queue.find((x) => x.id === btn.dataset.qSteer);
        if (item) steerCommandNow(item.text, item.id);
      });
    });
    listEl.querySelectorAll("[data-q-up]").forEach((btn) => {
      btn.addEventListener("click", () => moveQueueItem(Number(btn.dataset.qUp), -1));
    });
    listEl.querySelectorAll("[data-q-down]").forEach((btn) => {
      btn.addEventListener("click", () => moveQueueItem(Number(btn.dataset.qDown), 1));
    });
    listEl.querySelectorAll("[data-q-edit]").forEach((btn) => {
      btn.addEventListener("click", () => recallQueueItemToInput(btn.dataset.qEdit));
    });
    listEl.querySelectorAll("[data-q-del]").forEach((btn) => {
      btn.addEventListener("click", () => removeQueueItem(btn.dataset.qDel));
    });
  }

  function drainQueue() {
    if (aiState.streaming || !aiState.queue.length) return;
    const next = aiState.queue.shift();
    renderQueuePanel();
    if (next && next.text) {
      setTimeout(() => runStreamCommand(next.text), 100);
    }
  }

  function setStreaming(active) {
    aiState.streaming = active;
    const sendBtn = $("#ai-send-btn");
    const stopBtn = $("#ai-stop-btn");
    const steerBtn = $("#ai-steer-btn");
    if (sendBtn) sendBtn.textContent = active ? tr("入队") : tr("发送");
    if (stopBtn) stopBtn.hidden = !active;
    if (steerBtn) steerBtn.hidden = !active;
  }

  function submitOrQueueCommand(textOverride = null) {
    const inp = $("#ai-input");
    const text = (textOverride !== null ? textOverride : inp?.value || "").trim();
    if (!text) return;
    if (textOverride === null && inp) {
      inp.value = "";
      inp.style.height = "";
      aiState.inputHistIdx = -1;
      aiState.inputDraft = "";
    }
    if (aiState.streaming) {
      enqueueCommand(text);
      return;
    }
    runStreamCommand(text);
  }

  async function cancelCurrentCommand() {
    if (!aiState.streaming) return;
    const rid = aiState.activeReqId;
    try {
      if (rid) {
        await fetchJson("/api/ai/cancel", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ req_id: rid }),
        });
      }
    } catch {
      /* ignore */
    }
    // 给后端 600ms 正常收尾落盘 cancelled，如仍未结束再强断连接
    const ctrlRef = aiState.abortCtrl;
    setTimeout(() => {
      if (aiState.abortCtrl && aiState.abortCtrl === ctrlRef) {
        ctrlRef.abort();
      }
    }, 600);
  }

  function triggerQuickPrompt(quickId) {
    const q = QUICK_PROMPTS.find((x) => x.id === quickId);
    if (!q) return;
    let promptText = q.prompt;
    if (promptText === "__CURRENT_CTX__") {
      const ctx = getPortalContext();
      const vName = VIEW_LABELS[ctx.view] || ctx.view;
      if (ctx.selectedDevice?.table_name) {
        promptText = `请精查当前选中的设备 ${ctx.selectedDevice.name || ""}（${ctx.selectedDevice.table_name}[${ctx.selectedDevice.idx}]）的实时量测、质量状态、越限情况与近 6 小时走势，并给出评估。`;
      } else {
        promptText = `我现在停留在「${vName}」页面，请结合当前页面关注的真实数据，给出简明状态诊断与异常排查要点。`;
      }
    }
    submitOrQueueCommand(promptText);
  }

  async function runStreamCommand(text) {
    const clientReqId = `req_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 8)}`;
    aiState.activeReqId = clientReqId;
    aiState.activeStartedMs = Date.now();

    aiState.messages.push({ role: "user", content: text, req_id: clientReqId });
    const liveMsg = {
      role: "assistant",
      req_id: clientReqId,
      prompt: text,
      content: "",
      reasoning: "",
      trace: [],
      ui_actions: [],
      approvals: [],
      steers: [],
      status: "working",
      model: $("#ai-model-select")?.value || aiState.config?.model || "offline-harness",
      created_ms: aiState.activeStartedMs,
      _acked: false,
      _stageLabel: tr("处理中"),
      _elapsedMs: 0,
    };
    aiState.messages.push(liveMsg);

    // 同步向左侧历史栏顶部插入运行中占位项并选中
    const liveHistItem = {
      req_id: clientReqId,
      session_id: aiState.activeSessionId,
      prompt: text,
      steers: [],
      content: "",
      reasoning: "",
      trace: [],
      ui_actions: [],
      approvals: [],
      status: "working",
      model: liveMsg.model,
      created_ms: aiState.activeStartedMs,
      _localWorking: true,
    };
    aiState.historyItems = [liveHistItem, ...aiState.historyItems];
    aiState.selectedReqId = clientReqId;
    renderHistoryList();
    renderMessages();
    if (aiState.tab !== "log") renderResultPane();

    const listEl = $("#ai-msg-list");
    const lastBubble = listEl?.lastElementChild?.querySelector(".ai-bubble.assistant");
    const statusBar = $("#ai-live-status");
    const setStatus = (s) => {
      if (statusBar) statusBar.textContent = s;
    };

    const syncLiveToHistory = () => {
      liveHistItem.req_id = liveMsg.req_id;
      liveHistItem.session_id = aiState.activeSessionId;
      liveHistItem.content = liveMsg.content;
      liveHistItem.reasoning = liveMsg.reasoning;
      liveHistItem.trace = liveMsg.trace;
      liveHistItem.ui_actions = liveMsg.ui_actions;
      liveHistItem.approvals = liveMsg.approvals;
      liveHistItem.steers = liveMsg.steers;
      liveHistItem.status = liveMsg.status;
      liveHistItem.model = liveMsg.model;
    };

    const repaintLive = (isDone = false) => {
      liveMsg._elapsedMs = Date.now() - aiState.activeStartedMs;
      syncLiveToHistory();
      if (lastBubble) {
        lastBubble.innerHTML = renderAssistantBubbleInner(liveMsg, !isDone && aiState.streaming);
        bindDynamicEvents(lastBubble);
        if (listEl) listEl.scrollTop = listEl.scrollHeight;
      }
      if (aiState.tab !== "log" && aiState.selectedReqId === liveMsg.req_id) {
        renderResultPane();
      }
    };

    const ctrl = new AbortController();
    aiState.abortCtrl = ctrl;
    setStreaming(true);
    setStatus(tr("Harness 启动中…"));

    try {
      const modelOverride = $("#ai-model-select")?.value || "";
      const resp = await fetch("/api/ai/chat/stream", {
        method: "POST",
        headers: apiHeaders({ "Content-Type": "application/json", Accept: "text/event-stream" }),
        body: JSON.stringify({
          message: text,
          session_id: aiState.activeSessionId || null,
          req_id: clientReqId,
          ui_context: getPortalContext(),
          model: modelOverride || null,
        }),
        signal: ctrl.signal,
      });
      if (!resp.ok || !resp.body) {
        const errData = await resp.json().catch(() => ({}));
        throw new Error(errData.error || `HTTP ${resp.status}`);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buf = "";

      const handleEvent = (evName, dataStr) => {
        let data = {};
        try {
          data = JSON.parse(dataStr);
        } catch {
          return;
        }
        if (evName === "session") {
          liveMsg._acked = true;
          if (data.session_id) {
            aiState.activeSessionId = data.session_id;
            saveUiPrefs({ sessionId: aiState.activeSessionId });
          }
          if (data.req_id) {
            aiState.activeReqId = data.req_id;
            liveMsg.req_id = data.req_id;
            liveHistItem.req_id = data.req_id;
            aiState.selectedReqId = data.req_id;
          }
          if (data.model) liveMsg.model = data.model;
          repaintLive(false);
          renderHistoryList();
        } else if (evName === "status") {
          const stLabel = data.stage === "offline_harness" ? tr("离线巡检执行中…") : `${tr("推理与规划")} #${data.step || 1}`;
          liveMsg._stageLabel = stLabel;
          setStatus(stLabel);
          repaintLive(false);
        } else if (evName === "steer_applied") {
          liveMsg.steers = Array.isArray(data.steers) ? data.steers : [...liveMsg.steers, data.text].filter(Boolean);
          setStatus(`↳ ${tr("已吸收补充指令")}`);
          repaintLive(false);
          renderHistoryList();
        } else if (evName === "reasoning_delta") {
          liveMsg.reasoning += data.text || "";
          repaintLive(false);
        } else if (evName === "content_delta") {
          liveMsg.content += data.text || "";
          repaintLive(false);
        } else if (evName === "tool_start") {
          liveMsg._stageLabel = `${tr("调用工具")}: ${data.tool}`;
          setStatus(liveMsg._stageLabel);
          liveMsg.trace.push({ id: data.id, tool: data.tool, args: data.args, ok: true, pending_approval: false, ms: null });
          repaintLive(false);
        } else if (evName === "tool_result") {
          const idx = liveMsg.trace.findIndex((t) => t.tool === data.tool && t.ms === null);
          if (idx >= 0) liveMsg.trace[idx] = { ...liveMsg.trace[idx], ...data };
          else liveMsg.trace.push(data);
          repaintLive(false);
        } else if (evName === "approval_required") {
          liveMsg.approvals.push(data);
          setStatus(tr("等待值班员审批确认"));
          repaintLive(false);
        } else if (evName === "ui_actions") {
          for (const a of data.actions || []) liveMsg.ui_actions.push(a);
          repaintLive(false);
        } else if (evName === "cancelled") {
          liveMsg.id = data.message_id;
          liveMsg.status = "cancelled";
          if (Array.isArray(data.steers)) liveMsg.steers = data.steers;
          setStatus(tr("已中止"));
          repaintLive(true);
        } else if (evName === "error") {
          liveMsg.status = "error";
          liveMsg.content += `\n\n> **${tr("错误")}**：${data.message || tr("请求失败")}`;
          setStatus(tr("失败"));
          repaintLive(true);
        } else if (evName === "done") {
          liveMsg.id = data.message_id;
          liveMsg.status = "done";
          if (Array.isArray(data.steers)) liveMsg.steers = data.steers;
          setStatus(`${data.mode === "deepseek" ? data.model : tr("离线巡检")} · ${data.tools_used || 0} ${tr("次工具调用")}`);
          repaintLive(true);
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let sepIdx;
        while ((sepIdx = buf.indexOf("\n\n")) !== -1) {
          const block = buf.slice(0, sepIdx);
          buf = buf.slice(sepIdx + 2);
          let evName = "message";
          const dataLines = [];
          for (const rawLine of block.split("\n")) {
            const line = rawLine.replace(/\r$/, "");
            if (line.startsWith("event:")) evName = line.slice(6).trim();
            else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
          }
          if (dataLines.length) handleEvent(evName, dataLines.join("\n"));
        }
      }
      if (liveMsg.status === "working") liveMsg.status = "done";
    } catch (err) {
      if (err.name === "AbortError") {
        liveMsg.status = "cancelled";
        if (!liveMsg.content.includes("中止")) liveMsg.content += `\n\n> ${tr("已手动中止生成")}`;
        setStatus(tr("已中止"));
      } else {
        liveMsg.status = "error";
        liveMsg.content += `\n\n> **${tr("连接异常")}**：${err.message || err}`;
        setStatus(tr("异常"));
      }
    } finally {
      liveHistItem._localWorking = false;
      aiState.abortCtrl = null;
      aiState.activeReqId = "";
      setStreaming(false);
      repaintLive(true);
      await loadSessions(aiState.activeSessionId);
      await loadHistory(true);
      drainQueue();
    }
  }

  // =========================================================================
  // 弹窗开关与导出
  // =========================================================================
  async function openAssistant() {
    const modal = $("#ai-assistant-modal");
    if (!modal) return;
    aiState.open = true;
    modal.hidden = false;
    applyWindowLayout();
    updateContextBadge();
    await loadConfig();
    await loadSessions();
    await loadMessages(aiState.activeSessionId);
    await loadHistory(true);
    setTimeout(() => $("#ai-input")?.focus(), 40);
  }

  function closeAssistant() {
    const modal = $("#ai-assistant-modal");
    if (!modal) return;
    closeContextMenu();
    closeConfirm(false);
    aiState.open = false;
    modal.hidden = true;
  }

  function toggleAssistant() {
    if (aiState.open) closeAssistant();
    else openAssistant();
  }

  function exportMarkdown() {
    if (!aiState.messages.length) {
      window.ScadaExtras?.toast?.(tr("当前会话暂无内容"), "info");
      return;
    }
    const lines = [
      `# 南极秦岭站 SCADA AI 运维纪要`,
      `导出时间：${new Date().toLocaleString()}`,
      "",
    ];
    for (const m of aiState.messages) {
      lines.push(m.role === "user" ? `## 值班员\n\n${m.content}\n` : `## AI 运维副驾\n\n${m.content}\n`);
    }
    const content = lines.join("\n");
    const filename = `qinling-ai-notes-${new Date().toISOString().slice(0, 10)}.md`;
    if (typeof window.scadaExportFile === "function") {
      window.scadaExportFile({ title: "导出 AI 对话纪要", filename, content, mime: "text/markdown;charset=utf-8" });
      return;
    }
    const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  // =========================================================================
  // 初始化与全局事件绑定
  // =========================================================================
  function init() {
    const modal = $("#ai-assistant-modal");
    if (!modal) return;

    // 1. 窗口显隐、最大化、停靠、历史栏显隐
    $("#portal-ai-btn")?.addEventListener("click", () => toggleAssistant());
    $("#ai-close-btn")?.addEventListener("click", () => closeAssistant());
    $("#ai-backdrop")?.addEventListener("click", () => {
      if (!aiState.docked) closeAssistant();
    });
    $("#ai-dock-btn")?.addEventListener("click", () => setDocked(!aiState.docked));
    $("#ai-max-btn")?.addEventListener("click", () => setMaximized(!aiState.maximized));
    $("#ai-sidebar-toggle")?.addEventListener("click", () => {
      aiState.sidebarCollapsed = !aiState.sidebarCollapsed;
      saveUiPrefs({ sidebarCollapsed: aiState.sidebarCollapsed });
      applyWindowLayout();
    });
    $("#ai-export-btn")?.addEventListener("click", () => exportMarkdown());

    // 2. 日志 / 结果 / 分屏分页条与结果工具栏
    document.querySelectorAll(".ai-stage-tab").forEach((btn) => {
      btn.addEventListener("click", () => switchTab(btn.dataset.tab));
    });
    $("#ai-res-prev")?.addEventListener("click", () => stepResult(-1));
    $("#ai-res-next")?.addEventListener("click", () => stepResult(1));
    $("#ai-res-print")?.addEventListener("click", () => printCurrentResult());
    $("#ai-res-export")?.addEventListener("click", () => exportCurrentResultMarkdown());
    $("#ai-res-full")?.addEventListener("click", () => {
      aiState.resultFullscreen = !aiState.resultFullscreen;
      if (aiState.resultFullscreen && aiState.tab === "log") aiState.tab = "result";
      applyWindowLayout();
      renderResultPane();
    });

    // 3. 左侧历史栏筛选与操作
    $("#ai-hist-refresh-btn")?.addEventListener("click", () => loadHistory(true));
    $("#ai-hist-clear-btn")?.addEventListener("click", () => confirmClearHistory());
    $("#ai-hist-search")?.addEventListener("input", (e) => {
      aiState.filters.keyword = e.target.value || "";
      renderHistoryList();
      renderResultPane();
    });
    $("#ai-hist-time")?.addEventListener("change", (e) => {
      aiState.filters.time = e.target.value || "all";
      renderHistoryList();
      renderResultPane();
    });
    $("#ai-hist-status")?.addEventListener("change", (e) => {
      aiState.filters.status = e.target.value || "all";
      renderHistoryList();
      renderResultPane();
    });
    $("#ai-hist-reset-btn")?.addEventListener("click", () => {
      aiState.filters = { keyword: "", time: "all", status: "all" };
      const sInp = $("#ai-hist-search");
      const tSel = $("#ai-hist-time");
      const stSel = $("#ai-hist-status");
      if (sInp) sInp.value = "";
      if (tSel) tSel.value = "all";
      if (stSel) stSel.value = "all";
      renderHistoryList();
      renderResultPane();
    });

    // 4. 队列托盘控制
    $("#ai-queue-toggle")?.addEventListener("click", () => {
      aiState.queueCollapsed = !aiState.queueCollapsed;
      renderQueuePanel();
    });
    $("#ai-queue-clear-btn")?.addEventListener("click", () => {
      aiState.queue = [];
      renderQueuePanel();
    });

    // 5. 二次确认弹窗按钮
    $("#ai-confirm-cancel")?.addEventListener("click", () => closeConfirm(false));
    $("#ai-confirm-ok")?.addEventListener("click", () => closeConfirm(true));
    $("#ai-confirm-modal")?.addEventListener("click", (e) => {
      if (e.target === $("#ai-confirm-modal")) closeConfirm(false);
    });
    document.addEventListener("click", (e) => {
      const menu = $("#ai-ctx-menu");
      if (menu && !menu.hidden && !menu.contains(e.target)) closeContextMenu();
    });

    // 6. 快捷指令条
    const quickBar = $("#ai-quick-bar");
    if (quickBar) {
      quickBar.innerHTML = QUICK_PROMPTS.map(
        (q) => `<button type="button" class="ai-quick-chip" data-quick-id="${esc(q.id)}">${esc(tr(q.label))}</button>`
      ).join("");
      quickBar.querySelectorAll("[data-quick-id]").forEach((btn) => {
        btn.addEventListener("click", () => triggerQuickPrompt(btn.dataset.quickId));
      });
    }

    // 7. 会话切换/新建/删除（采用内置确认框替代浏览器原生 confirm）
    $("#ai-session-select")?.addEventListener("change", async (e) => {
      aiState.activeSessionId = e.target.value || "";
      saveUiPrefs({ sessionId: aiState.activeSessionId });
      await loadMessages(aiState.activeSessionId);
    });
    $("#ai-new-session-btn")?.addEventListener("click", async () => {
      const s = await fetchJson("/api/ai/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: "新运维会话" }),
      });
      await loadSessions(s.session_id);
      await loadMessages(s.session_id);
    });
    $("#ai-del-session-btn")?.addEventListener("click", async () => {
      if (!aiState.activeSessionId) return;
      const ok = await showConfirm({
        title: "删除当前会话",
        desc: "确定永久删除当前 AI 会话及其全部消息记录吗？此操作不可撤销。",
        okText: "确认删除",
        danger: true,
      });
      if (!ok) return;
      try {
        await fetchJson(`/api/ai/sessions/${encodeURIComponent(aiState.activeSessionId)}`, { method: "DELETE" });
        aiState.activeSessionId = "";
        await loadSessions();
        await loadMessages(aiState.activeSessionId);
        await loadHistory(true);
      } catch (err) {
        window.ScadaExtras?.toast?.(err.message || tr("删除会话失败"), "danger");
      }
    });

    // 8. 设置抽屉
    const settingsPane = $("#ai-settings-pane");
    const toggleSettings = (open) => {
      aiState.settingsOpen = open;
      if (settingsPane) settingsPane.hidden = !open;
      $("#ai-settings-btn")?.classList.toggle("active", open);
    };
    $("#ai-settings-btn")?.addEventListener("click", () => toggleSettings(!aiState.settingsOpen));
    $("#ai-cfg-close")?.addEventListener("click", () => toggleSettings(false));

    $("#ai-cfg-preset")?.addEventListener("change", (e) => {
      const v = e.target.value;
      const baseInp = $("#ai-cfg-base");
      const modelInp = $("#ai-cfg-model");
      if (v === "deepseek") {
        if (baseInp) baseInp.value = "https://api.deepseek.com";
        if (modelInp) modelInp.value = "deepseek-chat";
      } else if (v === "deepseek_r1") {
        if (baseInp) baseInp.value = "https://api.deepseek.com";
        if (modelInp) modelInp.value = "deepseek-reasoner";
      } else if (v === "ollama") {
        if (baseInp) baseInp.value = "http://127.0.0.1:11434/v1";
        if (modelInp) modelInp.value = "deepseek-r1:8b";
      } else if (v === "offline") {
        if (modelInp) modelInp.value = "offline-harness";
      }
    });

    $("#ai-cfg-test")?.addEventListener("click", async () => {
      const msgEl = $("#ai-cfg-msg");
      if (msgEl) {
        msgEl.textContent = tr("测试连接中…");
        msgEl.className = "ai-cfg-msg";
      }
      try {
        const res = await fetchJson("/api/ai/test", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            base_url: $("#ai-cfg-base")?.value || "",
            api_key: $("#ai-cfg-key")?.value || "",
            model: $("#ai-cfg-model")?.value || "",
          }),
        });
        if (msgEl) {
          msgEl.textContent = res.ok
            ? `${tr("连通成功")} (${res.mode} · ${res.latency_ms ?? 0}ms)`
            : `${tr("连通失败")}: ${res.message || ""}`;
          msgEl.className = `ai-cfg-msg ${res.ok ? "ok" : "danger"}`;
        }
      } catch (err) {
        if (msgEl) {
          msgEl.textContent = `${tr("连通失败")}: ${err.message}`;
          msgEl.className = "ai-cfg-msg danger";
        }
      }
    });

    settingsPane?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const msgEl = $("#ai-cfg-msg");
      try {
        const payload = {
          base_url: $("#ai-cfg-base")?.value || "",
          model: $("#ai-cfg-model")?.value || "",
          max_steps: Number($("#ai-cfg-steps")?.value || 8),
          allow_control: Boolean($("#ai-cfg-allow-ctrl")?.checked),
        };
        const rawKey = ($("#ai-cfg-key")?.value || "").trim();
        if (rawKey) payload.api_key = rawKey;
        await fetchJson("/api/ai/config", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        await loadConfig();
        if (msgEl) {
          msgEl.textContent = tr("配置已保存");
          msgEl.className = "ai-cfg-msg ok";
        }
      } catch (err) {
        if (msgEl) {
          msgEl.textContent = err.message || tr("保存失败");
          msgEl.className = "ai-cfg-msg danger";
        }
      }
    });

    // 9. 发送 / 入队 / 插入当前 / 中止 / 输入框历史翻查（↑/↓）
    $("#ai-send-btn")?.addEventListener("click", () => submitOrQueueCommand());
    $("#ai-steer-btn")?.addEventListener("click", () => {
      const inp = $("#ai-input");
      const val = (inp?.value || "").trim();
      if (!val) return;
      if (inp) {
        inp.value = "";
        inp.style.height = "";
      }
      steerCommandNow(val);
    });
    $("#ai-stop-btn")?.addEventListener("click", () => cancelCurrentCommand());

    const inputEl = $("#ai-input");
    inputEl?.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && aiState.streaming) {
        e.preventDefault();
        const val = (inputEl.value || "").trim();
        if (val) {
          inputEl.value = "";
          steerCommandNow(val);
        }
        return;
      }
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        submitOrQueueCommand();
        return;
      }
      // 输入框单行时 ↑/↓ 快速翻查历史指令
      const isSingleLine = !inputEl.value.includes("\n");
      if (isSingleLine && (e.key === "ArrowUp" || e.key === "ArrowDown") && aiState.historyItems.length) {
        const prompts = aiState.historyItems.map((x) => x.prompt).filter(Boolean);
        if (!prompts.length) return;
        if (e.key === "ArrowUp") {
          e.preventDefault();
          if (aiState.inputHistIdx < 0) aiState.inputDraft = inputEl.value;
          aiState.inputHistIdx = Math.min(prompts.length - 1, aiState.inputHistIdx + 1);
          inputEl.value = prompts[aiState.inputHistIdx];
        } else if (e.key === "ArrowDown" && aiState.inputHistIdx >= 0) {
          e.preventDefault();
          aiState.inputHistIdx -= 1;
          inputEl.value = aiState.inputHistIdx < 0 ? aiState.inputDraft : prompts[aiState.inputHistIdx];
        }
      }
    });

    // 10. 全局快捷键（Alt+1/2/S 切分页、Alt+←/→ 翻结果、Esc 关菜单/确认/全屏/窗口）
    document.addEventListener("keydown", (e) => {
      if (!aiState.open) return;
      if (e.key === "Escape") {
        if (!$("#ai-confirm-modal")?.hidden) {
          closeConfirm(false);
          return;
        }
        if (!$("#ai-ctx-menu")?.hidden) {
          closeContextMenu();
          return;
        }
        if (aiState.resultFullscreen) {
          aiState.resultFullscreen = false;
          applyWindowLayout();
          return;
        }
        if (!aiState.docked) closeAssistant();
        return;
      }
      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        if (e.key === "1") { e.preventDefault(); switchTab("log"); }
        else if (e.key === "2") { e.preventDefault(); switchTab("result"); }
        else if (e.key.toLowerCase() === "s") { e.preventDefault(); switchTab("split"); }
        else if (e.key === "ArrowLeft") { e.preventDefault(); stepResult(-1); }
        else if (e.key === "ArrowRight") { e.preventDefault(); stepResult(1); }
      }
    });

    // 11. 监听主画面主题与上下文切换，确保风格 100% 同步
    const themeObserver = new MutationObserver(() => {
      if (aiState.open) requestAnimationFrame(updateSidebarIndicator);
    });
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    window.addEventListener("scada:contextchange", () => {
      if (aiState.open) updateContextBadge();
    });

    bindWindowInteractions();
    applyWindowLayout();
    loadConfig();

    window.ScadaAiAssistant = {
      open: openAssistant,
      close: closeAssistant,
      toggle: toggleAssistant,
      switchTab,
      enqueue: enqueueCommand,
      steer: steerCommandNow,
      getClientId: () => CLIENT_ID,
      ask: (prompt) => {
        if (!aiState.open) openAssistant().then(() => submitOrQueueCommand(prompt));
        else submitOrQueueCommand(prompt);
      },
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
