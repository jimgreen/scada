// 使用本机 Chrome CDP + Node.js v24 原生 WebSocket 批量采集 SCADA 双端真实高清操作截图
// 支持可选命令行参数按文件名或前缀过滤（如：node tools/capture_manual_shots.mjs lab）
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const OUT_DIR = "D:\\codex\\scada\\docs\\manual_shots";
const PORT = 9240 + Math.floor(Math.random() * 400);
const VIEW_W = 1360;
const VIEW_H = 820;

fs.mkdirSync(OUT_DIR, { recursive: true });
const userDir = fs.mkdtempSync(path.join(os.tmpdir(), "scada-cdp-"));

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitForDevTools(port, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/list`);
      if (res.ok) {
        const list = await res.json();
        const page = list.find((t) => t.type === "page" && t.webSocketDebuggerUrl);
        if (page) return page.webSocketDebuggerUrl;
      }
    } catch {}
    await sleep(250);
  }
  throw new Error("Chrome DevTools 未在超时内就绪");
}

class CdpClient {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.seq = 0;
    this.pending = new Map();
    this.ready = new Promise((resolve, reject) => {
      this.ws.addEventListener("open", resolve, { once: true });
      this.ws.addEventListener("error", reject, { once: true });
    });
    this.ws.addEventListener("message", (ev) => {
      const msg = JSON.parse(String(ev.data));
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
        else resolve(msg.result);
      }
    });
  }
  async send(method, params = {}) {
    await this.ready;
    const id = ++this.seq;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  close() {
    try { this.ws.close(); } catch {}
  }
}

const chrome = spawn(
  CHROME,
  [
    "--headless=new",
    `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${userDir}`,
    "--use-gl=angle",
    "--use-angle=swiftshader",
    "--enable-webgl",
    "--ignore-gpu-blocklist",
    "--hide-scrollbars",
    `--window-size=${VIEW_W},${VIEW_H}`,
    "about:blank",
  ],
  { stdio: "ignore" }
);

const SHOTS = [
  // =========================================================================
  // 一、全功能界面总览截图（20 张，用于第 3、4 章功能说明）
  // =========================================================================
  { file: "01_home.jpg", url: "http://127.0.0.1:8981/", wait: 2200 },
  { file: "02_cockpit.jpg", url: "http://127.0.0.1:8981/cockpit", wait: 2000 },
  { file: "03_weather_dialog.jpg", url: "http://127.0.0.1:8981/cockpit", wait: 1500, afterJs: `document.querySelector('#topbar-weather-pill')?.click();`, afterWait: 600 },
  { file: "04_dispatch.jpg", url: "http://127.0.0.1:8981/dispatch", wait: 2000 },
  { file: "05_energyflow.jpg", url: "http://127.0.0.1:8981/energy-flow", wait: 1800 },
  { file: "06_scene3d.jpg", url: "http://127.0.0.1:8981/scene3d", wait: 3400, afterJs: `document.querySelector('[data-s3d-cam="station"]')?.click();`, afterWait: 1000 },
  { file: "07_statistics_bar.jpg", url: "http://127.0.0.1:8981/statistics", wait: 1800 },
  { file: "08_statistics_sankey.jpg", url: "http://127.0.0.1:8981/statistics", wait: 1600, afterJs: `document.querySelector('[data-st-mode="sankey"]')?.click();`, afterWait: 500 },
  { file: "09_analytics_gen.jpg", url: "http://127.0.0.1:8981/analytics", wait: 2000 },
  { file: "10_analytics_storage.jpg", url: "http://127.0.0.1:8981/analytics", wait: 1500, afterJs: `document.querySelector('[data-an-tab="storage"]')?.click();`, afterWait: 800 },
  { file: "11_analytics_multi.jpg", url: "http://127.0.0.1:8981/analytics", wait: 1600, afterJs: `document.querySelector('[data-an-tab="multi"]')?.click();`, waitExpr: `document.querySelectorAll('#an-multi-list canvas').length >= 4`, afterWait: 600 },
  { file: "12_powerflow.jpg", url: "http://127.0.0.1:8981/powerflow", wait: 2200 },
  { file: "13_devices.jpg", url: "http://127.0.0.1:8981/devices", wait: 2200 },
  { file: "14_alarms.jpg", url: "http://127.0.0.1:8981/alarms", wait: 1600 },
  { file: "15_comm_overview.jpg", url: "http://127.0.0.1:8981/comm", wait: 1600 },
  { file: "16_comm_completeness.jpg", url: "http://127.0.0.1:8981/comm", wait: 1400, afterJs: `document.querySelector('[data-comm-tab="completeness"]')?.click();`, waitExpr: `document.querySelectorAll('#comm-comp-wrap .comm-heat-cell').length > 0`, afterWait: 500 },
  { file: "17_logs.jpg", url: "http://127.0.0.1:8981/logs", wait: 1800 },
  { file: "18_scdfe_d_overview.jpg", url: "http://127.0.0.1:8980/", wait: 1800 },
  { file: "19_scdfe_d_measurements.jpg", url: "http://127.0.0.1:8980/measurements", wait: 2000 },
  { file: "20_scdfe_d_controls.jpg", url: "http://127.0.0.1:8980/controls", wait: 1800 },

  // =========================================================================
  // 二、第 5 章 8 大实战示例教学逐步骤操作截图（30 张，每步一一对应）
  // =========================================================================

  // 示例 1：按年 -> 按月 -> 按日逐级下钻电量核对、峰荷绿电与能流桑基（4 步）
  {
    file: "lab1_s1_year.jpg",
    url: "http://127.0.0.1:8981/statistics",
    wait: 1600,
    quality: 78,
    afterJs: `document.querySelector('[data-st-period="year"]')?.click();`,
    afterWait: 900,
  },
  {
    file: "lab1_s2_month.jpg",
    url: "http://127.0.0.1:8981/statistics",
    wait: 1600,
    quality: 78,
    afterJs: `document.querySelector('[data-st-period="month"]')?.click();`,
    afterWait: 900,
  },
  {
    file: "lab1_s3_day_peak.jpg",
    url: "http://127.0.0.1:8981/statistics",
    wait: 1600,
    quality: 78,
    afterJs: `document.querySelector('[data-st-period="day"]')?.click(); setTimeout(() => document.querySelector('[data-st-mode="peak"]')?.click(), 350);`,
    afterWait: 1000,
  },
  {
    file: "lab1_s4_sankey_csv.jpg",
    url: "http://127.0.0.1:8981/statistics",
    wait: 1600,
    quality: 78,
    afterJs: `
      document.querySelector('[data-st-mode="sankey"]')?.click();
      const btn = document.querySelector('#st-export-csv');
      if (btn) btn.style.boxShadow = '0 0 0 3px #f59e0b';
    `,
    afterWait: 700,
  },
  {
    file: "lab1_s5_monthly_archive.jpg",
    url: "http://127.0.0.1:8981/statistics",
    wait: 1600,
    quality: 78,
    afterJs: `
      document.querySelector('#st-compare-yoy')?.click();
      setTimeout(() => {
        document.querySelector('#st-monthly-btn')?.click();
      }, 400);
    `,
    waitExpr: `document.querySelectorAll('#ma-tbody tr').length > 0 && !document.querySelector('#ma-tbody').textContent.includes('—')`,
    afterWait: 500,
  },

  // 示例 2：南极气象单字段补录与暴雪覆冰推演（4 步，仅界面预览不写库）
  {
    file: "lab2_s1_open.jpg",
    url: "http://127.0.0.1:8981/cockpit",
    wait: 1500,
    quality: 78,
    afterJs: `document.querySelector('#topbar-weather-pill')?.click();`,
    afterWait: 600,
  },
  {
    file: "lab2_s2_single_field.jpg",
    url: "http://127.0.0.1:8981/cockpit",
    wait: 1500,
    quality: 78,
    afterJs: `
      document.querySelector('#topbar-weather-pill')?.click();
      setTimeout(() => {
        const inp = document.querySelector('#wx-temp');
        if (inp) {
          inp.value = '-25';
          inp.dispatchEvent(new Event('input', { bubbles: true }));
          inp.dispatchEvent(new Event('change', { bubbles: true }));
          inp.style.boxShadow = '0 0 0 2px #38bdf8';
        }
      }, 250);
    `,
    afterWait: 800,
  },
  {
    file: "lab2_s3_blizzard.jpg",
    url: "http://127.0.0.1:8981/cockpit",
    wait: 1600,
    quality: 78,
    afterJs: `
      document.querySelector('#topbar-weather-pill')?.click();
      setTimeout(() => {
        document.querySelector('[data-wx-mode="manual"]')?.click();
        setTimeout(() => {
          document.querySelector('[data-wx-preset="blizzard_icing"]')?.click();
        }, 120);
      }, 260);
    `,
    waitExpr: `document.querySelector('#wx-temp')?.value && Number(document.querySelector('#wx-temp').value) < -20`,
    afterWait: 500,
  },
  {
    file: "lab2_s4_restore.jpg",
    url: "http://127.0.0.1:8981/cockpit",
    wait: 1500,
    quality: 78,
    afterJs: `
      document.querySelector('#topbar-weather-pill')?.click();
      setTimeout(() => {
        const btn = document.querySelector('#wx-reset-live');
        if (btn) btn.style.boxShadow = '0 0 0 3px #10b981';
      }, 250);
    `,
    afterWait: 700,
  },

  // 示例 3：潮流图巡检 -> 悬停微趋势 -> 设备图改限值 -> 同比与多设备曲线对比（4 步）
  {
    file: "lab3_s1_pf_zoom.jpg",
    url: "http://127.0.0.1:8981/powerflow",
    wait: 2400,
    quality: 78,
    afterJs: `
      document.querySelector('#pf-zoom-in')?.click();
      setTimeout(() => {
        const devEl = document.querySelector('#pf-stage svg use[dev-id], #pf-stage svg text[dev-id]');
        if (devEl) {
          const r = devEl.getBoundingClientRect();
          devEl.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: Math.max(360, r.left + 8), clientY: Math.max(220, r.top + 8) }));
        }
      }, 450);
    `,
    waitExpr: `document.querySelector('#pf-dev-popover') && !document.querySelector('#pf-dev-popover').hidden`,
    afterWait: 500,
  },
  {
    file: "lab3_s2_pf_microtrend.jpg",
    url: "http://127.0.0.1:8981/powerflow",
    wait: 2400,
    quality: 78,
    afterJs: `
      const all = [...document.querySelectorAll('#pf-stage svg #Measurement_Layer g.mg[dev] text')];
      const target = all.find((el) => {
        const mv = el.querySelector('tspan.mv[mt]');
        return mv && mv.textContent && !mv.textContent.includes('--');
      }) || all[0];
      if (target) {
        const r = target.getBoundingClientRect();
        target.dispatchEvent(new MouseEvent('mousemove', { bubbles: true, clientX: Math.max(380, r.left + 12), clientY: Math.max(240, r.top + 8) }));
      }
    `,
    waitExpr: `document.querySelector('#pf-meas-popover') && !document.querySelector('#pf-meas-popover').hidden`,
    afterWait: 900,
  },
  {
    file: "lab3_s3_dev_limit.jpg",
    url: "http://127.0.0.1:8981/devices",
    wait: 2200,
    quality: 78,
    afterJs: `
      const s = document.querySelector('#dev-search');
      if (s) { s.value = '风电'; s.dispatchEvent(new Event('input', { bubbles: true })); }
      setTimeout(() => {
        document.querySelector('#dev-list .dev-item')?.click();
      }, 300);
    `,
    waitExpr: `document.querySelector('#dev-metric-grid .m-limit-btn') !== null`,
    afterWait: 300,
    postJs: `document.querySelector('#dev-metric-grid .m-limit-btn')?.click();`,
    postWait: 500,
  },
  {
    file: "lab3_s4_dev_compare.jpg",
    url: "http://127.0.0.1:8981/devices",
    wait: 2200,
    quality: 78,
    afterJs: `
      const pvTab = [...document.querySelectorAll('#dev-cat-tabs button')].find((b) => b.textContent.includes('光伏'));
      if (pvTab) pvTab.click();
      setTimeout(() => {
        const items = [...document.querySelectorAll('#dev-list .dev-item')];
        if (items[0]) items[0].click();
        setTimeout(() => {
          const prev = document.querySelector('#trend-compare-prev');
          if (prev && !prev.checked) prev.click();
          document.querySelector('#dev-add-compare')?.click();
          if (items[1]) items[1].click();
          setTimeout(() => document.querySelector('#dev-add-compare')?.click(), 350);
        }, 550);
      }, 350);
    `,
    afterWait: 1800,
  },

  // 示例 4：3D 站区极夜巡检 -> 储能抽屉 -> 氢储工艺均衡 -> 多测点小多图联动十字准星（4 步）
  {
    file: "lab4_s1_3d_night.jpg",
    url: "http://127.0.0.1:8981/scene3d",
    wait: 3400,
    quality: 78,
    afterJs: `
      document.querySelector('#portal-nav [data-view="scene3d"]')?.click();
      setTimeout(() => {
        document.querySelector('[data-s3d-day="night"]')?.click();
        document.querySelector('[data-s3d-cam="overview"]')?.click();
      }, 900);
    `,
    waitExpr: `document.querySelector('#s3d-canvas-host canvas') !== null`,
    afterWait: 1800,
  },
  {
    file: "lab4_s2_3d_bess.jpg",
    url: "http://127.0.0.1:8981/scene3d",
    wait: 3400,
    quality: 78,
    afterJs: `document.querySelector('[data-s3d-cam="bess"]')?.click();`,
    afterWait: 1100,
  },
  {
    file: "lab4_s3_an_h2bess.jpg",
    url: "http://127.0.0.1:8981/analytics",
    wait: 1600,
    quality: 78,
    afterJs: `document.querySelector('[data-an-tab="storage"]')?.click();`,
    afterWait: 900,
  },
  {
    file: "lab4_s4_an_multi_crosshair.jpg",
    url: "http://127.0.0.1:8981/analytics",
    wait: 1600,
    quality: 78,
    afterJs: `document.querySelector('[data-an-tab="multi"]')?.click();`,
    waitExpr: `document.querySelectorAll('#an-multi-list canvas').length >= 4`,
    afterWait: 500,
    postJs: `
      const cv = document.querySelector('#an-multi-list canvas');
      if (cv) {
        const r = cv.getBoundingClientRect();
        cv.dispatchEvent(new MouseEvent('mousemove', { bubbles: true, clientX: r.left + r.width * 0.62, clientY: r.top + r.height * 0.5 }));
      }
    `,
    postWait: 400,
  },

  // 示例 5：告警折叠筛选 -> 确认弹窗 -> 值班控调解锁 -> 操作审计抽屉（4 步，不提交写库）
  {
    file: "lab5_s1_alarm_filter.jpg",
    url: "http://127.0.0.1:8981/alarms",
    wait: 1600,
    quality: 78,
    afterJs: `
      const grp = document.querySelector('#alarm-group-rtu');
      if (grp && !grp.checked) grp.click();
    `,
    afterWait: 700,
  },
  {
    file: "lab5_s2_alarm_ack_dlg.jpg",
    url: "http://127.0.0.1:8981/alarms",
    wait: 1600,
    quality: 78,
    afterJs: `
      const grp = document.querySelector('#alarm-group-rtu');
      if (grp && grp.checked) grp.click();
    `,
    waitExpr: `document.querySelector('#alarm-tbody [data-alarm-ack]') !== null`,
    afterWait: 300,
    postJs: `
      document.querySelector('#alarm-tbody [data-alarm-ack]')?.click();
      setTimeout(() => {
        const op = document.querySelector('#alarm-note-operator');
        const tx = document.querySelector('#alarm-note-text');
        if (op) op.value = '值班员-张工';
        if (tx) tx.value = '已核查现场仪表，确认属大风瞬时波动';
      }, 220);
    `,
    postWait: 600,
  },
  {
    file: "lab5_s3_ctrl_unlock.jpg",
    url: "http://127.0.0.1:8981/devices",
    wait: 2000,
    quality: 78,
    afterJs: `
      const lockBtn = document.querySelector('#control-lock-btn');
      if (lockBtn && !lockBtn.classList.contains('unlocked')) lockBtn.click();
      setTimeout(() => {
        const items = [...document.querySelectorAll('#dev-list .dev-item')];
        if (items[0]) items[0].click();
        setTimeout(() => {
          document.querySelector('#dev-tab-control-btn')?.click();
        }, 400);
      }, 350);
    `,
    afterWait: 1100,
  },
  {
    file: "lab5_s4_audit_drawer.jpg",
    url: "http://127.0.0.1:8981/devices",
    wait: 2000,
    quality: 78,
    afterJs: `document.querySelector('#control-audit-btn')?.click();`,
    waitExpr: `document.querySelector('#audit-drawer-body') && !document.querySelector('#audit-drawer-body').textContent.includes('正在读取')`,
    afterWait: 500,
  },

  // 示例 6：scdfe_d 调整采集周期 -> 核查量测参数草稿 -> 检查设备控调（3 步，不写库）
  {
    file: "lab6_s1_d_interval.jpg",
    url: "http://127.0.0.1:8980/",
    wait: 1800,
    quality: 78,
    afterJs: `
      const inp = document.querySelector('input[type="number"]');
      if (inp) { inp.style.boxShadow = '0 0 0 3px #f59e0b'; }
    `,
    afterWait: 500,
  },
  {
    file: "lab6_s2_d_meas_batch.jpg",
    url: "http://127.0.0.1:8980/measurements",
    wait: 2000,
    quality: 78,
    afterJs: `
      const cbs = document.querySelectorAll('tbody input[type="checkbox"]');
      if (cbs[0]) cbs[0].click();
    `,
    afterWait: 600,
  },
  {
    file: "lab6_s3_d_controls.jpg",
    url: "http://127.0.0.1:8980/controls",
    wait: 1800,
    quality: 78,
  },

  // 示例 7：通信图 RTU 诊断 -> 四遥数据核对 -> 14 天数据完整率热力图 -> 年-月日志树过滤（4 步）
  {
    file: "lab7_s1_comm_rtu.jpg",
    url: "http://127.0.0.1:8981/comm",
    wait: 1600,
    quality: 78,
  },
  {
    file: "lab7_s2_comm_points.jpg",
    url: "http://127.0.0.1:8981/comm",
    wait: 1500,
    quality: 78,
    afterJs: `document.querySelector('[data-comm-tab="points"]')?.click();`,
    waitExpr: `document.querySelectorAll('#comm-points-body tr').length > 0`,
    afterWait: 600,
  },
  {
    file: "lab7_s3_comm_heat.jpg",
    url: "http://127.0.0.1:8981/comm",
    wait: 1400,
    quality: 78,
    afterJs: `document.querySelector('[data-comm-tab="completeness"]')?.click();`,
    waitExpr: `document.querySelectorAll('#comm-comp-wrap .comm-heat-cell').length > 0`,
    afterWait: 600,
  },
  {
    file: "lab7_s4_logs_filter.jpg",
    url: "http://127.0.0.1:8981/logs",
    wait: 1800,
    quality: 78,
    afterJs: `
      const flt = document.querySelector('#log-file-filter');
      if (flt) {
        flt.value = 'portal';
        flt.dispatchEvent(new Event('input', { bubbles: true }));
        flt.style.boxShadow = '0 0 0 2px #38bdf8';
      }
    `,
    afterWait: 600,
  },

  // 示例 8：Ctrl+K 全局命令面板 -> 14 主题/三语切换弹窗 -> 图标轨折叠与说明书下载菜单（3 步）
  {
    file: "lab8_s1_cmd_palette.jpg",
    url: "http://127.0.0.1:8981/devices",
    wait: 2400,
    quality: 78,
    afterJs: `
      document.querySelector('#cmd-palette-btn')?.click();
      setTimeout(() => {
        const inp = document.querySelector('#cmd-palette-input, .cmd-palette input, dialog[open] input, .scada-cmd-input');
        if (inp) {
          inp.value = '说明';
          inp.dispatchEvent(new Event('input', { bubbles: true }));
        }
      }, 260);
    `,
    afterWait: 700,
  },
  {
    file: "lab8_s2_theme_lang.jpg",
    url: "http://127.0.0.1:8981/statistics",
    wait: 1600,
    quality: 78,
    beforeWaitExpr: `document.querySelector('#st-k-gen') && document.querySelector('#st-k-gen').textContent.trim() !== '—'`,
    afterJs: `
      document.querySelector('#ui-prefs-toggle')?.click();
    `,
    afterWait: 600,
  },
  {
    file: "lab8_s3_rail_manual.jpg",
    url: "http://127.0.0.1:8981/dispatch",
    wait: 1800,
    quality: 78,
    afterJs: `
      document.querySelector('[data-sb-mode="rail"]')?.click();
      setTimeout(() => {
        const pop = document.querySelector('#portal-manual-pop');
        if (pop && pop.hidden) document.querySelector('#portal-manual-btn')?.click();
      }, 360);
    `,
    waitExpr: `document.querySelector('#portal-manual-pop') && !document.querySelector('#portal-manual-pop').hidden`,
    afterWait: 400,
  },
  // 3.13 AI 运维助手工作台（居中分屏模式 + 左侧历史指令栏 + 独立结果页 + 底部等候序列排队/插队托盘）
  {
    file: "21_ai_assistant.jpg",
    url: "http://127.0.0.1:8981/",
    wait: 2200,
    quality: 84,
    afterJs: `
      (async () => {
        document.documentElement.setAttribute('data-theme', 'sci-fi-cyan');
        document.querySelector('#portal-ai-btn')?.click();
        await new Promise(r => setTimeout(r, 700));
        const modal = document.querySelector('#ai-assistant-modal');
        if (modal?.classList.contains('is-docked')) document.querySelector('#ai-dock-btn')?.click();
        document.querySelector('#ai-quick-bar [data-quick-id="patrol"]')?.click();
        await new Promise(r => setTimeout(r, 1500));
        document.querySelector('#ai-quick-bar [data-quick-id="wind"]')?.click();
        await new Promise(r => setTimeout(r, 1500));
        window.ScadaAiAssistant?.switchTab?.('split');
        window.ScadaAiAssistant?.enqueue?.('核查近7天通信链路与采样完整率');
        window.ScadaAiAssistant?.enqueue?.('复盘今日全站发电量与绿电占比');
      })();
    `,
    waitExpr: `document.querySelectorAll('#ai-res-body .ai-md-table tbody tr').length >= 10 && document.querySelectorAll('#ai-queue-list .ai-queue-item').length >= 2`,
    afterWait: 350,
  },
  // 示例 8 第 4 步：AI 助手跟随主画面浅色主题（极地冰蓝）+ 独立结果直览页全宽展示
  {
    file: "lab8_s4_ai_copilot.jpg",
    url: "http://127.0.0.1:8981/dispatch",
    wait: 2000,
    quality: 84,
    afterJs: `
      (async () => {
        document.documentElement.setAttribute('data-theme', 'arctic-frost');
        document.querySelector('#portal-ai-btn')?.click();
        await new Promise(r => setTimeout(r, 600));
        const modal = document.querySelector('#ai-assistant-modal');
        if (modal?.classList.contains('is-docked')) document.querySelector('#ai-dock-btn')?.click();
        document.querySelector('#ai-queue-clear-btn')?.click();
        if (document.querySelectorAll('.ai-hist-item').length === 0) {
          document.querySelector('#ai-quick-bar [data-quick-id="wind"]')?.click();
          await new Promise(r => setTimeout(r, 1200));
        }
        window.ScadaAiAssistant?.switchTab?.('result');
      })();
    `,
    waitExpr: `document.querySelector('#ai-stage-body')?.dataset.mode === 'result' && document.querySelectorAll('#ai-res-body .ai-md-table tbody tr').length >= 10`,
    afterWait: 350,
  },
  // 3.13 / 示例 9 补图 1：AI 工作台 DeepSeek 配置抽屉与连通测试反馈
  {
    file: "22_ai_settings.jpg",
    url: "http://127.0.0.1:8981/",
    wait: 1800,
    quality: 84,
    afterJs: `
      (async () => {
        document.documentElement.setAttribute('data-theme', 'sci-fi-cyan');
        document.querySelector('#portal-ai-btn')?.click();
        await new Promise(r => setTimeout(r, 600));
        const modal = document.querySelector('#ai-assistant-modal');
        if (modal?.classList.contains('is-docked')) document.querySelector('#ai-dock-btn')?.click();
        window.ScadaAiAssistant?.switchTab?.('log');
        const pane = document.querySelector('#ai-settings-pane');
        if (pane?.hidden) document.querySelector('#ai-settings-btn')?.click();
        await new Promise(r => setTimeout(r, 250));
        const preset = document.querySelector('#ai-cfg-preset');
        if (preset) { preset.value = 'offline'; preset.dispatchEvent(new Event('change', { bubbles: true })); }
        document.querySelector('#ai-cfg-test')?.click();
      })();
    `,
    waitExpr: `!(document.querySelector('#ai-settings-pane')?.hidden) && (document.querySelector('#ai-cfg-msg')?.textContent || '').includes('连通')`,
    afterWait: 300,
  },
  // 3.13 / 示例 9 补图 2：AI 历史指令栏关键词筛选高亮 + 二次确认删除安全弹窗（默认聚焦取消）
  {
    file: "23_ai_history_ctx.jpg",
    url: "http://127.0.0.1:8981/",
    wait: 1800,
    quality: 84,
    afterJs: `
      (async () => {
        document.documentElement.setAttribute('data-theme', 'sci-fi-cyan');
        document.querySelector('#portal-ai-btn')?.click();
        await new Promise(r => setTimeout(r, 600));
        const modal = document.querySelector('#ai-assistant-modal');
        if (modal?.classList.contains('is-docked')) document.querySelector('#ai-dock-btn')?.click();
        const pane = document.querySelector('#ai-settings-pane');
        if (pane && !pane.hidden) document.querySelector('#ai-settings-btn')?.click();
        if (document.querySelectorAll('.ai-hist-item').length < 2) {
          document.querySelector('#ai-quick-bar [data-quick-id="patrol"]')?.click();
          await new Promise(r => setTimeout(r, 1200));
          document.querySelector('#ai-quick-bar [data-quick-id="wind"]')?.click();
          await new Promise(r => setTimeout(r, 1200));
        }
        const srch = document.querySelector('#ai-hist-search');
        if (srch) {
          srch.value = '风机';
          srch.dispatchEvent(new Event('input', { bubbles: true }));
        }
        await new Promise(r => setTimeout(r, 200));
        document.querySelector('.ai-hist-del')?.click();
      })();
    `,
    waitExpr: `!(document.querySelector('#ai-confirm-modal')?.hidden)`,
    afterWait: 250,
  },
  // 3.13 补图 3：AI 工作台右侧停靠副驾态（左侧完整显示运行态势大屏，右侧独立结果/诊断同步联动）
  {
    file: "25_ai_docked.jpg",
    url: "http://127.0.0.1:8981/dispatch",
    wait: 2000,
    quality: 84,
    afterJs: `
      (async () => {
        document.documentElement.setAttribute('data-theme', 'sci-fi-cyan');
        document.querySelector('#portal-ai-btn')?.click();
        await new Promise(r => setTimeout(r, 600));
        const confirmDlg = document.querySelector('#ai-confirm-modal');
        if (confirmDlg && !confirmDlg.hidden) document.querySelector('#ai-confirm-cancel')?.click();
        const srch = document.querySelector('#ai-hist-search');
        if (srch && srch.value) { srch.value = ''; srch.dispatchEvent(new Event('input', { bubbles: true })); }
        const modal = document.querySelector('#ai-assistant-modal');
        if (modal && !modal.classList.contains('is-docked')) document.querySelector('#ai-dock-btn')?.click();
        const shell = document.querySelector('#ai-body-shell');
        if (shell && !shell.classList.contains('sb-collapsed')) document.querySelector('#ai-sidebar-toggle')?.click();
        window.ScadaAiAssistant?.switchTab?.('result');
        if (document.querySelectorAll('#ai-res-body .ai-md-table tbody tr').length < 4) {
          document.querySelector('#ai-quick-bar [data-quick-id="patrol"]')?.click();
        }
      })();
    `,
    waitExpr: `document.querySelector('#ai-assistant-modal')?.classList.contains('is-docked') && document.querySelectorAll('#ai-res-body .ai-md-table tbody tr').length >= 4`,
    afterWait: 350,
  },
  // 3.6 补图：统计报表跨年同期对比（YoY）+ 多源曲线模式
  {
    file: "26_stat_yoy_multi.jpg",
    url: "http://127.0.0.1:8981/statistics",
    wait: 1800,
    quality: 80,
    beforeWaitExpr: `document.querySelector('#st-k-gen') && document.querySelector('#st-k-gen').textContent.trim() !== '—'`,
    afterJs: `
      document.querySelector('[data-st-mode="sources"]')?.click();
      const yoy = document.querySelector('#st-compare-yoy');
      if (yoy && !yoy.checked) yoy.click();
    `,
    afterWait: 900,
  },
  // 3.9 补图：设备图单机 24h 历史曲线 + 昨日同比勾选态
  {
    file: "27_device_trend.jpg",
    url: "http://127.0.0.1:8981/devices",
    wait: 2200,
    quality: 80,
    afterJs: `
      (async () => {
        const items = [...document.querySelectorAll('#dev-list .dev-item')];
        if (items[0]) items[0].click();
        await new Promise(r => setTimeout(r, 900));
        const hrs = document.querySelector('#trend-hours');
        if (hrs) { hrs.value = '24'; hrs.dispatchEvent(new Event('change', { bubbles: true })); }
        await new Promise(r => setTimeout(r, 700));
        const prev = document.querySelector('#trend-compare-prev');
        if (prev && !prev.checked) prev.click();
      })();
    `,
    afterWait: 1800,
  },
  // 3.10 补图：告警中心「检修挂牌」操作弹窗（不提交写库）
  {
    file: "28_alarm_maintenance.jpg",
    url: "http://127.0.0.1:8981/alarms",
    wait: 2200,
    quality: 80,
    afterJs: `
      (async () => {
        const grp = document.querySelector('#alarm-group-rtu');
        if (grp && grp.checked) grp.click();
        await new Promise(r => setTimeout(r, 700));
        document.querySelector('#alarm-tbody [data-alarm-maint]')?.click();
        await new Promise(r => setTimeout(r, 350));
        const op = document.querySelector('#alarm-note-operator');
        const tx = document.querySelector('#alarm-note-text');
        if (op) op.value = '值班员-李工';
        if (tx) tx.value = '风机叶片除冰例行检修挂牌 4 小时';
      })();
    `,
    afterWait: 1400,
  },
  // 4.2 补图：scdfe_d 量测定义（/mappings）
  {
    file: "29_scdfe_d_mappings.jpg",
    url: "http://127.0.0.1:8980/mappings",
    wait: 1800,
    quality: 80,
  },
  // 4.3 补图：scdfe_d 指令定义（/control-mappings）
  {
    file: "30_scdfe_d_control_mappings.jpg",
    url: "http://127.0.0.1:8980/control-mappings",
    wait: 1800,
    quality: 80,
  },
  // 4.4 补图 1：scdfe_d 运行日志与记录（/logs，点击采集批次展示真实流水）
  {
    file: "31_scdfe_d_logs.jpg",
    url: "http://127.0.0.1:8980/logs",
    wait: 1800,
    quality: 80,
    afterJs: `
      const btn = [...document.querySelectorAll('button')].find((b) => (b.textContent || '').includes('采集批次'));
      if (btn) btn.click();
    `,
    afterWait: 800,
  },
  // 4.4 补图 2：scdfe_d 运行诊断（/diagnostics）
  {
    file: "32_scdfe_d_diagnostics.jpg",
    url: "http://127.0.0.1:8980/diagnostics",
    wait: 1800,
    quality: 80,
  },
  // 4.4 补图 3：scdfe_d 采样管理（/point-trends）
  {
    file: "33_scdfe_d_point_trends.jpg",
    url: "http://127.0.0.1:8980/point-trends",
    wait: 1800,
    quality: 80,
  },
];

try {
  const wsUrl = await waitForDevTools(PORT);
  const cdp = new CdpClient(wsUrl);
  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");
  await cdp.send("Emulation.setDeviceMetricsOverride", {
    width: VIEW_W,
    height: VIEW_H,
    deviceScaleFactor: 1,
    mobile: false,
  });

  // 初始化门户侧边栏为展开态
  await cdp.send("Page.navigate", { url: "http://127.0.0.1:8981/" });
  await sleep(1200);
  await cdp.send("Runtime.evaluate", {
    expression: `localStorage.setItem('scada_sidebar_prefs', JSON.stringify({mode:'docked',width:206,hidden:false}));`,
  });

  const filterArgs = process.argv.slice(2);
  const targets = filterArgs.length
    ? SHOTS.filter((s) => filterArgs.some((arg) => s.file === arg || s.file.startsWith(arg)))
    : SHOTS;

  for (const shot of targets) {
    const t0 = Date.now();
    await cdp.send("Page.navigate", { url: shot.url });
    await sleep(shot.wait);
    if (shot.beforeWaitExpr) {
      const deadline = Date.now() + 15000;
      while (Date.now() < deadline) {
        const ev = await cdp.send("Runtime.evaluate", { expression: shot.beforeWaitExpr, returnByValue: true });
        if (ev?.result?.value) break;
        await sleep(250);
      }
    }
    if (shot.afterJs) {
      await cdp.send("Runtime.evaluate", { expression: shot.afterJs });
      if (shot.waitExpr) {
        const deadline = Date.now() + 15000;
        while (Date.now() < deadline) {
          const ev = await cdp.send("Runtime.evaluate", { expression: shot.waitExpr, returnByValue: true });
          if (ev?.result?.value) break;
          await sleep(300);
        }
      }
      await sleep(shot.afterWait || 600);
    }
    if (shot.postJs) {
      await cdp.send("Runtime.evaluate", { expression: shot.postJs });
      await sleep(shot.postWait || 300);
    }
    const { data } = await cdp.send("Page.captureScreenshot", {
      format: "jpeg",
      quality: shot.quality || 82,
    });
    const buf = Buffer.from(data, "base64");
    fs.writeFileSync(path.join(OUT_DIR, shot.file), buf);
    console.log(`${shot.file.padEnd(32)} | ${String(Math.round(buf.length / 1024)).padStart(4)} KB | ${Date.now() - t0} ms`);
  }
  cdp.close();
} finally {
  try { chrome.kill(); } catch {}
  try { fs.rmSync(userDir, { recursive: true, force: true }); } catch {}
}
