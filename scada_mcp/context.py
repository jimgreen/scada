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

import copy
import http.client
import json
import logging
from pathlib import Path
import socket
import ssl
import threading
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

import config
from core.workspace_paths import (
    resolve_runtime_name,
    resolve_scene_name,
    resolve_workspace_root,
)
from scada_portal.service import PortalService
from scdfe_d.service import DeviceStore

LOG = logging.getLogger("scada.mcp.context")
_BREAKER_COOLDOWN_SEC = 15.0
_GET_CACHE_TTL_SEC = 2.0
_GET_CACHE_MAX_ENTRIES = 64


def _default_local_service_url(service: str) -> str:
    """根据 config.py 与本地 TLS 证书配置动态拼装本机协同服务的默认地址。"""
    from core.web_tls import resolve_tls_paths

    host = config.get_host()
    if host in {"0.0.0.0", "::", ""}:
        host = "127.0.0.1"
    host_part = f"[{host}]" if ":" in host and not host.startswith("[") else host
    project_root = Path(__file__).resolve().parents[1]
    try:
        tls_enabled = resolve_tls_paths(auto_discover=True, project_root=project_root) is not None
    except (OSError, ValueError):
        tls_enabled = False
    scheme = "https" if tls_enabled else "http"
    return f"{scheme}://{host_part}:{config.get_port(service)}"


def _local_ssl_context() -> ssl.SSLContext:
    """构建本机 HTTPS 桥接 SSL 上下文，自动信任共享证书目录中的 rootCA.crt。"""
    from core.web_tls import default_cert_search_dirs

    ctx = ssl.create_default_context()
    project_root = Path(__file__).resolve().parents[1]
    for directory in default_cert_search_dirs(project_root):
        ca_file = directory / "rootCA.crt"
        if ca_file.is_file():
            try:
                ctx.load_verify_locations(cafile=str(ca_file))
                break
            except (OSError, ssl.SSLError):
                pass
    return ctx


