"""南极秦岭站 SCADA 全量业务能力 MCP Tools 封装（33 个高内聚工具）。

覆盖 scada_portal（8981）与 scdfe_d（8980）全部核心功能：
1. 态势与极地总览（4）
2. 统计报表、专项分析与月报归档（6）
3. 设备台账、明细、趋势、多曲线对比与一次潮流（5）
4. 告警中心、检修挂牌与控调审计（5）
5. 通信诊断、四遥点表、南极气象与运行日志（9）
6. 高危控调与 scdfe_d 工程维护（4）
"""
from __future__ import annotations

from datetime import date, datetime
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote

from core.log_paths import packet_log_directory
from core.runtime_log_policy import (
    DEFAULT_LOG_RETENTION_DAYS,
    MAX_LOG_RETENTION_DAYS,
    MIN_LOG_RETENTION_DAYS,
)
from scada_mcp.context import ScadaMcpContext
from scada_mcp.protocol import McpServer, ToolDef, ToolExecutionError
from scdfe_d.device_panel import device_catalog as d_device_catalog, read_device as d_read_device

_RO_ANNOT = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}
_OPS_WRITE_ANNOT = {
    "readOnlyHint": False,
    "destructiveHint": False,
    "idempotentHint": False,
    "openWorldHint": False,
}
_CTRL_WRITE_ANNOT = {
    "readOnlyHint": False,
    "destructiveHint": True,
    "idempotentHint": False,
    "openWorldHint": False,
}


def _as_int(args: dict[str, Any], key: str, default: int | None = None, *, min_val: int | None = None, max_val: int | None = None) -> int | None:
    raw = args.get(key)
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        raise ValueError(f"参数 {key} 必须为整数")
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"参数 {key} 必须为整数") from exc
    if min_val is not None and val < min_val:
        raise ValueError(f"参数 {key} 不能小于 {min_val}")
    if max_val is not None and val > max_val:
        raise ValueError(f"参数 {key} 不能大于 {max_val}")
    return val


def _as_float(args: dict[str, Any], key: str, default: float | None = None, *, min_val: float | None = None, max_val: float | None = None) -> float | None:
    raw = args.get(key)
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        raise ValueError(f"参数 {key} 必须为数值")
    try:
        val = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"参数 {key} 必须为数值") from exc
    if min_val is not None and val < min_val:
        raise ValueError(f"参数 {key} 不能小于 {min_val}")
    if max_val is not None and val > max_val:
        raise ValueError(f"参数 {key} 不能大于 {max_val}")
    return val


def _as_str(args: dict[str, Any], key: str, default: str = "") -> str:
    raw = args.get(key)
    if raw is None:
        return default
    return str(raw).strip()


def _downsample_points(points: list[Any], max_points: int) -> tuple[list[Any], dict[str, Any]]:
    """保留首末点与极值特征的均匀降采样，并计算数值统计摘要，避免超大数组撑爆 LLM 上下文。"""
    n = len(points)
    vals: list[float] = []
    for pt in points:
        if isinstance(pt, (list, tuple)) and len(pt) >= 2 and isinstance(pt[1], (int, float)):
            vals.append(float(pt[1]))
        elif isinstance(pt, dict) and isinstance(pt.get("value"), (int, float)):
            vals.append(float(pt["value"]))
    stats: dict[str, Any] = {
        "total_points": n,
        "min": round(min(vals), 4) if vals else None,
        "max": round(max(vals), 4) if vals else None,
        "avg": round(sum(vals) / len(vals), 4) if vals else None,
        "latest": round(vals[-1], 4) if vals else None,
    }
    if n <= max_points or max_points < 2:
        stats["returned_points"] = n
        stats["downsampled"] = False
        return points, stats
    step = (n - 1) / float(max_points - 1)
    idxs = sorted({min(n - 1, int(round(i * step))) for i in range(max_points)} | {0, n - 1})
    sampled = [points[i] for i in idxs]
    stats["returned_points"] = len(sampled)
    stats["downsampled"] = True
    return sampled, stats


def _compact_trend_payload(raw: dict[str, Any], max_points: int) -> dict[str, Any]:
    out = dict(raw)
    series_list = raw.get("series")
    if isinstance(series_list, list):
        compact_series = []
        for s in series_list:
            if not isinstance(s, dict):
                continue
            item = dict(s)
            pts = item.get("points")
            if isinstance(pts, list):
                sampled, stats = _downsample_points(pts, max_points)
                item["points"] = sampled
                item["stats"] = stats
            compact_series.append(item)
        out["series"] = compact_series
    return out


_LOG_DATE_RE = re.compile(r"(20\d{2})[-_/]?(\d{2})[-_/]?(\d{2})")
_SCDFE_PROC_RE = re.compile(r"^(?P<proc>scdfe_[a-z]+-[a-z0-9_-]+?)-\d{8}-\d{2}\.log$", re.IGNORECASE)
_LOG_LINE_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d{1,6})?|\d{2}:\d{2}:\d{2})\s+"
    r"\[(?P<level>[^\]]+)\]\s*(?P<msg>.*)$"
)
_RUNTIME_LEVEL_ALIAS = {
    "DEBUG": "DEBUG",
    "INFO": "INFO",
    "NORMAL": "INFO",
    "日志": "INFO",
    "进程": "INFO",
    "PROCESS": "INFO",
    "报文": "INFO",
    "PACKET": "INFO",
    "WARN": "WARNING",
    "WARNING": "WARNING",
    "告警": "WARNING",
    "警告": "WARNING",
    "ERROR": "ERROR",
    "ERR": "ERROR",
    "FATAL": "ERROR",
    "CRITICAL": "ERROR",
    "错误": "ERROR",
}


def _normalize_runtime_log_date(raw: str) -> str:
    """将 YYYY-MM-DD 或 YYYYMMDD 规范化为 YYYY-MM-DD。"""
    text = str(raw or "").strip()
    if not text:
        return ""
    m = re.fullmatch(r"(\d{4})-?(\d{2})-?(\d{2})", text)
    if not m:
        raise ValueError(f"日期格式无效: {text!r}，应为 YYYY-MM-DD 或 YYYYMMDD")
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError as exc:
        raise ValueError(f"日期值无效: {text!r}") from exc


def _normalize_runtime_log_level(raw: str, *, strict: bool = False) -> str:
    """规范化日志级别为 INFO / WARNING / ERROR / DEBUG。"""
    text = str(raw or "").strip()
    if not text:
        return ""
    mapped = _RUNTIME_LEVEL_ALIAS.get(text.upper()) or _RUNTIME_LEVEL_ALIAS.get(text)
    if mapped:
        return mapped
    if strict:
        raise ValueError(f"不支持的日志级别: {text!r}，仅支持 INFO / WARNING / ERROR / DEBUG")
    return "INFO"


def _extract_runtime_log_date(rel_path: str, fallback_mtime: float) -> str:
    """从日志文件名或相对目录提取自然日 YYYY-MM-DD，缺失时回退文件修改日期。"""
    for candidate in (Path(rel_path).name, rel_path):
        m = _LOG_DATE_RE.search(candidate)
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
            except ValueError:
                pass
    try:
        return datetime.fromtimestamp(fallback_mtime).strftime("%Y-%m-%d")
    except (OSError, ValueError, OverflowError):
        return ""


def _parse_runtime_log_line(raw_line: str, line_no: int) -> dict[str, Any]:
    """解析 ScdfeLogger 或标准文本日志单行，统一输出级别与正文。"""
    line = raw_line.rstrip("\r\n")
    m = _LOG_LINE_RE.match(line)
    if m:
        return {
            "line_no": line_no,
            "timestamp": m.group("ts"),
            "level": _normalize_runtime_log_level(m.group("level"), strict=False),
            "raw_level": m.group("level").strip(),
            "message": m.group("msg").strip(),
            "raw": line,
        }
    return {
        "line_no": line_no,
        "timestamp": "",
        "level": "INFO",
        "raw_level": "",
        "message": line,
        "raw": line,
    }


def _runtime_log_roots(ctx: ScadaMcpContext, module: str) -> list[tuple[str, Path]]:
    """按模块范围解析去重后的运行日志根目录列表。"""
    scope = str(module or "all").strip().lower() or "all"
    if scope not in {"all", "portal", "scdfe_d", "scdfe_c", "packet"}:
        raise ValueError("module 仅支持 all / portal / scdfe_d / scdfe_c / packet")
    d_dir = Path(ctx.portal.d_log_dir).resolve()
    c_dir = Path(ctx.portal.log_dir).resolve()
    p_dir = Path(packet_log_directory(ctx.portal.log_dir)).resolve()

    candidates: list[tuple[str, Path]] = []
    if scope in {"all", "portal", "scdfe_d"}:
        candidates.append(("scdfe_d", d_dir))
    if scope in {"all", "scdfe_c"}:
        candidates.append(("scdfe_c", c_dir))
    if scope == "packet":
        candidates.append(("packet", p_dir))

    roots: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for mod_name, root in candidates:
        if root in seen:
            continue
        seen.add(root)
        roots.append((mod_name, root))
    return roots


