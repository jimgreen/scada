r"""南极秦岭站 SCADA MCP 服务装配工厂与 CLI 主入口。

典型启动方式：
1. 本地 AI 客户端（Stdio，默认）：
   python -B -m scada_mcp --workspace-root D:\codex\workspace --runtime-name realtime --scene-name qinling
2. 局域网/远程 Agent（Streamable HTTP，默认端口 8982）：
   python -B -m scada_mcp --transport http --host 127.0.0.1 --port 8982
3. 解锁物理控调权限（仍需人工确认 confirm=true 才执行）：
   python -B -m scada_mcp --allow-control
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config
from core.web_tls import add_tls_arguments, resolve_cli_tls
from core.web_daemon import maybe_daemonize, strip_daemon_flags
from core.workspace_paths import add_workspace_arguments, resolve_workspace_args
from scada_mcp import SERVER_NAME, __version__
from scada_mcp.context import ScadaMcpContext
from scada_mcp.prompts import register_prompts
from scada_mcp.protocol import McpServer
from scada_mcp.resources import register_resources
from scada_mcp.tools import register_tools
from scada_mcp.transport_http import make_http_server
from scada_mcp.transport_stdio import serve_stdio

LOG = logging.getLogger("scada.mcp")

DEFAULT_INSTRUCTIONS = (
    "你是连接在「南极秦岭站综合能量管理系统（SCADA）」上的专业运维智能体。"
    "所有监控、统计、劣化诊断与归档数据均来自真实 SQLite 运行库（零造假原则）："
    "若某传感器未接入或时段无采集记录，工具会如实返回 null 或空值，严禁自行编造估算数字。"
    "执行高危物理控调（scada_dispatch_device_control）、改限（scada_update_device_limits）"
    "或采集器写操作（scdfe_d_collector_control）前，必须先以 confirm=false 执行安全预检，"
    "向值班人员汇报风险并取得明确授权后再以 confirm=true 执行。"
)


def build_mcp_server(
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
) -> tuple[McpServer, ScadaMcpContext]:
    """构建完整装配好 Tools / Resources / Prompts 的 MCP 服务端与业务上下文。"""
    ctx = ScadaMcpContext(
        workspace_root=workspace_root,
        runtime_name=runtime_name,
        scene_name=scene_name,
        c_db=c_db,
        d_db=d_db,
        model_db=model_db,
        svg_path=svg_path,
        log_dir=log_dir,
        history_db=history_db,
        read_only=read_only,
        allow_control=allow_control,
        portal_url=portal_url,
        scdfe_d_url=scdfe_d_url,
        direct_only=direct_only,
    )
    mcp = McpServer(
        name=SERVER_NAME,
        version=__version__,
        instructions=DEFAULT_INSTRUCTIONS,
        error_logger=ctx.log_runtime_issue,
    )
    register_tools(mcp, ctx)
    register_resources(mcp, ctx)
    register_prompts(mcp)
    return mcp, ctx


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="南极秦岭站综合能源 SCADA MCP 服务")
    parser.add_argument(
        "--transport",
        choices=("stdio", "http"),
        default="stdio",
        help=f"传输方式：stdio（默认，供本地 AI 客户端调用）或 http（Streamable HTTP，默认 config.py PORTS['mcp']: {config.get_port('mcp')}）",
    )
    parser.add_argument(
        "--host",
        default=None,
        help=f"HTTP 模式监听地址（未指定时读取 config.py HOST: {config.HOST}）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help=f"HTTP 模式监听端口（未指定时读取 config.py PORTS['mcp']: {config.get_port('mcp')}）",
    )
    parser.add_argument("--auth-token", default="", help="HTTP 模式可选 Bearer 鉴权令牌")
    parser.add_argument("--read-only", action="store_true", help="全局只读模式：禁止一切写操作（告警确认、挂牌、气象修改、归档、控调）")
    parser.add_argument("--allow-control", action="store_true", help="允许高危控调、改限与采集器写操作（仍强制要求 confirm=true）")
    parser.add_argument(
        "--portal-url",
        default=None,
        help=f"运行中的 scada_portal HTTP 地址（未指定时自动取 config.py portal 端口 {config.get_port('portal')}）",
    )
    parser.add_argument(
        "--scdfe-d-url",
        default=None,
        help=f"运行中的 scdfe_d HTTP 地址（未指定时自动取 config.py scdfe_d 端口 {config.get_port('scdfe_d')}）",
    )
    parser.add_argument("--direct-only", action="store_true", help="禁用 HTTP 桥接，仅直连本地 SQLite 工作区")
    parser.add_argument("--log-level", default="WARNING", choices=("DEBUG", "INFO", "WARNING", "ERROR"), help="日志级别（严格输出到 stderr）")
    add_workspace_arguments(parser)
    add_tls_arguments(parser)
    cleaned_argv, _, _ = strip_daemon_flags(argv)
    args = parser.parse_args(cleaned_argv)

    project_root = Path(__file__).resolve().parents[1]
    # 仅在网络服务（HTTP/SSE）模式下允许后台脱离；stdio MCP 必须独占当前进程 stdin/stdout
    if args.transport != "stdio":
        daemonized, _ = maybe_daemonize(
            "scada_mcp",
            module="scada_mcp.server",
            argv=argv,
            cwd=project_root,
            log_dir=project_root / "logs",
        )
        if daemonized:
            return 0

    # 日志必须走 stderr，绝不能向 stdout 输出非 JSON-RPC 内容
    logging.basicConfig(
        stream=sys.stderr,
        level=getattr(logging, args.log_level, logging.WARNING),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    workspace_root, runtime_name, scene_name = resolve_workspace_args(args)
    mcp, ctx = build_mcp_server(
        workspace_root=workspace_root,
        runtime_name=runtime_name,
        scene_name=scene_name,
        read_only=args.read_only,
        allow_control=args.allow_control,
        portal_url=args.portal_url,
        scdfe_d_url=args.scdfe_d_url,
        direct_only=args.direct_only,
    )

    if args.transport == "stdio":
        try:
            return serve_stdio(mcp)
        finally:
            ctx.close()

    tls_paths = resolve_cli_tls(args, project_root=Path(__file__).resolve().parents[1])
    server = make_http_server(
        args.host,
        args.port,
        mcp=mcp,
        ctx=ctx,
        auth_token=args.auth_token or None,
        ssl_cert=tls_paths[0] if tls_paths else None,
        ssl_key=tls_paths[1] if tls_paths else None,
    )
    bind_host = server.server_address[0]
    scheme = "https" if getattr(server, "tls_enabled", False) else "http"
    sys.stderr.write(
        f"SCADA MCP Streamable HTTP listening on {scheme}://{bind_host}:{server.server_port}/mcp "
        f"(workspace={ctx.workspace_root}, scene={ctx.scene_name}/{ctx.runtime_name}, "
        f"health={scheme}://{bind_host}:{server.server_port}/health, "
        f"tools={mcp.summary['tools_count']}, resources={mcp.summary['resources_count']}, "
        f"prompts={mcp.summary['prompts_count']}, read_only={ctx.read_only}, allow_control={ctx.allow_control})\n"
    )
    sys.stderr.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
