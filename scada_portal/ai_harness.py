"""南极秦岭站 SCADA DeepSeek + Agent Harness 引擎（纯 Python 3.11+ 标准库）。

核心能力：
1. DeepSeek OpenAI 兼容流式客户端（原生支持 deepseek-chat / deepseek-reasoner 及本地私有化端点）；
2. 直接复用 scada_mcp 的 29 个真实工具并扩展 ui_navigate 界面联动工具，构成受控多轮 ReAct Harness；
3. 三级工控安全门禁：只读工具自动执行；运维写与高危控调强制先预检生成 PendingApproval，
   由值班员在弹窗中显式批准（approve）后才真正落盘并写入审计；
4. 独立轻量 SQLite 库（scada_ai_assistant.db，WAL 模式）持久化配置（脱敏返回）、多会话与轨迹；
5. 无 API Key 离线兜底 Harness：站内纯离线或未填 Key 时仍可执行全站巡检/告警排障/风机劣化/通信完整率/统计复盘。
"""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Callable, Iterator
import urllib.error
import urllib.request
import uuid

from core.web_http import browser_safe
from scada_mcp.context import ScadaMcpContext, _default_local_service_url
from scada_mcp.protocol import McpServer, ToolDef
from scada_mcp.tools import register_tools

LOG = logging.getLogger("scada.portal.ai")

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"
MAX_CONCURRENT_GLOBAL_AI_TASKS = 128
_CLIENT_ID_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")
AVAILABLE_MODELS = (
    {"id": "deepseek-chat", "label": "DeepSeek-V3 (Chat · 快速工具调用)"},
    {"id": "deepseek-reasoner", "label": "DeepSeek-R1 (Reasoner · 深度推理)"},
    {"id": "offline-harness", "label": "本地离线巡检 Harness（无需 API Key）"},
)

# 运维写工具（需值班员弹窗确认）
OPS_WRITE_TOOLS = frozenset({
    "scada_ack_alarms",
    "scada_manage_maintenance",
    "scada_weather_control",
    "scada_generate_monthly_archive",
})

# 高危物理控调 / 改限 / 采集器写工具（需允许控调开关 + 值班员弹窗确认）
HIGH_RISK_TOOLS = frozenset({
    "scada_update_device_limits",
    "scada_dispatch_device_control",
    "scdfe_d_collector_control",
})

SYSTEM_PROMPT = """你是「南极秦岭站综合能量管理系统（SCADA）」内置的专业运维 AI 副驾，基于受控 Agent Harness 运行。

核心纪律（必须严格遵守）：
1. **零造假铁律**：所有数值、设备状态、告警、通信完整率与风机性能比（PR）必须来自工具返回的真实数据库数据；若某传感器未接入或某时段无数据，必须如实说明「未接入 / 无采集记录」，严禁编造或猜测任何数字。
2. **先查后答、善用工具**：回答任何实时状态、异常排查、历史曲线、统计报表或单机诊断问题前，主动调用对应工具获取最新一手数据；一次问题可连续调用多个工具交叉印证。
3. **工控安全红线**：凡涉及告警确认、设备检修挂牌、南极气象推演、月报归档、修改量测上下限、遥控/遥调下发或采集器写控制时，工具调用会自动进入人工审批卡片；请向值班员清晰说明操作依据、影响对象与风险，绝不催促跳过确认。
4. **界面实用联动**：当你定位到重点异常设备或建议用户查看某个专题页面时，顺手调用 `ui_navigate` 生成一键跳转按钮（例如定位到某台风机/储能的设备图，或打开告警中心/专项分析/通信图/气象推演弹窗）。
5. **高密度专业表达**：用简洁、清晰的中文工程表达回复（若用户用英文或俄文提问则用对应语言回复），多用紧凑 Markdown 表格和要点呈现关键指标、对比评价与可执行建议，不堆砌客套话。"""


def _now_ms() -> int:
    return int(time.time() * 1000)


def _normalize_client_id(raw: str | None) -> str:
    """规范化客户端隔离标识，确保多人（>=10人）并发会话、历史、插队与中止互不冲突。"""
    cleaned = _CLIENT_ID_SAFE_RE.sub("", str(raw or "").strip())[:64]
    return cleaned or "default"


def _normalize_req_id(raw: str | None) -> str:
    cleaned = _CLIENT_ID_SAFE_RE.sub("", str(raw or "").strip())[:64]
    return cleaned or f"req_{uuid.uuid4().hex[:14]}"


def _mask_api_key(key: str) -> str:
    raw = (key or "").strip()
    if not raw:
        return ""
    if len(raw) <= 8:
        return "*" * len(raw)
    return f"{raw[:4]}****{raw[-4:]}"


def _truncate_tool_result(obj: Any, max_chars: int = 12000) -> str:
    text = json.dumps(browser_safe(obj), ensure_ascii=False, separators=(",", ":"))
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"... [truncated {len(text) - max_chars} chars]"


def _is_write_call(tool_name: str, args: dict[str, Any]) -> tuple[bool, str]:
    """判定该次工具调用是否触发审批门禁，返回 (needs_approval, risk_level)。"""
    if tool_name in HIGH_RISK_TOOLS:
        if tool_name == "scdfe_d_collector_control" and str(args.get("action") or "status").lower() == "status":
            return False, "readonly"
        return True, "high"
    if tool_name in OPS_WRITE_TOOLS:
        if tool_name == "scada_manage_maintenance" and str(args.get("action") or "list").lower() == "list":
            return False, "readonly"
        if tool_name == "scada_weather_control" and str(args.get("action") or "get").lower() == "get":
            return False, "readonly"
        return True, "medium"
    return False, "readonly"


@dataclass
class PendingApproval:
    approval_id: str
    session_id: str
    tool_name: str
    arguments: dict[str, Any]
    risk_level: str  # "medium" | "high"
    summary: str
    preview: dict[str, Any]
    created_ms: int
    expires_ms: int
    client_id: str = "default"
    status: str = "pending"  # "pending" | "approved" | "rejected" | "expired"
    result: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "session_id": self.session_id,
            "client_id": self.client_id,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "risk_level": self.risk_level,
            "summary": self.summary,
            "preview": self.preview,
            "created_ms": self.created_ms,
            "expires_ms": self.expires_ms,
            "status": self.status,
            "result": self.result,
        }


@dataclass
class ActiveTaskState:
    """单个正在执行中的 AI 任务状态（按 client_id + req_id 强隔离）。"""
    req_id: str
    client_id: str
    session_id: str
    prompt: str
    started_ms: int
    cancel_event: threading.Event = field(default_factory=threading.Event)
    steer_lock: threading.Lock = field(default_factory=threading.Lock)
    steer_queue: list[str] = field(default_factory=list)
    steers_applied: list[str] = field(default_factory=list)

    def is_cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def push_steer(self, text: str) -> None:
        clean = str(text or "").strip()
        if not clean:
            return
        with self.steer_lock:
            self.steer_queue.append(clean)

    def pop_steers(self) -> list[str]:
        with self.steer_lock:
            if not self.steer_queue:
                return []
            items = list(self.steer_queue)
            self.steer_queue.clear()
            self.steers_applied.extend(items)
            return items


class _InProcessMcpContext(ScadaMcpContext):
    """直接复用当前进程内 PortalService 的线程安全零拷贝 MCP 上下文。

    使用 threading.local() 隔离每个并发工作线程的 allow_control 标志，
    确保多人并发查询与审批控调时权限绝对不会互相污染。
    """

    def __init__(self, portal_service, *, allow_control: bool = False):
        self.workspace_root = portal_service.workspace_root
        self.runtime_name = portal_service.runtime_name
        self.scene_name = portal_service.scene_name
        self.read_only = False
        self._default_allow_control = bool(allow_control)
        self._tls = threading.local()
        self.direct_only = False
        # 复用进程内 PortalService，仅对 scdfe_d 保留本地 HTTP 探测（动态读取 config.py 端口）
        self.portal_url = None
        self.scdfe_d_url = _default_local_service_url("scdfe_d")
        self._portal_kwargs = {}
        self._lock = threading.Lock()
        self._portal = portal_service
        self._device_store = None

    @property
    def allow_control(self) -> bool:
        return bool(getattr(self._tls, "allow_control", self._default_allow_control))

    @allow_control.setter
    def allow_control(self, value: bool) -> None:
        self._tls.allow_control = bool(value)

    def close(self) -> None:
        # 释放持久 HTTP 连接池（8980 探活连接）及按需打开的 DeviceStore，不关闭外部托管的 PortalService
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
                    pass
                self._device_store = None


