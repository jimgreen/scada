"""南极秦岭站 SCADA MCP Resources 与动态 Resource Templates。"""
from __future__ import annotations

import json
import re
from typing import Any

from core.web_http import browser_safe
from scada_mcp.context import ScadaMcpContext
from scada_mcp.protocol import McpServer, ResourceDef, ResourceTemplateDef
from scdfe_d.device_panel import read_device as d_read_device


def _dump(obj: Any) -> str:
    return json.dumps(browser_safe(obj), ensure_ascii=False, indent=2)


def register_resources(server: McpServer, ctx: ScadaMcpContext) -> None:
    """注册 7 个静态 SCADA 只读资源与 2 个动态资源模板。"""

    server.register_resource(
        ResourceDef(
            uri="scada://overview",
            name="全站实时运行总览",
            description="南极秦岭站实时发用电功率、绿电占比、累计发电与节油量、气象与通信健康快照（JSON）。",
            mime_type="application/json",
            handler=lambda: _dump(ctx.call_portal("GET", "/api/overview", lambda: ctx.portal.get_overview())),
        )
    )

    server.register_resource(
        ResourceDef(
            uri="scada://alarms/active",
            name="当前活动告警列表",
            description="全站当前未恢复的活动告警明细与分类统计（JSON）。",
            mime_type="application/json",
            handler=lambda: _dump(ctx.call_portal("GET", "/api/alarms", lambda: ctx.portal.get_alarms())),
        )
    )

    server.register_resource(
        ResourceDef(
            uri="scada://weather",
            name="南极气象与保供耦合状态",
            description="6 项环境传感器实测状态、补录/推演工况及风寒/温容/覆冰/采暖耦合评估（JSON）。",
            mime_type="application/json",
            handler=lambda: _dump(ctx.call_portal("GET", "/api/weather", lambda: ctx.portal.get_weather_state())),
        )
    )

    server.register_resource(
        ResourceDef(
            uri="scada://comm/status",
            name="通信链路与 14 天完整率摘要",
            description="全部 RTU、通信通道状态与近 14 天核心设备组采样完整率矩阵（JSON）。",
            mime_type="application/json",
            handler=lambda: _dump({
                "rtus": ctx.call_portal("GET", "/api/comm/rtus", lambda: ctx.portal.get_comm_rtus()),
                "channels": ctx.call_portal("GET", "/api/comm/channels", lambda: ctx.portal.get_comm_channels()),
                "completeness_14d": ctx.call_portal(
                    "GET",
                    "/api/comm/completeness",
                    lambda: ctx.portal.get_comm_completeness(days=14),
                    query={"days": 14},
                ),
            }),
        )
    )

    def _devices_catalog() -> str:
        raw = ctx.call_portal("GET", "/api/devices", lambda: ctx.portal.get_devices())
        items = [
            {
                "dev_id": d.get("dev_id"),
                "table_name": d.get("table_name"),
                "idx": d.get("idx"),
                "name": d.get("name"),
                "category": d.get("category"),
                "alarm_count": d.get("alarm_count"),
                "control_count": d.get("control_count"),
            }
            for d in (raw.get("items") or [])
        ]
        return _dump({"timestamp": raw.get("timestamp"), "total": len(items), "categories": raw.get("categories"), "items": items})

    server.register_resource(
        ResourceDef(
            uri="scada://devices/catalog",
            name="全站设备目录清单",
            description="全站 222 台设备的表名、索引、名称、分类与告警/控调计数清单（JSON）。",
            mime_type="application/json",
            handler=_devices_catalog,
        )
    )

    server.register_resource(
        ResourceDef(
            uri="scada://reports/monthly",
            name="月度归档报表索引",
            description="已归档的 A4 月度运行报表索引与可归档历史月份列表（JSON）。",
            mime_type="application/json",
            handler=lambda: _dump(ctx.call_portal("GET", "/api/reports/monthly", lambda: ctx.portal.list_monthly_archives())),
        )
    )

    def _manual_summary() -> str:
        return (
            "# 南极秦岭站综合能量管理系统（SCADA）MCP 服务概览\n\n"
            f"- 当前工作区：`{ctx.workspace_root}`（场景 `{ctx.scene_name}/{ctx.runtime_name}`）\n"
            f"- 权限策略：`read_only={ctx.read_only}`，`allow_control={ctx.allow_control}`\n"
            "- 核心架构：前置四遥库 `scdfe_c.db` -> 设备量测宽表 `scdfe_d.db`（8980）-> 门户分级历史与监控库 `scada_portal_history.db`（8981）\n"
            "- 交直流遥测字段约定（对齐 `scdfe_d`）：交流电源/负荷/开关具备三相线电压（`uab/ubc/uca`）、三相相电压（`ua/ub/uc`）与三相电流（`ia/ib/ic`）；"
            "直流电源/负荷/开关具备直流电压/电流（`u/i`）；交直流变流器（`DCACConverter`）具备交流侧三相线/相电压电流（`ac_uab/ac_ubc/ac_uca/ac_ua/ac_ub/ac_uc/ac_ia/ac_ib/ac_ic`）与直流侧（`dc_u/dc_i`），`DCDCConverter` 具备双端电压电流（`i_u/i_i/j_u/j_i`）。\n"
            "- 数据原则：**零造假原则**——未接入传感器或空白采集时段严格返回 `null` / `—`，不编造估算值。\n"
            "- 安全规范：高危物理控调（`scada_dispatch_device_control`）、改限（`scada_update_device_limits`）与采集器写操作"
            "默认 `confirm=false` 仅做安全预检；真正执行需服务端开启 `--allow-control` 且人工授权后以 `confirm=true` 调用。\n"
        )

    server.register_resource(
        ResourceDef(
            uri="scada://manual/summary",
            name="SCADA 架构与安全操作摘要",
            description="系统三库架构、零假数原则与 AI 安全调用规范（Markdown）。",
            mime_type="text/markdown",
            handler=_manual_summary,
        )
    )

    # 动态资源模板 1：单台设备实时详情
    def _tpl_device_detail(params: dict[str, str]) -> str:
        table_name = params["table_name"]
        idx = int(params["idx"])
        raw = ctx.call_portal("GET", "/api/devices", lambda: ctx.portal.get_devices())
        found = next(
            (d for d in (raw.get("items") or []) if str(d.get("table_name")) == table_name and int(d.get("idx", -1)) == idx),
            None,
        )
        if found is None:
            raise FileNotFoundError(f"未找到设备 {table_name}[{idx}]")
        d_ok, d_panel = ctx.call_scdfe_d_http(
            "GET", "/api/device-measurements", query={"table": table_name, "idx": idx, "view": "full"}
        )
        if not d_ok:
            try:
                d_panel = d_read_device(ctx.device_store, table_name, str(idx), live=False)
            except Exception:
                d_panel = None
        return _dump({"device": found, "scdfe_d_panel": d_panel})

    server.register_resource_template(
        ResourceTemplateDef(
            uri_template="scada://devices/{table_name}/{idx}",
            name="单台设备实时详情",
            description="按实体表名与索引读取单台设备的全部实时量测、限值与可控点详情（JSON）。",
            mime_type="application/json",
            pattern=re.compile(r"^scada://devices/(?P<table_name>[A-Za-z0-9_]+)/(?P<idx>\d+)$"),
            handler=_tpl_device_detail,
        )
    )

    # 动态资源模板 2：指定月份归档月报 CSV
    def _tpl_monthly_csv(params: dict[str, str]) -> str:
        month_str = params["month"]
        raw = ctx.call_portal(
            "GET",
            "/api/reports/monthly/download",
            lambda: ctx.portal.get_monthly_archive_file(month_str=month_str, fmt="csv")[2],
            query={"month": month_str, "format": "csv"},
            expect_json=False,
        )
        return raw.decode("utf-8-sig", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)

    server.register_resource_template(
        ResourceTemplateDef(
            uri_template="scada://reports/monthly/{month}",
            name="指定月份归档月报（CSV）",
            description="读取指定月份（YYYY-MM）的已归档运行月报 CSV 数据。",
            mime_type="text/csv",
            pattern=re.compile(r"^scada://reports/monthly/(?P<month>\d{4}-\d{2})$"),
            handler=_tpl_monthly_csv,
        )
    )
