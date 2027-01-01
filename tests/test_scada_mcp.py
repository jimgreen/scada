"""SCADA MCP 服务（scada_mcp）全量自动化测试。

覆盖：
1. JSON-RPC 2.0 / MCP 2025-03-26 协议握手、能力声明、错误码与通知；
2. 全部 33 个 Tools（只读查询、AI 降采样、运维写、月报归档、按天运行日志管理、高危控调三层安全护栏与预检）；
3. 全部 7 个静态 Resources 与 2 个动态 Resource Templates；
4. 全部 5 个运维专家 Prompts；
5. Stdio 传输层（NDJSON 与 Content-Length 帧，含真实子进程端到端）；
6. Streamable HTTP 传输层（/health、/mcp、Mcp-Session-Id、JSON/SSE、DELETE、Bearer 鉴权）。
"""
from __future__ import annotations

from contextlib import closing
import http.client
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from scada_mcp.server import build_mcp_server
from scada_mcp.transport_http import make_http_server
from scada_mcp.transport_stdio import serve_stdio


def _create_isolated_workspace(root: Path) -> dict[str, Path]:
    """构建一个完整、隔离的秦岭站临时工作区（零污染真实数据）。"""
    scene_dir = root / "qinling" / "realtime"
    fes_dir = scene_dir / "sqldb" / "fes"
    model_dir = scene_dir / "sqldb" / "model"
    scada_dir = scene_dir / "sqldb" / "scada"
    svg_dir = scene_dir / "model"
    log_dir = scada_dir / "logs" / "2026" / "12"
    for d in (fes_dir, model_dir, scada_dir, svg_dir, log_dir):
        d.mkdir(parents=True, exist_ok=True)

    c_db = fes_dir / "scdfe_c.db"
    d_db = scada_dir / "scdfe_d.db"
    model_db = model_dir / "devices.db"
    svg_path = svg_dir / "devices.svg"
    hist_db = scada_dir / "scada_portal_history.db"

    now_ms = int(time.time() * 1000)

    # 1. 前置四遥源库 scdfe_c.db
    with closing(sqlite3.connect(c_db)) as conn:
        conn.executescript(
            """
            CREATE TABLE fes_rtu_define (
                rtu_id INTEGER PRIMARY KEY, channel_id INTEGER, channel_type TEXT,
                name TEXT, process_enable INTEGER DEFAULT 0, status INTEGER DEFAULT 0,
                refresh_time INTEGER DEFAULT 0
            );
            CREATE TABLE fes_channel_iec104_define (
                id INTEGER PRIMARY KEY, channel_id INTEGER, rtu_addr INTEGER,
                remote_host TEXT, remote_port INTEGER
            );
            CREATE TABLE fes_yc_define (
                rtu_id INTEGER, pnt_no INTEGER, name TEXT,
                raw_value REAL, value REAL, status INTEGER, refresh_time INTEGER
            );
            CREATE TABLE fes_yx_define (
                rtu_id INTEGER, pnt_no INTEGER, name TEXT,
                raw_status INTEGER, value INTEGER, status INTEGER, refresh_time INTEGER
            );
            CREATE TABLE fes_yk_define (
                rtu_id INTEGER, pnt_no INTEGER, name TEXT,
                value INTEGER, status INTEGER, refresh_time INTEGER, cmd_handle_time INTEGER
            );
            CREATE TABLE fes_yt_define (
                rtu_id INTEGER, pnt_no INTEGER, name TEXT,
                value REAL, status INTEGER, refresh_time INTEGER, cmd_handle_time INTEGER
            );
            CREATE TABLE fes_channel_runtime_status (
                service_name TEXT, channel_id INTEGER, protocol TEXT, channel_name TEXT,
                state TEXT, running INTEGER, connection_state TEXT, process_pid INTEGER DEFAULT 0,
                rx_count INTEGER, tx_count INTEGER, error_count INTEGER,
                last_error TEXT, process_error TEXT, process_heartbeat_time INTEGER,
                diagnostic_json TEXT
            );
            """
        )
        conn.execute(
            "INSERT INTO fes_rtu_define VALUES (3, 3, 'iec104', '秦岭站RTU-3', 1, 1, ?)",
            (now_ms,),
        )
        conn.execute("INSERT INTO fes_channel_iec104_define VALUES (3, 3, 1, '127.0.0.1', 2405)")
        conn.execute(
            "INSERT INTO fes_yc_define VALUES (3, 1, 'ACWindGen.1.p', 36.5, 36.5, 0, ?)",
            (now_ms,),
        )
        conn.execute(
            "INSERT INTO fes_yc_define VALUES (3, 2, 'ACWindGen.1.wind_speed', 9.2, 9.2, 0, ?)",
            (now_ms,),
        )
        conn.execute(
            "INSERT INTO fes_yc_define VALUES (3, 3, 'ACWindGen.1.temperature', -18.5, -18.5, 0, ?)",
            (now_ms,),
        )
        conn.execute(
            "INSERT INTO fes_yx_define VALUES (3, 1, 'ACBreak.1.position', 1, 1, 0, ?)",
            (now_ms,),
        )
        conn.execute(
            "INSERT INTO fes_yt_define VALUES (3, 1, 'ACWindGen.1.p_set', 30.0, 0, ?, 0)",
            (now_ms,),
        )
        conn.execute(
            "INSERT INTO fes_channel_runtime_status VALUES "
            "('scdfe_c', 3, 'iec104', 'IEC104-秦岭站', 'running', 1, 'connected', 1001, 1200, 300, 0, '', '', ?, '{}')",
            (now_ms,),
        )
        conn.commit()

    # 2. 设备实体宽表库 scdfe_d.db（采用 scdfe_d 标准 10 列量测 + 9 列控调结构）
    with closing(sqlite3.connect(d_db)) as conn:
        def meas_cols(attr: str) -> str:
            return ", ".join([
                f'"{attr}" REAL',
                f'"{attr}_qual" INTEGER',
                f'"{attr}_pre" REAL',
                f'"{attr}_time" INTEGER',
                f'"{attr}_notuse" INTEGER DEFAULT 0',
                f'"{attr}_weight" REAL DEFAULT 1.0',
                f'"{attr}_rtu" INTEGER',
                f'"{attr}_pnt" INTEGER',
                f'"{attr}_max" REAL',
                f'"{attr}_min" REAL',
            ])

        def ctrl_cols(attr: str) -> str:
            return ", ".join([
                f'"{attr}" REAL',
                f'"{attr}_cmd_time" INTEGER',
                f'"{attr}_cmd_status" INTEGER DEFAULT 0',
                f'"{attr}_cmd_ack_time" INTEGER',
                f'"{attr}_cmd_notuse" INTEGER DEFAULT 0',
                f'"{attr}_cmd_rtu" INTEGER',
                f'"{attr}_cmd_pnt" INTEGER',
                f'"{attr}_cmd_max" REAL',
                f'"{attr}_cmd_min" REAL',
            ])

        conn.executescript(
            f"""
            CREATE TABLE ACWindGen (
                idx INTEGER PRIMARY KEY,
                name TEXT,
                {meas_cols("p")},
                {meas_cols("wind_speed")},
                {meas_cols("temperature")},
                {ctrl_cols("p_set")}
            );
            CREATE TABLE ACLoad (
                idx INTEGER PRIMARY KEY,
                name TEXT,
                {meas_cols("p")}
            );
            CREATE TABLE DCStorageGen (
                idx INTEGER PRIMARY KEY,
                name TEXT,
                {meas_cols("p")},
                {meas_cols("soc")}
            );
            """
        )
        now_iso = now_ms
        conn.execute(
            """
            INSERT INTO ACWindGen (
                idx, name,
                p, p_qual, p_rtu, p_pnt, p_notuse, p_max, p_min, p_time,
                wind_speed, wind_speed_qual, wind_speed_rtu, wind_speed_pnt, wind_speed_notuse, wind_speed_time,
                temperature, temperature_qual, temperature_rtu, temperature_pnt, temperature_notuse, temperature_time,
                p_set, p_set_cmd_status, p_set_cmd_notuse, p_set_cmd_rtu, p_set_cmd_pnt, p_set_cmd_max, p_set_cmd_min
            ) VALUES (
                1, '交流风电-1',
                36.5, 0, 3, 1, 0, 50.0, 0.0, ?,
                9.2, 0, 3, 2, 0, ?,
                -18.5, 0, 3, 3, 0, ?,
                30.0, 0, 0, 3, 1, 50.0, 0.0
            )
            """,
            (now_iso, now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO ACLoad (idx, name, p, p_qual, p_rtu, p_pnt, p_notuse, p_max, p_min, p_time)
            VALUES (1, '科考主楼负荷', 82.0, 3, 3, 10, 0, 60.0, 0.0, ?)
            """,
            (now_iso,),
        )
        conn.execute(
            """
            INSERT INTO DCStorageGen (
                idx, name,
                p, p_qual, p_rtu, p_pnt, p_notuse, p_time,
                soc, soc_qual, soc_rtu, soc_pnt, soc_notuse, soc_time
            ) VALUES (1, '直流储能-1', 12.0, 0, 3, 20, 0, ?, 78.5, 0, 3, 21, 0, ?)
            """,
            (now_iso, now_iso),
        )
        conn.commit()

    # 3. 静态模型库 devices.db
    with closing(sqlite3.connect(model_db)) as conn:
        conn.executescript(
            """
            CREATE TABLE ACWindGen (idx INTEGER PRIMARY KEY, name TEXT, rated_capacity TEXT);
            CREATE TABLE DCStorageGen (idx INTEGER PRIMARY KEY, name TEXT, energy_capacity REAL);
            INSERT INTO ACWindGen VALUES (1, '交流风电-1', '50 kW');
            INSERT INTO DCStorageGen VALUES (1, '直流储能-1', 200.0);
            """
        )
        conn.commit()

    # 4. 最小一次接线图 SVG
    svg_path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 120"><rect width="200" height="120" fill="#111"/></svg>',
        encoding="utf-8",
    )

    # 5. 示例运行日志
    (log_dir / "scada-portal-2026-12-03.log").write_text(
        "2026-12-03 10:00:00 [INFO] scada_portal: 启动完成\n"
        "2026-12-03 10:01:00 [ERROR] scdfe_c: RTU-3 偶发超时重试\n",
        encoding="utf-8",
    )

    return {
        "root": root,
        "c_db": c_db,
        "d_db": d_db,
        "model_db": model_db,
        "svg_path": svg_path,
        "log_dir": scada_dir / "logs",
        "hist_db": hist_db,
    }


class ScadaMcpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.paths = _create_isolated_workspace(Path(self.temp.name))

        # 默认安全模式（allow_control=False, direct_only=True）
        self.mcp, self.ctx = build_mcp_server(
            workspace_root=self.paths["root"],
            runtime_name="realtime",
            scene_name="qinling",
            direct_only=True,
            read_only=False,
            allow_control=False,
        )
        # 触发初始建表并写入一条真实采样，保障曲线与统计测试有数据
        self.ctx.portal._init_history_db()
        self.ctx.portal.sample_once()
        self.addCleanup(self.ctx.close)

    def _rpc(self, method: str, params: dict | None = None, req_id: int = 1, server=None):
        srv = server or self.mcp
        msg = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            msg["params"] = params
        return srv.handle_payload(msg)

    def _call_tool(self, name: str, arguments: dict | None = None, server=None) -> tuple[bool, dict]:
        resp = self._rpc("tools/call", {"name": name, "arguments": arguments or {}}, server=server)
        self.assertIn("result", resp, f"工具 {name} 返回协议错误: {resp}")
        result = resp["result"]
        is_err = bool(result.get("isError"))
        payload = result.get("structuredContent")
        if payload is None:
            payload = json.loads(result["content"][0]["text"])
        return is_err, payload

    def test_01_protocol_handshake_and_catalog(self):
        init = self._rpc("initialize", {"protocolVersion": "2025-03-26", "clientInfo": {"name": "unit-test", "version": "1"}})
        self.assertEqual(init["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(init["result"]["serverInfo"]["name"], "qinling-scada-mcp")
        self.assertIn("instructions", init["result"])

        # 通知不返回响应体
        notif = self.mcp.handle_payload({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertIsNone(notif)

        self.assertEqual(self._rpc("ping")["result"], {})

        tools = self._rpc("tools/list")["result"]["tools"]
        self.assertEqual(len(tools), 33)
        tool_names = {t["name"] for t in tools}
        self.assertIn("scada_get_overview", tool_names)
        self.assertIn("scada_dispatch_device_control", tool_names)
        self.assertIn("scdfe_d_collector_control", tool_names)
        self.assertIn("scada_list_runtime_log_files", tool_names)
        self.assertIn("scada_query_runtime_logs", tool_names)
        self.assertIn("scada_get_runtime_log_policy", tool_names)
        self.assertIn("scada_set_runtime_log_retention", tool_names)

        resources = self._rpc("resources/list")["result"]["resources"]
        self.assertEqual(len(resources), 7)

        templates = self._rpc("resources/templates/list")["result"]["resourceTemplates"]
        self.assertEqual(len(templates), 2)

        prompts = self._rpc("prompts/list")["result"]["prompts"]
        self.assertEqual(len(prompts), 5)

        # 未知方法与未知工具错误码校验
        bad_method = self._rpc("unknown/method")
        self.assertEqual(bad_method["error"]["code"], -32601)
        bad_tool = self._rpc("tools/call", {"name": "no_such_tool"})
        self.assertEqual(bad_tool["error"]["code"], -32602)

    def test_02_readonly_tools_and_ai_compaction(self):
        for tool_name, args in (
            ("scada_health", {}),
            ("scada_get_overview", {}),
            ("scada_get_polar_cockpit", {"hours": 6, "max_points": 30}),
            ("scada_get_energy_flow", {}),
            ("scada_get_statistics", {"period": "day", "compare": "prev_year"}),
            ("scada_get_statistics", {"period": "day", "format": "csv"}),
            ("scada_get_analytics", {"hours": 24}),
            ("scada_get_daily_report", {"format": "json"}),
            ("scada_list_monthly_archives", {}),
            ("scada_list_devices", {"limit": 10}),
            ("scada_get_device_detail", {"table_name": "ACWindGen", "idx": 1}),
            ("scada_get_device_trend", {"table_name": "ACWindGen", "idx": 1, "hours": 6, "compare": "prev_day"}),
            ("scada_compare_trends", {"targets": ["ACWindGen:1:p", "DCStorageGen:1:soc"], "hours": 6}),
            ("scada_get_powerflow_live", {"only_abnormal": False}),
            ("scada_get_alarms", {}),
            ("scada_get_alarm_history", {"limit": 20}),
            ("scada_get_control_audit", {"limit": 10}),
            ("scada_get_comm_status", {}),
            ("scada_get_comm_points", {"kind": "yc", "rtu_id": 3}),
            ("scada_get_comm_completeness", {"days": 7}),
            ("scada_weather_control", {"action": "get"}),
            ("scada_search_logs", {"mode": "list_files"}),
            ("scada_search_logs", {"mode": "read", "level": "error"}),
            ("scdfe_d_get_status", {"include_catalog": True}),
            ("scdfe_d_collector_control", {"action": "status"}),
        ):
            is_err, payload = self._call_tool(tool_name, args)
            self.assertFalse(is_err, f"只读工具 {tool_name} 执行异常: {payload}")

        # 确认设备列表中包含测试风机且为精简摘要结构
        is_err, devs = self._call_tool("scada_list_devices", {"search": "风电"})
        self.assertFalse(is_err)
        self.assertEqual(devs["matched"], 1)
        self.assertIn("key_metrics", devs["items"][0])

    def test_03_ops_writes_and_read_only_guard(self):
        # 1. 气象补录与恢复纯实测
        is_err, w1 = self._call_tool(
            "scada_weather_control",
            {"action": "update", "mode": "manual", "temperature_c": -26.0, "operator": "AI-测试"},
        )
        self.assertFalse(is_err, w1)
        self.assertEqual(w1["effective"]["temperature_c"], -26.0)

        is_err, w2 = self._call_tool("scada_weather_control", {"action": "restore_measured"})
        self.assertFalse(is_err, w2)
        self.assertEqual(w2["profile"]["mode"], "measured")

        # 2. 设备检修挂牌与撤销
        is_err, m1 = self._call_tool(
            "scada_manage_maintenance",
            {"action": "set", "table_name": "ACLoad", "idx": 1, "reason": "定期巡检", "hours": 4},
        )
        self.assertFalse(is_err, m1)
        is_err, m2 = self._call_tool(
            "scada_manage_maintenance",
            {"action": "clear", "table_name": "ACLoad", "idx": 1},
        )
        self.assertFalse(is_err, m2)

        # 3. 确认活动告警（ACLoad.p = 82 > max 60 且 qual=3 产生越上限告警）
        is_err, alarms = self._call_tool("scada_get_alarms")
        self.assertFalse(is_err)
        self.assertGreaterEqual(len(alarms["items"]), 1)
        first_key = alarms["items"][0]["key"]
        is_err, ack_res = self._call_tool(
            "scada_ack_alarms",
            {"keys": [first_key], "operator": "AI-测试", "note": "已核实负荷峰值"},
        )
        self.assertFalse(is_err, ack_res)

        # 4. 手动生成月报归档并读取 CSV
        is_err, arch = self._call_tool("scada_generate_monthly_archive", {})
        self.assertFalse(is_err, arch)
        month_str = arch["month_key"]
        is_err, csv_doc = self._call_tool("scada_read_monthly_archive", {"month": month_str, "format": "csv"})
        self.assertFalse(is_err, csv_doc)
        self.assertIn("kWh", csv_doc["content"])

        # 5. --read-only 全局只读模式严格拦截运维写操作
        ro_mcp, ro_ctx = build_mcp_server(
            workspace_root=self.paths["root"],
            runtime_name="realtime",
            scene_name="qinling",
            direct_only=True,
            read_only=True,
            allow_control=True,  # read_only 优先级更高，必须强制禁用 allow_control
        )
        self.addCleanup(ro_ctx.close)
        self.assertFalse(ro_ctx.allow_control)
        is_err, blocked = self._call_tool(
            "scada_weather_control",
            {"action": "restore_measured"},
            server=ro_mcp,
        )
        self.assertTrue(is_err)
        self.assertIn("只读模式", blocked["error"])

    def test_04_high_risk_control_safety_guards(self):
        # 1. 默认 confirm=false 仅返回安全预检（不落盘）
        is_err, preview = self._call_tool(
            "scada_update_device_limits",
            {"table_name": "ACWindGen", "idx": 1, "metric": "p", "min_value": 0.0, "max_value": 55.0},
        )
        self.assertFalse(is_err, preview)
        self.assertTrue(preview["dry_run"])
        self.assertFalse(preview["control_unlocked"])

        # 2. 未启用 --allow-control 时，即使 confirm=true 也必须拒绝
        is_err, denied = self._call_tool(
            "scada_update_device_limits",
            {"table_name": "ACWindGen", "idx": 1, "metric": "p", "min_value": 0.0, "max_value": 55.0, "confirm": True},
        )
        self.assertTrue(is_err)
        self.assertIn("--allow-control", denied["error"])

        is_err, ctrl_preview = self._call_tool(
            "scada_dispatch_device_control",
            {"table_name": "ACWindGen", "idx": 1, "control": "p_set", "value": 35.0},
        )
        self.assertFalse(is_err, ctrl_preview)
        self.assertTrue(ctrl_preview["dry_run"])

        is_err, ctrl_denied = self._call_tool(
            "scada_dispatch_device_control",
            {"table_name": "ACWindGen", "idx": 1, "control": "p_set", "value": 35.0, "confirm": True},
        )
        self.assertTrue(is_err)
        self.assertIn("--allow-control", ctrl_denied["error"])

        # 3. 显式启用 --allow-control 且 confirm=true 时执行成功并写入审计
        ul_mcp, ul_ctx = build_mcp_server(
            workspace_root=self.paths["root"],
            runtime_name="realtime",
            scene_name="qinling",
            direct_only=True,
            allow_control=True,
        )
        self.addCleanup(ul_ctx.close)

        # 下限 >= 上限拦截
        is_err, bad_lim = self._call_tool(
            "scada_update_device_limits",
            {"table_name": "ACWindGen", "idx": 1, "metric": "p", "min_value": 60.0, "max_value": 50.0, "confirm": True},
            server=ul_mcp,
        )
        self.assertTrue(is_err)

        # 合法改限落盘
        is_err, ok_lim = self._call_tool(
            "scada_update_device_limits",
            {"table_name": "ACWindGen", "idx": 1, "metric": "p", "min_value": 0.0, "max_value": 55.0, "confirm": True},
            server=ul_mcp,
        )
        self.assertFalse(is_err, ok_lim)
        self.assertEqual(ok_lim["max_value"], 55.0)

        # 合法遥调落盘
        is_err, ok_ctl = self._call_tool(
            "scada_dispatch_device_control",
            {"table_name": "ACWindGen", "idx": 1, "control": "p_set", "value": 35.0, "confirm": True},
            server=ul_mcp,
        )
        self.assertFalse(is_err, ok_ctl)

        # 核对控调审计流水（至少记录本次遥调下发）
        is_err, audit = self._call_tool("scada_get_control_audit", {"limit": 10}, server=ul_mcp)
        self.assertFalse(is_err)
        self.assertGreaterEqual(len(audit.get("items") or []), 1)

    def test_05_resources_templates_and_prompts(self):
        # 读取全部 7 个静态资源
        for uri in (
            "scada://overview",
            "scada://alarms/active",
            "scada://weather",
            "scada://comm/status",
            "scada://devices/catalog",
            "scada://reports/monthly",
            "scada://manual/summary",
        ):
            res = self._rpc("resources/read", {"uri": uri})
            self.assertIn("result", res, f"读取资源 {uri} 失败: {res}")
            contents = res["result"]["contents"]
            self.assertEqual(contents[0]["uri"], uri)
            self.assertTrue(contents[0]["text"])

        # 动态资源模板：单台设备
        dev_res = self._rpc("resources/read", {"uri": "scada://devices/ACWindGen/1"})
        dev_obj = json.loads(dev_res["result"]["contents"][0]["text"])
        self.assertEqual(dev_obj["device"]["name"], "交流风电-1")

        # 动态资源模板：指定月份月报
        is_err, arch = self._call_tool("scada_generate_monthly_archive", {})
        self.assertFalse(is_err)
        month_str = arch["month_key"]
        mon_res = self._rpc("resources/read", {"uri": f"scada://reports/monthly/{month_str}"})
        self.assertEqual(mon_res["result"]["contents"][0]["mimeType"], "text/csv")

        # 读取全部 5 个 Prompts
        for p_name, p_args in (
            ("polar_shift_handover", {"shift": "夜班", "hours": "8"}),
            ("troubleshoot_alarm_or_comm", {"symptom": "RTU-3 偶发超时"}),
            ("wind_degradation_diagnosis", {"hours": "24"}),
            ("extreme_weather_drill", {"preset": "blizzard"}),
            ("monthly_energy_review", {"month": month_str}),
        ):
            pr = self._rpc("prompts/get", {"name": p_name, "arguments": p_args})
            self.assertIn("result", pr)
            self.assertGreaterEqual(len(pr["result"]["messages"]), 1)

    def test_06_stdio_transport_ndjson_and_framed_and_subprocess(self):
        # 1. 内存流测 NDJSON + 通知
        in_lines = (
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}) + "\n"
            + json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"
            + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "scada_health", "arguments": {}}}) + "\n"
        ).encode("utf-8")
        out_buf = io.BytesIO()
        code = serve_stdio(self.mcp, stdin=io.BytesIO(in_lines), stdout=out_buf)
        self.assertEqual(code, 0)
        lines = [json.loads(line) for line in out_buf.getvalue().decode("utf-8").splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["id"], 1)
        self.assertEqual(lines[1]["id"], 2)
        self.assertFalse(lines[1]["result"]["isError"])

        # 2. Content-Length 帧协议兼容测试
        body = json.dumps({"jsonrpc": "2.0", "id": 9, "method": "ping"}).encode("utf-8")
        framed_in = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body
        framed_out = io.BytesIO()
        self.assertEqual(serve_stdio(self.mcp, stdin=io.BytesIO(framed_in), stdout=framed_out), 0)
        raw_out = framed_out.getvalue()
        self.assertTrue(raw_out.startswith(b"Content-Length:"))
        payload = json.loads(raw_out.split(b"\r\n\r\n", 1)[1].decode("utf-8"))
        self.assertEqual(payload, {"jsonrpc": "2.0", "id": 9, "result": {}})

        # 3. 真实子进程 `python -B -m scada_mcp` 端到端测试（验证 stdout 零污染）
        proc = subprocess.run(
            [
                sys.executable, "-B", "-m", "scada_mcp",
                "--workspace-root", str(self.paths["root"]),
                "--runtime-name", "realtime",
                "--scene-name", "qinling",
                "--direct-only",
            ],
            input=in_lines,
            capture_output=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        sub_lines = [json.loads(line) for line in proc.stdout.decode("utf-8").splitlines() if line.strip()]
        self.assertEqual(len(sub_lines), 2)
        self.assertEqual(sub_lines[0]["result"]["serverInfo"]["name"], "qinling-scada-mcp")

    def test_07_streamable_http_transport_and_auth(self):
        mcp, ctx = build_mcp_server(
            workspace_root=self.paths["root"],
            runtime_name="realtime",
            scene_name="qinling",
            direct_only=True,
        )
        httpd = make_http_server("127.0.0.1", 0, mcp=mcp, ctx=ctx, auth_token="polar-secret-token")
        port = httpd.server_port
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        self.addCleanup(lambda: (httpd.shutdown(), httpd.server_close(), t.join(5)))

        def req(method: str, path: str, body: dict | None = None, headers: dict | None = None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            hdrs = dict(headers or {})
            raw = None
            if body is not None:
                raw = json.dumps(body).encode("utf-8")
                hdrs.setdefault("Content-Type", "application/json")
            conn.request(method, path, body=raw, headers=hdrs)
            resp = conn.getresponse()
            data = resp.read()
            resp_headers = dict(resp.getheaders())
            conn.close()
            return resp.status, resp_headers, data

        # /health 无需鉴权即可探活
        st, _, data = req("GET", "/health")
        self.assertEqual(st, 200)
        health = json.loads(data.decode("utf-8"))
        self.assertEqual(health["tools_count"], 33)
        self.assertTrue(health["auth_required"])

        # 未带 token 返回 401，错误 token 返回 403
        st, _, _ = req("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"})
        self.assertEqual(st, 401)
        st, _, _ = req("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, {"Authorization": "Bearer wrong"})
        self.assertEqual(st, 403)

        auth = {"Authorization": "Bearer polar-secret-token"}
        # initialize 签发 Mcp-Session-Id
        st, hdrs, data = req(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            auth,
        )
        self.assertEqual(st, 200)
        sid = hdrs.get("Mcp-Session-Id")
        self.assertTrue(sid)

        # 通知返回 202
        st, _, _ = req("POST", "/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}, {**auth, "Mcp-Session-Id": sid})
        self.assertEqual(st, 202)

        # Accept: text/event-stream 返回 SSE 封装消息
        st, hdrs, data = req(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "scada_get_overview", "arguments": {}}},
            {**auth, "Mcp-Session-Id": sid, "Accept": "text/event-stream"},
        )
        self.assertEqual(st, 200)
        self.assertIn("text/event-stream", hdrs.get("Content-Type", ""))
        self.assertIn(b"event: message\ndata: ", data)

        # DELETE 注销会话后再用旧 sid 返回 404
        st, _, _ = req("DELETE", "/mcp", headers={**auth, "Mcp-Session-Id": sid})
        self.assertEqual(st, 200)
        st, _, _ = req("POST", "/mcp", {"jsonrpc": "2.0", "id": 3, "method": "ping"}, {**auth, "Mcp-Session-Id": sid})
        self.assertEqual(st, 404)

    def test_08_runtime_log_mcp_tools(self):
        # 构造一个过期运行日志（120 天前）与一个近期运行日志（ScdfeLogger 格式）
        d_log_dir = self.ctx.portal.d_log_dir
        old_dir = d_log_dir / "2025" / "01" / "01" / "00"
        old_dir.mkdir(parents=True, exist_ok=True)
        old_file = old_dir / "scdfe_d-web-20250101-00.log"
        old_file.write_text("00:00:01 [错误] 历史过期异常记录\n", encoding="utf-8")
        old_ts = time.time() - 120 * 86400
        os.utime(old_file, (old_ts, old_ts))

        recent_dir = d_log_dir / "2026" / "12" / "07" / "10"
        recent_dir.mkdir(parents=True, exist_ok=True)
        recent_file = recent_dir / "scdfe_d-web-20261207-10.log"
        recent_file.write_text(
            "10:00:01 [日志] 门户初始化完成\n"
            "10:00:05 [告警] 储能 SOC 偏低警告\n"
            "10:00:09 [错误] 采集周期超时 RTU-3\n",
            encoding="utf-8",
        )

        # 1. 列出运行日志文件（全量 + date + filename + module 过滤）
        is_err, listing = self._call_tool("scada_list_runtime_log_files", {})
        self.assertFalse(is_err, listing)
        self.assertGreaterEqual(listing["total_files"], 3)
        self.assertGreater(listing["total_bytes"], 0)
        self.assertIn("2026-12-07", listing["dates"])

        is_err, by_date = self._call_tool(
            "scada_list_runtime_log_files",
            {"module": "scdfe_d", "date": "2026-12-07", "filename": "scdfe_d-web"},
        )
        self.assertFalse(is_err, by_date)
        self.assertEqual(by_date["matched_files"], 1)
        self.assertEqual(by_date["files"][0]["basename"], "scdfe_d-web-20261207-10.log")

        # 2. 按日期、文件名、关键字、级别、条数查询运行日志内容
        is_err, err_logs = self._call_tool(
            "scada_query_runtime_logs",
            {"date": "2026-12-07", "filename": "scdfe_d-web-20261207-10.log", "level": "ERROR", "keyword": "RTU-3", "limit": 10},
        )
        self.assertFalse(is_err, err_logs)
        self.assertEqual(err_logs["matched_lines"], 1)
        self.assertEqual(err_logs["items"][0]["level"], "ERROR")
        self.assertIn("采集周期超时", err_logs["items"][0]["message"])

        is_err, warn_logs = self._call_tool(
            "scada_query_runtime_logs",
            {"date": "2026-12-07", "level": "WARNING"},
        )
        self.assertFalse(is_err, warn_logs)
        self.assertEqual(warn_logs["matched_lines"], 1)
        self.assertEqual(warn_logs["items"][0]["level"], "WARNING")

        # 路径穿越防护
        is_err, bad_path = self._call_tool("scada_query_runtime_logs", {"filename": "../secret.log"})
        self.assertTrue(is_err, bad_path)

        # 3. 获取运行日志保留策略
        is_err, policy = self._call_tool("scada_get_runtime_log_policy", {})
        self.assertFalse(is_err, policy)
        self.assertEqual(policy["retention_days"], 90)
        self.assertEqual(policy["default_retention_days"], 90)
        self.assertGreaterEqual(policy["file_count"], 3)
        self.assertGreater(policy["total_bytes"], 0)
        self.assertTrue(policy["log_dir"])

        # 4. 设置保留天数并立即清理过期日志
        is_err, invalid_days = self._call_tool("scada_set_runtime_log_retention", {"retention_days": 0})
        self.assertTrue(is_err, invalid_days)

        is_err, updated = self._call_tool("scada_set_runtime_log_retention", {"retention_days": 30})
        self.assertFalse(is_err, updated)
        self.assertEqual(updated["retention_days"], 30)
        self.assertGreaterEqual(updated["cleanup"]["removed_files"], 1)
        self.assertFalse(old_file.exists())
        self.assertTrue(recent_file.exists())

        # 验证保留策略已持久化更新
        is_err, policy2 = self._call_tool("scada_get_runtime_log_policy", {})
        self.assertFalse(is_err, policy2)
        self.assertEqual(policy2["retention_days"], 30)

        # --read-only 模式拦截设置保留天数
        ro_mcp, ro_ctx = build_mcp_server(
            workspace_root=self.paths["root"],
            runtime_name="realtime",
            scene_name="qinling",
            direct_only=True,
            read_only=True,
        )
        self.addCleanup(ro_ctx.close)
        is_err, ro_blk = self._call_tool("scada_set_runtime_log_retention", {"retention_days": 60}, server=ro_mcp)
        self.assertTrue(is_err)
        self.assertIn("只读模式", ro_blk["error"])

    def test_09_mcp_2026_07_28_discover_stateless_and_acdc_telemetry(self):
        """验证 SCADA MCP 2026-07-28 无状态调用、server/discover、头/_meta 校验及 scdfe_d 新增三相/直流遥测映射。"""
        mcp, ctx = build_mcp_server(
            workspace_root=self.paths["root"],
            runtime_name="realtime",
            scene_name="qinling",
            direct_only=True,
        )
        httpd = make_http_server("127.0.0.1", 0, mcp=mcp, ctx=ctx)
        port = httpd.server_port
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        self.addCleanup(lambda: (httpd.shutdown(), httpd.server_close(), t.join(5)))

        def req(method: str, path: str, body: dict | None = None, headers: dict | None = None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            hdrs = dict(headers or {})
            raw = None
            if body is not None:
                raw = json.dumps(body).encode("utf-8")
                hdrs.setdefault("Content-Type", "application/json")
            conn.request(method, path, body=raw, headers=hdrs)
            resp = conn.getresponse()
            data = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            conn.close()
            return resp.status, resp_headers, data

        meta_2026 = {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": {},
            "io.modelcontextprotocol/clientInfo": {"name": "scada-modern-test", "version": "1.0"},
        }

        # 1. GET /mcp 宣告最新 2026-07-28
        st, hdrs, data = req("GET", "/mcp")
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("mcp-protocol-version"), "2026-07-28")
        info = json.loads(data.decode("utf-8"))
        self.assertEqual(info["protocol_version"], "2026-07-28")
        self.assertEqual(info["supported_protocol_versions"][0], "2026-07-28")

        # 2. 无需 initialize / Mcp-Session-Id，单次 POST 调用 server/discover
        st, hdrs, data = req(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 101, "method": "server/discover", "params": {"_meta": meta_2026}},
            {"MCP-Protocol-Version": "2026-07-28"},
        )
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("mcp-protocol-version"), "2026-07-28")
        self.assertNotIn("mcp-session-id", hdrs)
        disc = json.loads(data.decode("utf-8"))["result"]
        self.assertEqual(disc["supportedVersions"][0], "2026-07-28")
        self.assertEqual(disc["resultType"], "complete")
        self.assertEqual(disc["_meta"]["io.modelcontextprotocol/serverInfo"]["name"], "qinling-scada-mcp")

        # 3. 无需会话单次 POST 调用 tools/list 与 tools/call
        st, hdrs, data = req(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 102, "method": "tools/list", "params": {"_meta": meta_2026}},
            {"MCP-Protocol-Version": "2026-07-28"},
        )
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("mcp-protocol-version"), "2026-07-28")
        tl_res = json.loads(data.decode("utf-8"))["result"]
        self.assertEqual(len(tl_res["tools"]), 33)
        self.assertEqual(tl_res["resultType"], "complete")
        detail_tool = next(t for t in tl_res["tools"] if t["name"] == "scada_get_device_detail")
        self.assertIn("ua/ub/uc", detail_tool["description"])
        self.assertIn("ac_uab", detail_tool["description"])

        st, hdrs, data = req(
            "POST",
            "/mcp",
            {
                "jsonrpc": "2.0",
                "id": 103,
                "method": "tools/call",
                "params": {"name": "scada_health", "arguments": {}, "_meta": meta_2026},
            },
            {"MCP-Protocol-Version": "2026-07-28"},
        )
        self.assertEqual(st, 200)
        tc_res = json.loads(data.decode("utf-8"))["result"]
        self.assertFalse(tc_res["isError"])
        self.assertEqual(tc_res["resultType"], "complete")

        # 4. Header 与 _meta 不一致 -> HTTP 400 + -32020
        st, _, data = req(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 104, "method": "ping", "params": {"_meta": meta_2026}},
            {"MCP-Protocol-Version": "2025-03-26"},
        )
        self.assertEqual(st, 400)
        self.assertEqual(json.loads(data.decode("utf-8"))["error"]["code"], -32020)

        # 5. 不支持的协议版本 -> HTTP 400 + -32022
        st, _, data = req(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 105, "method": "ping", "params": {}},
            {"MCP-Protocol-Version": "2099-01-01"},
        )
        self.assertEqual(st, 400)
        err = json.loads(data.decode("utf-8"))["error"]
        self.assertEqual(err["code"], -32022)
        self.assertIn("2026-07-28", err["data"]["supported"])

        # 6. 验证 scdfe_d 提交 839136a 新增三相相电压 ua/ub/uc 与变流器 ac_ua/ac_ia/dc_u/dc_i 遥测元数据映射完整
        from scada_portal.service import METRIC_META

        for metric_key in ("ua", "ub", "uc", "ac_uab", "ac_ubc", "ac_uca", "ac_ua", "ac_ub", "ac_uc", "ac_ia", "ac_ib", "ac_ic", "dc_u", "dc_i"):
            self.assertIn(metric_key, METRIC_META)


if __name__ == "__main__":
    unittest.main()
