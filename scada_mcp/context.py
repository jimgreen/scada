"""MCP 服务端统一业务上下文。

采用「双模式自适应」设计：
1. 在线协同（默认开启）：若本机 scada_portal（8981）/ scdfe_d（8980）Web 服务在线，
   则优先通过本地 HTTP 接口复用其内存热缓存，并在写操作时自动触发值班大屏 SSE 实时刷新，
   同时彻底规避多进程并发写大体积 SQLite WAL 带来的锁争抢。
2. 离线直连（自动回退或 --direct-only）：当 Web 服务未启动或显式指定直连模式时，
   懒加载 PortalService(enable_sampler=False, skip_history_init=True) 与 scdfe_d.service.DeviceStore
   直连本地 SQLite 工作区，实现零依赖独立可用。
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
import threading
from typing import Any
import urllib.error
from urllib.parse import urlencode
import urllib.request

from core.web_database import DEFAULT_WORKSPACE_ROOT
from scada_portal.service import PortalService
from scdfe_d.service import DeviceStore

LOG = logging.getLogger("scada.mcp.context")


class ScadaMcpContext:
    """聚合 scada_portal 与 scdfe_d 能力的线程安全上下文容器。"""

    def __init__(
        self,
        *,
        workspace_root: Path | str = DEFAULT_WORKSPACE_ROOT,
        runtime_name: str = "realtime",
        scene_name: str = "qinling",
        c_db: Path | str | None = None,
        d_db: Path | str | None = None,
        model_db: Path | str | None = None,
        svg_path: Path | str | None = None,
        log_dir: Path | str | None = None,
        history_db: Path | str | None = None,
        read_only: bool = False,
        allow_control: bool = False,
        portal_url: str | None = "http://127.0.0.1:8981",
        scdfe_d_url: str | None = "http://127.0.0.1:8980",
        direct_only: bool = False,
    ):
        self.workspace_root = Path(workspace_root).resolve()
        self.runtime_name = str(runtime_name or "realtime")
        self.scene_name = str(scene_name or "qinling")
        self.read_only = bool(read_only)
        # 若开启 read_only，则强制禁用所有控调写权限
        self.allow_control = False if self.read_only else bool(allow_control)
        self.direct_only = bool(direct_only)
        self.portal_url = None if self.direct_only else ((portal_url or "").strip().rstrip("/") or None)
        self.scdfe_d_url = None if self.direct_only else ((scdfe_d_url or "").strip().rstrip("/") or None)

        self._portal_kwargs = {
            "workspace_root": self.workspace_root,
            "runtime_name": self.runtime_name,
            "scene_name": self.scene_name,
            "c_db": c_db,
            "d_db": d_db,
            "model_db": model_db,
            "svg_path": svg_path,
            "log_dir": log_dir,
            "history_db": history_db,
        }
        self._lock = threading.Lock()
        self._portal: PortalService | None = None
        self._device_store: DeviceStore | None = None

    @property
    def portal(self) -> PortalService:
        """懒加载 PortalService（禁用采样线程且已有历史库时免写锁初始化）。"""
        with self._lock:
            if self._portal is None:
                self._portal = PortalService(
                    **self._portal_kwargs,
                    enable_sampler=False,
                    skip_history_init=True,
                )
            return self._portal

    @property
    def device_store(self) -> DeviceStore:
        """懒加载 scdfe_d DeviceStore，与 PortalService 共享同一份 scdfe_d.db。"""
        with self._lock:
            if self._device_store is None:
                if self._portal is not None:
                    d_db = self._portal.d_db
                elif self._portal_kwargs.get("d_db"):
                    d_db = Path(self._portal_kwargs["d_db"]).resolve()
                else:
                    d_db = self.workspace_root / self.runtime_name / self.scene_name / "sqldb" / "scada" / "scdfe_d.db"
                self._device_store = DeviceStore(
                    d_db,
                    workspace_root=self.workspace_root,
                )
            return self._device_store

    def require_write(self, action_label: str) -> None:
        """校验常规运维写权限（受 --read-only 控制）。"""
        if self.read_only:
            raise PermissionError(
                f"当前 MCP 服务运行在只读模式（--read-only），已拒绝执行「{action_label}」。"
                "如需启用运维写操作，请去掉 --read-only 参数后重启 MCP 服务。"
            )

    def require_control(self, action_label: str) -> None:
        """校验高危物理控调与限值/采集参数写权限（受 --allow-control 控制）。"""
        if self.read_only or not self.allow_control:
            raise PermissionError(
                f"高危操作「{action_label}」默认处于安全闭锁态（类似门户左下角只读监盘锁）。"
                "如需允许 AI 在人工二次确认后执行物理控调或改限，请在启动 MCP 服务时显式添加 --allow-control 参数。"
            )

    def _http_call(
        self,
        base_url: str | None,
        method: str,
        api_path: str,
        *,
        query: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
        timeout: float = 8.0,
        expect_json: bool = True,
    ) -> tuple[bool, Any]:
        """通用本地 HTTP 桥接调用：不可达时返回 (False, err)；业务 4xx/5xx 抛出明确 ValueError。"""
        if not base_url:
            return False, "未启用 HTTP 桥接"
        url = f"{base_url}{api_path}"
        if query:
            clean_q = {k: str(v) for k, v in query.items() if v is not None and str(v) != ""}
            if clean_q:
                url = f"{url}?{urlencode(clean_q)}"
        body_bytes = None
        headers = {"Accept": "application/json" if expect_json else "*/*"}
        if payload is not None:
            body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=body_bytes, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                if not expect_json:
                    return True, raw
                text = raw.decode("utf-8", errors="replace")
                return True, json.loads(text) if text.strip() else {}
        except urllib.error.HTTPError as exc:
            try:
                err_body = exc.read().decode("utf-8", errors="replace")
                parsed = json.loads(err_body)
                msg = (
                    parsed.get("error", {}).get("message")
                    if isinstance(parsed.get("error"), dict)
                    else parsed.get("error") or err_body
                )
            except Exception:
                msg = str(exc)
            raise ValueError(f"后端服务返回 HTTP {exc.code}: {msg}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return False, str(exc)

    def call_portal(
        self,
        method: str,
        api_path: str,
        fallback_fn,
        *,
        query: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
        timeout: float = 10.0,
        expect_json: bool = True,
    ) -> Any:
        """优先调用运行中的 8981 门户接口，不可达时自动回退本地 PortalService。"""
        if self.portal_url:
            ok, data = self._http_call(
                self.portal_url,
                method,
                api_path,
                query=query,
                payload=payload,
                timeout=timeout,
                expect_json=expect_json,
            )
            if ok:
                return data
            LOG.debug("Portal HTTP %s %s 不可达，自动回退直连模式: %s", method, api_path, data)
        return fallback_fn()

    def call_scdfe_d_http(
        self,
        method: str,
        api_path: str,
        payload: dict[str, Any] | None = None,
        *,
        query: dict[str, Any] | None = None,
        timeout: float = 5.0,
    ) -> tuple[bool, Any]:
        """调用运行中的 scdfe_d Web 服务（默认 8980）。"""
        return self._http_call(
            self.scdfe_d_url,
            method,
            api_path,
            query=query,
            payload=payload,
            timeout=timeout,
            expect_json=True,
        )

    def close(self) -> None:
        with self._lock:
            if self._device_store is not None:
                try:
                    self._device_store.close()
                except Exception:
                    LOG.debug("关闭 DeviceStore 失败", exc_info=True)
                self._device_store = None
            if self._portal is not None:
                try:
                    self._portal.close()
                except Exception:
                    LOG.debug("关闭 PortalService 失败", exc_info=True)
                self._portal = None
