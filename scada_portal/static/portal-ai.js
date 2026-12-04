"use strict";

/**
 * 南极秦岭站 SCADA AI 运维助手弹窗（DeepSeek + 受控 Agent Harness）。
 * - 原生 SSE 流式解析：思考链（DeepSeek-R1 reasoning_content）+ 工具执行轨迹 + 回复正文
 * - 三级工控安全审批门禁（Human-in-the-Loop）：运维写与高危控调必须人工点击批准
 * - 界面双向联动：自动感知当前视图/选中设备，回复底部支持一键跳转视图/定位设备/开弹窗
 * - 支持弹窗居中态与右侧停靠副驾态一键切换、多会话管理、配置与连通性测试、导出纪要
 */
(() => {
  const $ = (sel, root = document) => root.querySelector(sel);
  const tr = (text) => (window.ScadaI18n?.translateText ? window.ScadaI18n.translateText(text) : text);

  const PREF_KEY = "scada.ai.ui.v1";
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

  /** 安全轻量 Markdown 渲染器（零外部依赖，先转义再格式化，防 XSS）。 */
  function renderMarkdown(rawText) {
    const src = String(rawText || "").replace(/\r\n/g, "\n");
    if (!src.trim()) return "";

    // 提取围栏代码块避免被内联规则破坏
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
      if (/^\u0000CODEBLOCK_(\d+)\u0000$/.test(trim)) {
        html.push(trim);
        i += 1;
        continue;
      }
      // 标题
      const hm = /^(#{1,4})\s+(.*)$/.exec(trim);
      if (hm) {
        const lvl = Math.min(4, hm[1].length + 1);
        html.push(`<h${lvl} class="ai-md-h">${formatInline(hm[2])}</h${lvl}>`);
        i += 1;
        continue;
      }
      // 引用块
      if (trim.startsWith(">")) {
        const qLines = [];
        while (i < lines.length && lines[i].trim().startsWith(">")) {
          qLines.push(formatInline(lines[i].trim().replace(/^>\s?/, "")));
          i += 1;
        }
        html.push(`<blockquote class="ai-md-quote">${qLines.join("<br/>")}</blockquote>`);
        continue;
      }
      // Markdown 表格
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
      // 无序/有序列表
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
      // 普通段落
      const pLines = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        !/^(#{1,4}\s|>|[-*•]\s|\d+\.\s|\u0000CODEBLOCK_)/.test(lines[i].trim()) &&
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

  const aiState = {
    open: false,
    docked: Boolean(loadUiPrefs().docked),
    settingsOpen: false,
    streaming: false,
    abortCtrl: null,
    config: null,
    sessions: [],
    activeSessionId: loadUiPrefs().sessionId || "",
    messages: [],
  };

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

  async function fetchJson(url, opts = {}) {
    const resp = await fetch(url, opts);
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || `HTTP ${resp.status}`);
    }
    return data;
  }

  async function loadConfig() {
    try {
      const cfg = await fetchJson("/api/ai/config");
      aiState.config = cfg;
      updateHeaderStatusDot();
      const modelSel = $("#ai-model-select");
      if (modelSel) {
        modelSel.innerHTML = (cfg.available_models || [])
          .map((m) => `<option value="${esc(m.id)}">${esc(tr(m.label))}</option>`)
          .join("");
        modelSel.value = cfg.model || "deepseek-chat";
      }
      // 同步设置抽屉字段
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
      const res = await fetchJson("/api/ai/sessions?limit=30");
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
        const isUser = m.role === "user";
        if (isUser) {
          return `<div class="ai-msg user"><div class="ai-bubble user">${esc(m.content).replace(/\n/g, "<br/>")}</div></div>`;
        }
        return (
          `<div class="ai-msg assistant" data-msg-id="${esc(m.id || "")}">` +
          `<div class="ai-bubble assistant">` +
          renderReasoningHtml(m.reasoning, false) +
          renderTraceHtml(m.trace) +
          renderApprovalsHtml(m.approvals) +
          `<div class="ai-md-body">${renderMarkdown(m.content)}</div>` +
          renderUiActionsHtml(m.ui_actions) +
          `</div>` +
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
          const act = JSON.parse(btn.dataset.aiNav || "{}");
          executeUiAction(act);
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
  }

  function executeUiAction(act) {
    const bridge = window.ScadaPortalBridge;
    if (!bridge || !act) return;
    if (act.action === "view" && act.view) {
      bridge.navigate(act.view);
    } else if (act.action === "device" && act.table_name && act.idx != null) {
      bridge.openDevice(act.table_name, Number(act.idx));
    } else if (act.action === "weather") {
      bridge.openWeather();
    } else if (act.action === "monthly_archive") {
      bridge.openMonthlyArchive();
    }
    // 居中弹窗态点击跳转时自动转为右侧停靠，方便边看大屏边对照 AI 结论
    if (!aiState.docked) {
      setDocked(true);
    }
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
      // 更新本地消息里的审批状态
      for (const m of aiState.messages) {
        if (Array.isArray(m.approvals)) {
          for (const ap of m.approvals) {
            if (ap.approval_id === approvalId) {
              ap.status = res.approval?.status || (decision === "approve" ? "approved" : "rejected");
            }
          }
        }
      }
      if (aiState.activeSessionId) {
        await loadMessages(aiState.activeSessionId);
      } else {
        renderMessages();
      }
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
    sendMessage(promptText);
  }

  function setStreaming(active) {
    aiState.streaming = active;
    const sendBtn = $("#ai-send-btn");
    const stopBtn = $("#ai-stop-btn");
    if (sendBtn) sendBtn.hidden = active;
    if (stopBtn) stopBtn.hidden = !active;
  }

  async function sendMessage(textOverride = null) {
    if (aiState.streaming) return;
    const inp = $("#ai-input");
    const text = (textOverride !== null ? textOverride : inp?.value || "").trim();
    if (!text) return;
    if (textOverride === null && inp) {
      inp.value = "";
      inp.style.height = "";
    }

    // 推入用户消息和流式占位助手消息
    aiState.messages.push({ role: "user", content: text });
    const liveMsg = {
      role: "assistant",
      content: "",
      reasoning: "",
      trace: [],
      ui_actions: [],
      approvals: [],
    };
    aiState.messages.push(liveMsg);
    renderMessages();

    const listEl = $("#ai-msg-list");
    const lastBubble = listEl?.lastElementChild?.querySelector(".ai-bubble.assistant");
    const statusBar = $("#ai-live-status");
    const setStatus = (s) => {
      if (statusBar) statusBar.textContent = s;
    };

    const repaintLive = () => {
      if (!lastBubble) return;
      lastBubble.innerHTML =
        renderReasoningHtml(liveMsg.reasoning, Boolean(aiState.streaming && !liveMsg.content)) +
        renderTraceHtml(liveMsg.trace) +
        renderApprovalsHtml(liveMsg.approvals) +
        `<div class="ai-md-body">${renderMarkdown(liveMsg.content)}${aiState.streaming ? '<span class="ai-cursor"></span>' : ""}</div>` +
        renderUiActionsHtml(liveMsg.ui_actions);
      bindDynamicEvents(lastBubble);
      if (listEl) listEl.scrollTop = listEl.scrollHeight;
    };

    const ctrl = new AbortController();
    aiState.abortCtrl = ctrl;
    setStreaming(true);
    setStatus(tr("Harness 启动中…"));

    try {
      const modelOverride = $("#ai-model-select")?.value || "";
      const resp = await fetch("/api/ai/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({
          message: text,
          session_id: aiState.activeSessionId || null,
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
          aiState.activeSessionId = data.session_id || aiState.activeSessionId;
          saveUiPrefs({ sessionId: aiState.activeSessionId });
        } else if (evName === "status") {
          const stLabel = data.stage === "offline_harness" ? tr("离线巡检执行中…") : `${tr("推理与规划")} #${data.step || 1}`;
          setStatus(stLabel);
        } else if (evName === "reasoning_delta") {
          liveMsg.reasoning += data.text || "";
          repaintLive();
        } else if (evName === "content_delta") {
          liveMsg.content += data.text || "";
          repaintLive();
        } else if (evName === "tool_start") {
          setStatus(`${tr("调用工具")}: ${data.tool}`);
          liveMsg.trace.push({ id: data.id, tool: data.tool, args: data.args, ok: true, pending_approval: false, ms: null });
          repaintLive();
        } else if (evName === "tool_result") {
          const idx = liveMsg.trace.findIndex((t) => t.tool === data.tool && t.ms === null);
          if (idx >= 0) {
            liveMsg.trace[idx] = { ...liveMsg.trace[idx], ...data };
          } else {
            liveMsg.trace.push(data);
          }
          repaintLive();
        } else if (evName === "approval_required") {
          liveMsg.approvals.push(data);
          setStatus(tr("等待值班员审批确认"));
          repaintLive();
        } else if (evName === "ui_actions") {
          for (const a of data.actions || []) liveMsg.ui_actions.push(a);
          repaintLive();
        } else if (evName === "error") {
          liveMsg.content += `\n\n> **${tr("错误")}**：${data.message || tr("请求失败")}`;
          repaintLive();
        } else if (evName === "done") {
          liveMsg.id = data.message_id;
          setStatus(`${data.mode === "deepseek" ? data.model : tr("离线巡检")} · ${data.tools_used || 0} ${tr("次工具调用")}`);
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
      await loadSessions(aiState.activeSessionId);
    } catch (err) {
      if (err.name === "AbortError") {
        liveMsg.content += `\n\n> ${tr("已手动中止生成")}`;
        setStatus(tr("已中止"));
      } else {
        liveMsg.content += `\n\n> **${tr("连接异常")}**：${err.message || err}`;
        setStatus(tr("异常"));
      }
    } finally {
      aiState.abortCtrl = null;
      setStreaming(false);
      repaintLive();
    }
  }

  function setDocked(docked) {
    aiState.docked = Boolean(docked);
    saveUiPrefs({ docked: aiState.docked });
    const modal = $("#ai-assistant-modal");
    if (modal) {
      modal.classList.toggle("is-docked", aiState.docked);
    }
    const dockBtn = $("#ai-dock-btn");
    if (dockBtn) {
      dockBtn.classList.toggle("active", aiState.docked);
      dockBtn.title = aiState.docked ? tr("切换为居中弹窗") : tr("停靠右侧（边看大屏边问 AI）");
    }
  }

  async function openAssistant() {
    const modal = $("#ai-assistant-modal");
    if (!modal) return;
    aiState.open = true;
    modal.hidden = false;
    setDocked(aiState.docked);
    updateContextBadge();
    await loadConfig();
    await loadSessions();
    await loadMessages(aiState.activeSessionId);
    setTimeout(() => $("#ai-input")?.focus(), 40);
  }

  function closeAssistant() {
    const modal = $("#ai-assistant-modal");
    if (!modal) return;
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
    const blob = new Blob([lines.join("\n")], { type: "text/markdown;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `qinling-ai-notes-${new Date().toISOString().slice(0, 10)}.md`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  }

  function init() {
    const modal = $("#ai-assistant-modal");
    if (!modal) return;

    // 顶栏按钮与快捷打开
    $("#portal-ai-btn")?.addEventListener("click", () => toggleAssistant());
    $("#ai-close-btn")?.addEventListener("click", () => closeAssistant());
    $("#ai-backdrop")?.addEventListener("click", () => {
      if (!aiState.docked) closeAssistant();
    });
    $("#ai-dock-btn")?.addEventListener("click", () => setDocked(!aiState.docked));
    $("#ai-export-btn")?.addEventListener("click", () => exportMarkdown());

    // 快捷场景条
    const quickBar = $("#ai-quick-bar");
    if (quickBar) {
      quickBar.innerHTML = QUICK_PROMPTS.map(
        (q) => `<button type="button" class="ai-quick-chip" data-quick-id="${esc(q.id)}">${esc(tr(q.label))}</button>`
      ).join("");
      quickBar.querySelectorAll("[data-quick-id]").forEach((btn) => {
        btn.addEventListener("click", () => triggerQuickPrompt(btn.dataset.quickId));
      });
    }

    // 会话切换/新建/删除（不可逆删除先弹窗确认）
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
      const ok = window.confirm(tr("确定删除当前 AI 对话会话及其记录？"));
      if (!ok) return;
      await fetchJson(`/api/ai/sessions/${encodeURIComponent(aiState.activeSessionId)}`, { method: "DELETE" });
      aiState.activeSessionId = "";
      await loadSessions();
      await loadMessages(aiState.activeSessionId);
    });

    // 设置抽屉开关与保存/连通性测试
    const settingsPane = $("#ai-settings-pane");
    const toggleSettings = (force) => {
      aiState.settingsOpen = typeof force === "boolean" ? force : !aiState.settingsOpen;
      if (settingsPane) settingsPane.hidden = !aiState.settingsOpen;
      $("#ai-settings-btn")?.classList.toggle("active", aiState.settingsOpen);
    };
    $("#ai-settings-btn")?.addEventListener("click", () => toggleSettings());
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
        if (modelInp) modelInp.value = "deepseek-r1:14b";
      } else if (v === "offline") {
        if (modelInp) modelInp.value = "offline-harness";
      }
    });

    $("#ai-cfg-test")?.addEventListener("click", async () => {
      const stEl = $("#ai-cfg-msg");
      if (stEl) stEl.textContent = tr("测试连通中…");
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
        if (stEl) {
          stEl.className = `ai-cfg-msg ${res.ok ? "ok" : "danger"}`;
          stEl.textContent = res.ok
            ? `${tr("连通成功")} (${res.latency_ms ?? 0} ms)`
            : (res.message || tr("连通失败"));
        }
      } catch (err) {
        if (stEl) {
          stEl.className = "ai-cfg-msg danger";
          stEl.textContent = err.message;
        }
      }
    });

    $("#ai-cfg-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const stEl = $("#ai-cfg-msg");
      try {
        await fetchJson("/api/ai/config", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            base_url: $("#ai-cfg-base")?.value || "",
            api_key: $("#ai-cfg-key")?.value || undefined,
            model: $("#ai-cfg-model")?.value || "deepseek-chat",
            max_steps: Number($("#ai-cfg-steps")?.value || 8),
            allow_control: Boolean($("#ai-cfg-allow-ctrl")?.checked),
          }),
        });
        await loadConfig();
        if (stEl) {
          stEl.className = "ai-cfg-msg ok";
          stEl.textContent = tr("配置已保存");
        }
      } catch (err) {
        if (stEl) {
          stEl.className = "ai-cfg-msg danger";
          stEl.textContent = err.message;
        }
      }
    });

    // 发送与中止
    $("#ai-send-btn")?.addEventListener("click", () => sendMessage());
    $("#ai-stop-btn")?.addEventListener("click", () => aiState.abortCtrl?.abort());
    $("#ai-input")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      }
    });

    // 视图切换时自动更新弹窗上下文胶囊
    document.addEventListener("scada:view-change", () => updateContextBadge());

    // 全局快捷键 Ctrl+J 呼出 / Esc 关闭
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        toggleAssistant();
        return;
      }
      if (e.key === "Escape" && aiState.open && !document.querySelector("dialog[open]")) {
        e.preventDefault();
        closeAssistant();
      }
    });

    // 首屏静默拉一次配置以点亮顶栏状态点
    loadConfig();

    window.ScadaAiAssistant = {
      open: openAssistant,
      close: closeAssistant,
      toggle: toggleAssistant,
      ask: (prompt) => {
        openAssistant().then(() => sendMessage(prompt));
      },
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
