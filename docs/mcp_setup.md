# 南极秦岭站综合能量管理系统（SCADA）MCP 服务接入指南

`scada_mcp` 将现有 `scada_portal`（8981 监控门户）与 `scdfe_d`（8980 设备量测与控调工作台）的全部核心功能封装为标准 **MCP（Model Context Protocol，`2026-07-28` 无状态协议，含 `server/discover` 并支持 `2025-11-25` / `2025-06-18` / `2025-03-26` / `2024-11-05`）** 服务，供 Claude Desktop、Cursor、Antigravity、VS Code Copilot、Dify/n8n 及自定义 AI Agent 调用。

- **零第三方依赖**：纯 Python 3.11+ 标准库实现，保持南极离线单机开箱即用。
- **在线协同 + 离线直连**：默认自动检测运行中的 `8981` / `8980` 服务复用热缓存并实时推送大屏 SSE；若 Web 服务未启动或显式指定 `--direct-only`，自动无缝回退直连本地 SQLite 工作区。
- **三层工控安全护栏**：默认只读监盘优先，高危物理控调/改限/采集器写操作必须经过 `confirm=false` 安全预检，且仅在显式开启 `--allow-control` 并传入 `confirm=true` 后才落盘执行并记入 `control_audit`。

---

## 1. 快速启动

### 方式 A：Stdio 模式（本地 AI 客户端默认方式）

```bash
# 兼容 Python 3.11+（Windows 多版本环境可用 py -3.11 显式指定 Python 3.11）
py -3.11 -B -m scada_mcp --workspace-root D:\codex\workspace --runtime-name realtime --scene-name qinling
```

> 日志严格输出至 `stderr`，`stdout` 仅输出标准 JSON-RPC 2.0 协议帧。

### 方式 B：Streamable HTTP 模式（局域网/远程 Agent）

```bash
py -3.11 -B -m scada_mcp --transport http --host 127.0.0.1 --port 8982 --workspace-root D:\codex\workspace --runtime-name realtime --scene-name qinling
```

- MCP 协议端点：`http://127.0.0.1:8982/mcp`（支持 `POST` JSON-RPC / `Mcp-Session-Id` / `GET` SSE 保活 / `DELETE` 会话注销）
- 运维健康检查：`http://127.0.0.1:8982/health`
- 局域网访问建议附加 `--auth-token <密钥>` 开启 `Authorization: Bearer <密钥>` 鉴权。

---

## 2. 主流 AI 客户端配置示例

### Antigravity / Claude Desktop / Cursor（Stdio）

在客户端的 MCP 配置文件（如 `mcp_config.json`、`claude_desktop_config.json` 或 `.cursor/mcp.json`）中添加：

```json
{
  "mcpServers": {
    "qinling-scada": {
      "command": "py",
      "args": [
        "-3.11",
        "-B",
        "-m",
        "scada_mcp",
        "--workspace-root",
        "D:\\codex\\workspace",
        "--runtime-name",
        "realtime",
        "--scene-name",
        "qinling"
      ],
      "cwd": "D:\\codex\\scada"
    }
  }
}
```

> Linux / macOS 或单版本环境可将 `"command"` 设为 `"python3.11"`（或 `"python"`）并去掉 `"-3.11"` 参数。

### 远程 Agent / 工作流平台（Streamable HTTP）

```json
{
  "mcpServers": {
    "qinling-scada-http": {
      "url": "http://127.0.0.1:8982/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_SECRET_TOKEN"
      }
    }
  }
}
```

---

## 3. 安全权限与启动参数

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--transport` | `stdio` | 传输方式：`stdio` 或 `http` |
| `--host` / `--port` | `127.0.0.1` / `8982` | Streamable HTTP 监听地址与端口 |
| `--auth-token` | 空 | HTTP 模式可选 Bearer 鉴权令牌 |
| `--read-only` | 关闭 | **全局只读锁**：拒绝一切写操作（含告警确认、挂牌、气象修改、归档与控调） |
| `--allow-control` | 关闭 | **高危控调锁**：默认关闭；仅当显式开启且调用参数传 `confirm=true` 时才允许下发遥控/遥调、改上下限与采集器写控制 |
| `--portal-url` | `http://127.0.0.1:8981` | 在线协同的 `scada_portal` 地址 |
| `--scdfe-d-url` | `http://127.0.0.1:8980` | 在线协同的 `scdfe_d` 地址 |
| `--direct-only` | 关闭 | 强制直连本地 SQLite 工作区，不走 HTTP 桥接 |

---

## 4. 暴露的 MCP 能力清单

### 4.1 Tools（29 个）