class ScadaAiHarness:
    """DeepSeek + 受控 Agent Harness 核心控制器（支持 >=50 人并发隔离交互）。"""

    def __init__(
        self,
        portal_service,
        *,
        db_path: Path | None = None,
        llm_requester: Callable[[dict[str, Any], dict[str, Any]], Iterator[dict[str, Any]]] | None = None,
    ) -> None:
        self.portal = portal_service
        self.db_path = db_path or (portal_service.history_db.parent / "scada_ai_assistant.db")
        # 写锁仅串行化毫秒级 SQLite 写入；读操作利用 WAL 多连接并发免阻塞
        self._db_lock = threading.RLock()
        self._cfg_lock = threading.Lock()
        self._cfg_cache: dict[str, Any] | None = None
        self._approval_lock = threading.Lock()
        self._approvals: dict[str, PendingApproval] = {}
        self._active_lock = threading.Lock()
        self._active_tasks: dict[str, ActiveTaskState] = {}
        self._llm_requester = llm_requester

        # 注册全部 29 个 SCADA MCP 工具 + 1 个前端界面联动工具
        self._mcp_ctx = _InProcessMcpContext(portal_service, allow_control=False)
        self._mcp = McpServer(name="qinling-scada-harness", version="1.0.0")
        register_tools(self._mcp, self._mcp_ctx)
        self._register_ui_tools()
        self._openai_tools = self._build_openai_tools()
        self._init_db()

    def _register_ui_tools(self) -> None:
        def _ui_navigate(args: dict[str, Any]) -> dict[str, Any]:
            action_type = str(args.get("action") or "view").strip().lower()
            label = str(args.get("label") or "").strip()
            view = str(args.get("view") or "").strip()
            table_name = str(args.get("table_name") or "").strip()
            idx = args.get("idx")
            if action_type == "device":
                if not table_name or idx is None:
                    raise ValueError("定位设备需要 table_name 与 idx")
                return {
                    "ok": True,
                    "ui_action": {
                        "action": "device",
                        "table_name": table_name,
                        "idx": int(idx),
                        "label": label or f"定位 {table_name}[{idx}]",
                    },
                }
            if action_type in {"weather", "monthly_archive"}:
                return {
                    "ok": True,
                    "ui_action": {
                        "action": action_type,
                        "label": label or ("打开气象推演" if action_type == "weather" else "打开月报归档"),
                    },
                }
            valid = {"home", "cockpit", "dispatch", "energyflow", "scene3d", "statistics", "analytics", "powerflow", "devices", "alarms", "comm", "logs"}
            if view not in valid:
                raise ValueError(f"无效视图 {view!r}，可选: {', '.join(sorted(valid))}")
            return {
                "ok": True,
                "ui_action": {
                    "action": "view",
                    "view": view,
                    "label": label or f"跳转 {view}",
                },
            }

        self._mcp.register_tool(
            ToolDef(
                name="ui_navigate",
                description="在 AI 回复底部生成一个可点击的前端联动按钮，帮值班员一键跳转监控页面、精准定位到某台设备的设备图，或打开气象推演/月报归档弹窗。",
                input_schema={
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["view", "device", "weather", "monthly_archive"], "default": "view"},
                        "view": {"type": "string", "description": "目标视图名（home/cockpit/dispatch/energyflow/scene3d/statistics/analytics/powerflow/devices/alarms/comm/logs）"},
                        "table_name": {"type": "string", "description": "设备表名（action='device' 时必填）"},
                        "idx": {"type": "integer", "description": "设备索引（action='device' 时必填）"},
                        "label": {"type": "string", "description": "按钮短文案（如 '定位 交流风电-1' 或 '查看告警中心'）"},
                    },
                    "required": ["action"],
                    "additionalProperties": False,
                },
                annotations={"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
                handler=_ui_navigate,
            )
        )

    def _build_openai_tools(self) -> list[dict[str, Any]]:
        tools_list = self._mcp.handle_payload({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]
        out = []
        for t in tools_list:
            out.append({
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["inputSchema"],
                },
            })
        return out

    # ------------------------------------------------------------------
    # SQLite 轻量独立存储（scada_ai_assistant.db，WAL 高并发免锁读）
    # ------------------------------------------------------------------
    def _open_db(self, *, readonly: bool = False) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=30000")
        if not readonly:
            conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_db(self) -> None:
        with self._db_lock, closing(self._open_db()) as conn:
            # WAL 模式仅在初始化时持久化设置一次，避免 50+ 并发连接重复抢写锁
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS ai_settings (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    base_url TEXT NOT NULL DEFAULT 'https://api.deepseek.com',
                    api_key TEXT NOT NULL DEFAULT '',
                    model TEXT NOT NULL DEFAULT 'deepseek-chat',
                    temperature REAL NOT NULL DEFAULT 0.2,
                    max_steps INTEGER NOT NULL DEFAULT 8,
                    allow_control INTEGER NOT NULL DEFAULT 0,
                    updated_ms INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS ai_sessions (
                    session_id TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL DEFAULT 'default',
                    title TEXT NOT NULL,
                    created_ms INTEGER NOT NULL,
                    updated_ms INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ai_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    client_id TEXT NOT NULL DEFAULT 'default',
                    req_id TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL,
                    prompt_text TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL DEFAULT '',
                    reasoning TEXT NOT NULL DEFAULT '',
                    trace_json TEXT NOT NULL DEFAULT '[]',
                    ui_actions_json TEXT NOT NULL DEFAULT '[]',
                    approvals_json TEXT NOT NULL DEFAULT '[]',
                    steers_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'done',
                    model TEXT NOT NULL DEFAULT '',
                    created_ms INTEGER NOT NULL
                );
                """
            )
            # 平滑迁移老库字段
            sess_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(ai_sessions)").fetchall()}
            if "client_id" not in sess_cols:
                conn.execute("ALTER TABLE ai_sessions ADD COLUMN client_id TEXT NOT NULL DEFAULT 'default'")

            msg_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(ai_messages)").fetchall()}
            migrations = [
                ("client_id", "TEXT NOT NULL DEFAULT 'default'"),
                ("req_id", "TEXT NOT NULL DEFAULT ''"),
                ("prompt_text", "TEXT NOT NULL DEFAULT ''"),
                ("steers_json", "TEXT NOT NULL DEFAULT '[]'"),
                ("status", "TEXT NOT NULL DEFAULT 'done'"),
                ("model", "TEXT NOT NULL DEFAULT ''"),
            ]
            for col_name, col_def in migrations:
                if col_name not in msg_cols:
                    conn.execute(f"ALTER TABLE ai_messages ADD COLUMN {col_name} {col_def}")

            conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_ai_sess_client ON ai_sessions(client_id, updated_ms DESC);
                CREATE INDEX IF NOT EXISTS idx_ai_msg_sess ON ai_messages(session_id, id);
                CREATE INDEX IF NOT EXISTS idx_ai_msg_client ON ai_messages(client_id, id DESC);
                CREATE INDEX IF NOT EXISTS idx_ai_msg_req ON ai_messages(client_id, req_id);
                """
            )
            conn.commit()

    def _load_db_settings_row(self) -> dict[str, Any] | None:
        with self._cfg_lock:
            if self._cfg_cache is not None:
                return dict(self._cfg_cache) if self._cfg_cache else None
        with closing(self._open_db(readonly=True)) as conn:
            row = conn.execute(
                "SELECT base_url, api_key, model, temperature, max_steps, allow_control, updated_ms FROM ai_settings WHERE id = 1"
            ).fetchone()
        cached = dict(row) if row is not None else {}
        with self._cfg_lock:
            self._cfg_cache = cached
        return dict(cached) if cached else None

    def _load_raw_config(self) -> dict[str, Any]:
        env_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        env_base = os.environ.get("DEEPSEEK_BASE_URL", "").strip()
        env_model = os.environ.get("DEEPSEEK_MODEL", "").strip()
        cfg = {
            "base_url": env_base or DEFAULT_BASE_URL,
            "api_key": env_key,
            "model": env_model or DEFAULT_MODEL,
            "temperature": 0.2,
            "max_steps": 8,
            "allow_control": False,
            "updated_ms": 0,
            "key_source": "env" if env_key else "none",
        }
        row = self._load_db_settings_row()
        if row is not None:
            db_key = str(row.get("api_key") or "").strip()
            cfg["base_url"] = str(row.get("base_url") or "").strip() or cfg["base_url"]
            cfg["model"] = str(row.get("model") or "").strip() or cfg["model"]
            cfg["temperature"] = float(row["temperature"] if row.get("temperature") is not None else 0.2)
            cfg["max_steps"] = max(1, min(12, int(row.get("max_steps") or 8)))
            cfg["allow_control"] = bool(row.get("allow_control"))
            cfg["updated_ms"] = int(row.get("updated_ms") or 0)
            if db_key:
                cfg["api_key"] = db_key
                cfg["key_source"] = "db"
        return cfg

    def get_public_config(self) -> dict[str, Any]:
        cfg = self._load_raw_config()
        has_key = bool(cfg["api_key"])
        effective_mode = "offline" if (cfg["model"] == "offline-harness" or not has_key) else "deepseek"
        return {
            "base_url": cfg["base_url"],
            "model": cfg["model"],
            "temperature": cfg["temperature"],
            "max_steps": cfg["max_steps"],
            "allow_control": cfg["allow_control"],
            "has_api_key": has_key,
            "api_key_masked": _mask_api_key(cfg["api_key"]),
            "key_source": cfg["key_source"],
            "effective_mode": effective_mode,
            "tools_count": len(self._openai_tools),
            "available_models": list(AVAILABLE_MODELS),
            "updated_ms": cfg["updated_ms"],
        }

    def update_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        cur = self._load_raw_config()
        base_url = str(payload.get("base_url") if "base_url" in payload else cur["base_url"]).strip().rstrip("/")
        if not base_url:
            base_url = DEFAULT_BASE_URL
        if not (base_url.startswith("http://") or base_url.startswith("https://")):
            raise ValueError("base_url 必须以 http:// 或 https:// 开头")

        model = str(payload.get("model") if "model" in payload else cur["model"]).strip() or DEFAULT_MODEL
        temp = float(payload.get("temperature") if payload.get("temperature") is not None else cur["temperature"])
        if not (0.0 <= temp <= 2.0):
            raise ValueError("temperature 须在 0.0 ~ 2.0 之间")
        max_steps = int(payload.get("max_steps") if payload.get("max_steps") is not None else cur["max_steps"])
        max_steps = max(1, min(12, max_steps))
        allow_control = bool(payload.get("allow_control")) if "allow_control" in payload else cur["allow_control"]

        # 仅当显式提交了新 api_key 或 clear_api_key=true 时更新密钥
        api_key = cur["api_key"] if cur["key_source"] == "db" else ""
        if payload.get("clear_api_key"):
            api_key = ""
        elif "api_key" in payload and payload["api_key"] is not None:
            new_k = str(payload["api_key"]).strip()
            if new_k and "****" not in new_k:
                api_key = new_k

        now_ms = _now_ms()
        with self._db_lock, closing(self._open_db()) as conn:
            conn.execute(
                """
                INSERT INTO ai_settings (id, base_url, api_key, model, temperature, max_steps, allow_control, updated_ms)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    base_url=excluded.base_url,
                    api_key=excluded.api_key,
                    model=excluded.model,
                    temperature=excluded.temperature,
                    max_steps=excluded.max_steps,
                    allow_control=excluded.allow_control,
                    updated_ms=excluded.updated_ms
                """,
                (base_url, api_key, model, temp, max_steps, 1 if allow_control else 0, now_ms),
            )
            conn.commit()
        with self._cfg_lock:
            self._cfg_cache = None
        return self.get_public_config()

    def test_connection(self, override: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = self._load_raw_config()
        if override:
            if override.get("base_url"):
                cfg["base_url"] = str(override["base_url"]).strip().rstrip("/")
            if override.get("model"):
                cfg["model"] = str(override["model"]).strip()
            raw_k = str(override.get("api_key") or "").strip()
            if raw_k and "****" not in raw_k:
                cfg["api_key"] = raw_k
        if cfg["model"] == "offline-harness":
            return {"ok": True, "mode": "offline", "latency_ms": 0, "message": "本地离线巡检 Harness 就绪（29 个实时 SCADA 工具可用）"}
        if not cfg["api_key"]:
            return {"ok": False, "mode": "offline", "message": "未配置 DeepSeek API Key，当前可使用本地离线巡检模式"}

        t0 = time.perf_counter()
        url = self._chat_endpoint(cfg["base_url"])
        body = {
            "model": cfg["model"],
            "messages": [{"role": "user", "content": "回复OK"}],
            "max_tokens": 8,
            "stream": False,
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {cfg['api_key']}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15.0) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            ms = round((time.perf_counter() - t0) * 1000, 1)
            reply = ""
            choices = data.get("choices") or []
            if choices:
                reply = str((choices[0].get("message") or {}).get("content") or "").strip()
            return {"ok": True, "mode": "deepseek", "model": cfg["model"], "latency_ms": ms, "reply": reply or "OK"}
        except urllib.error.HTTPError as exc:
            err_txt = exc.read().decode("utf-8", errors="replace")[:300]
            return {"ok": False, "status": exc.code, "message": f"HTTP {exc.code}: {err_txt}"}
        except Exception as exc:
            return {"ok": False, "message": f"连接失败: {exc}"}

    # ------------------------------------------------------------------
    # 会话管理（按 client_id 强隔离，支持 >=10 人并发互不干扰）
    # ------------------------------------------------------------------
    def list_sessions(self, limit: int = 30, *, client_id: str = "default") -> dict[str, Any]:
        cid = _normalize_client_id(client_id)
        with closing(self._open_db(readonly=True)) as conn:
            rows = conn.execute(
                """
                SELECT s.session_id, s.title, s.created_ms, s.updated_ms,
                       (SELECT COUNT(*) FROM ai_messages m WHERE m.session_id = s.session_id AND m.client_id = s.client_id) AS msg_count
                FROM ai_sessions s
                WHERE s.client_id = ?
                ORDER BY s.updated_ms DESC
                LIMIT ?
                """,
                (cid, max(1, min(100, int(limit)))),
            ).fetchall()
        return {
            "client_id": cid,
            "sessions": [
                {
                    "session_id": r["session_id"],
                    "title": r["title"],
                    "created_ms": int(r["created_ms"]),
                    "updated_ms": int(r["updated_ms"]),
                    "msg_count": int(r["msg_count"]),
                }
                for r in rows
            ],
        }

    def create_session(self, title: str = "新运维会话", *, client_id: str = "default") -> dict[str, Any]:
        cid = _normalize_client_id(client_id)
        sid = uuid.uuid4().hex[:16]
        now_ms = _now_ms()
        clean_title = (title or "新运维会话").strip()[:48] or "新运维会话"
        with self._db_lock, closing(self._open_db()) as conn:
            conn.execute(
                "INSERT INTO ai_sessions (session_id, client_id, title, created_ms, updated_ms) VALUES (?, ?, ?, ?, ?)",
                (sid, cid, clean_title, now_ms, now_ms),
            )
            conn.commit()
        return {
            "session_id": sid,
            "client_id": cid,
            "title": clean_title,
            "created_ms": now_ms,
            "updated_ms": now_ms,
            "msg_count": 0,
        }

    def delete_session(self, session_id: str, *, client_id: str = "default") -> dict[str, Any]:
        cid = _normalize_client_id(client_id)
        sid = str(session_id or "").strip()
        if not sid:
            raise ValueError("session_id 不能为空")
        with self._active_lock:
            for t in self._active_tasks.values():
                if t.client_id == cid and t.session_id == sid:
                    raise ValueError("该会话仍有指令正在执行中，请先中止后再删除")
        with self._db_lock, closing(self._open_db()) as conn:
            conn.execute("DELETE FROM ai_messages WHERE session_id = ? AND client_id = ?", (sid, cid))
            cur = conn.execute("DELETE FROM ai_sessions WHERE session_id = ? AND client_id = ?", (sid, cid))
            conn.commit()
        return {"deleted": cur.rowcount > 0, "session_id": sid}

    def get_session_messages(self, session_id: str, limit: int = 80, *, client_id: str = "default") -> dict[str, Any]:
        cid = _normalize_client_id(client_id)
        sid = str(session_id or "").strip()
        if not sid:
            raise ValueError("session_id 不能为空")
        with closing(self._open_db(readonly=True)) as conn:
            sess = conn.execute(
                "SELECT session_id, title, created_ms, updated_ms FROM ai_sessions WHERE session_id = ? AND client_id = ?",
                (sid, cid),
            ).fetchone()
            if sess is None:
                raise FileNotFoundError(f"会话不存在: {sid}")
            rows = conn.execute(
                """
                SELECT id, req_id, role, prompt_text, content, reasoning, trace_json,
                       ui_actions_json, approvals_json, steers_json, status, model, created_ms
                FROM ai_messages
                WHERE session_id = ? AND client_id = ?
                ORDER BY id ASC
                LIMIT ?
                """,
                (sid, cid, max(1, min(200, int(limit)))),
            ).fetchall()
        msgs = []
        for r in rows:
            msgs.append(self._row_to_message(r))
        return {
            "session": {
                "session_id": sess["session_id"],
                "title": sess["title"],
                "created_ms": int(sess["created_ms"]),
                "updated_ms": int(sess["updated_ms"]),
            },
            "messages": msgs,
        }

    @staticmethod
    def _parse_json_list(raw: Any) -> list[Any]:
        try:
            v = json.loads(raw or "[]")
            return v if isinstance(v, list) else []
        except Exception:
            return []

    def _row_to_message(self, r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(r["id"]),
            "req_id": str(r["req_id"] or f"msg_{int(r['id'])}"),
            "role": r["role"],
            "prompt": str(r["prompt_text"] or ""),
            "content": r["content"],
            "reasoning": r["reasoning"],
            "trace": self._parse_json_list(r["trace_json"]),
            "ui_actions": self._parse_json_list(r["ui_actions_json"]),
            "approvals": self._parse_json_list(r["approvals_json"]),
            "steers": self._parse_json_list(r["steers_json"]),
            "status": str(r["status"] or "done"),
            "model": str(r["model"] or ""),
            "created_ms": int(r["created_ms"]),
        }

    # ------------------------------------------------------------------
    # 指令级历史浏览 / 筛选 / 单删 / 批删 / 清空（按 client_id 强隔离）
    # ------------------------------------------------------------------
    def list_command_history(
        self,
        *,
        client_id: str = "default",
        keyword: str = "",
        status: str = "all",
        limit: int = 120,
    ) -> dict[str, Any]:
        cid = _normalize_client_id(client_id)
        kw = str(keyword or "").strip().lower()
        st_filter = str(status or "all").strip().lower()
        lim = max(1, min(300, int(limit)))

        with closing(self._open_db(readonly=True)) as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, req_id, role, prompt_text, content, reasoning,
                       trace_json, ui_actions_json, approvals_json, steers_json, status, model, created_ms
                FROM ai_messages
                WHERE client_id = ?
                ORDER BY id ASC
                """,
                (cid,),
            ).fetchall()

        # 按 session 配对老记录中无 prompt_text 的 assistant 消息
        last_user_by_sess: dict[str, str] = {}
        user_by_req: dict[str, str] = {}
        raw_items: list[dict[str, Any]] = []
        for r in rows:
            role = str(r["role"] or "")
            sid = str(r["session_id"] or "")
            rid = str(r["req_id"] or "")
            if role == "user":
                txt = str(r["content"] or "").strip()
                last_user_by_sess[sid] = txt
                if rid:
                    user_by_req[rid] = txt
                continue
            if role != "assistant":
                continue
            item_rid = rid or f"msg_{int(r['id'])}"
            prompt = str(r["prompt_text"] or "").strip() or user_by_req.get(rid, "") or last_user_by_sess.get(sid, "")
            steers = self._parse_json_list(r["steers_json"])
            item_status = str(r["status"] or "done").lower()
            content = str(r["content"] or "")
            item = {
                "id": int(r["id"]),
                "req_id": item_rid,
                "session_id": sid,
                "prompt": prompt or content.splitlines()[0][:60] or "历史指令",
                "steers": [str(s) for s in steers if str(s).strip()],
                "content": content,
                "reasoning": str(r["reasoning"] or ""),
                "trace": self._parse_json_list(r["trace_json"]),
                "ui_actions": self._parse_json_list(r["ui_actions_json"]),
                "approvals": self._parse_json_list(r["approvals_json"]),
                "status": item_status,
                "model": str(r["model"] or ""),
                "created_ms": int(r["created_ms"]),
            }
            raw_items.append(item)

        # 按最新优先排序并应用过滤
        raw_items.reverse()
        filtered: list[dict[str, Any]] = []
        for it in raw_items:
            if st_filter and st_filter != "all" and it["status"] != st_filter:
                continue
            if kw:
                hay = " ".join([it["prompt"], " ".join(it["steers"]), it["content"][:500]]).lower()
                if kw not in hay:
                    continue
            filtered.append(it)
            if len(filtered) >= lim:
                break

        with self._active_lock:
            own_active = [
                {
                    "req_id": t.req_id,
                    "session_id": t.session_id,
                    "prompt": t.prompt,
                    "steers": list(t.steers_applied),
                    "started_ms": t.started_ms,
                }
                for t in self._active_tasks.values()
                if t.client_id == cid
            ]
            global_active_count = len(self._active_tasks)
            active_clients = len({t.client_id for t in self._active_tasks.values()})

        return {
            "client_id": cid,
            "items": filtered,
            "total": len(filtered),
            "active_tasks": own_active,
            "concurrency": {
                "active_tasks": global_active_count,
                "active_clients": active_clients,
                "max_concurrent": MAX_CONCURRENT_GLOBAL_AI_TASKS,
            },
        }

    def delete_command_history(self, req_ids: list[str], *, client_id: str = "default") -> dict[str, Any]:
        cid = _normalize_client_id(client_id)
        cleaned = [str(r or "").strip() for r in (req_ids or []) if str(r or "").strip()]
        if not cleaned:
            raise ValueError("req_ids 不能为空")

        with self._active_lock:
            active_own = {t.req_id for t in self._active_tasks.values() if t.client_id == cid}

        blocked = [r for r in cleaned if r in active_own]
        deletable = [r for r in cleaned if r not in active_own]
        if not deletable and blocked:
            raise ValueError("正在执行中的指令不可删除，请先中止任务")

        deleted_reqs: list[str] = []
        deleted_rows = 0
        with self._db_lock, closing(self._open_db()) as conn:
            for rid in deletable:
                if rid.startswith("msg_") and rid[4:].isdigit():
                    mid = int(rid[4:])
                    row = conn.execute(
                        "SELECT id, session_id FROM ai_messages WHERE id = ? AND client_id = ?",
                        (mid, cid),
                    ).fetchone()
                    if row is None:
                        continue
                    # 同时清理紧邻的前一条无 req_id 的 user 提问
                    prev_u = conn.execute(
                        """
                        SELECT id FROM ai_messages
                        WHERE session_id = ? AND client_id = ? AND role = 'user' AND req_id = '' AND id < ?
                        ORDER BY id DESC LIMIT 1
                        """,
                        (row["session_id"], cid, mid),
                    ).fetchone()
                    cur = conn.execute("DELETE FROM ai_messages WHERE id = ? AND client_id = ?", (mid, cid))
                    deleted_rows += cur.rowcount
                    if prev_u is not None:
                        cur2 = conn.execute("DELETE FROM ai_messages WHERE id = ? AND client_id = ?", (prev_u["id"], cid))
                        deleted_rows += cur2.rowcount
                    deleted_reqs.append(rid)
                else:
                    cur = conn.execute(
                        "DELETE FROM ai_messages WHERE req_id = ? AND client_id = ?",
                        (rid, cid),
                    )
                    if cur.rowcount > 0:
                        deleted_rows += cur.rowcount
                        deleted_reqs.append(rid)
            conn.commit()
        return {
            "ok": True,
            "client_id": cid,
            "deleted_req_ids": deleted_reqs,
            "deleted_count": len(deleted_reqs),
            "deleted_rows": deleted_rows,
            "blocked_req_ids": blocked,
        }

    def clear_command_history(self, *, client_id: str = "default") -> dict[str, Any]:
        cid = _normalize_client_id(client_id)
        with self._active_lock:
            active_own = {t.req_id for t in self._active_tasks.values() if t.client_id == cid}
            active_sids = {t.session_id for t in self._active_tasks.values() if t.client_id == cid}

        with self._db_lock, closing(self._open_db()) as conn:
            if active_own:
                placeholders = ",".join("?" for _ in active_own)
                cur = conn.execute(
                    f"DELETE FROM ai_messages WHERE client_id = ? AND req_id NOT IN ({placeholders})",
                    (cid, *active_own),
                )
            else:
                cur = conn.execute("DELETE FROM ai_messages WHERE client_id = ?", (cid,))
            if active_sids:
                placeholders = ",".join("?" for _ in active_sids)
                conn.execute(
                    f"DELETE FROM ai_sessions WHERE client_id = ? AND session_id NOT IN ({placeholders})",
                    (cid, *active_sids),
                )
            else:
                conn.execute("DELETE FROM ai_sessions WHERE client_id = ?", (cid,))
            conn.commit()
        return {
            "ok": True,
            "client_id": cid,
            "deleted_rows": int(cur.rowcount),
            "preserved_active": len(active_own),
        }

    # ------------------------------------------------------------------
    # 运行中任务实时插队（Steer）、安全中止（Cancel）与并发态查询
    # ------------------------------------------------------------------
    def _find_active_task(self, client_id: str, target_req_id: str = "") -> ActiveTaskState | None:
        cid = _normalize_client_id(client_id)
        rid = str(target_req_id or "").strip()
        with self._active_lock:
            if rid:
                task = self._active_tasks.get(rid)
                if task is not None and task.client_id == cid:
                    return task
                return None
            # 未指定 req_id 时取该客户端最新启动的运行中任务
            candidates = [t for t in self._active_tasks.values() if t.client_id == cid]
            if not candidates:
                return None
            candidates.sort(key=lambda t: t.started_ms, reverse=True)
            return candidates[0]

    def steer_active_task(
        self,
        text: str,
        *,
        client_id: str = "default",
        target_req_id: str = "",
    ) -> dict[str, Any]:
        """向当前用户正在运行的 AI 任务实时注入补充/修正指令（绝不跨用户冲突）。"""
        cid = _normalize_client_id(client_id)
        clean = str(text or "").strip()
        if not clean:
            raise ValueError("补充指令内容不能为空")
        task = self._find_active_task(cid, target_req_id)
        if task is None:
            return {"ok": True, "injected": False, "client_id": cid, "reason": "当前无正在运行的任务"}
        task.push_steer(clean)
        return {
            "ok": True,
            "injected": True,
            "client_id": cid,
            "req_id": task.req_id,
            "session_id": task.session_id,
            "text": clean,
        }

    def cancel_active_task(
        self,
        *,
        client_id: str = "default",
        target_req_id: str = "",
    ) -> dict[str, Any]:
        """安全中止当前用户的运行中任务（绝不影响其他并发用户）。"""
        cid = _normalize_client_id(client_id)
        rid = str(target_req_id or "").strip()
        cancelled: list[str] = []
        with self._active_lock:
            for t in self._active_tasks.values():
                if t.client_id != cid:
                    continue
                if rid and t.req_id != rid:
                    continue
                t.cancel_event.set()
                cancelled.append(t.req_id)
        return {
            "ok": True,
            "client_id": cid,
            "cancelled": len(cancelled) > 0,
            "cancelled_req_ids": cancelled,
        }

    def get_runtime_status(self, *, client_id: str = "default") -> dict[str, Any]:
        cid = _normalize_client_id(client_id)
        with self._active_lock:
            own = [
                {"req_id": t.req_id, "session_id": t.session_id, "started_ms": t.started_ms, "steers": len(t.steers_applied)}
                for t in self._active_tasks.values()
                if t.client_id == cid
            ]
            total = len(self._active_tasks)
            clients = len({t.client_id for t in self._active_tasks.values()})
        return {
            "client_id": cid,
            "own_active": own,
            "global_active_tasks": total,
            "global_active_clients": clients,
            "max_concurrent": MAX_CONCURRENT_GLOBAL_AI_TASKS,
        }

    def _ensure_session(self, session_id: str | None, first_prompt: str, *, client_id: str = "default") -> str:
        cid = _normalize_client_id(client_id)
        sid = str(session_id or "").strip()
        now_ms = _now_ms()
        auto_title = first_prompt.strip().replace("\n", " ")[:28] or "新运维会话"
        with self._db_lock, closing(self._open_db()) as conn:
            if sid:
                row = conn.execute(
                    "SELECT client_id, title FROM ai_sessions WHERE session_id = ?",
                    (sid,),
                ).fetchone()
                if row is not None:
                    if str(row["client_id"] or "default") == cid:
                        if row["title"] == "新运维会话" and auto_title:
                            conn.execute(
                                "UPDATE ai_sessions SET title = ?, updated_ms = ? WHERE session_id = ? AND client_id = ?",
                                (auto_title, now_ms, sid, cid),
                            )
                        else:
                            conn.execute(
                                "UPDATE ai_sessions SET updated_ms = ? WHERE session_id = ? AND client_id = ?",
                                (now_ms, sid, cid),
                            )
                        conn.commit()
                        return sid
                    # 会话 ID 归属其他用户，自动分配新会话避免越权串台
                    sid = uuid.uuid4().hex[:16]
            sid = sid or uuid.uuid4().hex[:16]
            conn.execute(
                "INSERT INTO ai_sessions (session_id, client_id, title, created_ms, updated_ms) VALUES (?, ?, ?, ?, ?)",
                (sid, cid, auto_title, now_ms, now_ms),
            )
            conn.commit()
            return sid

    def _save_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        client_id: str = "default",
        req_id: str = "",
        prompt_text: str = "",
        reasoning: str = "",
        trace: list[dict[str, Any]] | None = None,
        ui_actions: list[dict[str, Any]] | None = None,
        approvals: list[dict[str, Any]] | None = None,
        steers: list[str] | None = None,
        status: str = "done",
        model: str = "",
    ) -> int:
        cid = _normalize_client_id(client_id)
        now_ms = _now_ms()
        with self._db_lock, closing(self._open_db()) as conn:
            cur = conn.execute(
                """
                INSERT INTO ai_messages (
                    session_id, client_id, req_id, role, prompt_text, content, reasoning,
                    trace_json, ui_actions_json, approvals_json, steers_json, status, model, created_ms
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    cid,
                    str(req_id or ""),
                    role,
                    str(prompt_text or ""),
                    content,
                    reasoning,
                    json.dumps(browser_safe(trace or []), ensure_ascii=False),
                    json.dumps(browser_safe(ui_actions or []), ensure_ascii=False),
                    json.dumps(browser_safe(approvals or []), ensure_ascii=False),
                    json.dumps(browser_safe(steers or []), ensure_ascii=False),
                    str(status or "done"),
                    str(model or ""),
                    now_ms,
                ),
            )
            conn.execute(
                "UPDATE ai_sessions SET updated_ms = ? WHERE session_id = ? AND client_id = ?",
                (now_ms, session_id, cid),
            )
            conn.commit()
            return int(cur.lastrowid or 0)

    def _recent_llm_history(self, session_id: str, limit: int = 12, *, client_id: str = "default") -> list[dict[str, Any]]:
        cid = _normalize_client_id(client_id)
        with closing(self._open_db(readonly=True)) as conn:
            rows = conn.execute(
                """
                SELECT role, content FROM ai_messages
                WHERE session_id = ? AND client_id = ? AND role IN ('user', 'assistant')
                ORDER BY id DESC LIMIT ?
                """,
                (session_id, cid, limit),
            ).fetchall()
        out = []
        for r in reversed(rows):
            if r["content"]:
                out.append({"role": r["role"], "content": r["content"]})
        return out

    # ------------------------------------------------------------------
    # 工具执行与 Human-in-the-Loop 审批门禁
    # ------------------------------------------------------------------
    def _invoke_mcp_tool(self, tool_name: str, arguments: dict[str, Any], *, allow_control: bool = False) -> tuple[bool, Any]:
        prev_allow = self._mcp_ctx.allow_control
        self._mcp_ctx.allow_control = bool(allow_control)
        try:
            resp = self._mcp.handle_payload({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            })
        finally:
            self._mcp_ctx.allow_control = prev_allow
        if not isinstance(resp, dict) or "error" in resp:
            err = (resp or {}).get("error", {}).get("message", "工具调用协议错误")
            return True, {"ok": False, "error": err}
        res = resp.get("result") or {}
        is_err = bool(res.get("isError"))
        payload = res.get("structuredContent")
        if payload is None:
            txt = ((res.get("content") or [{}])[0]).get("text") or "{}"
            try:
                payload = json.loads(txt)
            except Exception:
                payload = {"text": txt}
        return is_err, payload

    def _create_approval(
        self,
        session_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        risk_level: str,
        cfg: dict[str, Any],
        *,
        client_id: str = "default",
    ) -> PendingApproval:
        # 对高危工具先执行安全预检（confirm=false）以向值班员展示当前值与拟变更范围
        preview: dict[str, Any] = {}
        if tool_name in HIGH_RISK_TOOLS:
            dry_args = dict(arguments, confirm=False)
            _, prev_data = self._invoke_mcp_tool(tool_name, dry_args, allow_control=cfg["allow_control"])
            if isinstance(prev_data, dict):
                preview = prev_data
        else:
            preview = {"arguments": arguments}

        summary = self._format_approval_summary(tool_name, arguments)
        now_ms = _now_ms()
        appr = PendingApproval(
            approval_id=uuid.uuid4().hex[:14],
            session_id=session_id,
            client_id=_normalize_client_id(client_id),
            tool_name=tool_name,
            arguments=dict(arguments),
            risk_level=risk_level,
            summary=summary,
            preview=browser_safe(preview),
            created_ms=now_ms,
            expires_ms=now_ms + 300_000,  # 5 分钟有效
        )
        with self._approval_lock:
            # 清理已过期旧审批，并限制内存容量防 50+ 并发长期运行慢涨
            for k in [ak for ak, av in self._approvals.items() if av.expires_ms < now_ms - 600_000]:
                self._approvals.pop(k, None)
            if len(self._approvals) >= 2000:
                oldest = sorted(self._approvals.items(), key=lambda kv: kv[1].created_ms)[:500]
                for ak, _ in oldest:
                    self._approvals.pop(ak, None)
            self._approvals[appr.approval_id] = appr
        return appr

    @staticmethod
    def _format_approval_summary(tool_name: str, args: dict[str, Any]) -> str:
        if tool_name == "scada_ack_alarms":
            if args.get("ack_all"):
                return f"批量确认全部活动告警（备注：{args.get('note') or '无'}）"
            keys = args.get("keys") or []
            return f"确认 {len(keys)} 条活动告警（备注：{args.get('note') or '无'}）"
        if tool_name == "scada_manage_maintenance":
            act = args.get("action")
            target = args.get("dev_id") or f"{args.get('table_name')}:{args.get('idx')}"
            return f"{'设置' if act == 'set' else '撤销'}设备检修挂牌 {target}"
        if tool_name == "scada_weather_control":
            if args.get("action") == "restore_measured":
                return "清空手工推演值，恢复南极气象纯实测模式"
            return f"更新南极气象工况（mode={args.get('mode')}, preset={args.get('preset') or 'custom'}）"
        if tool_name == "scada_generate_monthly_archive":
            return f"生成 {args.get('month') or '最新月份'} A4 运行月报归档（HTML + CSV）"
        if tool_name == "scada_update_device_limits":
            return f"修改量测上下限 {args.get('table_name')}[{args.get('idx')}].{args.get('metric')} -> [{args.get('min_value')}, {args.get('max_value')}]"
        if tool_name == "scada_dispatch_device_control":
            return f"下发物理控调指令 {args.get('table_name')}[{args.get('idx')}].{args.get('control')} = {args.get('value')}"
        if tool_name == "scdfe_d_collector_control":
            return f"执行 scdfe_d 采集器操作：{args.get('action')}"
        return f"执行写操作 {tool_name}"

    def resolve_approval(
        self,
        approval_id: str,
        decision: str,
        *,
        operator: str = "值班员",
        control_unlocked: bool = False,
        client_id: str = "default",
    ) -> dict[str, Any]:
        """执行或拒绝前端弹窗中的待审批动作。"""
        cid = _normalize_client_id(client_id)
        aid = str(approval_id or "").strip()
        dec = str(decision or "").strip().lower()
        if dec not in {"approve", "reject"}:
            raise ValueError("decision 必须为 approve 或 reject")
        with self._approval_lock:
            appr = self._approvals.get(aid)
            if appr is None:
                raise FileNotFoundError("审批单不存在或服务已重启，请重新发起请求")
            if appr.client_id != "default" and cid != "default" and appr.client_id != cid:
                raise PermissionError("无权操作其他终端发起的审批单")
            if appr.status != "pending":
                return {"ok": True, "approval": appr.to_dict(), "message": f"该审批已处理（{appr.status}）"}
            if _now_ms() > appr.expires_ms:
                appr.status = "expired"
                raise ValueError("审批已超过 5 分钟有效期，请重新发起")

            if dec == "reject":
                appr.status = "rejected"
                appr.result = {"rejected_by": operator}
                self._save_message(
                    appr.session_id,
                    "assistant",
                    f"已拒绝执行：**{appr.summary}**（操作人：{operator}）。",
                    client_id=appr.client_id,
                    req_id=f"appr_{appr.approval_id}",
                    prompt_text=f"审批：{appr.summary}",
                    approvals=[appr.to_dict()],
                    status="done",
                )
                return {"ok": True, "approval": appr.to_dict()}

            # 校验高危权限
            cfg = self._load_raw_config()
            if appr.risk_level == "high":
                if not (cfg["allow_control"] or control_unlocked):
                    raise PermissionError("当前处于只读监盘锁闭态，请先在左下角解锁「值班控调」或在 AI 设置中开启「允许控调」后再批准执行。")

            exec_args = dict(appr.arguments)
            if appr.tool_name in HIGH_RISK_TOOLS:
                exec_args["confirm"] = True
            if appr.tool_name in {"scada_ack_alarms", "scada_manage_maintenance", "scada_weather_control"} and not exec_args.get("operator"):
                exec_args["operator"] = operator or "值班员(AI审批)"

            is_err, res = self._invoke_mcp_tool(appr.tool_name, exec_args, allow_control=True)
            if is_err:
                raise ValueError(str(res.get("error") if isinstance(res, dict) else res))

            appr.status = "approved"
            appr.result = browser_safe(res) if isinstance(res, dict) else {"result": browser_safe(res)}
            self._save_message(
                appr.session_id,
                "assistant",
                f"已批准并执行完成：**{appr.summary}**（操作人：{operator}）。",
                client_id=appr.client_id,
                req_id=f"appr_{appr.approval_id}",
                prompt_text=f"审批：{appr.summary}",
                trace=[{"tool": appr.tool_name, "args": exec_args, "ok": True, "approved": True, "ms": 0}],
                approvals=[appr.to_dict()],
                status="done",
            )
            return {"ok": True, "approval": appr.to_dict(), "result": appr.result}

    # ------------------------------------------------------------------
    # DeepSeek 流式请求封装（OpenAI Chat Completions 兼容协议）
    # ------------------------------------------------------------------
    @staticmethod
    def _chat_endpoint(base_url: str) -> str:
        clean = base_url.strip().rstrip("/")
        if clean.endswith("/chat/completions"):
            return clean
        if clean.endswith("/v1"):
            return f"{clean}/chat/completions"
        return f"{clean}/chat/completions"

    def _stream_deepseek(self, cfg: dict[str, Any], body: dict[str, Any]) -> Iterator[dict[str, Any]]:
        if self._llm_requester is not None:
            yield from self._llm_requester(cfg, body)
            return

        url = self._chat_endpoint(cfg["base_url"])
        req = urllib.request.Request(
            url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "Authorization": f"Bearer {cfg['api_key']}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90.0) as resp:
                while True:
                    raw_line = resp.readline()
                    if not raw_line:
                        break
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    payload_str = line[5:].strip()
                    if payload_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(payload_str)
                    except json.JSONDecodeError:
                        continue
                    yield chunk
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:400]
            raise RuntimeError(f"DeepSeek 接口错误 (HTTP {exc.code}): {err_body}") from exc
        except Exception as exc:
            raise RuntimeError(f"连接 DeepSeek 失败: {exc}") from exc

    # ------------------------------------------------------------------
    # 主对话流（SSE 事件生成器）：DeepSeek Harness + 离线兜底 Harness
    # ------------------------------------------------------------------
    def stream_chat(
        self,
        *,
        message: str,
        session_id: str | None = None,
        ui_context: dict[str, Any] | None = None,
        model_override: str | None = None,
        client_id: str = "default",
        req_id: str | None = None,
    ) -> Iterator[tuple[str, dict[str, Any]]]:
        """执行一次完整的 Agent Harness 交互回路，按 (event_name, payload) 产出流式事件。"""
        user_msg = str(message or "").strip()
        if not user_msg:
            yield ("error", {"message": "请输入要咨询或执行的运维指令"})
            return

        cid = _normalize_client_id(client_id)
        rid = _normalize_req_id(req_id)

        cfg = self._load_raw_config()
        if model_override and str(model_override).strip():
            cfg["model"] = str(model_override).strip()

        sid = self._ensure_session(session_id, user_msg, client_id=cid)

        with self._active_lock:
            if len(self._active_tasks) >= MAX_CONCURRENT_GLOBAL_AI_TASKS:
                yield ("error", {"message": f"当前并发 AI 任务数已达上限（{MAX_CONCURRENT_GLOBAL_AI_TASKS}），请稍候重试"})
                return
            if rid in self._active_tasks:
                rid = f"{rid}_{uuid.uuid4().hex[:6]}"
            task = ActiveTaskState(
                req_id=rid,
                client_id=cid,
                session_id=sid,
                prompt=user_msg,
                started_ms=_now_ms(),
            )
            self._active_tasks[rid] = task

        try:
            yield ("session", {"session_id": sid, "req_id": rid, "client_id": cid, "model": cfg["model"]})

            # 先读取历史上下文再落盘当前用户消息，避免重复拼接
            history = self._recent_llm_history(sid, limit=10, client_id=cid)
            self._save_message(
                sid,
                "user",
                user_msg,
                client_id=cid,
                req_id=rid,
                prompt_text=user_msg,
                status="done",
                model=cfg["model"],
            )

            use_offline = (cfg["model"] == "offline-harness") or (not cfg["api_key"])
            if use_offline:
                yield from self._run_offline_harness(task, user_msg, ui_context or {})
                return

            yield from self._run_deepseek_harness(task, cfg, history, user_msg, ui_context or {})
        finally:
            with self._active_lock:
                self._active_tasks.pop(rid, None)

    def _build_context_note(self, ui_context: dict[str, Any]) -> str:
        view = str(ui_context.get("view") or "home")
        dev = ui_context.get("selectedDevice")
        unlocked = bool(ui_context.get("controlUnlocked"))
        lang = str(ui_context.get("lang") or "zh-CN")
        parts = [
            f"当前时间(UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}",
            f"当前页面视图: {view}",
            f"界面语言: {lang}",
            f"值班控调锁: {'已解锁' if unlocked else '只读锁定'}",
        ]
        if isinstance(dev, dict) and dev.get("table_name") is not None:
            parts.append(f"当前选中设备: {dev.get('name') or ''} ({dev.get('table_name')}[{dev.get('idx')}])")
        return "\n".join(parts)

    def _run_deepseek_harness(
        self,
        task: ActiveTaskState,
        cfg: dict[str, Any],
        history: list[dict[str, Any]],
        user_msg: str,
        ui_context: dict[str, Any],
    ) -> Iterator[tuple[str, dict[str, Any]]]:
        session_id = task.session_id
        cid = task.client_id
        rid = task.req_id
        is_reasoner = "reasoner" in cfg["model"].lower()
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT + "\n\n【当前界面实时上下文】\n" + self._build_context_note(ui_context)},
            *history,
            {"role": "user", "content": user_msg},
        ]

        trace: list[dict[str, Any]] = []
        ui_actions: list[dict[str, Any]] = []
        approvals: list[dict[str, Any]] = []
        full_content_parts: list[str] = []
        full_reasoning_parts: list[str] = []
        cancelled = False

        max_steps = max(1, min(12, int(cfg.get("max_steps") or 8)))
        for step in range(1, max_steps + 1):
            if task.is_cancelled():
                cancelled = True
                break

            # 在每一轮推理前消费值班员实时插入的补充/修正指令
            pending_steers = task.pop_steers()
            if pending_steers:
                for st_txt in pending_steers:
                    messages.append({"role": "user", "content": f"【值班员实时插入补充/修正指令】\n{st_txt}"})
                    yield ("steer_applied", {"req_id": rid, "text": st_txt, "steers": list(task.steers_applied)})

            yield ("status", {"step": step, "stage": "thinking", "model": cfg["model"], "req_id": rid})
            req_body: dict[str, Any] = {
                "model": cfg["model"],
                "messages": messages,
                "tools": self._openai_tools,
                "tool_choice": "auto",
                "stream": True,
            }
            if not is_reasoner:
                req_body["temperature"] = cfg.get("temperature", 0.2)

            step_content = []
            step_reasoning = []
            tool_calls_map: dict[int, dict[str, Any]] = {}

            try:
                for chunk in self._stream_deepseek(cfg, req_body):
                    if task.is_cancelled():
                        cancelled = True
                        break
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    rc = delta.get("reasoning_content")
                    if rc:
                        step_reasoning.append(rc)
                        full_reasoning_parts.append(rc)
                        yield ("reasoning_delta", {"text": rc})
                    cc = delta.get("content")
                    if cc:
                        step_content.append(cc)
                        full_content_parts.append(cc)
                        yield ("content_delta", {"text": cc})
                    tcs = delta.get("tool_calls") or []
                    for tc in tcs:
                        idx = int(tc.get("index", 0))
                        slot = tool_calls_map.setdefault(idx, {
                            "id": tc.get("id") or f"call_{step}_{idx}",
                            "type": "function",
                            "function": {"name": "", "arguments": ""},
                        })
                        if tc.get("id"):
                            slot["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            slot["function"]["name"] += fn["name"]
                        if fn.get("arguments"):
                            slot["function"]["arguments"] += fn["arguments"]
            except Exception as exc:
                LOG.warning("DeepSeek stream failed at step %d (req=%s): %s", step, rid, exc)
                err_msg = str(exc)
                try:
                    svc = getattr(self, "service", None)
                    if svc is not None and hasattr(svc, "_log_runtime_issue"):
                        svc._log_runtime_issue(
                            "ai_deepseek_stream",
                            "ERROR",
                            f"DeepSeek 流式推理失败 step={step} req={rid}：{err_msg}",
                            cooldown_sec=15.0,
                        )
                except Exception:
                    pass
                self._save_message(
                    session_id,
                    "assistant",
                    "".join(full_content_parts).strip() or f"执行出错：{err_msg}",
                    client_id=cid,
                    req_id=rid,
                    prompt_text=user_msg,
                    reasoning="".join(full_reasoning_parts).strip(),
                    trace=trace,
                    ui_actions=ui_actions,
                    approvals=approvals,
                    steers=list(task.steers_applied),
                    status="error",
                    model=cfg["model"],
                )
                yield ("error", {"message": err_msg, "req_id": rid})
                return

            if cancelled or task.is_cancelled():
                cancelled = True
                break

            ordered_calls = [tool_calls_map[k] for k in sorted(tool_calls_map.keys())]
            assistant_msg: dict[str, Any] = {
                "role": "assistant",
                "content": "".join(step_content) or None,
            }
            if step_reasoning and is_reasoner:
                assistant_msg["reasoning_content"] = "".join(step_reasoning)
            if ordered_calls:
                assistant_msg["tool_calls"] = ordered_calls
            messages.append(assistant_msg)

            if not ordered_calls:
                # 若本轮模型刚结束但用户恰好在流式尾声插入了新指令，继续再跑一轮回应补充指令
                late_steers = task.pop_steers()
                if late_steers and step < max_steps:
                    for st_txt in late_steers:
                        messages.append({"role": "user", "content": f"【值班员实时插入补充/修正指令】\n{st_txt}"})
                        yield ("steer_applied", {"req_id": rid, "text": st_txt, "steers": list(task.steers_applied)})
                    continue
                break

            # 依次执行 Harness 工具调用
            for call in ordered_calls:
                if task.is_cancelled():
                    cancelled = True
                    break
                fn_name = str((call.get("function") or {}).get("name") or "").strip()
                raw_args = str((call.get("function") or {}).get("arguments") or "{}")
                try:
                    parsed_args = json.loads(raw_args) if raw_args.strip() else {}
                    if not isinstance(parsed_args, dict):
                        parsed_args = {}
                except json.JSONDecodeError:
                    parsed_args = {}

                yield ("tool_start", {"id": call["id"], "tool": fn_name, "args": parsed_args, "req_id": rid})
                t0 = time.perf_counter()

                needs_approval, risk_level = _is_write_call(fn_name, parsed_args)
                if needs_approval:
                    appr = self._create_approval(session_id, fn_name, parsed_args, risk_level, cfg, client_id=cid)
                    appr_dict = appr.to_dict()
                    approvals.append(appr_dict)
                    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
                    trace_item = {
                        "tool": fn_name,
                        "args": parsed_args,
                        "ok": True,
                        "pending_approval": True,
                        "risk_level": risk_level,
                        "ms": elapsed_ms,
                    }
                    trace.append(trace_item)
                    yield ("approval_required", appr_dict)
                    yield ("tool_result", trace_item)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": json.dumps(
                            {
                                "status": "pending_human_approval",
                                "approval_id": appr.approval_id,
                                "risk_level": risk_level,
                                "summary": appr.summary,
                                "preview": appr.preview,
                                "note": "该操作已推送审批卡片至值班员界面，尚未落盘执行。请向值班员简明说明拟执行动作并等待其点击批准。",
                            },
                            ensure_ascii=False,
                        ),
                    })
                    continue

                is_err, result_obj = self._invoke_mcp_tool(fn_name, parsed_args, allow_control=False)
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)

                if fn_name == "ui_navigate" and not is_err and isinstance(result_obj, dict) and result_obj.get("ui_action"):
                    act = result_obj["ui_action"]
                    ui_actions.append(act)
                    yield ("ui_actions", {"actions": [act]})

                trace_item = {
                    "tool": fn_name,
                    "args": parsed_args,
                    "ok": not is_err,
                    "ms": elapsed_ms,
                    "preview": _truncate_tool_result(result_obj, 420),
                }
                trace.append(trace_item)
                yield ("tool_result", trace_item)
                messages.append({
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": _truncate_tool_result(result_obj, 10000),
                })

            if cancelled:
                break

        final_reasoning = "".join(full_reasoning_parts).strip()
        if cancelled:
            partial = "".join(full_content_parts).strip()
            final_content = (partial + "\n\n> [已由值班员中止当前任务]") if partial else "已中止当前任务。"
            msg_id = self._save_message(
                session_id,
                "assistant",
                final_content,
                client_id=cid,
                req_id=rid,
                prompt_text=user_msg,
                reasoning=final_reasoning,
                trace=trace,
                ui_actions=ui_actions,
                approvals=approvals,
                steers=list(task.steers_applied),
                status="cancelled",
                model=cfg["model"],
            )
            yield ("cancelled", {
                "session_id": session_id,
                "req_id": rid,
                "message_id": msg_id,
                "status": "cancelled",
                "steers": list(task.steers_applied),
                "tools_used": len(trace),
            })
            return

        final_content = "".join(full_content_parts).strip()
        if not final_content:
            final_content = "已完成工具研判与预检，请查看上方工具轨迹或审批卡片。"
            yield ("content_delta", {"text": final_content})

        msg_id = self._save_message(
            session_id,
            "assistant",
            final_content,
            client_id=cid,
            req_id=rid,
            prompt_text=user_msg,
            reasoning=final_reasoning,
            trace=trace,
            ui_actions=ui_actions,
            approvals=approvals,
            steers=list(task.steers_applied),
            status="done",
            model=cfg["model"],
        )
        yield ("done", {
            "session_id": session_id,
            "req_id": rid,
            "message_id": msg_id,
            "mode": "deepseek",
            "model": cfg["model"],
            "status": "done",
            "steers": list(task.steers_applied),
            "tools_used": len(trace),
            "ui_actions": ui_actions,
            "approvals": approvals,
        })

    # ------------------------------------------------------------------
    # 本地离线确定性巡检 Harness（未配置 DeepSeek API Key 时依然实用！）
    # ------------------------------------------------------------------
    def _eval_offline_route(
        self,
        task: ActiveTaskState,
        query_text: str,
        ui_context: dict[str, Any],
        trace: list[dict[str, Any]],
        ui_actions: list[dict[str, Any]],
        lines_out: list[str],
    ) -> Iterator[tuple[str, dict[str, Any]]]:
        q = query_text.lower()

        def exec_step(name: str, args: dict[str, Any] | None = None):
            a = args or {}
            t0 = time.perf_counter()
            is_err, res = self._invoke_mcp_tool(name, a, allow_control=False)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            item = {"tool": name, "args": a, "ok": not is_err, "ms": ms, "preview": _truncate_tool_result(res, 320)}
            trace.append(item)
            return is_err, res, item

        def next_id() -> str:
            return f"off_{len(trace) + 1}"

        # 路由 1：当前页 / 选中设备精查
        sel_dev = ui_context.get("selectedDevice")
        if ("当前" in q or "这台" in q or "选中设备" in q) and isinstance(sel_dev, dict) and sel_dev.get("table_name") is not None and sel_dev.get("idx") is not None:
            tname, didx = str(sel_dev["table_name"]), int(sel_dev["idx"])
            yield ("tool_start", {"id": next_id(), "tool": "scada_get_device_detail", "args": {"table_name": tname, "idx": didx}, "req_id": task.req_id})
            err, detail, tr = exec_step("scada_get_device_detail", {"table_name": tname, "idx": didx})
            yield ("tool_result", tr)
            if not err and isinstance(detail, dict):
                dev = detail.get("device") or {}
                lines_out.append(f"### 设备诊断：{dev.get('name')}（`{tname}[{didx}]`）")
                lines_out.append("")
                lines_out.append("| 测点 | 当前值 | 质量 | 下限 ~ 上限 | RTU/点号 |")
                lines_out.append("| --- | ---: | --- | --- | --- |")
                for m in (dev.get("metrics") or [])[:12]:
                    lim = f"{m.get('min_value') if m.get('min_value') is not None else '—'} ~ {m.get('max_value') if m.get('max_value') is not None else '—'}"
                    rtu = f"R{m.get('rtu_id')}/P{m.get('point_no')}" if m.get("rtu_id") is not None else "—"
                    lines_out.append(f"| {m.get('label') or m.get('metric')} | `{m.get('display_value') or m.get('value')}` {m.get('unit') or ''} | {m.get('quality_label') or m.get('quality')} | {lim} | {rtu} |")
                ui_actions.append({"action": "device", "table_name": tname, "idx": didx, "label": f"定位 {dev.get('name') or tname}"})
            return

        # 路由 2：全站值班综合巡检（优先于单域关键词）
        if "全站" in q and ("巡检" in q or "总览" in q or "值班" in q):
            yield ("tool_start", {"id": next_id(), "tool": "scada_get_overview", "args": {}, "req_id": task.req_id})
            _, ov, tr1 = exec_step("scada_get_overview", {})
            yield ("tool_result", tr1)
            if task.is_cancelled():
                return
            yield ("tool_start", {"id": next_id(), "tool": "scada_get_alarms", "args": {"limit": 10}, "req_id": task.req_id})
            _, al, tr2 = exec_step("scada_get_alarms", {"limit": 10})
            yield ("tool_result", tr2)
            if task.is_cancelled():
                return
            yield ("tool_start", {"id": next_id(), "tool": "scada_weather_control", "args": {"action": "get"}, "req_id": task.req_id})
            _, wx, tr3 = exec_step("scada_weather_control", {"action": "get"})
            yield ("tool_result", tr3)
            rt = (ov or {}).get("realtime") or {}
            cov = ((wx or {}).get("measured") or {}).get("sensor_coverage") or {}
            lines_out.append("### 南极秦岭站实时值班巡检摘要")
            lines_out.append("")
            lines_out.append("| 核心指标 | 实时值 | 说明 |")
            lines_out.append("| --- | ---: | --- |")
            lines_out.append(f"| 全站总发电 / 总负荷 | `{rt.get('total_gen_kw', '—')}` / `{rt.get('total_load_kw', '—')}` kW | 绿电占比 `{rt.get('renewable_ratio_pct', '—')}%` |")
            lines_out.append(f"| 风电 / 光伏 / 柴发 | `{rt.get('wind_kw', '—')}` / `{rt.get('pv_kw', '—')}` / `{rt.get('diesel_kw', '—')}` kW | 实时出力 |")
            lines_out.append(f"| 电化学储能 / SOC | `{rt.get('storage_kw', '—')}` kW / `{rt.get('storage_soc_pct', '—')}%` | 充放电平衡 |")
            lines_out.append(f"| 活动告警总数 | `{(al or {}).get('total', 0)}` 条 | 未确认 `{((al or {}).get('summary') or {}).get('unacked', 0)}` 条 |")
            lines_out.append(f"| 气象传感器实测覆盖 | `{cov.get('online_fields', 0)} / {cov.get('total_fields', 6)}` | 模式 `{((wx or {}).get('profile') or {}).get('mode', 'measured')}` |")
            ui_actions.append({"action": "view", "view": "dispatch", "label": "打开运行态势"})
            ui_actions.append({"action": "view", "view": "alarms", "label": "查看告警中心"})
            ui_actions.append({"action": "weather", "label": "气象工况配置"})
            return

        # 路由 3：风机劣化诊断
        if "风机" in q or "劣化" in q or "pr" in q or "风电" in q:
            yield ("tool_start", {"id": next_id(), "tool": "scada_get_analytics", "args": {"hours": 24}, "req_id": task.req_id})
            _, an, tr = exec_step("scada_get_analytics", {"hours": 24})
            yield ("tool_result", tr)
            wd = (an or {}).get("wind_degradation") or {}
            summ = wd.get("summary") or {}
            units = wd.get("units") or []
            lines_out.append("### 风电场功率曲线劣化诊断（近 24h）")
            lines_out.append(f"- 综合评价：**{summ.get('health_label') or '—'}**｜全风场均值 PR：`{summ.get('avg_pr_pct') if summ.get('avg_pr_pct') is not None else '—'}%`｜正常 `{summ.get('normal', 0)}` / 关注 `{summ.get('watch', 0)}` / 预警 `{summ.get('alert', 0)}`")
            lines_out.append("")
            lines_out.append("| 风机 | 额定(kW) | 实测均值(kW) | 理论参考(kW) | PR(%) | 状态 |")
            lines_out.append("| --- | ---: | ---: | ---: | ---: | --- |")
            lvl_map = {"normal": "正常", "watch": "关注", "alert": "劣化预警", "insufficient": "样本不足"}
            for u in units[:11]:
                pr_v = u.get("performance_ratio_pct") if u.get("performance_ratio_pct") is not None else u.get("pr_pct")
                st_lbl = u.get("status_label") or lvl_map.get(str(u.get("level") or ""), u.get("level") or "—")
                lines_out.append(
                    f"| {u.get('name')} | {u.get('rated_kw') or '—'} | {u.get('actual_avg_kw') if u.get('actual_avg_kw') is not None else '—'} | "
                    f"{u.get('expected_avg_kw') if u.get('expected_avg_kw') is not None else '—'} | {pr_v if pr_v is not None else '—'} | {st_lbl} |"
                )
            ui_actions.append({"action": "view", "view": "analytics", "label": "打开专项分析"})
            if units:
                u0 = units[0]
                if u0.get("table_name") and u0.get("idx") is not None:
                    ui_actions.append({"action": "device", "table_name": u0["table_name"], "idx": int(u0["idx"]), "label": f"定位 {u0.get('name')}"})
            return

        # 路由 4：告警排查
        if "告警" in q or "报警" in q or "故障" in q or "排障" in q or "异常" in q:
            yield ("tool_start", {"id": next_id(), "tool": "scada_get_alarms", "args": {"limit": 20}, "req_id": task.req_id})
            _, al, tr1 = exec_step("scada_get_alarms", {"limit": 20})
            yield ("tool_result", tr1)
            if task.is_cancelled():
                return
            yield ("tool_start", {"id": next_id(), "tool": "scada_get_comm_status", "args": {"include_topology": False}, "req_id": task.req_id})
            _, cm, tr2 = exec_step("scada_get_comm_status", {"include_topology": False})
            yield ("tool_result", tr2)
            summ = (al or {}).get("summary") or {}
            items = (al or {}).get("items") or []
            lines_out.append("### 活动告警与链路速查")
            lines_out.append(f"- 当前活动告警：**{(al or {}).get('total', 0)} 条**（未确认 `{summ.get('unacked', 0)}`｜越限 `{summ.get('limit', 0)}`｜通信/质量 `{summ.get('quality', 0)}`｜挂牌设备 `{(al or {}).get('maintenance_count', 0)}`）")
            if items:
                lines_out.append("")
                lines_out.append("| 设备 | 测点 | 触发值 | 告警详情 | 状态 |")
                lines_out.append("| --- | --- | ---: | --- | --- |")
                for a in items[:10]:
                    raw_v = a.get("value")
                    v_fmt = f"{float(raw_v):.2f}" if isinstance(raw_v, (int, float)) and not isinstance(raw_v, bool) else (raw_v if raw_v is not None else "—")
                    lines_out.append(f"| {a.get('device_name')} | {a.get('attr_label')} | `{v_fmt}` | {a.get('detail') or a.get('title')} | {'已确认' if a.get('acked') else '未确认'} |")
            ui_actions.append({"action": "view", "view": "alarms", "label": "打开告警中心"})
            ui_actions.append({"action": "view", "view": "comm", "label": "查看通信图"})
            return

        # 路由 5：通信与完整率
        if "通信" in q or "rtu" in q or "丢包" in q or "完整率" in q:
            yield ("tool_start", {"id": next_id(), "tool": "scada_get_comm_status", "args": {"include_topology": False}, "req_id": task.req_id})
            _, cm, tr1 = exec_step("scada_get_comm_status", {"include_topology": False})
            yield ("tool_result", tr1)
            if task.is_cancelled():
                return
            yield ("tool_start", {"id": next_id(), "tool": "scada_get_comm_completeness", "args": {"days": 7}, "req_id": task.req_id})
            _, cp, tr2 = exec_step("scada_get_comm_completeness", {"days": 7})
            yield ("tool_result", tr2)
            rtus = ((cm or {}).get("rtus") or {}).get("items") or []
            lines_out.append("### 通信链路与近 7 天采样完整率")
            lines_out.append("| RTU | 规约 | 连接态 | 点数 | 错帧 |")
            lines_out.append("| --- | --- | --- | ---: | ---: |")
            for r in rtus[:10]:
                lines_out.append(f"| {r.get('name') or r.get('rtu_id')} | {r.get('channel_type') or '—'} | {r.get('connection_state') or r.get('status')} | {r.get('point_total') or '—'} | {r.get('error_count', 0)} |")
            cp_summary = (cp or {}).get("summary") or {}
            lines_out.append(f"\n- 近 7 天整体完整率：`{cp_summary.get('avg_pct', '—')}%`")
            ui_actions.append({"action": "view", "view": "comm", "label": "打开通信图"})
            return

        # 路由 6：统计 / 电量 / 月报复盘
        if "发电" in q or "电量" in q or "统计" in q or "月报" in q or "日报" in q or "复盘" in q:
            period = "month" if "月" in q else ("year" if "年" in q else "day")
            yield ("tool_start", {"id": next_id(), "tool": "scada_get_statistics", "args": {"period": period, "compare": "prev_year"}, "req_id": task.req_id})
            _, st, tr1 = exec_step("scada_get_statistics", {"period": period, "compare": "prev_year"})
            yield ("tool_result", tr1)
            s = (st or {}).get("summary") or {}
            lines_out.append(f"### 全站电量统计复盘（`{period}` · `{(st or {}).get('anchor') or '最新'}`）")
            lines_out.append("")
            lines_out.append("| 指标 | 数值 |")
            lines_out.append("| --- | ---: |")
            lines_out.append(f"| 总发电量 | `{s.get('total_gen_kwh', '—')}` kWh |")
            lines_out.append(f"| 总用电量 | `{s.get('total_load_kwh', '—')}` kWh |")
            lines_out.append(f"| 绿电占比 | `{s.get('green_ratio_pct', '—')}` % |")
            lines_out.append(f"| 峰值负荷 | `{s.get('peak_load_kw', '—')}` kW |")
            lines_out.append(f"| 节约柴油 | `{s.get('diesel_saved_tons', '—')}` t |")
            ui_actions.append({"action": "view", "view": "statistics", "label": "打开统计报表"})
            ui_actions.append({"action": "monthly_archive", "label": "打开月报归档"})
            return

        # 默认路由：全站综合值班巡检
        yield ("tool_start", {"id": next_id(), "tool": "scada_get_overview", "args": {}, "req_id": task.req_id})
        _, ov, tr1 = exec_step("scada_get_overview", {})
        yield ("tool_result", tr1)
        if task.is_cancelled():
            return
        yield ("tool_start", {"id": next_id(), "tool": "scada_get_alarms", "args": {"limit": 10}, "req_id": task.req_id})
        _, al, tr2 = exec_step("scada_get_alarms", {"limit": 10})
        yield ("tool_result", tr2)
        if task.is_cancelled():
            return
        yield ("tool_start", {"id": next_id(), "tool": "scada_weather_control", "args": {"action": "get"}, "req_id": task.req_id})
        _, wx, tr3 = exec_step("scada_weather_control", {"action": "get"})
        yield ("tool_result", tr3)
        rt = (ov or {}).get("realtime") or {}
        cov = ((wx or {}).get("measured") or {}).get("sensor_coverage") or {}
        lines_out.append("### 南极秦岭站实时值班巡检摘要")
        lines_out.append("")
        lines_out.append("| 核心指标 | 实时值 | 说明 |")
        lines_out.append("| --- | ---: | --- |")
        lines_out.append(f"| 全站总发电 / 总负荷 | `{rt.get('total_gen_kw', '—')}` / `{rt.get('total_load_kw', '—')}` kW | 绿电占比 `{rt.get('renewable_ratio_pct', '—')}%` |")
        lines_out.append(f"| 风电 / 光伏 / 柴发 | `{rt.get('wind_kw', '—')}` / `{rt.get('pv_kw', '—')}` / `{rt.get('diesel_kw', '—')}` kW | 实时出力 |")
        lines_out.append(f"| 电化学储能 / SOC | `{rt.get('storage_kw', '—')}` kW / `{rt.get('storage_soc_pct', '—')}%` | 充放电平衡 |")
        lines_out.append(f"| 活动告警总数 | `{(al or {}).get('total', 0)}` 条 | 未确认 `{((al or {}).get('summary') or {}).get('unacked', 0)}` 条 |")
        lines_out.append(f"| 气象传感器实测覆盖 | `{cov.get('online_fields', 0)} / {cov.get('total_fields', 6)}` | 模式 `{((wx or {}).get('profile') or {}).get('mode', 'measured')}` |")
        ui_actions.append({"action": "view", "view": "dispatch", "label": "打开运行态势"})
        ui_actions.append({"action": "view", "view": "alarms", "label": "查看告警中心"})
        ui_actions.append({"action": "weather", "label": "气象工况配置"})

    def _run_offline_harness(
        self,
        task: ActiveTaskState,
        user_msg: str,
        ui_context: dict[str, Any],
    ) -> Iterator[tuple[str, dict[str, Any]]]:
        session_id = task.session_id
        cid = task.client_id
        rid = task.req_id
        trace: list[dict[str, Any]] = []
        ui_actions: list[dict[str, Any]] = []
        lines: list[str] = []

        yield ("status", {"step": 1, "stage": "offline_harness", "model": "offline-harness", "req_id": rid})
        yield from self._eval_offline_route(task, user_msg, ui_context, trace, ui_actions, lines)

        # 处理执行期间实时插入的补充指令
        steer_round = 0
        while not task.is_cancelled() and steer_round < 5:
            steers = task.pop_steers()
            if not steers:
                break
            steer_round += 1
            for st_txt in steers:
                if task.is_cancelled():
                    break
                yield ("steer_applied", {"req_id": rid, "text": st_txt, "steers": list(task.steers_applied)})
                lines.append("")
                lines.append(f"---\n#### ↳ 实时补充指令：{st_txt}")
                lines.append("")
                yield from self._eval_offline_route(task, st_txt, ui_context, trace, ui_actions, lines)

        if task.is_cancelled():
            partial = "\n".join(lines).strip()
            final_text = (partial + "\n\n> [已由值班员中止当前任务]") if partial else "已中止当前任务。"
            msg_id = self._save_message(
                session_id,
                "assistant",
                final_text,
                client_id=cid,
                req_id=rid,
                prompt_text=user_msg,
                trace=trace,
                ui_actions=ui_actions,
                steers=list(task.steers_applied),
                status="cancelled",
                model="offline-harness",
            )
            yield ("cancelled", {
                "session_id": session_id,
                "req_id": rid,
                "message_id": msg_id,
                "status": "cancelled",
                "steers": list(task.steers_applied),
                "tools_used": len(trace),
            })
            return

        # 去重 UI 联动按钮
        dedup_actions: list[dict[str, Any]] = []
        seen_act: set[str] = set()
        for act in ui_actions:
            k = json.dumps(act, ensure_ascii=False, sort_keys=True)
            if k not in seen_act:
                seen_act.add(k)
                dedup_actions.append(act)

        lines.append("")
        lines.append("> 当前为 **本地离线巡检 Harness**（零外网直读实时数据库）。点击右上角齿轮填入 **DeepSeek API Key** 即可解锁 `DeepSeek-V3 / R1` 深度推理、自由问答与审批控调。")
        final_text = "\n".join(lines)
        yield ("content_delta", {"text": final_text})
        if dedup_actions:
            yield ("ui_actions", {"actions": dedup_actions})
        msg_id = self._save_message(
            session_id,
            "assistant",
            final_text,
            client_id=cid,
            req_id=rid,
            prompt_text=user_msg,
            trace=trace,
            ui_actions=dedup_actions,
            steers=list(task.steers_applied),
            status="done",
            model="offline-harness",
        )
        yield ("done", {
            "session_id": session_id,
            "req_id": rid,
            "message_id": msg_id,
            "mode": "offline",
            "model": "offline-harness",
            "status": "done",
            "steers": list(task.steers_applied),
            "tools_used": len(trace),
            "ui_actions": dedup_actions,
            "approvals": [],
        })

    def close(self) -> None:
        with self._active_lock:
            for t in self._active_tasks.values():
                t.cancel_event.set()
        self._mcp_ctx.close()
