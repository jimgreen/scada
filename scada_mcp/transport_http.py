"""MCP Streamable HTTP 传输层（纯标准库实现，默认端口 8982，端点 /mcp）。

遵循 MCP 2025-03-26 Streamable HTTP 规范：
- POST /mcp：接收 JSON-RPC 2.0 单条/批量请求；initialize 时分配 Mcp-Session-Id；
  通知请求返回 202 Accepted；根据 Accept 头返回 application/json 或 text/event-stream；
- GET /mcp：建立轻量 SSE 通道并定期发送 keepalive 注释，兼容需要服务端流的客户端；
- DELETE /mcp：注销指定 Mcp-Session-Id 会话；
- GET /health：运维探活端点，返回服务摘要与权限开关；
- 支持可选 --auth-token（Authorization: Bearer <token>）保护局域网访问。
"""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import logging
import threading
import time
from urllib.parse import urlsplit
import uuid

import config
from core.network_limits import LISTEN_BACKLOG
from core.web_http import browser_safe
from core.web_tls import wrap_http_server_tls
from scada_mcp.context import ScadaMcpContext
from scada_mcp.protocol import (
    DEFAULT_PROTOCOL_VERSION,
    ERR_HEADER_MISMATCH,
    ERR_UNSUPPORTED_PROTOCOL_VERSION,
    McpServer,
)

LOG = logging.getLogger("scada.mcp.http")
_MAX_BODY_BYTES = 1024 * 1024  # 1 MiB


class _McpHttpHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    # 禁用 Nagle 算法，消除 Windows 回环 HTTP/1.1 Keep-Alive 分段写入 40ms/200ms 延迟 ACK
    disable_nagle_algorithm = True

    @property
    def mcp(self) -> McpServer:
        return self.server.mcp

    @property
    def ctx(self) -> ScadaMcpContext:
        return self.server.ctx

    def log_message(self, fmt, *args):
        LOG.debug(fmt, *args)

    def _add_common_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin")
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, Accept, Authorization, Mcp-Session-Id, MCP-Protocol-Version, Mcp-Method, Mcp-Name",
            )
            self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id, MCP-Protocol-Version")

    def _send_json(self, status: int, payload: object, extra_headers: dict[str, str] | None = None) -> None:
        data = json.dumps(browser_safe(payload), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self._add_common_headers()
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _send_sse_single(self, payload: object, extra_headers: dict[str, str] | None = None) -> None:
        raw = json.dumps(browser_safe(payload), ensure_ascii=False, separators=(",", ":"))
        body = f"event: message\ndata: {raw}\n\n".encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._add_common_headers()
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _check_auth(self) -> bool:
        expected = self.server.auth_token
        if not expected:
            return True
        auth_hdr = (self.headers.get("Authorization") or "").strip()
        if not auth_hdr.lower().startswith("bearer "):
            self._send_json(401, {"error": "需要有效的 Authorization: Bearer <token>"})
            return False
        token = auth_hdr[7:].strip()
        if not hmac.compare_digest(token, expected):
            self._send_json(403, {"error": "鉴权令牌无效"})
            return False
        return True

    def do_OPTIONS(self):
        self.send_response(204)
        self._add_common_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if path in {"/health", "/mcp"}:
            self.send_response(200)
            self._add_common_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send_json(404, {"error": "路径不存在"})

    def do_GET(self):
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if path == "/health":
            return self._send_json(200, {
                "status": "ok",
                "transport": "streamable-http",
                "endpoint": "/mcp",
                "scene": f"{self.ctx.scene_name}/{self.ctx.runtime_name}",
                "read_only": self.ctx.read_only,
                "allow_control": self.ctx.allow_control,
                "auth_required": bool(self.server.auth_token),
                "active_sessions": len(self.server.sessions),
                **self.mcp.summary,
            })

        if path == "/mcp":
            if not self._check_auth():
                return
            accept = (self.headers.get("Accept") or "").lower()
            if "text/event-stream" not in accept:
                return self._send_json(
                    200,
                    {
                        "protocol": "MCP Streamable HTTP",
                        "endpoint": "/mcp",
                        "usage": "请通过 POST /mcp 发送 JSON-RPC 2.0 请求（支持 2026-07-28 无状态单次调用与 server/discover），或带 Accept: text/event-stream 建立 SSE 通道。",
                        **self.mcp.summary,
                    },
                    {"MCP-Protocol-Version": DEFAULT_PROTOCOL_VERSION},
                )
            # 建立轻量 SSE 保活流
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self._add_common_headers()
            self.end_headers()
            try:
                self.wfile.write(b": mcp-stream-open\n\n")
                self.wfile.flush()
                while not self.server.stop_event.wait(15.0):
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError, OSError):
                pass
            return

        self._send_json(404, {"error": "路径不存在，请访问 /mcp 或 /health"})

    def do_DELETE(self):
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if path != "/mcp":
            return self._send_json(404, {"error": "路径不存在"})
        if not self._check_auth():
            return
        sid = (self.headers.get("Mcp-Session-Id") or "").strip()
        removed = self.server.remove_session(sid)
        self._send_json(200, {"closed": removed, "session_id": sid})

    def do_POST(self):
        path = urlsplit(self.path).path.rstrip("/") or "/"
        if path != "/mcp":
            return self._send_json(404, {"error": "路径不存在，MCP 端点为 /mcp"})
        if not self._check_auth():
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            return self._send_json(400, {"error": "无效的 Content-Length"})
        if length < 0 or length > _MAX_BODY_BYTES:
            return self._send_json(413, {"error": "请求体大小超出 1 MiB 限制"})
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw.strip():
            return self._send_json(400, {"error": "请求体不能为空"})

        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return self._send_json(400, {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"JSON 解析失败: {exc}"},
            })

        is_init = isinstance(payload, dict) and payload.get("method") == "initialize"
        extra_headers: dict[str, str] = {}
        req_sid = (self.headers.get("Mcp-Session-Id") or "").strip()
        if is_init:
            new_sid = self.server.create_session()
            extra_headers["Mcp-Session-Id"] = new_sid
        elif req_sid:
            if not self.server.touch_session(req_sid):
                return self._send_json(
                    404,
                    {"error": "Mcp-Session-Id 已过期或不存在，请重新 initialize"},
                    {"MCP-Protocol-Version": DEFAULT_PROTOCOL_VERSION},
                )
            extra_headers["Mcp-Session-Id"] = req_sid

        proto_header = (self.headers.get("MCP-Protocol-Version") or "").strip() or None
        response, effective_ver = self.mcp.handle_payload_ex(payload, protocol_version_header=proto_header)
        extra_headers["MCP-Protocol-Version"] = effective_ver
        if response is None:
            # 通知类消息遵循 Streamable HTTP 规范返回 202 Accepted
            self.send_response(202)
            self._add_common_headers()
            for k, v in extra_headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        http_status = 200
        if isinstance(response, dict) and isinstance(response.get("error"), dict):
            if response["error"].get("code") in (ERR_HEADER_MISMATCH, ERR_UNSUPPORTED_PROTOCOL_VERSION):
                http_status = 400

        accept = (self.headers.get("Accept") or "application/json").lower()
        wants_sse_only = ("text/event-stream" in accept) and ("application/json" not in accept) and ("*/*" not in accept)
        if wants_sse_only and http_status == 200:
            return self._send_sse_single(response, extra_headers)
        return self._send_json(http_status, response, extra_headers)


class McpHttpServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = LISTEN_BACKLOG

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        mcp: McpServer,
        ctx: ScadaMcpContext,
        auth_token: str | None = None,
    ):
        self.mcp = mcp
        self.ctx = ctx
        self.auth_token = (auth_token or "").strip() or None
        self.stop_event = threading.Event()
        self._sess_lock = threading.Lock()
        self.sessions: dict[str, float] = {}
        super().__init__(server_address, _McpHttpHandler)

    def create_session(self) -> str:
        sid = uuid.uuid4().hex
        now = time.monotonic()
        with self._sess_lock:
            # 清理超过 24 小时未活跃会话，避免长期运行堆积
            cutoff = now - 86400.0
            for k in [sk for sk, ts in self.sessions.items() if ts < cutoff]:
                self.sessions.pop(k, None)
            self.sessions[sid] = now
        return sid

    def touch_session(self, sid: str) -> bool:
        with self._sess_lock:
            if sid not in self.sessions:
                return False
            self.sessions[sid] = time.monotonic()
            return True

    def remove_session(self, sid: str) -> bool:
        with self._sess_lock:
            return self.sessions.pop(sid, None) is not None

    def server_close(self):
        self.stop_event.set()
        try:
            self.ctx.close()
        finally:
            super().server_close()


def make_http_server(
    host: str | None = None,
    port: int | None = None,
    *,
    mcp: McpServer,
    ctx: ScadaMcpContext,
    auth_token: str | None = None,
    ssl_cert: str | None = None,
    ssl_key: str | None = None,
) -> McpHttpServer:
    resolved_host = config.get_host(host)
    if port == 0 and not isinstance(port, bool):
        resolved_port = 0
    else:
        resolved_port = config.get_port("mcp", override=port)
    server = McpHttpServer((resolved_host, resolved_port), mcp=mcp, ctx=ctx, auth_token=auth_token)
    try:
        wrap_http_server_tls(server, ssl_cert, ssl_key)
    except Exception:
        server.server_close()
        raise
    return server