class ScadaMcpContext:
    """聚合 scada_portal 与 scdfe_d 能力的线程安全上下文容器。"""

    def __init__(
        self,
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
        read_only: bool = False,
        allow_control: bool = False,
        portal_url: str | None = None,
        scdfe_d_url: str | None = None,
        direct_only: bool = False,
    ):
        self.workspace_root = resolve_workspace_root(workspace_root)
        self.runtime_name = resolve_runtime_name(runtime_name)
        self.scene_name = resolve_scene_name(scene_name)
        self.read_only = bool(read_only)
        # 若开启 read_only，则强制禁用所有控调写权限
        self.allow_control = False if self.read_only else bool(allow_control)
        self.direct_only = bool(direct_only)
        if self.direct_only:
            self.portal_url = None
            self.scdfe_d_url = None
        else:
            raw_portal = _default_local_service_url("portal") if portal_url is None else portal_url
            raw_d = _default_local_service_url("scdfe_d") if scdfe_d_url is None else scdfe_d_url
            self.portal_url = raw_portal.strip().rstrip("/") or None
            self.scdfe_d_url = raw_d.strip().rstrip("/") or None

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
        self._init_http_runtime()

    def _init_http_runtime(self) -> None:
        """初始化 HTTP/1.1 Keep-Alive 连接池、快速断路器与短时只读热缓存。"""
        if not hasattr(self, "_http_tls"):
            self._http_tls = threading.local()
        if not hasattr(self, "_http_pool_lock"):
            self._http_pool_lock = threading.Lock()
        if not hasattr(self, "_http_all_conns"):
            self._http_all_conns: set[http.client.HTTPConnection] = set()
        if not hasattr(self, "_breaker_lock"):
            self._breaker_lock = threading.Lock()
        if not hasattr(self, "_breaker_until"):
            self._breaker_until: dict[str, float] = {}
        if not hasattr(self, "_get_cache_lock"):
            self._get_cache_lock = threading.Lock()
        if not hasattr(self, "_get_cache"):
            self._get_cache: dict[str, tuple[float, Any]] = {}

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

    def _is_circuit_open(self, base_url: str) -> bool:
        self._init_http_runtime()
        now = time.monotonic()
        with self._breaker_lock:
            until = self._breaker_until.get(base_url, 0.0)
            if until > now:
                return True
            if until:
                self._breaker_until.pop(base_url, None)
            return False

    def _trip_circuit(self, base_url: str) -> None:
        self._init_http_runtime()
        with self._breaker_lock:
            self._breaker_until[base_url] = time.monotonic() + _BREAKER_COOLDOWN_SEC

    def _clear_get_cache(self) -> None:
        self._init_http_runtime()
        with self._get_cache_lock:
            self._get_cache.clear()

    def _get_thread_conn(self, base_url: str, timeout: float) -> tuple[http.client.HTTPConnection, str]:
        """获取当前线程复用的 HTTP/1.1 Keep-Alive 直连对象（彻底绕过 Windows 注册表代理检查）。"""
        self._init_http_runtime()
        parsed = urlsplit(base_url)
        scheme = (parsed.scheme or "http").lower()
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if scheme == "https" else 80)
        prefix = parsed.path.rstrip("/")
        pool_key = f"{scheme}://{host}:{port}"

        conns: dict[str, http.client.HTTPConnection] | None = getattr(self._http_tls, "conns", None)
        if conns is None:
            conns = {}
            self._http_tls.conns = conns

        conn = conns.get(pool_key)
        if conn is None:
            if scheme == "https":
                conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=_local_ssl_context())
            else:
                conn = http.client.HTTPConnection(host, port, timeout=timeout)
            conns[pool_key] = conn
            with self._http_pool_lock:
                self._http_all_conns.add(conn)
        else:
            conn.timeout = timeout
            if conn.sock is not None:
                try:
                    conn.sock.settimeout(timeout)
                except OSError:
                    pass
        return conn, prefix

    def _drop_thread_conn(self, base_url: str) -> None:
        self._init_http_runtime()
        parsed = urlsplit(base_url)
        scheme = (parsed.scheme or "http").lower()
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if scheme == "https" else 80)
        pool_key = f"{scheme}://{host}:{port}"
        conns: dict[str, http.client.HTTPConnection] | None = getattr(self._http_tls, "conns", None)
        if not conns:
            return
        conn = conns.pop(pool_key, None)
        if conn is not None:
            with self._http_pool_lock:
                self._http_all_conns.discard(conn)
            try:
                conn.close()
            except Exception:
                pass

    def _http_call(
        self,
        base_url: str | None,
        method: str,
        api_path: str,
        *,
        query: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
        timeout: float = 12.0,
        expect_json: bool = True,
    ) -> tuple[bool, Any]:
        """通用本地 HTTP/1.1 Keep-Alive 桥接调用：绕过系统代理、带熔断冷却与短时只读热缓存。"""
        if not base_url:
            return False, "未启用 HTTP 桥接"
        self._init_http_runtime()

        verb = method.upper()
        req_path = api_path
        if query:
            clean_q = {k: str(v) for k, v in query.items() if v is not None and str(v) != ""}
            if clean_q:
                req_path = f"{req_path}?{urlencode(clean_q)}"

        cache_key = f"{base_url}{req_path}|{int(expect_json)}"
        if verb == "GET":
            now = time.monotonic()
            with self._get_cache_lock:
                hit = self._get_cache.get(cache_key)
                if hit is not None and (now - hit[0]) < _GET_CACHE_TTL_SEC:
                    return True, copy.deepcopy(hit[1]) if isinstance(hit[1], (dict, list)) else hit[1]
        else:
            # 任意写请求立即失效只读热缓存，确保后续读取立即看到最新状态
            self._clear_get_cache()

        if self._is_circuit_open(base_url):
            return False, "HTTP 桥接短时熔断，直连本地"

        body_bytes = None
        headers = {
            "Accept": "application/json" if expect_json else "*/*",
            "Accept-Encoding": "identity",
            "Connection": "keep-alive",
        }
        if payload is not None:
            body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        # 复用长连接遇到服务端空闲关闭时自动重连重试 1 次（仅限建连/半开断链，不重复执行非幂等写）
        max_attempts = 2 if verb == "GET" else 1
        last_err: str = ""
        for attempt in range(max_attempts):
            try:
                conn, prefix = self._get_thread_conn(base_url, timeout)
                full_path = f"{prefix}{req_path}" if prefix else req_path
                conn.request(verb, full_path, body=body_bytes, headers=headers)
                if conn.sock is not None:
                    try:
                        conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    except OSError:
                        pass
                resp = conn.getresponse()
                raw = resp.read()
                status = resp.status
                if (resp.getheader("Connection") or "").lower() == "close":
                    self._drop_thread_conn(base_url)
                if status >= 400:
                    try:
                        err_body = raw.decode("utf-8", errors="replace")
                        parsed = json.loads(err_body)
                        msg = (
                            parsed.get("error", {}).get("message")
                            if isinstance(parsed.get("error"), dict)
                            else parsed.get("error") or err_body
                        )
                    except Exception:
                        msg = f"HTTP {status}"
                    raise ValueError(f"后端服务返回 HTTP {status}: {msg}")
                if not expect_json:
                    result_val: Any = raw
                else:
                    text = raw.decode("utf-8", errors="replace")
                    result_val = json.loads(text) if text.strip() else {}
                if verb == "GET":
                    with self._get_cache_lock:
                        if len(self._get_cache) >= _GET_CACHE_MAX_ENTRIES:
                            self._get_cache.clear()
                        self._get_cache[cache_key] = (
                            time.monotonic(),
                            copy.deepcopy(result_val) if isinstance(result_val, (dict, list)) else result_val,
                        )
                return True, result_val
            except ValueError:
                raise
            except (http.client.HTTPException, OSError, TimeoutError) as exc:
                last_err = str(exc) or type(exc).__name__
                self._drop_thread_conn(base_url)
                # 明确连接被拒绝（服务未启动）直接熔断，无需重试
                if isinstance(exc, ConnectionRefusedError):
                    self._trip_circuit(base_url)
                    return False, last_err
                if attempt + 1 < max_attempts:
                    continue
                self._trip_circuit(base_url)
                return False, last_err
        return False, last_err

    def call_portal(
        self,
        method: str,
        api_path: str,
        fallback_fn,
        *,
        query: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
        timeout: float = 12.0,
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
            self.log_runtime_issue(
                f"mcp_portal_fallback:{method}:{api_path}",
                "WARNING",
                f"SCADA MCP 调用门户接口 {method} {api_path} 不可达，已回退直连模式：{data}",
                cooldown_sec=60.0,
            )
        return fallback_fn()

    def log_runtime_issue(
        self,
        key: str,
        level: str,
        message: str,
        *,
        cooldown_sec: float = 60.0,
    ) -> None:
        """将 MCP 运行期异常或降级事件写入 SCADA 运行 .log 文件。"""
        try:
            self.portal._log_runtime_issue(
                key,
                level,
                message,
                process_name="scdfe_d-web",
                cooldown_sec=cooldown_sec,
            )
        except Exception:
            LOG.debug("MCP runtime file log skipped: %s", message, exc_info=True)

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
        if hasattr(self, "_http_pool_lock") and hasattr(self, "_http_all_conns"):
            with self._http_pool_lock:
                conns = list(self._http_all_conns)
                self._http_all_conns.clear()
            for c in conns:
                try:
                    c.close()
                except Exception:
                    pass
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
