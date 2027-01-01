# SCADA 综合监控与设备量测平台

本仓库承载南极秦岭站综合能量管理系统（SCADA）应用层核心组件，包含 **`scada_portal` 综合监控门户（8981）**、**`scdfe_d` 设备量测与控调工作台（8980）** 以及 **`scada_mcp` 零依赖 MCP 服务（8982 / Stdio）**。三大核心服务均仅依赖 **Python 3.11+ 标准库**运行。

## 核心模块与目录结构

| 目录 / 文件 | 职责说明 |
| :--- | :--- |
| `scada_portal/` | 综合监控 Web 门户：运行总览、极地保供驾驶舱、实时能量流、`devices.svg` 一次接线潮流可视化、设备详情与多曲线对比、告警与检修挂牌、控调审计、气象推演与日月报归档（`server.py`、`service.py`、`history_store.py`、`report.py`、`stream.py`、`ai_harness.py`、`start.ps1`、`start.bat`） |
| `scdfe_d/` | 设备量测与控调工作台：从只读前置业务库采集四遥并映射至设备宽表 `scdfe_d.db`，支持采集周期控制、点表映射、设备面板、控调指令下发与实时查询（`service.py`、`measurement_layout.py`、`device_panel.py`、`web/`） |
| `scada_mcp/` | 零外部依赖 MCP 服务端（`protocol.py`、`tools.py`、`resources.py`、`prompts.py`、`context.py`、`transport_stdio.py`、`transport_http.py`、`start_mcp.ps1`） |
| `core/` | 公共基础库：工作区路径解析（`workspace_paths.py`）、RTDB 内置结构同步（`rtdb_schema.py`）、HTTP/TLS/后台守护（`web_http.py`、`web_tls.py`、`web_daemon.py`）、运行日志与审计（`runtime_log_policy.py`、`operation_audit.py`） |
| `tools/` | 工程工具：`generate_scdfe_d.py`（按 `model/devices.meas` 与模型库生成 `scdfe_d.db` 宽表）、`rebuild_scdfe_d.py`、`build_manual.py` |
| `config.py` | 统一运行配置入口，自动继承上级全平台 `D:\codex\config.py` |
| `pyproject.toml` | 包元信息、可选协议依赖及 CLI 入口点（`scada-portal` / `scdfe-d` / `scada-mcp`） |
| `docs/` | MCP 接入指南（`mcp_setup.md`）、`scdfe_d` 说明（`scdfe_d.md`）、工作区路径规范（`workspace_root.md`）与软件手册（`scada_software_manual.html` / `.pdf`） |
| `tests/` | 门户、设备量测、宽表生成、MCP 协议、日志策略与路径安全单元测试套件 |

## `scdfe_d` 设备宽表与交直流遥测定义

`tools/generate_scdfe_d.py` 支持根据模型库（`<scene>/<runtime>/sqldb/model/devices.db`）与量测定义文件（`model/devices.meas`）生成标准设备宽表数据库 `<scene>/<runtime>/sqldb/scada/scdfe_d.db`，并同步写入 RTDB 内置元数据表（`rtdb_schema_*`）与 `Environment` 环境表：

- **宽表字段组规范**：
  - 遥测（YC，10 列）：`<m>`（REAL）、`<m>_qual`、`<m>_pre`、`<m>_time`、`<m>_notuse`、`<m>_weight`、`<m>_rtu`、`<m>_pnt`、`<m>_max`、`<m>_min`
  - 遥信（YX，10 列）：`<m>`（INTEGER）及同组质量、前值、时标、禁用、权重、RTU/点号与限值列
  - 遥控（YK，9 列） / 遥调（YT，9 列）：`<c>`、`<c>_cmd_time`、`<c>_cmd_status`、`<c>_cmd_ack_time`、`<c>_cmd_notuse`、`<c>_cmd_rtu`、`<c>_cmd_pnt`、`<c>_cmd_max`、`<c>_cmd_min`
- **交直流遥测覆盖**：已统一补齐交直流电源、负荷、开关及变流器的交流三相相/线电压（`ua`、`ub`、`uc`、`uab`、`ubc`、`uca`）、三相电流（`ia`、`ib`、`ic`、`i`）及直流电压/电流遥测定义（见 `scdfe_d/measurement_layout.py` 与 `tools/generate_scdfe_d.py`）。

常用生成命令：

```powershell
# 导出标准 devices.meas JSON 模板
python -B -m tools.generate_scdfe_d --init-meas

# 按 config.py 默认工作区从 model/devices.meas + sqldb/model/devices.db 生成 scdfe_d.db
python -B -m tools.generate_scdfe_d --force
```

## 环境与配置

- **运行环境**：Python >= 3.11。`scada_portal`、`scdfe_d` 与 `scada_mcp` 均为**零第三方依赖**。
- **可选依赖**：如需安装前置协议扩展依赖可执行 `python -m pip install -r requirements.txt` 或 `python -m pip install -e ".[protocols]"`。

### 工作区层级与配置参数

自动继承 `D:\codex\config.py`，工作区统一按 `<workspace>/<scene>/<runtime>` 组织，规范模型文件为 `devices.svg` 与 `devices.e`，SCADA 数据位于 `<workspace>/<scene>/<runtime>/sqldb/scada/`：

