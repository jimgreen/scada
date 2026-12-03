"""MCP Stdio 传输层（纯标准库实现）。

遵循 MCP Stdio 规范：
- 逐行读取 UTF-8 JSON-RPC 2.0 消息（NDJSON），同时自动兼容 Content-Length 帧头格式；
- 向 stdout 仅写入单行合法 JSON 响应（末尾 `\n`）并立即 flush；
- 所有运行日志严格定向至 stderr，绝不污染 stdout 协议通道。
"""
from __future__ import annotations

import json
import logging
import sys
from typing import BinaryIO

from scada_mcp.protocol import McpServer

LOG = logging.getLogger("scada.mcp.stdio")


def _read_message(stream: BinaryIO) -> tuple[bytes | None, bool]:
    """从二进制输入流读取一条完整消息，返回 (payload_bytes, use_content_length_framing)。"""
    while True:
        line = stream.readline()
        if not line:
            return None, False
        stripped = line.strip()
        if not stripped:
            continue
        # 兼容 LSP / Content-Length 帧协议
        if stripped.lower().startswith(b"content-length:"):
            try:
                length = int(stripped.split(b":", 1)[1].strip())
            except ValueError:
                return stripped, False
            # 读掉剩余 header 直到空行
            while True:
                hdr = stream.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stream.read(length)
            return (body if body else None), True
        return stripped, False


def _write_message(stream: BinaryIO, payload: dict | list, framed: bool) -> None:
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if framed:
        header = f"Content-Length: {len(data)}\r\n\r\n".encode("ascii")
        stream.write(header)
        stream.write(data)
    else:
        stream.write(data + b"\n")
    stream.flush()


def serve_stdio(
    mcp: McpServer,
    *,
    stdin: BinaryIO | None = None,
    stdout: BinaryIO | None = None,
) -> int:
    """在标准输入输出上循环提供 MCP JSON-RPC 2.0 服务直至 EOF。"""
    in_stream = stdin if stdin is not None else sys.stdin.buffer
    out_stream = stdout if stdout is not None else sys.stdout.buffer
    LOG.info("SCADA MCP Stdio 服务已启动 (%s)", mcp.summary)
    try:
        while True:
            raw, framed = _read_message(in_stream)
            if raw is None:
                break
            response = mcp.handle_json_bytes(raw)
            if response is not None:
                _write_message(out_stream, response, framed)
    except (KeyboardInterrupt, BrokenPipeError):
        pass
    except Exception:
        LOG.exception("Stdio 主循环发生异常")
        return 1
    LOG.info("SCADA MCP Stdio 服务已退出")
    return 0
