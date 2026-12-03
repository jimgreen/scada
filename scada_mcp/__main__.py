"""允许通过 `python -m scada_mcp` 直接启动 MCP 服务。"""
from __future__ import annotations

from scada_mcp.server import main

if __name__ == "__main__":
    raise SystemExit(main())