| 配置项 | CLI 参数 | 环境变量 | 默认值 |
| :--- | :--- | :--- | :--- |
| 工作区根目录 | `--workspace` / `--workspace-root` | `SCDFE_WORKSPACE` / `SCDFE_WORKSPACE_ROOT` | `../workspace`（`D:\codex\workspace`） |
| 场景名称 | `--scene` / `--scene-name` | `SCDFE_SCENE` / `SCDFE_SCENE_NAME` | `qinling` |
| 运行态名称 | `--runtime` / `--runtime-name` | `SCDFE_RUNTIME` / `SCDFE_RUNTIME_NAME` | `realtime` |
| 监听主机 | `--host` | `SCDFE_HOST` | `127.0.0.1` |

## 快速启动与端口

| 服务 | 默认端口 | 启动脚本 / 命令 | 说明 |
| :--- | :--- | :--- | :--- |
| `scdfe_d` Web | `8980` | `scdfe_d\web\start.bat` / `python -B -m scdfe_d.web.server` | 设备量测与控调工作台（追加 `--collect` 自动开启采集） |
| `scada_portal` | `8981` | `scada_portal\start.ps1` / `python -B -m scada_portal.server` | SCADA 综合监控门户与实时大屏 SSE 服务 |
| `scada_mcp` | `8982` / stdio | `scada_mcp\start_mcp.ps1` / `python -B -m scada_mcp` | 零依赖 MCP 服务（支持 Streamable HTTP 与 Stdio） |

> `start.ps1`、`start.bat` 与 `start.sh` 均默认以 `--daemon` 后台脱离终端运行，日志落盘至 `logs/`；传入 `-Foreground` 或 `--foreground` 可留在前台调试。

启动示例：

```powershell
# 后台启动 SCADA 监控门户（8981）、设备量测工作台（8980）与 HTTP MCP 服务（8982）
.\scdfe_d\web\start.bat --collect
.\scada_portal\start.ps1
.\scada_mcp\start_mcp.ps1

# 独立后台运行 scdfe_d 采集进程（不启动 Web）
python -B -m scdfe_d --workspace-root D:\codex\workspace --scene-name qinling --runtime-name realtime --interval 5
```

## MCP 服务

`scada_mcp` 采用纯 Python 标准库实现，支持 **`2026-07-28` 无状态协议**（含 `server/discover`，向下兼容 `2025-11-25` / `2025-06-18` / `2025-03-26` / `2024-11-05`），详见 [docs/mcp_setup.md](docs/mcp_setup.md)。

- **双传输模式**：
  - **Stdio 模式**（本地 AI 客户端默认）：`python -B -m scada_mcp --workspace-root D:\codex\workspace --runtime-name realtime --scene-name qinling`
  - **Streamable HTTP 模式**：`.\scada_mcp\start_mcp.ps1`（端点 `http://127.0.0.1:8982/mcp`，健康检查 `http://127.0.0.1:8982/health`，局域网开放建议配置 `--auth-token`）
- **在线协同与离线直连**：默认自动桥接运行中的 `8981` / `8980` 服务复用热缓存；服务未启动或传入 `--direct-only` 时自动直连本地 SQLite 工作区。
- **三层安全护栏**：支持 `--read-only` 全局只读锁；高危写操作（改告警限值、下发遥控/遥调、控制采集器）默认 `confirm=false` 预检，仅在启动时显式开启 `--allow-control` 且调用传 `confirm=true` 后才落盘执行并记入审计。
- **开放能力**：
  - **33 个 Tools**：覆盖态势总览、统计分析与月报归档、设备详情与潮流/曲线对比、告警与检修挂牌、通信完整率与气象推演、4 个运行日志管理工具（`scada_list_runtime_log_files`、`scada_query_runtime_logs`、`scada_get_runtime_log_policy`、`scada_set_runtime_log_retention`）及 `scdfe_d` 采集与控调。
  - **9 个 Resources**：7 个静态资源（`scada://overview`、`scada://alarms/active`、`scada://weather`、`scada://comm/status`、`scada://devices/catalog`、`scada://reports/monthly`、`scada://manual/summary`）+ 2 个动态模板（`scada://devices/{table_name}/{idx}`、`scada://reports/monthly/{month}`）。
  - **5 个 Prompts**：值班交接巡检、告警/通信排障、风机劣化诊断、极端天气保供推演、月度运行复盘。

## 测试验证

```powershell
# 运行全量单元测试
python -B -m unittest discover -s tests -v

# 聚焦测试：MCP 协议、宽表生成、门户、设备量测、日志策略与工作区路径
python -B -m unittest tests.test_scada_mcp tests.test_generate_scdfe_d tests.test_scada_portal `
  tests.test_scdfe_d tests.test_scdfe_d_controls tests.test_runtime_log_policy `
  tests.test_workspace_paths tests.test_web_daemon -q
```

## 延伸文档

- [MCP 服务接入指南](docs/mcp_setup.md)
- [scdfe_d 设备量测说明](docs/scdfe_d.md)
- [工作区三参数与路径规范](docs/workspace_root.md)