def _scan_runtime_log_files(
    ctx: ScadaMcpContext,
    *,
    module: str = "all",
    date_str: str = "",
    filename_filter: str = "",
) -> dict[str, Any]:
    """安全扫描指定模块范围下的全部 .log 运行日志文件（支持日期与文件名过滤）。"""
    roots = _runtime_log_roots(ctx, module)
    norm_date = _normalize_runtime_log_date(date_str)
    fn_raw = str(filename_filter or "").strip()
    if fn_raw:
        if ".." in Path(fn_raw).parts or Path(fn_raw).is_absolute():
            raise ValueError("无效的日志文件名过滤条件")
    fn_needle = fn_raw.replace("\\", "/").lower()

    all_files: list[dict[str, Any]] = []
    for mod_name, root in roots:
        if not root.is_dir():
            continue
        for current, _dirnames, filenames in os.walk(root, followlinks=False):
            cur_path = Path(current)
            for fname in filenames:
                if not fname.lower().endswith(".log"):
                    continue
                full = cur_path / fname
                try:
                    if full.is_symlink():
                        continue
                    resolved = full.resolve()
                    if not resolved.is_relative_to(root):
                        continue
                    st = resolved.stat()
                except OSError:
                    continue
                rel = resolved.relative_to(root).as_posix()
                fdate = _extract_runtime_log_date(rel, st.st_mtime)
                proc_m = _SCDFE_PROC_RE.match(fname)
                proc_name = proc_m.group("proc") if proc_m else mod_name
                all_files.append({
                    "filename": rel,
                    "basename": fname,
                    "module": mod_name,
                    "process": proc_name,
                    "date": fdate,
                    "size": st.st_size,
                    "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    "_mtime_ts": st.st_mtime,
                    "_path": resolved,
                })

    all_files.sort(key=lambda item: (item["date"], item["_mtime_ts"], item["filename"]), reverse=True)
    all_dates = sorted({f["date"] for f in all_files if f["date"]}, reverse=True)
    total_bytes = sum(int(f["size"]) for f in all_files)

    matched: list[dict[str, Any]] = []
    for item in all_files:
        if norm_date and item["date"] != norm_date:
            continue
        if fn_needle and fn_needle not in item["filename"].lower() and fn_needle not in item["basename"].lower():
            continue
        matched.append(item)

    return {
        "module": str(module or "all").strip().lower() or "all",
        "directories": [{"module": m, "path": str(r)} for m, r in roots],
        "dates": all_dates,
        "total_files": len(all_files),
        "total_bytes": total_bytes,
        "matched_files": len(matched),
        "matched_bytes": sum(int(f["size"]) for f in matched),
        "files": matched,
    }


