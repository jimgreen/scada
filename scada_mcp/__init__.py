"""南极秦岭站综合能量管理系统（SCADA）MCP（Model Context Protocol）服务端。

纯 Python 标准库实现，零第三方依赖，支持 Stdio 与 Streamable HTTP（JSON-RPC 2.0）双传输，
将 scada_portal（8981）与 scdfe_d（8980）全部监控、分析、归档、诊断与受控运维能力暴露给 AI 调用。
"""
from __future__ import annotations

__version__ = "1.0.0"
SERVER_NAME = "qinling-scada-mcp"

__all__ = ["SERVER_NAME", "__version__"]