| 分类 | 工具名 | 权限级别 | 功能说明 |
| --- | --- | --- | --- |
| 态势总览 | `scada_health` | 只读 | 检查双端服务、数据库就绪态与当前权限开关 |
| 态势总览 | `scada_get_overview` | 只读 | 全站实时发用电功率、绿电占比、累计发电与节油量、气象与通信摘要 |
| 态势总览 | `scada_get_polar_cockpit` | 只读 | 极地管控 7 项保供指标（孤网自持时长、储氢压力等）与源荷曲线 |
| 态势总览 | `scada_get_energy_flow` | 只读 | 6 大节点实时双向能量流向 |
| 统计分析 | `scada_get_statistics` | 只读 | 按日/月/年电量统计、桑基数据、跨年同期对比（`compare=prev_year`）与 CSV |
| 统计分析 | `scada_get_analytics` | 只读 | 风/光散点特性、11 台风机功率曲线劣化与单机 `PR`、8 套储能均衡、氢能工艺 |
| 统计分析 | `scada_get_daily_report` | 只读 | 生成指定日期全站运行日报（JSON / CSV） |
| 统计分析 | `scada_list_monthly_archives` | 只读 | 查看已归档月报列表与可归档历史月份 |
| 统计分析 | `scada_generate_monthly_archive` | 运维写 | 手动生成指定月份 A4 HTML + CSV 运行月报归档 |
| 统计分析 | `scada_read_monthly_archive` | 只读 | 读取已归档指定月份的 CSV / HTML 月报内容 |
| 设备潮流 | `scada_list_devices` | 只读 | 按分类/关键字/告警检索全站 222 台设备（默认精简摘要，分页防超长） |
| 设备潮流 | `scada_get_device_detail` | 只读 | 单台设备完整量测、限值、控调点与 `scdfe_d` 工程宽表参数 |
| 设备潮流 | `scada_get_device_trend` | 只读 | 单台设备历史曲线与统计极值，支持 `compare=prev_day` 昨日同比 |
| 设备潮流 | `scada_compare_trends` | 只读 | 最多 8 条跨设备测点曲线同轴对比与自动降采样 |
| 设备潮流 | `scada_get_powerflow_live` | 只读 | 真实一次接线图（`devices.svg`）实时支路潮流、分合闸与异常筛选 |
| 告警审计 | `scada_get_alarms` | 只读 | 查询当前活动告警（支持分类/确认态/关键字筛选及隐藏挂牌） |
| 告警审计 | `scada_get_alarm_history` | 只读 | 查询持久化历史告警与恢复记录 |
| 告警审计 | `scada_ack_alarms` | 运维写 | 带操作人与核查备注确认单条/多条/全部活动告警 |
| 告警审计 | `scada_manage_maintenance` | 读/运维写 | 查询、设置或撤销设备检修挂牌（`list / set / clear`） |
| 告警审计 | `scada_get_control_audit` | 只读 | 查询控调下发与改限持久化审计流水 |
| 通信气象日志 | `scada_get_comm_status` | 只读 | RTU 在线状态、通信通道收发错帧与通信拓扑 |
| 通信气象日志 | `scada_get_comm_points` | 只读 | 分页查前置源库四遥原始点（`yc / yx / yt / yk`） |
| 通信气象日志 | `scada_get_comm_completeness` | 只读 | 近 3–30 天 15 组核心设备每日采样完整率热力矩阵 |
| 通信气象日志 | `scada_weather_control` | 读/运维写 | 查 6 项环境实测传感器与保供耦合，或补录/推演/一键恢复实测 |
| 通信气象日志 | `scada_search_logs` | 只读 | 浏览年-月归档日志树并按进程/级别/RX-TX/关键字检索日志 |
| 工程与控调 | `scdfe_d_get_status` | 只读 | 查询 `scdfe_d` 采集规模、当前周期与批次耗时历史 |
| 工程与控调 | `scada_update_device_limits` | **高危双锁** | 修改量测告警上下限（默认 `confirm=false` 预检，执行需 `--allow-control` + `confirm=true`） |
| 工程与控调 | `scada_dispatch_device_control` | **高危双锁** | 下发遥控/遥调指令（默认 `confirm=false` 预检，执行需 `--allow-control` + `confirm=true`） |
| 工程与控调 | `scdfe_d_collector_control` | **读/高危双锁** | 查询或控制 `scdfe_d` 采集器（`status / once / set_interval / start / stop`） |

### 4.2 Resources（7 静态 + 2 动态模板）

- `scada://overview` — 全站实时运行总览（JSON）
- `scada://alarms/active` — 当前活动告警列表（JSON）
- `scada://weather` — 南极气象与保供耦合状态（JSON）
- `scada://comm/status` — RTU、通道与 14 天完整率摘要（JSON）
- `scada://devices/catalog` — 全站设备目录清单（JSON）
- `scada://reports/monthly` — 月度归档报表索引（JSON）
- `scada://manual/summary` — 架构与安全操作摘要（Markdown）
- `scada://devices/{table_name}/{idx}` — 动态读取单台设备实时详情
- `scada://reports/monthly/{month}` — 动态读取指定月份已归档 CSV 月报

### 4.3 Prompts（5 个内置专家模板）

- `polar_shift_handover` — 南极秦岭站值班交接班巡检报告
- `troubleshoot_alarm_or_comm` — 告警风暴与 RTU 通信中断分步排障
- `wind_degradation_diagnosis` — 风电场功率曲线劣化与单机 `PR` 诊断
- `extreme_weather_drill` — 南极暴雪/极夜极端天气保供推演评估
- `monthly_energy_review` — 月度发电量、绿电占比、跨年同比与节油复盘