def register_tools(server: McpServer, ctx: ScadaMcpContext) -> None:
    """将全部 33 个 SCADA MCP Tools 注册到协议服务端。"""

    # =========================================================================
    # 一、态势与极地总览（4 个只读工具）
    # =========================================================================

    def _tool_health(_args: dict[str, Any]) -> dict[str, Any]:
        portal_health = ctx.call_portal(
            "GET",
            "/api/health",
            lambda: {
                "status": "ok",
                "module": "scada_portal",
                "scene": f"{ctx.portal.scene_name}/{ctx.portal.runtime_name}",
                "svg_ready": ctx.portal.svg_path.is_file(),
                "c_db_ready": ctx.portal.c_db.is_file(),
                "d_db_ready": ctx.portal.d_db.is_file(),
                "collector_running": ctx.portal.is_collector_running(),
                "history": ctx.portal.get_history_summary(),
            },
        )
        d_ok, d_health = ctx.call_scdfe_d_http("GET", "/api/health")
        return {
            "mcp": {
                "workspace_root": str(ctx.workspace_root),
                "scene": f"{ctx.scene_name}/{ctx.runtime_name}",
                "read_only": ctx.read_only,
                "allow_control": ctx.allow_control,
                "direct_only": ctx.direct_only,
                "portal_http_bridge": ctx.portal_url,
                "scdfe_d_http_bridge": ctx.scdfe_d_url,
                "scdfe_d_reachable": d_ok,
            },
            "portal": portal_health,
            "scdfe_d": d_health if d_ok else {"status": "offline_or_direct", "detail": str(d_health)},
        }

    server.register_tool(
        ToolDef(
            name="scada_health",
            description="检查南极秦岭站 SCADA 双端服务（scada_portal 与 scdfe_d）、数据库就绪状态、历史库摘要与当前 MCP 权限开关（read_only / allow_control）。",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            annotations=_RO_ANNOT,
            handler=_tool_health,
        )
    )

    def _tool_overview(_args: dict[str, Any]) -> dict[str, Any]:
        return ctx.call_portal("GET", "/api/overview", lambda: ctx.portal.get_overview())

    server.register_tool(
        ToolDef(
            name="scada_get_overview",
            description="获取全站实时运行总览：风电/光伏/柴发/储能/氢能/负荷实时功率、绿电占比、运行天数、累计发用电量与节油量、气象耦合与通信健康摘要。",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            annotations=_RO_ANNOT,
            handler=_tool_overview,
        )
    )

    def _tool_polar_cockpit(args: dict[str, Any]) -> dict[str, Any]:
        hours = _as_float(args, "hours", 6.0, min_val=0.5, max_val=72.0) or 6.0
        max_points = _as_int(args, "max_points", 120, min_val=10, max_val=1000) or 120
        data = ctx.call_portal(
            "GET",
            "/api/polar-cockpit",
            lambda: ctx.portal.get_polar_cockpit(hours=hours),
            query={"hours": hours},
        )
        # 裁剪长趋势曲线点列以节省上下文
        if isinstance(data, dict) and isinstance(data.get("curves"), dict):
            curves = {}
            for ck, cv in data["curves"].items():
                if isinstance(cv, list):
                    sampled, stats = _downsample_points(cv, max_points)
                    curves[ck] = {"points": sampled, "stats": stats}
                else:
                    curves[ck] = cv
            data = dict(data, curves=curves)
        return data

    server.register_tool(
        ToolDef(
            name="scada_get_polar_cockpit",
            description="获取极地管控 7 块核心保供卡片（孤网自持时长、储氢压力、量测健康率、风光出力、储能调度、极地气象耦合影响）及近 N 小时源荷/储能走势。",
            input_schema={
                "type": "object",
                "properties": {
                    "hours": {"type": "number", "description": "走势回溯小时数（0.5~72，默认 6）", "default": 6},
                    "max_points": {"type": "integer", "description": "每条曲线最大返回点数（自动均匀降采样，默认 120）", "default": 120},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_polar_cockpit,
        )
    )

    def _tool_energy_flow(_args: dict[str, Any]) -> dict[str, Any]:
        return ctx.call_portal("GET", "/api/energy-flow", lambda: ctx.portal.get_energy_flow())

    server.register_tool(
        ToolDef(
            name="scada_get_energy_flow",
            description="获取全景能量流向：风电、光伏、电储、氢能、柴发与科考负荷 6 大节点的实时双向功率流向与环境实测状态。",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            annotations=_RO_ANNOT,
            handler=_tool_energy_flow,
        )
    )

    # =========================================================================
    # 二、统计报表、专项分析与月报归档（6 个工具）
    # =========================================================================

    def _tool_statistics(args: dict[str, Any]) -> dict[str, Any]:
        period = _as_str(args, "period", "day").lower()
        if period not in {"day", "month", "year"}:
            raise ValueError("period 仅支持 day / month / year")
        date_str = _as_str(args, "date") or None
        compare = _as_str(args, "compare").lower()
        if compare not in {"", "prev_year"}:
            raise ValueError("compare 仅支持留空或 prev_year")
        fmt = _as_str(args, "format", "json").lower()
        if fmt not in {"json", "csv"}:
            raise ValueError("format 仅支持 json / csv")

        if fmt == "csv":
            raw = ctx.call_portal(
                "GET",
                "/api/statistics",
                lambda: ctx.portal.get_station_statistics(period=period, date_str=date_str, fmt="csv", compare=compare)[1],
                query={"period": period, "date": date_str, "compare": compare, "format": "csv"},
                expect_json=False,
            )
            text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
            return {"period": period, "date": date_str or "", "format": "csv", "csv": text}

        return ctx.call_portal(
            "GET",
            "/api/statistics",
            lambda: ctx.portal.get_station_statistics(period=period, date_str=date_str, fmt="json", compare=compare)[1],
            query={"period": period, "date": date_str, "compare": compare, "format": "json"},
        )

    server.register_tool(
        ToolDef(
            name="scada_get_statistics",
            description="查询全站按日/按月/按年发用电量统计、绿电占比、峰值负荷、能流桑基与节油汇总；支持 compare='prev_year' 跨年同期对比及 JSON/CSV 格式。",
            input_schema={
                "type": "object",
                "properties": {
                    "period": {"type": "string", "enum": ["day", "month", "year"], "description": "统计周期（默认 day）", "default": "day"},
                    "date": {"type": "string", "description": "目标日期（day: YYYY-MM-DD, month: YYYY-MM, year: YYYY；留空自动取最新有效时段）"},
                    "compare": {"type": "string", "enum": ["", "prev_year"], "description": "传 prev_year 开启去年同期对比", "default": ""},
                    "format": {"type": "string", "enum": ["json", "csv"], "description": "返回格式（默认 json）", "default": "json"},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_statistics,
        )
    )

    def _tool_analytics(args: dict[str, Any]) -> dict[str, Any]:
        hours = _as_float(args, "hours", 24.0, min_val=1.0, max_val=72.0) or 24.0
        include_scatter = bool(args.get("include_scatter_points", False))
        include_catalog = bool(args.get("include_trend_catalog", False))
        data = ctx.call_portal(
            "GET",
            "/api/analytics",
            lambda: ctx.portal.get_analytics_snapshot(hours=hours),
            query={"hours": hours},
        )
        if not isinstance(data, dict):
            return {"data": data}
        out = dict(data)
        if not include_scatter:
            for key in ("wind_scatter", "pv_scatter"):
                blk = out.get(key)
                if isinstance(blk, dict) and isinstance(blk.get("points"), list):
                    pts = blk["points"]
                    sampled, stats = _downsample_points(pts, 40)
                    out[key] = dict(blk, points=sampled, points_summary=stats)
        if isinstance(out.get("storage_curves"), dict):
            sc = {}
            for ck, cv in out["storage_curves"].items():
                if isinstance(cv, list):
                    sampled, stats = _downsample_points(cv, 60)
                    sc[ck] = {"points": sampled, "stats": stats}
                else:
                    sc[ck] = cv
            out["storage_curves"] = sc
        if not include_catalog and isinstance(out.get("trend_catalog"), list):
            out["trend_catalog_count"] = len(out["trend_catalog"])
            out["trend_catalog"] = out["trend_catalog"][:12]
            out["trend_catalog_truncated"] = out["trend_catalog_count"] > 12
        return out

    server.register_tool(
        ToolDef(
            name="scada_get_analytics",
            description="获取专项分析数据：风速-风电与辐照-光伏散点特性、11 台风机功率曲线理论基准与单机性能比（PR）劣化预警、8 套电化学储能均衡与 ΔSOC、氢能工艺链状态。",
            input_schema={
                "type": "object",
                "properties": {
                    "hours": {"type": "number", "description": "分析时长（小时，默认 24）", "default": 24},
                    "include_scatter_points": {"type": "boolean", "description": "是否返回全部原始散点坐标（默认 false，仅返回代表抽样以节约 token）", "default": False},
                    "include_trend_catalog": {"type": "boolean", "description": "是否返回全部 57 项小多图测点目录（默认 false）", "default": False},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_analytics,
        )
    )

    def _tool_daily_report(args: dict[str, Any]) -> dict[str, Any]:
        date_str = _as_str(args, "date") or None
        fmt = _as_str(args, "format", "json").lower()
        if fmt not in {"json", "csv"}:
            raise ValueError("format 仅支持 json / csv")
        if fmt == "csv":
            raw = ctx.call_portal(
                "GET",
                "/api/report/daily",
                lambda: ctx.portal.build_daily_report(date_str=date_str, fmt="csv")[1],
                query={"date": date_str, "format": "csv"},
                expect_json=False,
            )
            text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
            return {"date": date_str or "today", "format": "csv", "csv": text}
        return ctx.call_portal(
            "GET",
            "/api/report/daily",
            lambda: ctx.portal.build_daily_report(date_str=date_str, fmt="json")[1],
            query={"date": date_str, "format": "json"},
        )

    server.register_tool(
        ToolDef(
            name="scada_get_daily_report",
            description="生成指定日期的全站运行日报（含总发用电、绿电占比、逐小时明细与节油折算），支持 json 或 csv。",
            input_schema={
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "日期 YYYY-MM-DD（留空默认今日或最新采样日）"},
                    "format": {"type": "string", "enum": ["json", "csv"], "default": "json"},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_daily_report,
        )
    )

    def _tool_list_monthly_archives(_args: dict[str, Any]) -> dict[str, Any]:
        return ctx.call_portal("GET", "/api/reports/monthly", lambda: ctx.portal.list_monthly_archives())

    server.register_tool(
        ToolDef(
            name="scada_list_monthly_archives",
            description="查询已生成的月度运行归档报表列表（含总发电、总用电、绿电率、数据完整率、告警总数）以及历史库中所有可归档月份。",
            input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            annotations=_RO_ANNOT,
            handler=_tool_list_monthly_archives,
        )
    )

    def _tool_generate_monthly_archive(args: dict[str, Any]) -> dict[str, Any]:
        ctx.require_write("生成月度运行归档报表")
        month_str = _as_str(args, "month") or None
        return ctx.call_portal(
            "POST",
            "/api/reports/monthly/archive",
            lambda: ctx.portal.generate_monthly_archive(month_str=month_str, auto=False),
            payload={"month": month_str} if month_str else {},
        )

    server.register_tool(
        ToolDef(
            name="scada_generate_monthly_archive",
            description="手动触发指定月份的 A4 打印版离线 HTML 与 CSV 运行月报归档，落盘并写入 monthly_report_archives 索引。",
            input_schema={
                "type": "object",
                "properties": {
                    "month": {"type": "string", "description": "目标月份 YYYY-MM（留空默认归档最新有数据月份）"},
                },
                "additionalProperties": False,
            },
            annotations=_OPS_WRITE_ANNOT,
            handler=_tool_generate_monthly_archive,
        )
    )

    def _tool_read_monthly_archive(args: dict[str, Any]) -> dict[str, Any]:
        month_str = _as_str(args, "month")
        if not month_str:
            raise ValueError("请指定要读取的月份 month（格式 YYYY-MM）")
        fmt = _as_str(args, "format", "csv").lower()
        if fmt not in {"csv", "html"}:
            raise ValueError("format 仅支持 csv / html")
        raw = ctx.call_portal(
            "GET",
            "/api/reports/monthly/download",
            lambda: ctx.portal.get_monthly_archive_file(month_str=month_str, fmt=fmt)[2],
            query={"month": month_str, "format": fmt},
            expect_json=False,
        )
        text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
        max_chars = _as_int(args, "max_chars", 24000, min_val=1000, max_val=100000) or 24000
        truncated = len(text) > max_chars
        return {
            "month": month_str,
            "format": fmt,
            "total_chars": len(text),
            "truncated": truncated,
            "content": text[:max_chars],
        }

    server.register_tool(
        ToolDef(
            name="scada_read_monthly_archive",
            description="读取已归档指定月份的 CSV（推荐，便于 AI 直接汇总分析）或 A4 HTML 月报文本内容。",
            input_schema={
                "type": "object",
                "properties": {
                    "month": {"type": "string", "description": "归档月份 YYYY-MM"},
                    "format": {"type": "string", "enum": ["csv", "html"], "description": "读取格式（默认 csv）", "default": "csv"},
                    "max_chars": {"type": "integer", "description": "最大返回字符数（默认 24000）", "default": 24000},
                },
                "required": ["month"],
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_read_monthly_archive,
        )
    )

    # =========================================================================
    # 三、设备台账、明细、趋势对比与一次潮流（5 个只读工具）
    # =========================================================================

    def _tool_list_devices(args: dict[str, Any]) -> dict[str, Any]:
        category = _as_str(args, "category") or None
        search = _as_str(args, "search") or None
        only_alarm = bool(args.get("only_alarm", False))
        include_meas = bool(args.get("include_measurements", False))
        limit = _as_int(args, "limit", 60, min_val=1, max_val=300) or 60
        offset = _as_int(args, "offset", 0, min_val=0, max_val=10000) or 0

        raw = ctx.call_portal(
            "GET",
            "/api/devices",
            lambda: ctx.portal.get_devices(category=category, search=search),
            query={"category": category, "search": search},
        )
        items = list(raw.get("items") or [])
        if only_alarm:
            items = [d for d in items if int(d.get("alarm_count") or 0) > 0]
        total_matched = len(items)
        page_items = items[offset : offset + limit]

        if not include_meas:
            compact = []
            for d in page_items:
                metrics = d.get("metrics") or []
                key_vals = {}
                for m in metrics[:6]:
                    if isinstance(m, dict):
                        mk = m.get("metric") or m.get("attr") or m.get("label")
                        if mk:
                            key_vals[mk] = {
                                "label": m.get("label"),
                                "value": m.get("value"),
                                "unit": m.get("unit"),
                                "quality": m.get("quality"),
                            }
                compact.append({
                    "dev_id": d.get("dev_id"),
                    "table_name": d.get("table_name"),
                    "idx": d.get("idx"),
                    "name": d.get("name"),
                    "category": d.get("category"),
                    "run": d.get("run"),
                    "position": d.get("position"),
                    "bound_count": d.get("bound_count"),
                    "valid_count": d.get("valid_count"),
                    "alarm_count": d.get("alarm_count"),
                    "control_count": d.get("control_count"),
                    "key_metrics": key_vals,
                })
            page_items = compact

        return {
            "timestamp": raw.get("timestamp"),
            "categories": raw.get("categories"),
            "total": raw.get("total"),
            "matched": total_matched,
            "offset": offset,
            "limit": limit,
            "items": page_items,
        }

    server.register_tool(
        ToolDef(
            name="scada_list_devices",
            description="检索全站 222 台设备台账（支持按大类 wind/pv/diesel/storage/hydrogen/converter/load/line/bus/breaker、关键字或仅异常过滤），默认返回精简摘要以防上下文过长。",
            input_schema={
                "type": "object",
                "properties": {
                    "category": {"type": "string", "description": "设备大类（如 wind/pv/diesel/storage/hydrogen/converter/load/line/bus/breaker）"},
                    "search": {"type": "string", "description": "设备名称、表名或编号关键字"},
                    "only_alarm": {"type": "boolean", "description": "仅返回当前存在告警的设备", "default": False},
                    "include_measurements": {"type": "boolean", "description": "是否展开全部量测与控调明细（默认 false）", "default": False},
                    "limit": {"type": "integer", "description": "分页条数（1~300，默认 60）", "default": 60},
                    "offset": {"type": "integer", "description": "分页偏移（默认 0）", "default": 0},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_list_devices,
        )
    )

    def _tool_get_device_detail(args: dict[str, Any]) -> dict[str, Any]:
        table_name = _as_str(args, "table_name")
        idx = _as_int(args, "idx", min_val=0)
        if not table_name or idx is None:
            raise ValueError("需要有效的 table_name 与非负整数 idx")
        raw = ctx.call_portal("GET", "/api/devices", lambda: ctx.portal.get_devices())
        target = None
        for item in raw.get("items") or []:
            if str(item.get("table_name")) == table_name and int(item.get("idx", -1)) == idx:
                target = item
                break
        if target is None:
            raise FileNotFoundError(f"未找到设备 {table_name}[{idx}]")

        # 补充 scdfe_d 底层工程宽表实时参数（若可用）
        d_ok, d_detail = ctx.call_scdfe_d_http(
            "GET",
            "/api/device-measurements",
            query={"table": table_name, "idx": idx, "view": "full"},
        )
        if not d_ok:
            try:
                d_detail = d_read_device(ctx.device_store, table_name, str(idx), live=False)
            except Exception:
                d_detail = None

        return {
            "device": target,
            "scdfe_d_panel": d_detail,
        }

    server.register_tool(
        ToolDef(
            name="scada_get_device_detail",
            description=(
                "获取单台设备的完整实时画像：全部量测（当前值/质量/RTU点号/上下限，含交流设备三相线电压 uab/ubc/uca、"
                "三相相电压 ua/ub/uc、三相电流 ia/ib/ic，直流设备直流电压电流 u/i，以及变流器交流侧 ac_uab..ac_ic 与直流侧 dc_u/dc_i、i_u/i_i/j_u/j_i）、"
                "可控点清单（YK/YT 闭锁与边界）及 scdfe_d 底层工程宽表参数。"
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "table_name": {"type": "string", "description": "设备实体表名（如 ACWindGen / ACGenerator / ACLoad / ACBreak / DCGenerator / DCLoad / DCBreak / DCACConverter / DCDCConverter / DCStorageGen）"},
                    "idx": {"type": "integer", "description": "设备索引编号（非负整数）"},
                },
                "required": ["table_name", "idx"],
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_get_device_detail,
        )
    )

    def _tool_device_trend(args: dict[str, Any]) -> dict[str, Any]:
        table_name = _as_str(args, "table_name")
        idx = _as_int(args, "idx", min_val=0)
        if not table_name or idx is None:
            raise ValueError("需要有效的 table_name 与非负整数 idx")
        hours = _as_float(args, "hours", 24.0, min_val=0.1, max_val=168.0) or 24.0
        metric = _as_str(args, "metric") or None
        date_str = _as_str(args, "date") or None
        compare = _as_str(args, "compare") or None
        max_points = _as_int(args, "max_points", 120, min_val=10, max_val=1000) or 120

        raw = ctx.call_portal(
            "GET",
            f"/api/devices/{quote(table_name, safe='')}/{idx}/trend",
            lambda: ctx.portal.get_device_trend(
                table_name,
                idx,
                hours=hours,
                metric=metric,
                date_str=date_str,
                compare=compare,
            ),
            query={"hours": hours, "metric": metric, "date": date_str, "compare": compare},
            timeout=15.0,
        )
        return _compact_trend_payload(raw, max_points)

    server.register_tool(
        ToolDef(
            name="scada_get_device_trend",
            description="查询单台设备的历史采样曲线及统计极值（min/max/avg/latest），支持指定测点、日期、回溯小时数及 compare='prev_day' 昨日同比。",
            input_schema={
                "type": "object",
                "properties": {
                    "table_name": {"type": "string", "description": "设备实体表名（如 ACWindGen）"},
                    "idx": {"type": "integer", "description": "设备索引编号"},
                    "metric": {"type": "string", "description": "指定量测属性名（如 p/q/uab/ubc/uca/ua/ub/uc/ia/ib/ic/u/i/ac_uab/ac_ua/ac_ia/dc_u/dc_i/i_u/i_i/j_u/j_i/soc；留空返回主要测点）"},
                    "hours": {"type": "number", "description": "回溯小时数（默认 24）", "default": 24},
                    "date": {"type": "string", "description": "查询指定自然日 YYYY-MM-DD"},
                    "compare": {"type": "string", "enum": ["", "prev_day"], "description": "传 prev_day 叠加昨日同期曲线", "default": ""},
                    "max_points": {"type": "integer", "description": "每条曲线最大点数（默认 120）", "default": 120},
                },
                "required": ["table_name", "idx"],
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_device_trend,
        )
    )

    def _tool_compare_trends(args: dict[str, Any]) -> dict[str, Any]:
        raw_targets = args.get("targets")
        if not isinstance(raw_targets, list) or not raw_targets:
            raise ValueError("targets 必须为非空字符串数组，格式如 ['ACWindGen:1:p', 'DCStorageGen:1:soc']")
        if len(raw_targets) > 8:
            raise ValueError("单次最多同时对比 8 条测点曲线")
        parsed_targets: list[tuple[str, int, str]] = []
        target_strs: list[str] = []
        for item in raw_targets:
            s = str(item).strip()
            parts = s.split(":")
            if len(parts) != 3 or not parts[0] or not parts[2]:
                raise ValueError(f"目标格式错误: {s!r}，应为 Table:idx:metric")
            idx_val = int(parts[1])
            if idx_val < 0:
                raise ValueError(f"设备 idx 不能为负: {s!r}")
            parsed_targets.append((parts[0], idx_val, parts[2]))
            target_strs.append(f"{parts[0]}:{idx_val}:{parts[2]}")
        hours = _as_float(args, "hours", 24.0, min_val=0.25, max_val=168.0) or 24.0
        max_points = _as_int(args, "max_points", 120, min_val=10, max_val=1000) or 120

        raw = ctx.call_portal(
            "GET",
            "/api/trends/compare",
            lambda: ctx.portal.compare_trends(parsed_targets, hours=hours),
            query={"targets": ",".join(target_strs), "hours": hours},
            timeout=15.0,
        )
        return _compact_trend_payload(raw, max_points)

    server.register_tool(
        ToolDef(
            name="scada_compare_trends",
            description="最多 8 条跨设备测点历史曲线同轴对比（格式 Table:idx:metric），自动降采样并返回每条曲线的 min/max/avg/latest 统计摘要。",
            input_schema={
                "type": "object",
                "properties": {
                    "targets": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "maxItems": 8,
                        "description": "目标测点数组，每项为 'Table:idx:metric'（如 'ACWindGen:1:p'）",
                    },
                    "hours": {"type": "number", "description": "回溯小时数（默认 24）", "default": 24},
                    "max_points": {"type": "integer", "description": "每条曲线最大点数（默认 120）", "default": 120},
                },
                "required": ["targets"],
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_compare_trends,
        )
    )

    def _tool_powerflow_live(args: dict[str, Any]) -> dict[str, Any]:
        only_abnormal = bool(args.get("only_abnormal", False))
        include_slots = bool(args.get("include_svg_slots", False))
        raw = ctx.call_portal("GET", "/api/powerflow/live", lambda: ctx.portal.get_powerflow_live())
        if not isinstance(raw, dict):
            return {"data": raw}
        breakers = raw.get("breakers") or {}
        flows = raw.get("flows") or {}
        devices_live = raw.get("devices_live") or {}
        if only_abnormal:
            breakers = {k: v for k, v in breakers.items() if isinstance(v, dict) and (v.get("position") == 0 or v.get("alarm_count", 0) > 0)}
            devices_live = {k: v for k, v in devices_live.items() if isinstance(v, dict) and (v.get("alarm_count", 0) > 0 or v.get("run") == 0)}
        out: dict[str, Any] = {
            "timestamp": raw.get("timestamp"),
            "version": raw.get("version"),
            "counts": {
                "svg_slots": len(raw.get("svg_slots") or {}),
                "breakers": len(raw.get("breakers") or {}),
                "flows": len(raw.get("flows") or {}),
                "devices_live": len(raw.get("devices_live") or {}),
            },
            "flows": flows,
            "breakers": breakers,
            "devices_live": devices_live,
        }
        if include_slots:
            out["svg_slots"] = raw.get("svg_slots")
        return out

    server.register_tool(
        ToolDef(
            name="scada_get_powerflow_live",
            description="获取真实一次接线图（devices.svg）实时支路潮流方向、开关分合状态与设备实时运行状态；支持 only_abnormal=true 快速筛查异常/分闸设备。",
            input_schema={
                "type": "object",
                "properties": {
                    "only_abnormal": {"type": "boolean", "description": "是否仅返回异常、告警或分闸设备（默认 false）", "default": False},
                    "include_svg_slots": {"type": "boolean", "description": "是否包含全部 SVG 槽位原始映射（默认 false）", "default": False},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_powerflow_live,
        )
    )

    # =========================================================================
    # 四、告警中心、检修挂牌与控调审计（5 个工具）
    # =========================================================================

    def _tool_get_alarms(args: dict[str, Any]) -> dict[str, Any]:
        alarm_type = _as_str(args, "type") or None
        acked = _as_str(args, "acked") or None
        category = _as_str(args, "category") or None
        search = _as_str(args, "search") or None
        hide_maint = bool(args.get("hide_maintenance", False))
        limit = _as_int(args, "limit", 100, min_val=1, max_val=500) or 100

        raw = ctx.call_portal(
            "GET",
            "/api/alarms",
            lambda: ctx.portal.get_alarms(
                alarm_type=alarm_type,
                acked=acked,
                category=category,
                search=search,
                hide_maintenance=hide_maint,
            ),
            query={
                "type": alarm_type,
                "acked": acked,
                "category": category,
                "search": search,
                "hide_maintenance": "1" if hide_maint else "0",
            },
        )
        items = list(raw.get("items") or [])
        out = dict(raw)
        out["total_returned"] = min(len(items), limit)
        out["truncated"] = len(items) > limit
        out["items"] = items[:limit]
        return out

    server.register_tool(
        ToolDef(
            name="scada_get_alarms",
            description="查询当前全站活动告警列表与分类统计，支持按告警类型、确认状态、设备分类、关键字过滤及隐藏检修挂牌设备。",
            input_schema={
                "type": "object",
                "properties": {
                    "type": {"type": "string", "description": "告警类型（如 over_limit / under_limit / quality / comm）"},
                    "acked": {"type": "string", "enum": ["", "0", "1"], "description": "确认状态（'0' 未确认 / '1' 已确认）"},
                    "category": {"type": "string", "description": "设备大类过滤"},
                    "search": {"type": "string", "description": "关键字搜索"},
                    "hide_maintenance": {"type": "boolean", "description": "是否隐藏已挂检修牌设备的告警", "default": False},
                    "limit": {"type": "integer", "description": "最多返回条数（1~500，默认 100）", "default": 100},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_get_alarms,
        )
    )

    def _tool_get_alarm_history(args: dict[str, Any]) -> dict[str, Any]:
        alarm_type = _as_str(args, "type") or None
        state = _as_str(args, "state") or None
        search = _as_str(args, "search") or None
        limit = _as_int(args, "limit", 100, min_val=10, max_val=1000) or 100
        return ctx.call_portal(
            "GET",
            "/api/alarms/history",
            lambda: ctx.portal.get_alarm_history(
                alarm_type=alarm_type,
                state=state,
                search=search,
                limit=limit,
            ),
            query={"type": alarm_type, "state": state, "search": search, "limit": limit},
        )

    server.register_tool(
        ToolDef(
            name="scada_get_alarm_history",
            description="查询持久化历史告警事件与恢复记录（alarm_events），含首次触发、最近更新、恢复时间及确认人与备注。",
            input_schema={
                "type": "object",
                "properties": {
                    "type": {"type": "string", "description": "告警类型过滤"},
                    "state": {"type": "string", "enum": ["", "active", "recovered"], "description": "状态（active 活动中 / recovered 已恢复）"},
                    "search": {"type": "string", "description": "设备或告警详情关键字"},
                    "limit": {"type": "integer", "description": "返回条数（10~1000，默认 100）", "default": 100},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_get_alarm_history,
        )
    )

    def _tool_ack_alarms(args: dict[str, Any]) -> dict[str, Any]:
        ctx.require_write("确认活动告警")
        keys = args.get("keys")
        ack_all = bool(args.get("ack_all", False))
        if not ack_all and (not isinstance(keys, list) or not keys):
            raise ValueError("请提供要确认的告警 keys 数组，或显式设置 ack_all=true")
        if keys is not None:
            keys = [str(k) for k in keys if str(k).strip()]
        operator = _as_str(args, "operator", "AI-MCP")
        note = _as_str(args, "note")
        return ctx.call_portal(
            "POST",
            "/api/alarms/ack",
            lambda: ctx.portal.ack_alarms(keys=keys, ack_all=ack_all, operator=operator, note=note),
            payload={"keys": keys, "ack_all": ack_all, "operator": operator, "note": note},
        )

    server.register_tool(
        ToolDef(
            name="scada_ack_alarms",
            description="带操作人与现场核查备注确认单条、多条或全部活动告警，持久化写入 alarm_events（受 --read-only 开关保护）。",
            input_schema={
                "type": "object",
                "properties": {
                    "keys": {"type": "array", "items": {"type": "string"}, "description": "待确认告警的 alarm_key 列表"},
                    "ack_all": {"type": "boolean", "description": "是否一键确认全部活动告警", "default": False},
                    "operator": {"type": "string", "description": "确认操作人（默认 AI-MCP）", "default": "AI-MCP"},
                    "note": {"type": "string", "description": "现场核查与处置备注"},
                },
                "additionalProperties": False,
            },
            annotations=_OPS_WRITE_ANNOT,
            handler=_tool_ack_alarms,
        )
    )

    def _tool_manage_maintenance(args: dict[str, Any]) -> dict[str, Any]:
        action = _as_str(args, "action", "list").lower()
        if action == "list":
            return ctx.call_portal("GET", "/api/maintenance", lambda: ctx.portal.list_maintenance())
        if action == "set":
            ctx.require_write("设置设备检修挂牌")
            table_name = _as_str(args, "table_name")
            idx = _as_int(args, "idx", min_val=0)
            if not table_name or idx is None:
                raise ValueError("设置挂牌需要 table_name 与 idx")
            device_name = _as_str(args, "device_name")
            reason = _as_str(args, "reason") or "计划检修"
            operator = _as_str(args, "operator", "AI-MCP")
            hours = _as_float(args, "hours", 8.0, min_val=0.5, max_val=720.0) or 8.0
            return ctx.call_portal(
                "POST",
                "/api/maintenance",
                lambda: ctx.portal.set_maintenance(
                    table_name=table_name,
                    idx=idx,
                    device_name=device_name,
                    reason=reason,
                    operator=operator,
                    hours=hours,
                ),
                payload={
                    "table_name": table_name,
                    "idx": idx,
                    "device_name": device_name,
                    "reason": reason,
                    "operator": operator,
                    "hours": hours,
                },
            )
        if action == "clear":
            ctx.require_write("撤销设备检修挂牌")
            dev_id = _as_str(args, "dev_id")
            if not dev_id:
                table_name = _as_str(args, "table_name")
                idx = _as_int(args, "idx", min_val=0)
                if table_name and idx is not None:
                    dev_id = f"{table_name}:{idx}"
            if not dev_id:
                raise ValueError("撤销挂牌需要 dev_id（如 ACWindGen:1）或 table_name + idx")
            return ctx.call_portal(
                "DELETE",
                f"/api/maintenance/{quote(dev_id, safe='')}",
                lambda: ctx.portal.clear_maintenance(dev_id),
            )
        raise ValueError("action 仅支持 list / set / clear")

    server.register_tool(
        ToolDef(
            name="scada_manage_maintenance",
            description="管理设备检修挂牌：查看当前挂牌列表（list）、给设备挂检修牌并设定时长/原因（set）或摘除检修牌（clear）。",
            input_schema={
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "set", "clear"], "default": "list"},
                    "table_name": {"type": "string", "description": "设备表名（set/clear 时使用）"},
                    "idx": {"type": "integer", "description": "设备索引（set/clear 时使用）"},
                    "dev_id": {"type": "string", "description": "设备标识 Table:idx（clear 时可直接传入）"},
                    "device_name": {"type": "string", "description": "设备名称（set 时可选）"},
                    "reason": {"type": "string", "description": "检修原因说明（set 时使用）"},
                    "operator": {"type": "string", "description": "操作人（默认 AI-MCP）", "default": "AI-MCP"},
                    "hours": {"type": "number", "description": "预计检修时长（小时，默认 8）", "default": 8},
                },
                "additionalProperties": False,
            },
            annotations=_OPS_WRITE_ANNOT,
            handler=_tool_manage_maintenance,
        )
    )

    def _tool_control_audit(args: dict[str, Any]) -> dict[str, Any]:
        limit = _as_int(args, "limit", 50, min_val=1, max_val=200) or 50
        return ctx.call_portal(
            "GET",
            "/api/controls/audit",
            lambda: ctx.portal.get_control_audit(limit=limit),
            query={"limit": limit},
        )

    server.register_tool(
        ToolDef(
            name="scada_get_control_audit",
            description="查询遥控/遥调下发与量测上下限修改的持久化操作审计流水（control_audit）。",
            input_schema={
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "返回最近条数（1~200，默认 50）", "default": 50},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_control_audit,
        )
    )

    # =========================================================================
    # 五、通信诊断、四遥点表、南极气象与运行日志（9 个工具）
    # =========================================================================

    def _tool_comm_status(args: dict[str, Any]) -> dict[str, Any]:
        include_topology = bool(args.get("include_topology", True))
        rtus = ctx.call_portal("GET", "/api/comm/rtus", lambda: ctx.portal.get_comm_rtus())
        channels = ctx.call_portal("GET", "/api/comm/channels", lambda: ctx.portal.get_comm_channels())
        out: dict[str, Any] = {"rtus": rtus, "channels": channels}
        if include_topology:
            out["topology"] = ctx.call_portal("GET", "/api/comm/topology", lambda: ctx.portal.get_comm_topology())
        return out

    server.register_tool(
        ToolDef(
            name="scada_get_comm_status",
            description="查询前置通信全局健康态：全部 RTU 在线状态与健康率、通信通道收发帧数/错帧数/最近心跳及通信拓扑摘要。",
            input_schema={
                "type": "object",
                "properties": {
                    "include_topology": {"type": "boolean", "description": "是否附带全站通信拓扑图数据（默认 true）", "default": True},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_comm_status,
        )
    )

    def _tool_comm_points(args: dict[str, Any]) -> dict[str, Any]:
        kind = _as_str(args, "kind", "yc").lower()
        if kind not in {"yc", "yx", "yt", "yk"}:
            raise ValueError("kind 仅支持 yc / yx / yt / yk")
        rtu_id = _as_int(args, "rtu_id", min_val=0)
        search = _as_str(args, "search") or None
        limit = _as_int(args, "limit", 50, min_val=1, max_val=200) or 50
        offset = _as_int(args, "offset", 0, min_val=0, max_val=100000) or 0
        return ctx.call_portal(
            "GET",
            "/api/comm/points",
            lambda: ctx.portal.get_comm_points(kind=kind, rtu_id=rtu_id, search=search, limit=limit, offset=offset),
            query={"kind": kind, "rtu_id": rtu_id, "search": search, "limit": limit, "offset": offset},
        )

    server.register_tool(
        ToolDef(
            name="scada_get_comm_points",
            description="分页查询前置源库 scdfe_c.db 的四遥原始点（YC/YX/YT/YK），核对原始值、工程值、质量状态与最后刷新时间戳。",
            input_schema={
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["yc", "yx", "yt", "yk"], "default": "yc"},
                    "rtu_id": {"type": "integer", "description": "按 RTU 编号过滤（留空查全部）"},
                    "search": {"type": "string", "description": "点名或点号关键字"},
                    "limit": {"type": "integer", "description": "每页条数（1~200，默认 50）", "default": 50},
                    "offset": {"type": "integer", "description": "分页偏移（默认 0）", "default": 0},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_comm_points,
        )
    )

    def _tool_comm_completeness(args: dict[str, Any]) -> dict[str, Any]:
        days = _as_int(args, "days", 14, min_val=3, max_val=30) or 14
        return ctx.call_portal(
            "GET",
            "/api/comm/completeness",
            lambda: ctx.portal.get_comm_completeness(days=days),
            query={"days": days},
        )

    server.register_tool(
        ToolDef(
            name="scada_get_comm_completeness",
            description="查询近 3~30 天 15 组核心设备每日采样分钟完整率矩阵，用于精准定位哪天哪组设备发生了采集丢包或中断。",
            input_schema={
                "type": "object",
                "properties": {
                    "days": {"type": "integer", "description": "回溯天数（3~30，默认 14）", "default": 14},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_comm_completeness,
        )
    )

    def _tool_weather_control(args: dict[str, Any]) -> dict[str, Any]:
        action = _as_str(args, "action", "get").lower()
        if action == "get":
            return ctx.call_portal("GET", "/api/weather", lambda: ctx.portal.get_weather_state())
        if action == "restore_measured":
            ctx.require_write("恢复纯现场实测气象模式")
            payload = {"mode": "measured", "operator": _as_str(args, "operator", "AI-MCP")}
            return ctx.call_portal(
                "PUT",
                "/api/weather",
                lambda: ctx.portal.update_weather_profile(payload),
                payload=payload,
            )
        if action == "update":
            ctx.require_write("更新南极气象补录/工况推演配置")
            payload: dict[str, Any] = {
                "mode": _as_str(args, "mode", "manual"),
                "operator": _as_str(args, "operator", "AI-MCP"),
            }
            for field_name in (
                "preset",
                "temperature_c",
                "wind_speed_ms",
                "irradiance_wm2",
                "pressure_hpa",
                "icing_level",
                "snow_condition",
            ):
                if field_name in args:
                    payload[field_name] = args[field_name]
            return ctx.call_portal(
                "PUT",
                "/api/weather",
                lambda: ctx.portal.update_weather_profile(payload),
                payload=payload,
            )
        raise ValueError("action 仅支持 get / update / restore_measured")

    server.register_tool(
        ToolDef(
            name="scada_weather_control",
            description="查询南极气象 6 项实测传感器（气温/风速/辐照/气压/叶片覆冰/积雪）与极地保供耦合影响（action='get'），或按需补录缺项/加载极端工况推演（action='update'），或一键清空手工值恢复纯实测（action='restore_measured'）。",
            input_schema={
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["get", "update", "restore_measured"], "default": "get"},
                    "mode": {"type": "string", "enum": ["measured", "manual", "simulation"], "description": "模式（update 时使用）"},
                    "preset": {"type": "string", "description": "极端预设（polar_summer / polar_night / blizzard / katabatic / mild_cold / custom）"},
                    "temperature_c": {"type": ["number", "null"], "description": "环境气温 °C（传 null 表示留空不覆盖实测）"},
                    "wind_speed_ms": {"type": ["number", "null"], "description": "风速 m/s"},
                    "irradiance_wm2": {"type": ["number", "null"], "description": "太阳辐照度 W/m²"},
                    "pressure_hpa": {"type": ["number", "null"], "description": "大气气压 hPa"},
                    "icing_level": {"type": ["integer", "null"], "description": "风机叶片覆冰等级（0无 / 1轻 / 2中 / 3重）"},
                    "snow_condition": {"type": ["string", "null"], "description": "积雪天气（clear / light_snow / blowing_snow / blizzard）"},
                    "operator": {"type": "string", "description": "操作人（默认 AI-MCP）", "default": "AI-MCP"},
                },
                "additionalProperties": False,
            },
            annotations=_OPS_WRITE_ANNOT,
            handler=_tool_weather_control,
        )
    )

    def _tool_search_logs(args: dict[str, Any]) -> dict[str, Any]:
        mode = _as_str(args, "mode", "read").lower()
        record = _as_str(args, "record", "runtime")
        if mode == "list_files":
            name = _as_str(args, "name") or None
            return ctx.call_portal(
                "GET",
                "/api/logs/files",
                lambda: ctx.portal.list_log_files(record=record, name=name),
                query={"record": record, "name": name},
            )
        if mode == "read":
            filename = _as_str(args, "filename") or None
            process = _as_str(args, "process") or None
            level = _as_str(args, "level") or None
            direction = _as_str(args, "direction") or None
            keyword = _as_str(args, "keyword") or None
            limit = _as_int(args, "limit", 120, min_val=10, max_val=1000) or 120
            return ctx.call_portal(
                "GET",
                "/api/logs/read",
                lambda: ctx.portal.read_logs(
                    record=record,
                    filename=filename,
                    process=process,
                    level=level,
                    direction=direction,
                    keyword=keyword,
                    limit=limit,
                ),
                query={
                    "record": record,
                    "filename": filename,
                    "process": process,
                    "level": level,
                    "direction": direction,
                    "keyword": keyword,
                    "limit": limit,
                },
            )
        raise ValueError("mode 仅支持 read / list_files")

    server.register_tool(
        ToolDef(
            name="scada_search_logs",
            description="浏览年-月归档日志文件树（mode='list_files'）或按进程、级别、RX/TX 报文方向与关键字检索系统运行/通信/控制日志（mode='read'）。",
            input_schema={
                "type": "object",
                "properties": {
                    "mode": {"type": "string", "enum": ["read", "list_files"], "default": "read"},
                    "record": {"type": "string", "description": "日志类别（默认 runtime）", "default": "runtime"},
                    "name": {"type": "string", "description": "文件名关键字过滤（list_files 时使用）"},
                    "filename": {"type": "string", "description": "指定日志相对路径（留空查最新综合日志）"},
                    "process": {"type": "string", "description": "进程名过滤"},
                    "level": {"type": "string", "description": "日志级别（info / warning / error / frame / process）"},
                    "direction": {"type": "string", "description": "报文方向（RX / TX）"},
                    "keyword": {"type": "string", "description": "正文关键字"},
                    "limit": {"type": "integer", "description": "返回最大行数（10~1000，默认 120）", "default": 120},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_search_logs,
        )
    )

    def _tool_list_runtime_log_files(args: dict[str, Any]) -> dict[str, Any]:
        module = _as_str(args, "module", "all") or "all"
        date_str = _as_str(args, "date")
        filename = _as_str(args, "filename")
        limit = _as_int(args, "limit", 200, min_val=1, max_val=1000) or 200
        cfg = ctx.call_portal("GET", "/api/logs/config", lambda: ctx.portal.get_log_retention_config())
        scan = _scan_runtime_log_files(ctx, module=module, date_str=date_str, filename_filter=filename)
        public_files = [
            {k: v for k, v in item.items() if not k.startswith("_")}
            for item in scan["files"][:limit]
        ]
        return {
            "module": scan["module"],
            "retention_days": cfg.get("retention_days", DEFAULT_LOG_RETENTION_DAYS),
            "log_dir": cfg.get("log_dir", str(ctx.portal.d_log_dir)),
            "directories": scan["directories"],
            "dates": scan["dates"],
            "total_files": scan["total_files"],
            "matched_files": scan["matched_files"],
            "total_bytes": scan["total_bytes"],
            "matched_bytes": scan["matched_bytes"],
            "truncated": scan["matched_files"] > limit,
            "files": public_files,
        }

    server.register_tool(
        ToolDef(
            name="scada_list_runtime_log_files",
            description="列出 SCADA 按天归档运行日志文件清单（支持按 date、filename 与 module 范围过滤，并返回可用日期与占用字节数）。",
            input_schema={
                "type": "object",
                "properties": {
                    "module": {
                        "type": "string",
                        "enum": ["all", "portal", "scdfe_d", "scdfe_c", "packet"],
                        "description": "日志模块范围（默认 all，合并 scada_portal/scdfe_d 与 scdfe_c）",
                        "default": "all",
                    },
                    "date": {"type": "string", "description": "按自然日过滤（YYYY-MM-DD 或 YYYYMMDD）"},
                    "filename": {"type": "string", "description": "按文件名或相对路径关键字过滤"},
                    "limit": {"type": "integer", "description": "最多返回文件数（1~1000，默认 200）", "default": 200},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_list_runtime_log_files,
        )
    )

    def _tool_query_runtime_logs(args: dict[str, Any]) -> dict[str, Any]:
        module = _as_str(args, "module", "all") or "all"
        date_str = _as_str(args, "date")
        filename = _as_str(args, "filename")
        keyword = _as_str(args, "keyword")
        level_raw = _as_str(args, "level")
        level_filter = _normalize_runtime_log_level(level_raw, strict=True) if level_raw else ""
        limit = _as_int(args, "limit", 200, min_val=1, max_val=2000) or 200
        order = _as_str(args, "order", "desc").lower()
        if order not in {"desc", "asc"}:
            raise ValueError("order 仅支持 desc 或 asc")

        scan = _scan_runtime_log_files(ctx, module=module, date_str=date_str, filename_filter=filename)
        kw_lower = keyword.lower()
        target_files = scan["files"]
        # 优先精确匹配文件名/相对路径，否则遍历当前过滤集合（单次最多扫描 64 个文件防过载）
        if filename:
            norm_fn = filename.replace("\\", "/").lower()
            exact = [f for f in target_files if f["filename"].lower() == norm_fn or f["basename"].lower() == norm_fn]
            if exact:
                target_files = exact
        target_files = target_files[:64]

        total_lines = 0
        matched_lines = 0
        items: list[dict[str, Any]] = []
        scanned_names: list[str] = []
        for fmeta in target_files:
            fpath: Path = fmeta["_path"]
            scanned_names.append(fmeta["filename"])
            file_records: list[dict[str, Any]] = []
            try:
                with fpath.open("r", encoding="utf-8", errors="replace") as fp:
                    for line_no, raw_line in enumerate(fp, start=1):
                        if not raw_line.strip():
                            continue
                        total_lines += 1
                        rec = _parse_runtime_log_line(raw_line, line_no)
                        if level_filter and rec["level"] != level_filter:
                            continue
                        if kw_lower and kw_lower not in rec["raw"].lower():
                            continue
                        matched_lines += 1
                        file_records.append({
                            "filename": fmeta["filename"],
                            "module": fmeta["module"],
                            "date": fmeta["date"],
                            **rec,
                        })
            except OSError:
                continue
            if order == "desc":
                file_records.reverse()
            items.extend(file_records)

        if order == "asc":
            # 文件按时间正序排列，行号保持正序
            items.sort(key=lambda r: (r["date"], r["filename"], r["line_no"]))
        truncated = len(items) > limit
        return {
            "module": scan["module"],
            "date": _normalize_runtime_log_date(date_str),
            "filename": filename,
            "level": level_filter,
            "keyword": keyword,
            "order": order,
            "scanned_files": len(scanned_names),
            "files": scanned_names,
            "total_lines": total_lines,
            "matched_lines": matched_lines,
            "truncated": truncated,
            "items": items[:limit],
        }

    server.register_tool(
        ToolDef(
            name="scada_query_runtime_logs",
            description="按日期、文件名、关键字、级别（INFO/WARNING/ERROR）与行数上限查询 SCADA 按天运行日志内容。",
            input_schema={
                "type": "object",
                "properties": {
                    "module": {
                        "type": "string",
                        "enum": ["all", "portal", "scdfe_d", "scdfe_c", "packet"],
                        "description": "日志模块范围（默认 all）",
                        "default": "all",
                    },
                    "date": {"type": "string", "description": "目标日期（YYYY-MM-DD 或 YYYYMMDD）"},
                    "filename": {"type": "string", "description": "指定日志文件名或相对路径关键字"},
                    "keyword": {"type": "string", "description": "日志正文关键字（不区分大小写）"},
                    "level": {
                        "type": "string",
                        "enum": ["", "INFO", "WARNING", "ERROR", "DEBUG"],
                        "description": "日志级别过滤（INFO / WARNING / ERROR）",
                    },
                    "limit": {"type": "integer", "description": "最多返回日志行数（1~2000，默认 200）", "default": 200},
                    "order": {"type": "string", "enum": ["desc", "asc"], "description": "排序方向（默认 desc 最新优先）", "default": "desc"},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_query_runtime_logs,
        )
    )

    def _tool_get_runtime_log_policy(args: dict[str, Any]) -> dict[str, Any]:
        module = _as_str(args, "module", "all") or "all"
        cfg = ctx.call_portal("GET", "/api/logs/config", lambda: ctx.portal.get_log_retention_config())
        scan = _scan_runtime_log_files(ctx, module=module)
        return {
            "module": scan["module"],
            "retention_days": cfg.get("retention_days", DEFAULT_LOG_RETENTION_DAYS),
            "default_retention_days": DEFAULT_LOG_RETENTION_DAYS,
            "min_retention_days": MIN_LOG_RETENTION_DAYS,
            "max_retention_days": MAX_LOG_RETENTION_DAYS,
            "log_dir": cfg.get("log_dir", str(ctx.portal.d_log_dir)),
            "directories": scan["directories"],
            "file_count": scan["total_files"],
            "total_bytes": scan["total_bytes"],
            "dates": scan["dates"],
        }

    server.register_tool(
        ToolDef(
            name="scada_get_runtime_log_policy",
            description="获取 SCADA 运行日志保留策略与磁盘占用摘要（保留天数、日志目录、文件数、占用字节数与可用日期）。",
            input_schema={
                "type": "object",
                "properties": {
                    "module": {
                        "type": "string",
                        "enum": ["all", "portal", "scdfe_d", "scdfe_c", "packet"],
                        "description": "统计范围（默认 all）",
                        "default": "all",
                    },
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_get_runtime_log_policy,
        )
    )

    def _tool_set_runtime_log_retention(args: dict[str, Any]) -> dict[str, Any]:
        ctx.require_write("设置运行日志保留天数并清理过期日志")
        days = _as_int(
            args,
            "retention_days",
            DEFAULT_LOG_RETENTION_DAYS,
            min_val=MIN_LOG_RETENTION_DAYS,
            max_val=MAX_LOG_RETENTION_DAYS,
        )
        assert days is not None
        updated = ctx.call_portal(
            "PUT",
            "/api/logs/config",
            lambda: ctx.portal.set_log_retention_days(days),
            payload={"retention_days": days},
        )
        cleanup = ctx.call_portal(
            "POST",
            "/api/logs/cleanup",
            lambda: ctx.portal.cleanup_expired_logs(),
            payload={},
        )
        scan = _scan_runtime_log_files(ctx, module="all")
        return {
            "ok": True,
            "retention_days": updated.get("retention_days", days),
            "log_dir": updated.get("log_dir", str(ctx.portal.d_log_dir)),
            "updated_at": updated.get("updated_at"),
            "cleanup": cleanup,
            "file_count": scan["total_files"],
            "total_bytes": scan["total_bytes"],
        }

    server.register_tool(
        ToolDef(
            name="scada_set_runtime_log_retention",
            description="设置 SCADA 运行日志保留天数（1~3650 天，默认 90）并立即触发一次过期日志文件清理（受 --read-only 保护）。",
            input_schema={
                "type": "object",
                "properties": {
                    "retention_days": {
                        "type": "integer",
                        "description": "日志保留天数（1~3650，默认 90）",
                        "default": DEFAULT_LOG_RETENTION_DAYS,
                        "minimum": MIN_LOG_RETENTION_DAYS,
                        "maximum": MAX_LOG_RETENTION_DAYS,
                    },
                },
                "additionalProperties": False,
            },
            annotations=_OPS_WRITE_ANNOT,
            handler=_tool_set_runtime_log_retention,
        )
    )

    # =========================================================================
    # 六、高危控调与 scdfe_d 工程维护（4 个工具）
    # =========================================================================

    def _tool_scdfe_d_status(args: dict[str, Any]) -> dict[str, Any]:
        include_catalog = bool(args.get("include_catalog", False))
        include_history = bool(args.get("include_history", True))
        ok, ov = ctx.call_scdfe_d_http("GET", "/api/overview")
        if ok:
            out: dict[str, Any] = {"source": "http_8980", "overview": ov}
            if include_history:
                h_ok, hist = ctx.call_scdfe_d_http("GET", "/api/history")
                if h_ok:
                    out["history"] = hist
            if include_catalog:
                c_ok, cat = ctx.call_scdfe_d_http("GET", "/api/device-catalog")
                if c_ok:
                    out["catalog"] = cat
            return out

        store = ctx.device_store
        out = {
            "source": "direct_sqlite",
            "overview": dict(
                store.overview(),
                collector={"running": False, "interval_seconds": store.get_interval(), "note": "8980 Web 未连接，显示库内持久化周期"},
            ),
        }
        if include_history:
            out["history"] = store.history()
        if include_catalog:
            out["catalog"] = d_device_catalog(store)
        return out

    server.register_tool(
        ToolDef(
            name="scdfe_d_get_status",
            description="查询 scdfe_d（8980）设备量测工作台总览：加载设备数、点表映射与控调规模、当前采集周期、采集器运行态与最近采集批次耗时流水。",
            input_schema={
                "type": "object",
                "properties": {
                    "include_history": {"type": "boolean", "description": "是否返回最近采集批次耗时流水（默认 true）", "default": True},
                    "include_catalog": {"type": "boolean", "description": "是否返回全部实体表设备目录（默认 false）", "default": False},
                },
                "additionalProperties": False,
            },
            annotations=_RO_ANNOT,
            handler=_tool_scdfe_d_status,
        )
    )

    def _tool_update_device_limits(args: dict[str, Any]) -> dict[str, Any]:
        table_name = _as_str(args, "table_name")
        idx = _as_int(args, "idx", min_val=0)
        metric = _as_str(args, "metric")
        if not table_name or idx is None or not metric:
            raise ValueError("需要有效的 table_name、idx 与 metric")
        max_value = args.get("max_value")
        min_value = args.get("min_value")
        if max_value is not None and min_value is not None:
            if float(min_value) >= float(max_value):
                raise ValueError(f"下限 min_value ({min_value}) 必须严格小于上限 max_value ({max_value})")

        confirm = bool(args.get("confirm", False))
        reason = _as_str(args, "reason")
        if not confirm:
            # 安全预检模式：不落库，展示当前配置与拟变更边界
            detail = _tool_get_device_detail({"table_name": table_name, "idx": idx})
            cur_metric = next(
                (
                    m
                    for m in (detail["device"].get("metrics") or [])
                    if (m.get("metric") or m.get("attr")) == metric
                ),
                None,
            )
            if cur_metric is None:
                raise ValueError(f"设备 {table_name}[{idx}] 不存在量测属性 {metric}")
            return {
                "dry_run": True,
                "control_unlocked": ctx.allow_control,
                "message": "预检通过，尚未写入数据库。请向值班员确认拟修改限值后，使用 confirm=true 再次调用（需服务端启用 --allow-control）。",
                "target": {"table_name": table_name, "idx": idx, "device_name": detail["device"].get("name"), "metric": metric},
                "current": {"value": cur_metric.get("value"), "min_value": cur_metric.get("min_value"), "max_value": cur_metric.get("max_value"), "unit": cur_metric.get("unit")},
                "proposed": {"min_value": min_value, "max_value": max_value, "reason": reason},
            }

        ctx.require_control(f"修改量测上下限 {table_name}[{idx}].{metric}")
        return ctx.call_portal(
            "PUT",
            f"/api/devices/{quote(table_name, safe='')}/{idx}/limits",
            lambda: ctx.portal.update_device_measurement_limits(table_name, idx, metric, max_value, min_value),
            payload={"metric": metric, "max_value": max_value, "min_value": min_value},
        )

    server.register_tool(
        ToolDef(
            name="scada_update_device_limits",
            description="【高危操作】修改指定设备量测属性的告警上下限（min_value / max_value）。默认 confirm=false 仅执行安全预检；真正写库需启动参数 --allow-control 且显式传入 confirm=true。",
            input_schema={
                "type": "object",
                "properties": {
                    "table_name": {"type": "string", "description": "设备实体表名"},
                    "idx": {"type": "integer", "description": "设备索引编号"},
                    "metric": {"type": "string", "description": "量测属性名（如 p/q/uab/ua/ia/u/i/ac_uab/ac_ua/ac_ia/dc_u/dc_i/soc）"},
                    "min_value": {"type": ["number", "null"], "description": "新下限值（null 表示清除下限）"},
                    "max_value": {"type": ["number", "null"], "description": "新上限值（null 表示清除上限）"},
                    "reason": {"type": "string", "description": "修改原因说明"},
                    "confirm": {"type": "boolean", "description": "是否确认真正落盘修改（默认 false 仅预检）", "default": False},
                },
                "required": ["table_name", "idx", "metric"],
                "additionalProperties": False,
            },
            annotations=_CTRL_WRITE_ANNOT,
            handler=_tool_update_device_limits,
        )
    )

    def _tool_dispatch_control(args: dict[str, Any]) -> dict[str, Any]:
        table_name = _as_str(args, "table_name")
        idx = _as_int(args, "idx", min_val=0)
        control = _as_str(args, "control")
        if not table_name or idx is None or not control:
            raise ValueError("需要有效的 table_name、idx 与 control 属性名")
        if "value" not in args:
            raise ValueError("缺少下发目标值 value")
        value = args["value"]
        confirm = bool(args.get("confirm", False))
        reason = _as_str(args, "reason")

        if not confirm:
            detail = _tool_get_device_detail({"table_name": table_name, "idx": idx})
            ctrl_item = next(
                (c for c in (detail["device"].get("controls") or []) if c.get("attr") == control or c.get("control") == control),
                None,
            )
            if ctrl_item is None:
                raise ValueError(f"设备 {table_name}[{idx}] 不存在控调点 {control}")
            return {
                "dry_run": True,
                "control_unlocked": ctx.allow_control,
                "message": "控调安全预检完成，尚未下发任何现场指令。请向值班员核对闭锁状态与限值范围，取得明确授权后以 confirm=true 再次调用（需服务端启用 --allow-control）。",
                "target": {"table_name": table_name, "idx": idx, "device_name": detail["device"].get("name"), "control": control},
                "control_point": ctrl_item,
                "proposed_value": value,
                "reason": reason,
            }

        ctx.require_control(f"下发设备控调指令 {table_name}[{idx}].{control}={value}")
        return ctx.call_portal(
            "POST",
            f"/api/devices/{quote(table_name, safe='')}/{idx}/control",
            lambda: ctx.portal.dispatch_device_control(table_name, idx, control, value),
            payload={"control": control, "value": value},
        )

    server.register_tool(
        ToolDef(
            name="scada_dispatch_device_control",
            description="【高危物理控制】向指定设备下发遥控（YK 合/分）或遥调（YT 设定值）指令。默认 confirm=false 仅执行闭锁与范围预检；真正下发必须服务启用 --allow-control 且显式 confirm=true，全过程写入 control_audit 审计。",
            input_schema={
                "type": "object",
                "properties": {
                    "table_name": {"type": "string", "description": "设备实体表名"},
                    "idx": {"type": "integer", "description": "设备索引编号"},
                    "control": {"type": "string", "description": "控调属性名"},
                    "value": {"description": "指令目标值（遥控枚举或遥调数值）"},
                    "reason": {"type": "string", "description": "本次控调的操作依据与原因"},
                    "confirm": {"type": "boolean", "description": "是否确认真正下发物理控调（默认 false 仅安全预检）", "default": False},
                },
                "required": ["table_name", "idx", "control", "value"],
                "additionalProperties": False,
            },
            annotations=_CTRL_WRITE_ANNOT,
            handler=_tool_dispatch_control,
        )
    )

    def _tool_collector_control(args: dict[str, Any]) -> dict[str, Any]:
        action = _as_str(args, "action", "status").lower()
        if action == "status":
            ok, ov = ctx.call_scdfe_d_http("GET", "/api/overview")
            if ok:
                return {"source": "http_8980", "collector": ov.get("collector"), "interval_seconds": ov.get("collector", {}).get("interval_seconds")}
            return {"source": "direct_sqlite", "collector": {"running": False, "interval_seconds": ctx.device_store.get_interval()}}

        if action not in {"once", "set_interval", "start", "stop"}:
            raise ValueError("action 仅支持 status / once / set_interval / start / stop")

        interval_seconds = _as_int(args, "interval_seconds", min_val=1, max_val=60)
        if action == "set_interval" and interval_seconds is None:
            raise ValueError("set_interval 需要 interval_seconds（1~60 的整数秒）")

        confirm = bool(args.get("confirm", False))
        if not confirm:
            return {
                "dry_run": True,
                "control_unlocked": ctx.allow_control,
                "message": f"采集器操作「{action}」预检通过，尚未执行。请传入 confirm=true 确认执行（需启用 --allow-control）。",
                "action": action,
                "interval_seconds": interval_seconds,
            }

        ctx.require_control(f"scdfe_d 采集器控制 ({action})")
        if action == "once":
            ok, res = ctx.call_scdfe_d_http("POST", "/api/collector/once", {})
            if ok:
                return {"source": "http_8980", "result": res}
            return {"source": "direct_sqlite", "result": ctx.device_store.collect_once()}
        if action == "set_interval":
            ok, res = ctx.call_scdfe_d_http("PUT", "/api/collector/interval", {"interval_seconds": interval_seconds})
            if ok:
                return {"source": "http_8980", "result": res}
            ctx.device_store.set_interval_value(interval_seconds)
            return {"source": "direct_sqlite", "interval_seconds": ctx.device_store.get_interval(), "note": "已持久化至 scdfe_d.db，待 8980 服务启动时生效"}
        if action == "start":
            body = {"interval_seconds": interval_seconds} if interval_seconds is not None else {}
            ok, res = ctx.call_scdfe_d_http("POST", "/api/collector/start", body)
            if not ok:
                raise ToolExecutionError("scdfe_d Web 服务（8980）未运行，无法启动远程后台采集线程；可先使用 action='once' 执行单次本地采集。")
            return {"source": "http_8980", "result": res}
        if action == "stop":
            ok, res = ctx.call_scdfe_d_http("POST", "/api/collector/stop", {})
            if not ok:
                raise ToolExecutionError("scdfe_d Web 服务（8980）未运行，无需停止采集线程。")
            return {"source": "http_8980", "result": res}
        raise ValueError(f"未知操作: {action}")

    server.register_tool(
        ToolDef(
            name="scdfe_d_collector_control",
            description="查询或控制 scdfe_d 底层采集器：status（查运行状态与周期）、once（手动采一批）、set_interval（改 1~60 秒周期）、start/stop（启停 8980 后台采集线程）。写操作需 --allow-control 且 confirm=true。",
            input_schema={
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["status", "once", "set_interval", "start", "stop"], "default": "status"},
                    "interval_seconds": {"type": "integer", "description": "采集周期（1~60 秒，set_interval 或 start 时使用）"},
                    "confirm": {"type": "boolean", "description": "执行写动作时需显式确认（默认 false 仅预检）", "default": False},
                },
                "additionalProperties": False,
            },
            annotations=_CTRL_WRITE_ANNOT,
            handler=_tool_collector_control,
        )
    )
