"""SCADA 综合网站 HTTP 服务（Python 标准库，默认端口 8981）。"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import math
from pathlib import Path
import queue
import sqlite3
import sys
from urllib.parse import parse_qs, unquote, urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
from core.network_limits import LISTEN_BACKLOG
from core.web_http import BaseScadaHandlerMixin, browser_safe, encode_json, load_static, prepare_response
from core.web_workbench import ASSET_DIR as SHARED_ASSET_DIR
from core.web_tls import add_tls_arguments, resolve_cli_tls, wrap_http_server_tls
from core.web_daemon import maybe_daemonize
from core.workspace_paths import add_workspace_arguments, resolve_workspace_args
from scada_portal.service import PortalService

STATIC_DIR = Path(__file__).resolve().parent / "static"
DOCS_DIR = Path(__file__).resolve().parents[1] / "docs"
LOG = logging.getLogger("scada.portal")
_INT64_MIN = -(1 << 63)
_INT64_MAX = (1 << 63) - 1


def _parse_int(raw: str | None, name: str, *, default: int | None = None, min_val: int = _INT64_MIN, max_val: int = _INT64_MAX) -> int | None:
    if raw is None or not str(raw).strip():
        return default
    try:
        val = int(str(raw).strip(), 10)
    except ValueError as exc:
        raise ValueError(f"参数 {name} 必须为整数") from exc
    if val < min_val or val > max_val:
        raise ValueError(f"参数 {name} 超出有效范围")
    return val


def _parse_float(raw: str | None, name: str, *, default: float) -> float:
    if raw is None or not str(raw).strip():
        return default
    try:
        val = float(str(raw).strip())
    except ValueError as exc:
        raise ValueError(f"参数 {name} 必须为有效数值") from exc
    if not math.isfinite(val):
        raise ValueError(f"参数 {name} 必须为有限数值")
    return val

# 允许内嵌 SVG 的 style 属性（例如 qinling.svg 中的 writing-mode / display），保持 script-src 严格为 'self'
PORTAL_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
)

_MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml; charset=utf-8",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".json": "application/json; charset=utf-8",
    ".pdf": "application/pdf",
}


class PortalHandler(BaseScadaHandlerMixin, BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    # 禁用 Nagle 算法，消除 Windows 回环 HTTP/1.1 分段写入延迟 ACK
    disable_nagle_algorithm = True

    @property
    def service(self) -> PortalService:
        return self.server.service

    def log_message(self, message, *args):
        LOG.debug(message, *args)

    def _send_bytes(self, status: int, content_type: str, data: bytes, headers: dict[str, str] | None = None):
        payload, merged = prepare_response(self, status, content_type, data, headers)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", PORTAL_CSP)
        has_cc = any(k.lower() == "cache-control" for k in merged)
        if content_type.startswith("application/json") and not has_cc:
            self.send_header("Cache-Control", "no-store")
        for key, value in merged.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def _json(self, status: int, payload: dict, headers: dict[str, str] | None = None):
        data = encode_json(browser_safe(payload))
        self._send_bytes(status, "application/json; charset=utf-8", data, headers)

    def _serve_file(self, file_path: Path):
        if not file_path.is_file():
            return self._json(404, {"error": "资源不存在"})
        ext = file_path.suffix.lower()
        ctype = _MIME_TYPES.get(ext, "application/octet-stream")
        if "vendor" in file_path.parts and ext == ".js":
            cache = "public, max-age=86400, immutable"
        elif ext in {".jpg", ".jpeg", ".png", ".webp", ".svg", ".ico"}:
            cache = "public, max-age=3600"
        else:
            cache = "no-cache"
        raw, gzipped, etag = load_static(file_path)
        headers = {"Cache-Control": cache, "ETag": etag}
        if self.headers.get("If-None-Match") == etag:
            self._send_bytes(304, ctype, b"", headers)
            return
        compressible = ext not in {".jpg", ".jpeg", ".png", ".webp", ".ico", ".pdf"}
        if compressible and gzipped is not None and "gzip" in (self.headers.get("Accept-Encoding") or "").lower():
            headers["Content-Encoding"] = "gzip"
            headers["Vary"] = "Accept-Encoding"
            self._send_bytes(200, ctype, gzipped, headers)
            return
        self._send_bytes(200, ctype, raw, headers)

    def _safe_under(self, base: Path, rel: str) -> Path | None:
        if "\x00" in rel:
            return None
        try:
            candidate = (base / rel).resolve()
            candidate.relative_to(base.resolve())
        except (ValueError, OSError):
            return None
        return candidate

    def _method_not_allowed(self):
        self._json(405, {"error": "不支持该 HTTP 请求方法"}, {"Allow": "GET, HEAD, POST, PUT"})

    def _read_json_body(self, *, max_bytes: int = 65536) -> dict:
        length = _parse_int(self.headers.get("Content-Length"), "Content-Length", default=0, min_val=0)
        if length > max_bytes:
            raise OverflowError("请求体大小超出限制")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("请求体 JSON 格式错误") from exc
        if not isinstance(body, dict):
            raise ValueError("请求体须为 JSON 对象")
        return body

    def do_POST(self):
        parsed = urlsplit(self.path)
        parts = [unquote(p) for p in parsed.path.split("/") if p]
        path = "/" + "/".join(parts) if parts else "/"
        try:
            if path in {"/api/export/mkdir", "/api/export/save"}:
                from core.common import ApiError
                from core.web_export import create_export_dir, save_export_file
                try:
                    if path == "/api/export/mkdir":
                        body = self._read_json_body()
                        return self._json(201, create_export_dir(self.service.workspace_root, body.get("dir", ""), body.get("name", "")))
                    body = self._read_json_body(max_bytes=90_000_000)
                    return self._json(200, save_export_file(
                        self.service.workspace_root,
                        rel_dir=body.get("dir", ""),
                        filename=body.get("filename", ""),
                        content=body.get("content", ""),
                        encoding=body.get("encoding", "utf-8"),
                        overwrite=bool(body.get("overwrite", False)),
                    ))
                except ApiError as exc:
                    return self._json(exc.status, {"error": {"code": exc.code, "message": exc.message}})
            if path == "/api/alarms/ack":
                body = self._read_json_body()
                keys = body.get("keys")
                if keys is not None and (not isinstance(keys, list) or not all(isinstance(k, str) for k in keys)):
                    raise ValueError("keys 必须为字符串数组")
                ack_all = bool(body.get("ack_all"))
                operator = str(body.get("operator") or "")
                note = str(body.get("note") or "")
                return self._json(200, self.service.ack_alarms(keys=keys, ack_all=ack_all, operator=operator, note=note))
            if path == "/api/maintenance":
                body = self._read_json_body()
                table_name = str(body.get("table_name") or "").strip()
                idx_val = _parse_int(str(body.get("idx")) if body.get("idx") is not None else None, "idx", min_val=0)
                if idx_val is None:
                    raise ValueError("设备编号 idx 不能为空")
                hours_val = _parse_float(
                    str(body.get("hours")) if body.get("hours") is not None else None,
                    "hours",
                    default=8.0,
                )
                return self._json(
                    200,
                    self.service.set_maintenance(
                        table_name=table_name,
                        idx=idx_val,
                        device_name=str(body.get("device_name") or ""),
                        reason=str(body.get("reason") or ""),
                        operator=str(body.get("operator") or ""),
                        hours=hours_val,
                    ),
                )
            if path == "/api/reports/monthly/archive":
                body = self._read_json_body()
                month_str = body.get("month")
                return self._json(
                    200,
                    self.service.generate_monthly_archive(
                        month_str=str(month_str) if month_str is not None else None,
                        auto=False,
                    ),
                )
            if path == "/api/ai/test":
                body = self._read_json_body()
                return self._json(200, self.service.ai_harness.test_connection(body))
            if path == "/api/ai/sessions":
                body = self._read_json_body()
                cid = self._get_ai_client_id(body=body)
                return self._json(200, self.service.ai_harness.create_session(
                    str(body.get("title") or "新运维会话"),
                    client_id=cid,
                ))
            if path == "/api/ai/approve":
                body = self._read_json_body()
                cid = self._get_ai_client_id(body=body)
                return self._json(
                    200,
                    self.service.ai_harness.resolve_approval(
                        approval_id=str(body.get("approval_id") or ""),
                        decision=str(body.get("decision") or ""),
                        operator=str(body.get("operator") or "值班员"),
                        control_unlocked=bool(body.get("control_unlocked")),
                        client_id=cid,
                    ),
                )
            if path == "/api/ai/steer":
                body = self._read_json_body()
                cid = self._get_ai_client_id(body=body)
                return self._json(
                    200,
                    self.service.ai_harness.steer_active_task(
                        str(body.get("text") or body.get("message") or ""),
                        client_id=cid,
                        target_req_id=str(body.get("req_id") or body.get("target_req_id") or ""),
                    ),
                )
            if path == "/api/ai/cancel":
                body = self._read_json_body()
                cid = self._get_ai_client_id(body=body)
                return self._json(
                    200,
                    self.service.ai_harness.cancel_active_task(
                        client_id=cid,
                        target_req_id=str(body.get("req_id") or body.get("target_req_id") or ""),
                    ),
                )
            if path == "/api/ai/history/delete-batch":
                body = self._read_json_body()
                cid = self._get_ai_client_id(body=body)
                req_ids = body.get("req_ids")
                if not isinstance(req_ids, list):
                    raise ValueError("req_ids 必须为数组")
                return self._json(200, self.service.ai_harness.delete_command_history(req_ids, client_id=cid))
            if path == "/api/ai/history/clear":
                body = self._read_json_body()
                cid = self._get_ai_client_id(body=body)
                return self._json(200, self.service.ai_harness.clear_command_history(client_id=cid))
            if path == "/api/logs/cleanup":
                return self._json(200, self.service.cleanup_expired_logs())
            if path == "/api/ai/chat/stream":
                body = self._read_json_body()
                return self._serve_ai_chat_stream(body)
            if len(parts) == 5 and parts[:2] == ["api", "devices"] and parts[4] == "control":
                body = self._read_json_body()
                ctrl = body.get("control")
                if not isinstance(ctrl, str) or not ctrl.strip():
                    raise ValueError("控调属性名不能为空")
                if "value" not in body:
                    raise ValueError("下发指令需要 value 字段")
                table_name = parts[2]
                idx = _parse_int(parts[3], "idx", min_val=0)
                result = self.service.dispatch_device_control(
                    table_name, idx, ctrl.strip(), body.get("value")
                )
                return self._json(200, result)
            return self._method_not_allowed()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            LOG.debug("Client disconnected during POST %s", path)
            return
        except PermissionError as exc:
            return self._json(403, {"error": str(exc)})
        except FileNotFoundError as exc:
            return self._json(404, {"error": str(exc)})
        except OverflowError as exc:
            return self._json(413, {"error": str(exc)})
        except ValueError as exc:
            return self._json(400, {"error": str(exc)})
        except sqlite3.Error as exc:
            self.service._log_runtime_issue(
                f"portal_post_db:{path}",
                "ERROR",
                f"Portal POST 数据库异常 {path}：{exc}",
                exc=exc,
                cooldown_sec=15.0,
            )
            return self._json(503, {"error": "数据库繁忙或暂不可用，请重试"})
        except Exception as exc:
            self.service._log_runtime_issue(
                f"portal_post_err:{path}",
                "ERROR",
                f"Portal POST 内部异常 {path}：{exc}",
                exc=exc,
                cooldown_sec=15.0,
            )
            return self._json(500, {"error": "服务器内部错误，请查看运行日志"})

    def _get_ai_client_id(self, *, query: dict | None = None, body: dict | None = None) -> str:
        """提取 AI 客户端独立隔离标识，确保 >=50 人并发独立使用互不干扰。"""
        hdr = (self.headers.get("X-AI-Client-Id") or "").strip() if self.headers else ""
        if hdr:
            return hdr
        if isinstance(body, dict) and body.get("client_id"):
            return str(body.get("client_id")).strip()
        if isinstance(query, dict) and query.get("client_id"):
            return str(query.get("client_id")).strip()
        return "default"

    def do_DELETE(self):
        parsed = urlsplit(self.path)
        parts = [unquote(p) for p in parsed.path.split("/") if p]
        query = {k: v[0] for k, v in parse_qs(parsed.query, keep_blank_values=False).items() if v}
        try:
            if len(parts) == 3 and parts[:2] == ["api", "maintenance"] and parts[2]:
                return self._json(200, self.service.clear_maintenance(parts[2]))
            if len(parts) == 4 and parts[:3] == ["api", "ai", "sessions"] and parts[3]:
                cid = self._get_ai_client_id(query=query)
                return self._json(200, self.service.ai_harness.delete_session(parts[3], client_id=cid))
            if len(parts) == 4 and parts[:3] == ["api", "ai", "history"] and parts[3]:
                cid = self._get_ai_client_id(query=query)
                return self._json(200, self.service.ai_harness.delete_command_history([parts[3]], client_id=cid))
            return self._method_not_allowed()
        except ValueError as exc:
            return self._json(400, {"error": str(exc)})
        except Exception as exc:
            self.service._log_runtime_issue(
                f"portal_delete_err:{parsed.path}",
                "ERROR",
                f"Portal DELETE 内部异常 {parsed.path}：{exc}",
                exc=exc,
                cooldown_sec=15.0,
            )
            return self._json(500, {"error": "服务器内部错误，请查看运行日志"})

    def _serve_ai_chat_stream(self, body: dict):
        """以 SSE 流式返回 DeepSeek + Agent Harness 思考链、工具调用轨迹与回复正文。"""
        cid = self._get_ai_client_id(body=body)
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        gen = self.service.ai_harness.stream_chat(
            message=str(body.get("message") or ""),
            session_id=body.get("session_id"),
            ui_context=body.get("ui_context") if isinstance(body.get("ui_context"), dict) else None,
            model_override=body.get("model"),
            client_id=cid,
            req_id=str(body.get("req_id") or "") or None,
        )
        try:
            for event_name, payload in gen:
                data_str = json.dumps(browser_safe(payload), ensure_ascii=False, separators=(",", ":"))
                chunk = f"event: {event_name}\ndata: {data_str}\n\n".encode("utf-8")
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError, OSError):
            pass
        except Exception as exc:
            self.service._log_runtime_issue(
                "portal_ai_sse",
                "ERROR",
                f"AI SSE 流式会话异常：{exc}",
                exc=exc,
                cooldown_sec=15.0,
            )
            try:
                err_chunk = (
                    f"event: error\ndata: {json.dumps({'message': str(exc)}, ensure_ascii=False)}\n\n"
                ).encode("utf-8")
                self.wfile.write(err_chunk)
                self.wfile.flush()
            except Exception:
                pass
        finally:
            try:
                gen.close()
            except Exception:
                pass

    def _serve_sse(self):
        """建立轻量 SSE 实时事件流，客户端断开或服务关闭时自动回收。"""
        if self.command == "HEAD":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.end_headers()
            return
        q = self.service.event_bus.subscribe()
        if q is None:
            return self._json(503, {"error": "实时订阅连接数已达上限"})
        try:
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(
                self.service.event_bus.format_sse("hello", {"version": self.service.event_bus.version})
            )
            self.wfile.flush()
            while not self.service._stop_event.is_set():
                try:
                    event_name, payload = q.get(timeout=15.0)
                    self.wfile.write(self.service.event_bus.format_sse(event_name, payload))
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError, OSError):
            pass
        finally:
            self.service.event_bus.unsubscribe(q)

    def do_PATCH(self):
        self._method_not_allowed()

    def do_OPTIONS(self):
        self._method_not_allowed()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        parsed = urlsplit(self.path)
        raw_parts = [unquote(p) for p in parsed.path.split("/") if p]
        path = "/" + "/".join(raw_parts) if raw_parts else "/"
        try:
            query = {
                k: v[-1]
                for k, v in parse_qs(parsed.query, keep_blank_values=False, max_num_fields=64).items()
            }
        except ValueError:
            return self._json(400, {"error": "查询参数数量过多或格式无效"})

        try:
            # 静态页面与前端资源
            if path in {"/", "/index.html", "/cockpit", "/dispatch", "/energy-flow", "/scene3d", "/statistics", "/analytics", "/powerflow", "/devices", "/alarms", "/comm", "/logs"}:
                return self._serve_file(STATIC_DIR / "index.html")
            if path in {"/manual", "/manual.html"}:
                manual_html = DOCS_DIR / "scada_software_manual.html"
                if not manual_html.is_file():
                    return self._json(404, {"error": "软件说明书尚未生成，请运行 tools/build_manual.py"})
                return self._serve_file(manual_html)
            if path == "/api/manual/download":
                fmt = (query.get("format") or "pdf").strip().lower()
                if fmt == "html":
                    target = DOCS_DIR / "scada_software_manual.html"
                    ctype = "text/html; charset=utf-8"
                    fname = "scada-software-manual.html"
                elif fmt == "pdf":
                    target = DOCS_DIR / "scada_software_manual.pdf"
                    ctype = "application/pdf"
                    fname = "scada-software-manual.pdf"
                else:
                    raise ValueError("下载格式 format 仅支持 html / pdf")
                if not target.is_file():
                    raise FileNotFoundError(f"软件说明书文件不存在：{target.name}")
                raw = target.read_bytes()
                return self._send_bytes(
                    200,
                    ctype,
                    raw,
                    {
                        "Content-Disposition": f'attachment; filename="{fname}"',
                        "Cache-Control": "no-cache",
                    },
                )
            if path.startswith("/static/"):
                rel = path.removeprefix("/static/")
                local_file = self._safe_under(STATIC_DIR, rel)
                if local_file is not None and local_file.is_file():
                    return self._serve_file(local_file)
                shared_file = self._safe_under(SHARED_ASSET_DIR, rel)
                if shared_file is not None and shared_file.is_file():
                    return self._serve_file(shared_file)
                return self._json(404, {"error": "静态资源不存在"})

            # API 路由
            if path == "/api/export/dirs":
                from core.common import ApiError
                from core.web_export import list_export_dirs
                try:
                    return self._json(200, list_export_dirs(self.service.workspace_root, query.get("dir", "")))
                except ApiError as exc:
                    return self._json(exc.status, {"error": {"code": exc.code, "message": exc.message}})
            if path == "/api/health":
                return self._json(200, {
                    "status": "ok",
                    "module": "scada_portal",
                    "scene": f"{self.service.runtime_name}/{self.service.scene_name}",
                    "svg_ready": self.service.svg_path.is_file(),
                    "c_db_ready": self.service.c_db.is_file(),
                    "d_db_ready": self.service.d_db.is_file(),
                    "collector_running": self.service.is_collector_running(),
                    "sse_clients": self.service.event_bus.subscriber_count,
                    "history": self.service.get_history_summary(),
                })
            if path == "/api/events":
                return self._serve_sse()
            if path == "/api/overview":
                return self._json(200, self.service.get_overview())
            if path == "/api/polar-cockpit":
                hours = _parse_float(query.get("hours"), "hours", default=6.0)
                return self._json(200, self.service.get_polar_cockpit(hours=hours))
            if path == "/api/energy-flow":
                return self._json(200, self.service.get_energy_flow())
            if path == "/api/statistics":
                period = (query.get("period") or "day").strip().lower()
                date_str = query.get("date")
                fmt = (query.get("format") or "json").strip().lower()
                compare = (query.get("compare") or "").strip().lower()
                ctype, data = self.service.get_station_statistics(
                    period=period,
                    date_str=date_str,
                    fmt=fmt,
                    compare=compare,
                )
                if isinstance(data, dict):
                    return self._json(200, data)
                extra_headers = {}
                if fmt == "csv":
                    safe_tag = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in str(date_str or period))[:32] or period
                    fname = f"scada-stats-{period}-{safe_tag}.csv"
                    extra_headers["Content-Disposition"] = f'attachment; filename="{fname}"'
                return self._send_bytes(200, ctype, data, extra_headers)
            if path == "/api/reports/monthly":
                return self._json(200, self.service.list_monthly_archives())
            if path == "/api/reports/monthly/download":
                month_str = (query.get("month") or "").strip()
                fmt = (query.get("format") or "html").strip().lower()
                inline = (query.get("inline") or "0").strip().lower() in {"1", "true", "yes"}
                ctype, fname, raw = self.service.get_monthly_archive_file(month_str=month_str, fmt=fmt)
                extra = {"Cache-Control": "no-cache"}
                if not inline:
                    extra["Content-Disposition"] = f'attachment; filename="{fname}"'
                return self._send_bytes(200, ctype, raw, extra)
            if path == "/api/analytics":
                hours = _parse_float(query.get("hours"), "hours", default=24.0)
                return self._json(200, self.service.get_analytics_snapshot(hours=hours))
            if path == "/api/comm/completeness":
                days = _parse_int(query.get("days"), "days", default=14, min_val=3, max_val=30)
                return self._json(200, self.service.get_comm_completeness(days=days))
            if path == "/api/svg":
                if not self.service.svg_path.is_file():
                    raise FileNotFoundError(f"未找到潮流图 SVG 文件：{self.service.svg_path}")
                return self._serve_file(self.service.svg_path)
            if path == "/api/powerflow":
                return self._json(200, self.service.get_powerflow())
            if path == "/api/powerflow/meta":
                etag, payload = self.service.get_powerflow_meta()
                headers = {"Cache-Control": "no-cache", "ETag": etag}
                if self.headers.get("If-None-Match") == etag:
                    self._send_bytes(304, "application/json; charset=utf-8", b"", headers)
                    return
                return self._json(200, payload, headers)
            if path == "/api/powerflow/live":
                return self._json(200, self.service.get_powerflow_live())
            if path == "/api/devices":
                return self._json(200, self.service.get_devices(
                    category=query.get("category"),
                    search=query.get("search"),
                ))
            parts = raw_parts
            if len(parts) == 5 and parts[:2] == ["api", "devices"] and parts[4] == "trend":
                table_name = parts[2]
                idx = _parse_int(parts[3], "idx", min_val=0)
                hours = _parse_float(query.get("hours"), "hours", default=24.0)
                start_ms = _parse_int(query.get("start_ms"), "start_ms", min_val=0)
                end_ms = _parse_int(query.get("end_ms"), "end_ms", min_val=0)
                metric = query.get("metric")
                date_str = query.get("date")
                compare = query.get("compare")
                return self._json(
                    200,
                    self.service.get_device_trend(
                        table_name,
                        idx,
                        hours=hours,
                        start_ms=start_ms,
                        end_ms=end_ms,
                        metric=metric,
                        date_str=date_str,
                        compare=compare,
                    ),
                )
            if path == "/api/alarms":
                hide_maint = query.get("hide_maintenance") in {"1", "true", "yes"}
                return self._json(200, self.service.get_alarms(
                    alarm_type=query.get("type"),
                    acked=query.get("acked"),
                    category=query.get("category"),
                    search=query.get("search"),
                    hide_maintenance=hide_maint,
                ))
            if path == "/api/maintenance":
                return self._json(200, self.service.list_maintenance())
            if path == "/api/controls/audit":
                limit_val = _parse_int(query.get("limit"), "limit", default=50, min_val=1, max_val=200)
                return self._json(200, self.service.get_control_audit(limit=limit_val))
            if path == "/api/comm/topology":
                return self._json(200, self.service.get_comm_topology())
            if path == "/api/report/daily":
                fmt = (query.get("format") or "json").lower()
                date_str = query.get("date")
                ctype, data = self.service.build_daily_report(date_str=date_str, fmt=fmt)
                if isinstance(data, dict):
                    return self._json(200, data)
                extra_headers = {}
                if fmt == "csv":
                    safe_d = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in str(date_str or "today"))[:32] or "today"
                    fname = f"scada-daily-report-{safe_d}.csv"
                    extra_headers["Content-Disposition"] = f'attachment; filename="{fname}"'
                return self._send_bytes(200, ctype, data, extra_headers)
            if path == "/api/alarms/history":
                limit_val = _parse_int(query.get("limit"), "limit", default=300, min_val=10, max_val=1000)
                return self._json(200, self.service.get_alarm_history(
                    alarm_type=query.get("type"),
                    state=query.get("state"),
                    search=query.get("search"),
                    limit=limit_val,
                ))
            if path == "/api/trends/compare":
                raw_targets = query.get("targets", "").strip()
                targets = []
                if raw_targets:
                    for item in raw_targets.split(","):
                        seg = item.strip().split(":")
                        if len(seg) != 3 or not seg[0] or not seg[2]:
                            raise ValueError("对比曲线目标格式应为 Table:idx:metric")
                        targets.append((seg[0], _parse_int(seg[1], "idx", min_val=0), seg[2]))
                hours = _parse_float(query.get("hours"), "hours", default=24.0)
                return self._json(200, self.service.compare_trends(targets, hours=hours))
            if path == "/api/comm/rtus":
                return self._json(200, self.service.get_comm_rtus())
            if path == "/api/comm/channels":
                return self._json(200, self.service.get_comm_channels())
            if path == "/api/comm/points":
                rtu_val = _parse_int(query.get("rtu_id"), "rtu_id", min_val=0)
                limit_val = _parse_int(query.get("limit"), "limit", default=50, min_val=1, max_val=200)
                offset_val = _parse_int(query.get("offset"), "offset", default=0, min_val=0)
                return self._json(200, self.service.get_comm_points(
                    kind=query.get("kind", "yc"),
                    rtu_id=rtu_val,
                    search=query.get("search"),
                    limit=limit_val,
                    offset=offset_val,
                ))
            if path == "/api/logs/config":
                return self._json(200, self.service.get_log_retention_config())
            if path == "/api/logs/files":
                return self._json(200, self.service.list_log_files(
                    record=query.get("record", "runtime"),
                    name=query.get("name") or query.get("q"),
                ))
            if path == "/api/weather":
                return self._json(200, self.service.get_weather_state())
            if path == "/api/ai/config":
                return self._json(200, self.service.ai_harness.get_public_config())
            if path == "/api/ai/status":
                cid = self._get_ai_client_id(query=query)
                return self._json(200, self.service.ai_harness.get_runtime_status(client_id=cid))
            if path == "/api/ai/history":
                cid = self._get_ai_client_id(query=query)
                limit_val = _parse_int(query.get("limit"), "limit", default=120, min_val=1, max_val=300)
                return self._json(200, self.service.ai_harness.list_command_history(
                    client_id=cid,
                    keyword=query.get("keyword") or query.get("q") or "",
                    status=query.get("status") or "all",
                    limit=limit_val,
                ))
            if path == "/api/ai/sessions":
                cid = self._get_ai_client_id(query=query)
                limit_val = _parse_int(query.get("limit"), "limit", default=30, min_val=1, max_val=100)
                return self._json(200, self.service.ai_harness.list_sessions(limit=limit_val, client_id=cid))
            if len(parts) == 5 and parts[:3] == ["api", "ai", "sessions"] and parts[4] == "messages":
                cid = self._get_ai_client_id(query=query)
                limit_val = _parse_int(query.get("limit"), "limit", default=80, min_val=1, max_val=200)
                return self._json(200, self.service.ai_harness.get_session_messages(parts[3], limit=limit_val, client_id=cid))
            if path == "/api/logs/read":
                limit_val = _parse_int(query.get("limit"), "limit", default=300, min_val=10, max_val=1000)
                return self._json(200, self.service.read_logs(
                    record=query.get("record", "runtime"),
                    filename=query.get("filename"),
                    process=query.get("process"),
                    level=query.get("level"),
                    direction=query.get("direction"),
                    keyword=query.get("keyword"),
                    limit=limit_val,
                ))
            return self._json(404, {"error": "接口路径不存在"})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            LOG.debug("Client disconnected during GET %s", path)
            return
        except FileNotFoundError as exc:
            return self._json(404, {"error": str(exc)})
        except (ValueError, OverflowError) as exc:
            return self._json(400, {"error": str(exc)})
        except sqlite3.Error as exc:
            self.service._log_runtime_issue(
                f"portal_get_db:{path}",
                "ERROR",
                f"Portal GET 数据库异常 {path}：{exc}",
                exc=exc,
                cooldown_sec=15.0,
            )
            return self._json(503, {"error": "数据库暂不可用，请稍后重试"})
        except Exception as exc:
            self.service._log_runtime_issue(
                f"portal_get_err:{path}",
                "ERROR",
                f"Portal GET 内部异常 {path}：{exc}",
                exc=exc,
                cooldown_sec=15.0,
            )
            return self._json(500, {"error": "服务器内部错误，请查看运行日志"})

    def do_PUT(self):
        parsed = urlsplit(self.path)
        parts = [unquote(p) for p in parsed.path.split("/") if p]
        path = "/" + "/".join(parts) if parts else "/"
        try:
            if path == "/api/logs/config":
                body = self._read_json_body()
                if "retention_days" not in body:
                    raise ValueError("缺少 retention_days 参数")
                return self._json(200, self.service.set_log_retention_days(body.get("retention_days")))
            if path == "/api/weather":
                body = self._read_json_body()
                return self._json(200, self.service.update_weather_profile(body))
            if path == "/api/ai/config":
                body = self._read_json_body()
                return self._json(200, self.service.ai_harness.update_config(body))
            if not (len(parts) == 5 and parts[:2] == ["api", "devices"] and parts[4] == "limits"):
                return self._json(404, {"error": "接口路径不存在"})
            length = _parse_int(self.headers.get("Content-Length"), "Content-Length", default=0, min_val=0)
            if length > 65536:
                return self._json(413, {"error": "请求体大小超出限制"})
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return self._json(400, {"error": "请求体 JSON 格式错误"})
            if not isinstance(body, dict):
                return self._json(400, {"error": "请求体须为 JSON 对象"})
            metric = body.get("metric")
            if not isinstance(metric, str) or not metric.strip():
                return self._json(400, {"error": "量测属性名不能为空"})
            table_name = parts[2]
            idx = _parse_int(parts[3], "idx", min_val=0)
            result = self.service.update_device_measurement_limits(
                table_name,
                idx,
                metric.strip(),
                body.get("max_value"),
                body.get("min_value"),
            )
            return self._json(200, result)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            LOG.debug("Client disconnected during PUT %s", path)
            return
        except FileNotFoundError as exc:
            return self._json(404, {"error": str(exc)})
        except (ValueError, OverflowError) as exc:
            return self._json(400, {"error": str(exc)})
        except sqlite3.Error as exc:
            self.service._log_runtime_issue(
                f"portal_put_db:{path}",
                "ERROR",
                f"Portal PUT 数据库异常 {path}：{exc}",
                exc=exc,
                cooldown_sec=15.0,
            )
            return self._json(503, {"error": "数据库繁忙或暂不可用，请重试"})
        except Exception as exc:
            self.service._log_runtime_issue(
                f"portal_put_err:{path}",
                "ERROR",
                f"Portal PUT 内部异常 {path}：{exc}",
                exc=exc,
                cooldown_sec=15.0,
            )
            return self._json(500, {"error": "服务器内部错误，请查看运行日志"})


class PortalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    # 保障 >=50 人并发 HTTP / SSE AI 会话连接队列充裕不丢包
    request_queue_size = max(128, LISTEN_BACKLOG)

    def __init__(self, server_address, handler_class, *, service: PortalService):
        self.service = service
        super().__init__(server_address, handler_class)

    def server_close(self):
        try:
            self.service.close()
        finally:
            super().server_close()


def make_server(
    host: str | None = None,
    port: int | None = None,
    *,
    workspace_root: Path | str | None = None,
    runtime_name: str | None = None,
    scene_name: str | None = None,
    c_db: Path | str | None = None,
    d_db: Path | str | None = None,
    model_db: Path | str | None = None,
    svg_path: Path | str | None = None,
    log_dir: Path | str | None = None,
    history_db: Path | str | None = None,
    sample_interval_sec: float = 5.0,
    enable_sampler: bool = True,
    ssl_cert: Path | str | None = None,
    ssl_key: Path | str | None = None,
) -> PortalServer:
    resolved_host = config.get_host(host)
    if port == 0 and not isinstance(port, bool):
        resolved_port = 0
    else:
        resolved_port = config.get_port("portal", override=port)
    service = PortalService(
        workspace_root=workspace_root,
        runtime_name=runtime_name,
        scene_name=scene_name,
        c_db=c_db,
        d_db=d_db,
        model_db=model_db,
        svg_path=svg_path,
        log_dir=log_dir,
        history_db=history_db,
        sample_interval_sec=sample_interval_sec,
        enable_sampler=enable_sampler,
    )
    server = PortalServer((resolved_host, resolved_port), PortalHandler, service=service)
    try:
        wrap_http_server_tls(server, ssl_cert, ssl_key)
    except Exception:
        server.server_close()
        raise
    return server


def main(argv: list[str] | None = None) -> int:
    project_root = Path(__file__).resolve().parents[1]
    daemonized, cleaned_argv = maybe_daemonize(
        "scada_portal",
        module="scada_portal.server",
        argv=argv,
        cwd=project_root,
        log_dir=project_root / "logs",
    )
    if daemonized:
        return 0
    parser = argparse.ArgumentParser(description="南极秦岭站综合能源 SCADA Web 门户")
    parser.add_argument(
        "--host",
        default=None,
        help=f"服务监听主机地址（未指定时读取 config.py HOST: {config.HOST}）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help=f"服务监听端口（未指定时读取 config.py PORTS['portal']: {config.get_port('portal')}）",
    )
    parser.add_argument("--sample-interval", type=float, default=5.0, help="设备日曲线采样周期（秒）")
    add_workspace_arguments(parser)
    add_tls_arguments(parser)
    args = parser.parse_args(cleaned_argv)
    workspace_root, runtime_name, scene_name = resolve_workspace_args(args)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    tls_paths = resolve_cli_tls(args, project_root=project_root)
    server = make_server(
        args.host,
        args.port,
        workspace_root=workspace_root,
        runtime_name=runtime_name,
        scene_name=scene_name,
        sample_interval_sec=args.sample_interval,
        ssl_cert=tls_paths[0] if tls_paths else None,
        ssl_key=tls_paths[1] if tls_paths else None,
    )
    scheme = "https" if getattr(server, "tls_enabled", False) else "http"
    LOG.info(
        "SCADA Portal listening on %s://%s:%s (workspace=%s, scene=%s/%s)",
        scheme,
        server.server_address[0],
        server.server_port,
        workspace_root,
        runtime_name,
        scene_name,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
