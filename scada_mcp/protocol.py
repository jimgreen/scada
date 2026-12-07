"""MCP（Model Context Protocol）JSON-RPC 2.0 协议内核。

完整支持 MCP 2025-03-26 / 2024-11-05 规范核心方法：
- initialize / notifications/initialized / notifications/cancelled / ping
- tools/list / tools/call（支持 annotations 与 structuredContent）
- resources/list / resources/templates/list / resources/read
- prompts/list / prompts/get
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import logging
import re
from typing import Any, Callable

from core.web_http import browser_safe
from scada_mcp import SERVER_NAME, __version__

LOG = logging.getLogger("scada.mcp.protocol")

SUPPORTED_PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")
DEFAULT_PROTOCOL_VERSION = "2025-03-26"

# JSON-RPC 2.0 标准错误码
ERR_PARSE = -32700
ERR_INVALID_REQUEST = -32600
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL = -32603


class ProtocolError(Exception):
    """JSON-RPC 协议层错误（直接返回 JSON-RPC error 对象）。"""

    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class ToolExecutionError(Exception):
    """工具业务执行错误（在 tools/call 中返回 isError=true，不中断会话）。"""


@dataclass
class ToolDef:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], Any]
    annotations: dict[str, Any] = field(default_factory=dict)

    def to_mcp(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }
        if self.annotations:
            payload["annotations"] = dict(self.annotations)
        return payload


@dataclass
class ResourceDef:
    uri: str
    name: str
    description: str
    mime_type: str
    handler: Callable[[], str]

    def to_mcp(self) -> dict[str, Any]:
        return {
            "uri": self.uri,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


@dataclass
class ResourceTemplateDef:
    uri_template: str
    name: str
    description: str
    mime_type: str
    pattern: re.Pattern[str]
    handler: Callable[[dict[str, str]], str]

    def to_mcp(self) -> dict[str, Any]:
        return {
            "uriTemplate": self.uri_template,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


@dataclass
class PromptDef:
    name: str
    description: str
    arguments: list[dict[str, Any]]
    handler: Callable[[dict[str, str]], list[dict[str, Any]]]

    def to_mcp(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "arguments": list(self.arguments),
        }


def _to_json_text(data: Any) -> str:
    safe = browser_safe(data)
    return json.dumps(safe, ensure_ascii=False, separators=(",", ":"))


def _jsonrpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": browser_safe(result)}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = browser_safe(data)
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class McpServer:
    """无状态/轻量会话 MCP 请求路由器，可挂载于 Stdio 或 Streamable HTTP 传输层。"""

    def __init__(
        self,
        *,
        name: str = SERVER_NAME,
        version: str = __version__,
        instructions: str = "",
        error_logger: Callable[..., None] | None = None,
    ):
        self.name = name
        self.version = version
        self.instructions = instructions
        self._error_logger = error_logger
        self._tools: dict[str, ToolDef] = {}
        self._resources: dict[str, ResourceDef] = {}
        self._resource_templates: list[ResourceTemplateDef] = []
        self._prompts: dict[str, PromptDef] = {}

    def register_tool(self, tool: ToolDef) -> None:
        self._tools[tool.name] = tool

    def register_resource(self, resource: ResourceDef) -> None:
        self._resources[resource.uri] = resource

    def register_resource_template(self, template: ResourceTemplateDef) -> None:
        self._resource_templates.append(template)

    def register_prompt(self, prompt: PromptDef) -> None:
        self._prompts[prompt.name] = prompt

    @property
    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "tools_count": len(self._tools),
            "resources_count": len(self._resources),
            "resource_templates_count": len(self._resource_templates),
            "prompts_count": len(self._prompts),
        }

    def handle_payload(self, payload: Any) -> dict[str, Any] | list[dict[str, Any]] | None:
        """处理单个 JSON-RPC 消息或 JSON-RPC 批量消息。

        通知（无 id）返回 None；批量消息中若全为通知也返回 None。
        """
        if isinstance(payload, list):
            if not payload:
                return _jsonrpc_error(None, ERR_INVALID_REQUEST, "批量请求不能为空数组")
            responses = []
            for item in payload:
                resp = self._handle_single(item)
                if resp is not None:
                    responses.append(resp)
            return responses if responses else None
        return self._handle_single(payload)

    def handle_json_bytes(self, raw: bytes) -> dict[str, Any] | list[dict[str, Any]] | None:
        """解析原始 UTF-8 JSON 字节并分发。"""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return _jsonrpc_error(None, ERR_PARSE, f"JSON 解析失败: {exc}")
        return self.handle_payload(payload)

    def _handle_single(self, msg: Any) -> dict[str, Any] | None:
        if not isinstance(msg, dict):
            return _jsonrpc_error(None, ERR_INVALID_REQUEST, "JSON-RPC 消息必须为对象")
        if msg.get("jsonrpc") != "2.0":
            return _jsonrpc_error(msg.get("id"), ERR_INVALID_REQUEST, "jsonrpc 字段必须为 '2.0'")
        method = msg.get("method")
        if not isinstance(method, str) or not method:
            return _jsonrpc_error(msg.get("id"), ERR_INVALID_REQUEST, "缺少有效的 method 字段")

        is_notification = "id" not in msg
        req_id = msg.get("id")
        params = msg.get("params")
        if params is None:
            params = {}
        elif not isinstance(params, dict):
            if is_notification:
                return None
            return _jsonrpc_error(req_id, ERR_INVALID_PARAMS, "params 必须为 JSON 对象")

        if is_notification:
            # 通知类消息按协议不返回响应体
            if method in {"notifications/initialized", "notifications/cancelled", "notifications/roots/list_changed"}:
                LOG.debug("收到 MCP 通知: %s", method)
            return None

        try:
            result = self._dispatch(method, params)
            return _jsonrpc_result(req_id, result)
        except ProtocolError as exc:
            return _jsonrpc_error(req_id, exc.code, exc.message, exc.data)
        except Exception as exc:
            LOG.exception("处理 MCP 方法 %s 时发生未预期异常", method)
            if self._error_logger is not None:
                self._error_logger(f"mcp_method_err:{method}", "ERROR", f"MCP 方法 {method} 异常：{exc}", cooldown_sec=15.0)
            return _jsonrpc_error(req_id, ERR_INTERNAL, f"服务端内部错误: {exc}")

    def _dispatch(self, method: str, params: dict[str, Any]) -> Any:
        if method == "initialize":
            req_ver = str(params.get("protocolVersion") or "").strip()
            chosen_ver = req_ver if req_ver in SUPPORTED_PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
            res: dict[str, Any] = {
                "protocolVersion": chosen_ver,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                    "prompts": {"listChanged": False},
                },
                "serverInfo": {
                    "name": self.name,
                    "version": self.version,
                },
            }
            if self.instructions:
                res["instructions"] = self.instructions
            return res

        if method == "ping":
            return {}

        if method == "tools/list":
            return {"tools": [t.to_mcp() for t in self._tools.values()]}

        if method == "tools/call":
            return self._call_tool(params)

        if method == "resources/list":
            return {"resources": [r.to_mcp() for r in self._resources.values()]}

        if method == "resources/templates/list":
            return {"resourceTemplates": [rt.to_mcp() for rt in self._resource_templates]}

        if method == "resources/read":
            return self._read_resource(params)

        if method == "prompts/list":
            return {"prompts": [p.to_mcp() for p in self._prompts.values()]}

        if method == "prompts/get":
            return self._get_prompt(params)

        raise ProtocolError(ERR_METHOD_NOT_FOUND, f"不支持的 MCP 方法: {method}")

    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        if not isinstance(name, str) or name not in self._tools:
            raise ProtocolError(ERR_INVALID_PARAMS, f"未知工具: {name!r}")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        elif not isinstance(arguments, dict):
            raise ProtocolError(ERR_INVALID_PARAMS, "arguments 必须为 JSON 对象")

        tool = self._tools[name]
        try:
            raw_result = tool.handler(arguments)
        except (ToolExecutionError, ValueError, FileNotFoundError, KeyError, PermissionError) as exc:
            err_payload = {"ok": False, "error": str(exc), "tool": name}
            return {
                "content": [{"type": "text", "text": _to_json_text(err_payload)}],
                "structuredContent": err_payload,
                "isError": True,
            }
        except Exception as exc:
            LOG.exception("工具 %s 执行失败", name)
            if self._error_logger is not None:
                self._error_logger(f"mcp_tool_err:{name}", "ERROR", f"MCP 工具 {name} 执行异常：{exc}", cooldown_sec=15.0)
            err_payload = {"ok": False, "error": f"执行失败: {exc}", "tool": name}
            return {
                "content": [{"type": "text", "text": _to_json_text(err_payload)}],
                "structuredContent": err_payload,
                "isError": True,
            }

        if isinstance(raw_result, str):
            return {
                "content": [{"type": "text", "text": raw_result}],
                "isError": False,
            }

        safe_obj = browser_safe(raw_result)
        res: dict[str, Any] = {
            "content": [{"type": "text", "text": json.dumps(safe_obj, ensure_ascii=False)}],
            "isError": False,
        }
        if isinstance(safe_obj, dict):
            res["structuredContent"] = safe_obj
        return res

    def _read_resource(self, params: dict[str, Any]) -> dict[str, Any]:
        uri = params.get("uri")
        if not isinstance(uri, str) or not uri.strip():
            raise ProtocolError(ERR_INVALID_PARAMS, "resources/read 需要有效的 uri 字符串")
        uri = uri.strip()

        if uri in self._resources:
            r = self._resources[uri]
            text = r.handler()
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": r.mime_type,
                        "text": text,
                    }
                ]
            }

        for rt in self._resource_templates:
            m = rt.pattern.fullmatch(uri)
            if m:
                try:
                    text = rt.handler(m.groupdict())
                except (ValueError, FileNotFoundError, KeyError) as exc:
                    raise ProtocolError(ERR_INVALID_PARAMS, str(exc)) from exc
                return {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": rt.mime_type,
                            "text": text,
                        }
                    ]
                }

        raise ProtocolError(ERR_INVALID_PARAMS, f"未找到资源 URI: {uri}")

    def _get_prompt(self, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        if not isinstance(name, str) or name not in self._prompts:
            raise ProtocolError(ERR_INVALID_PARAMS, f"未知提示词模板: {name!r}")
        raw_args = params.get("arguments")
        if raw_args is None:
            args: dict[str, str] = {}
        elif isinstance(raw_args, dict):
            args = {str(k): str(v) for k, v in raw_args.items() if v is not None}
        else:
            raise ProtocolError(ERR_INVALID_PARAMS, "prompt arguments 必须为 JSON 对象")

        prompt = self._prompts[name]
        messages = prompt.handler(args)
        return {
            "description": prompt.description,
            "messages": messages,
        }
