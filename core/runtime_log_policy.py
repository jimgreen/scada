"""SCADA 运行日志文件保留策略配置（默认 90 天，可设置，定期自动清理）。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time
from typing import Any

from core.log_retention import cleanup_log_tree

DEFAULT_LOG_RETENTION_DAYS = 90
MIN_LOG_RETENTION_DAYS = 1
MAX_LOG_RETENTION_DAYS = 3650
_CLEANUP_INTERVAL_SEC = 3600.0
_CONFIG_FILENAME = ".runtime-log-config.json"

_LOCK = threading.Lock()
_LAST_CLEANUP_MONO: dict[str, float] = {}


def _parse_retention_days(value: Any, *, default: int | None = None) -> int:
    if isinstance(value, bool):
        raise ValueError("日志保留天数必须是 1 到 3650 之间的整数")
    try:
        days = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        if default is not None:
            return default
        raise ValueError("日志保留天数必须是 1 到 3650 之间的整数") from exc
    if days < MIN_LOG_RETENTION_DAYS or days > MAX_LOG_RETENTION_DAYS:
        if default is not None:
            return max(MIN_LOG_RETENTION_DAYS, min(MAX_LOG_RETENTION_DAYS, days))
        raise ValueError(f"日志保留天数必须在 {MIN_LOG_RETENTION_DAYS} 到 {MAX_LOG_RETENTION_DAYS} 之间")
    return days


def _default_retention_from_env() -> int:
    for key in ("SCADA_LOG_RETENTION_DAYS", "QINLING_LOG_RETENTION_DAYS"):
        raw = os.environ.get(key)
        if raw and raw.strip():
            return _parse_retention_days(raw, default=DEFAULT_LOG_RETENTION_DAYS)
    return DEFAULT_LOG_RETENTION_DAYS


def get_log_retention_days(log_dir: str | Path) -> int:
    """读取指定日志目录的保留天数（配置优先，其次环境变量，默认 90 天）。"""
    root = Path(log_dir).resolve()
    cfg_path = root / _CONFIG_FILENAME
    if cfg_path.is_file():
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "retention_days" in data:
                return _parse_retention_days(data["retention_days"], default=DEFAULT_LOG_RETENTION_DAYS)
        except (OSError, ValueError, TypeError):
            pass
    return _default_retention_from_env()


def set_log_retention_days(log_dir: str | Path, retention_days: Any) -> dict[str, Any]:
    """持久化设置指定日志目录的保留天数（1..3650 天）。"""
    days = _parse_retention_days(retention_days)
    root = Path(log_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    cfg_path = root / _CONFIG_FILENAME
    tmp_path = root / f"{_CONFIG_FILENAME}.tmp"
    payload = {
        "retention_days": days,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with _LOCK:
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, cfg_path)
    return {
        "log_dir": str(root),
        "retention_days": days,
        "updated_at": payload["updated_at"],
    }


def maybe_cleanup_log_dir(
    log_dir: str | Path,
    *,
    packet_dir: str | Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """按配置的保留天数（默认 90 天）定期清理过期日志文件。"""
    root = Path(log_dir).resolve()
    key = str(root)
    now = time.monotonic()
    with _LOCK:
        last = _LAST_CLEANUP_MONO.get(key, 0.0)
        if not force and (now - last) < _CLEANUP_INTERVAL_SEC:
            return {
                "skipped": True,
                "retention_days": get_log_retention_days(root),
                "removed_files": 0,
                "removed_dirs": 0,
                "freed_bytes": 0,
            }
        _LAST_CLEANUP_MONO[key] = now
    days = get_log_retention_days(root)
    result = cleanup_log_tree(
        root,
        packet_dir=packet_dir,
        retention_hours=float(days) * 24.0,
    )
    return {
        "skipped": False,
        "log_dir": str(root),
        "retention_days": days,
        **result,
    }
