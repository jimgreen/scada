"""允许通过 `python -m scada_portal` 直接启动 SCADA 综合 Web 门户。"""
from __future__ import annotations

from scada_portal.server import main

if __name__ == "__main__":
    raise SystemExit(main())
