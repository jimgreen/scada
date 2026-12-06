"""验证根目录 config.py 与全部入口程序的 workspace / scene 参数解析优先级。"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import config
from core.web_database import resolve_web_database_args
from core.workspace_paths import (
    ENV_RUNTIME_NAME,
    ENV_SCENE_NAME,
    ENV_WORKSPACE_ROOT,
    add_workspace_arguments,
    default_database_path,
    resolve_runtime_name,
    resolve_scene_name,
    resolve_workspace_args,
    resolve_workspace_root,
)
from scada_mcp.context import ScadaMcpContext
from scada_mcp.server import build_mcp_server
from scada_portal.service import PortalService

REPO_ROOT = Path(__file__).resolve().parents[1]


class ConfigWorkspaceTests(unittest.TestCase):
    """验证 config.py 读取、参数覆盖优先级及所有核心服务/入口兼容性。"""

    def _clean_env(self) -> dict[str, str]:
        env = dict(os.environ)
        for key in (
            ENV_WORKSPACE_ROOT,
            ENV_RUNTIME_NAME,
            ENV_SCENE_NAME,
            "SCDFE_WORKSPACE",
            "SCDFE_RUNTIME",
            "SCDFE_SCENE",
            "SCDFE_HOST",
            "SCDFE_PORT",
            "SCDFE_SCDFE_D_PORT",
            "SCDFE_PORTAL_PORT",
            "SCDFE_MCP_PORT",
        ):
            env.pop(key, None)
        return env

    def tearDown(self):
        config.reset_config()

    def test_config_dynamic_aliases_and_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom_ws = Path(tmp) / "ws_alias"
            # 1. 修改统一主常量 WORKSPACE / RUNTIME / SCENE，旧别名 WORKSPACE_ROOT / RUNTIME_NAME / SCENE_NAME 动态跟随
            with (
                mock.patch.dict(os.environ, self._clean_env(), clear=True),
                mock.patch.object(config, "WORKSPACE", str(custom_ws)),
                mock.patch.object(config, "RUNTIME", "simulation"),
                mock.patch.object(config, "SCENE", "antarctica"),
            ):
                self.assertEqual(config.WORKSPACE_ROOT, custom_ws.resolve())
                self.assertEqual(config.RUNTIME_NAME, "simulation")
                self.assertEqual(config.SCENE_NAME, "antarctica")
                self.assertEqual(config.get_workspace(), custom_ws.resolve())
                self.assertEqual(config.get_runtime(), "simulation")
                self.assertEqual(config.get_scene(), "antarctica")
                snap = config.get_workspace_config()
                self.assertEqual(snap["workspace_root"], custom_ws.resolve())
                self.assertEqual(snap["runtime_name"], "simulation")
                self.assertEqual(snap["scene_name"], "antarctica")

            # 2. 旧测试方式 patch WORKSPACE_ROOT / RUNTIME_NAME / SCENE_NAME 同样向后兼容
            with (
                mock.patch.dict(os.environ, self._clean_env(), clear=True),
                mock.patch.object(config, "WORKSPACE_ROOT", custom_ws),
                mock.patch.object(config, "RUNTIME_NAME", "sim_old"),
                mock.patch.object(config, "SCENE_NAME", "scene_old"),
            ):
                self.assertEqual(config.get_workspace(), custom_ws.resolve())
                self.assertEqual(config.get_runtime(), "sim_old")
                self.assertEqual(config.get_scene(), "scene_old")
                snap = config.get_workspace_config()
                self.assertEqual(snap["workspace_root"], custom_ws.resolve())
                self.assertEqual(snap["runtime_name"], "sim_old")
                self.assertEqual(snap["scene_name"], "scene_old")

    def test_dynamic_getters_reflect_constants_env_and_configure(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws_const = Path(tmp) / "ws_const"
            ws_env = Path(tmp) / "ws_env"
            ws_cfg = Path(tmp) / "ws_cfg"
            config.reset_config()

            # 1. 未 configure 锁定时，动态读取修改后的模块常量
            with (
                mock.patch.dict(os.environ, self._clean_env(), clear=True),
                mock.patch.object(config, "WORKSPACE", str(ws_const)),
                mock.patch.object(config, "RUNTIME", "rt_dyn"),
                mock.patch.object(config, "SCENE", "sc_dyn"),
                mock.patch.object(config, "HOST", "0.0.0.0"),
                mock.patch.object(config, "PORTS", {"scdfe_d": 18980, "portal": 18981, "mcp": 18982}),
            ):
                self.assertEqual(config.get_workspace(), ws_const.resolve())
                self.assertEqual(config.get_runtime(), "rt_dyn")
                self.assertEqual(config.get_scene(), "sc_dyn")
                self.assertEqual(config.get_host(), "0.0.0.0")
                self.assertEqual(config.get_port("scdfe_d"), 18980)
                self.assertEqual(config.get_port("portal"), 18981)
                self.assertEqual(config.get_port("mcp"), 18982)
                self.assertEqual(config.get_ports(), {"scdfe_d": 18980, "portal": 18981, "mcp": 18982})

            # 2. 未锁定时，环境变量优先级高于模块常量
            env_vars = self._clean_env()
            env_vars.update(
                {
                    "SCDFE_WORKSPACE": str(ws_env),
                    "SCDFE_RUNTIME": "rt_env",
                    "SCDFE_SCENE": "sc_env",
                    "SCDFE_HOST": "192.168.10.20",
                    "SCDFE_SCDFE_D_PORT": "28980",
                    "SCDFE_PORTAL_PORT": "28981",
                    "SCDFE_MCP_PORT": "28982",
                }
            )
            with mock.patch.dict(os.environ, env_vars, clear=True):
                self.assertEqual(config.get_workspace(), ws_env.resolve())
                self.assertEqual(config.get_runtime(), "rt_env")
                self.assertEqual(config.get_scene(), "sc_env")
                self.assertEqual(config.get_host(), "192.168.10.20")
                self.assertEqual(config.get_port("scdfe_d"), 28980)
                self.assertEqual(config.get_port("portal"), 28981)
                self.assertEqual(config.get_port("mcp"), 28982)

            # 3. configure 显式锁定后，getter 尊重锁定值；reset_config 后恢复动态读取
            config.configure(
                workspace=ws_cfg,
                runtime="rt_locked",
                scene="sc_locked",
                host="127.0.0.1",
                ports={"scdfe_d": 38980, "portal": 38981, "mcp": 38982},
            )
            try:
                self.assertEqual(config.get_workspace(), ws_cfg.resolve())
                self.assertEqual(config.get_runtime(), "rt_locked")
                self.assertEqual(config.get_scene(), "sc_locked")
                self.assertEqual(config.get_host(), "127.0.0.1")
                self.assertEqual(config.get_port("scdfe_d"), 38980)
                self.assertEqual(config.get_port("portal"), 38981)
                self.assertEqual(config.get_port("mcp"), 38982)
            finally:
                config.reset_config()

    def test_server_factories_respect_config_and_port_zero(self):
        from scada_mcp.transport_http import make_http_server
        from scada_portal.server import make_server as make_portal_server
        from scdfe_d.web.server import make_server as make_d_server

        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws_srv"
            d_db = ws / "realtime" / "qinling" / "sqldb" / "scada" / "scdfe_d.db"
            d_db.parent.mkdir(parents=True, exist_ok=True)
            with (
                mock.patch.dict(os.environ, self._clean_env(), clear=True),
                mock.patch.object(config, "HOST", "0.0.0.0"),
                mock.patch.object(config, "PORTS", {"scdfe_d": 18980, "portal": 18981, "mcp": 18982}),
            ):
                # 1. MCP 上下文自动从 config.py 推导默认协同地址（0.0.0.0 自动转为 127.0.0.1）
                ctx_auto = ScadaMcpContext(workspace_root=ws, runtime_name="realtime", scene_name="qinling")
                try:
                    self.assertEqual(ctx_auto.portal_url, "http://127.0.0.1:18981")
                    self.assertEqual(ctx_auto.scdfe_d_url, "http://127.0.0.1:18980")
                finally:
                    ctx_auto.close()

            # 2. port=0 必须在三个服务工厂中全部原样保留，由操作系统分配空闲端口
            with mock.patch.dict(os.environ, self._clean_env(), clear=True):
                d_srv = make_d_server(port=0, db_path=d_db, workspace_root=ws)
                try:
                    self.assertEqual(d_srv.server_address[0], config.get_host())
                    self.assertGreater(d_srv.server_port, 0)
                finally:
                    d_srv.server_close()

                p_srv = make_portal_server(
                    port=0,
                    workspace_root=ws,
                    runtime_name="realtime",
                    scene_name="qinling",
                    enable_sampler=False,
                )
                try:
                    self.assertEqual(p_srv.server_address[0], config.get_host())
                    self.assertGreater(p_srv.server_port, 0)
                finally:
                    p_srv.server_close()

                mcp, ctx = build_mcp_server(
                    workspace_root=ws,
                    runtime_name="realtime",
                    scene_name="qinling",
                    direct_only=True,
                )
                m_srv = make_http_server(port=0, mcp=mcp, ctx=ctx)
                try:
                    self.assertEqual(m_srv.server_address[0], config.get_host())
                    self.assertGreater(m_srv.server_port, 0)
                finally:
                    m_srv.server_close()

    def test_precedence_cli_over_env_over_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_ws = Path(tmp) / "ws_cfg"
            env_ws = Path(tmp) / "ws_env"
            cli_ws = Path(tmp) / "ws_cli"
            parser = argparse.ArgumentParser()
            add_workspace_arguments(parser)

            with (
                mock.patch.object(config, "WORKSPACE_ROOT", cfg_ws),
                mock.patch.object(config, "RUNTIME_NAME", "cfg_rt"),
                mock.patch.object(config, "SCENE_NAME", "cfg_scene"),
            ):
                # 1. 无 CLI、无环境变量 -> 使用 config.py
                with mock.patch.dict(os.environ, self._clean_env(), clear=True):
                    args = parser.parse_args([])
                    ws, rt, sc = resolve_workspace_args(args)
                    self.assertEqual(ws, cfg_ws.resolve())
                    self.assertEqual(rt, "cfg_rt")
                    self.assertEqual(sc, "cfg_scene")
                    self.assertEqual(resolve_workspace_root(), cfg_ws.resolve())
                    self.assertEqual(resolve_runtime_name(), "cfg_rt")
                    self.assertEqual(resolve_scene_name(), "cfg_scene")

                # 2. 有环境变量、无 CLI -> 使用环境变量覆盖 config.py
                env_with_vars = self._clean_env()
                env_with_vars.update(
                    {
                        ENV_WORKSPACE_ROOT: str(env_ws),
                        ENV_RUNTIME_NAME: "env_rt",
                        ENV_SCENE_NAME: "env_scene",
                    }
                )
                with mock.patch.dict(os.environ, env_with_vars, clear=True):
                    args = parser.parse_args([])
                    ws, rt, sc = resolve_workspace_args(args)
                    self.assertEqual(ws, env_ws.resolve())
                    self.assertEqual(rt, "env_rt")
                    self.assertEqual(sc, "env_scene")

                    # 3. 显式传入简写 --workspace / --runtime / --scene -> 覆盖环境变量与 config.py
                    args_short = parser.parse_args(
                        ["--workspace", str(cli_ws), "--runtime", "cli_rt", "--scene", "cli_scene"]
                    )
                    ws, rt, sc = resolve_workspace_args(args_short)
                    self.assertEqual(ws, cli_ws.resolve())
                    self.assertEqual(rt, "cli_rt")
                    self.assertEqual(sc, "cli_scene")

                    # 4. 仅传部分参数时，未传项继续按优先级回落
                    args_partial = parser.parse_args(["--scene", "only_scene"])
                    ws, rt, sc = resolve_workspace_args(args_partial)
                    self.assertEqual(ws, env_ws.resolve())
                    self.assertEqual(rt, "env_rt")
                    self.assertEqual(sc, "only_scene")

    def test_portal_and_mcp_use_config_by_default_and_accept_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_ws = Path(tmp) / "ws_from_cfg"
            override_ws = Path(tmp) / "ws_override"
            with (
                mock.patch.dict(os.environ, self._clean_env(), clear=True),
                mock.patch.object(config, "WORKSPACE_ROOT", cfg_ws),
                mock.patch.object(config, "RUNTIME_NAME", "sim_rt"),
                mock.patch.object(config, "SCENE_NAME", "demo_scene"),
            ):
                # 不传参时应动态取自 config.py
                svc_default = PortalService(enable_sampler=False, skip_history_init=True)
                try:
                    self.assertEqual(svc_default.workspace_root, cfg_ws.resolve())
                    self.assertEqual(svc_default.runtime_name, "sim_rt")
                    self.assertEqual(svc_default.scene_name, "demo_scene")
                finally:
                    svc_default.close()

                ctx_default = ScadaMcpContext(direct_only=True)
                try:
                    self.assertEqual(ctx_default.workspace_root, cfg_ws.resolve())
                    self.assertEqual(ctx_default.runtime_name, "sim_rt")
                    self.assertEqual(ctx_default.scene_name, "demo_scene")
                finally:
                    ctx_default.close()

                _mcp, ctx_factory = build_mcp_server(direct_only=True)
                try:
                    self.assertEqual(ctx_factory.workspace_root, cfg_ws.resolve())
                    self.assertEqual(ctx_factory.runtime_name, "sim_rt")
                    self.assertEqual(ctx_factory.scene_name, "demo_scene")
                finally:
                    ctx_factory.close()

                # 传入指定值时优先采用指定值
                svc_override = PortalService(
                    workspace_root=override_ws,
                    runtime_name="custom_rt",
                    scene_name="custom_scene",
                    enable_sampler=False,
                    skip_history_init=True,
                )
                try:
                    self.assertEqual(svc_override.workspace_root, override_ws.resolve())
                    self.assertEqual(svc_override.runtime_name, "custom_rt")
                    self.assertEqual(svc_override.scene_name, "custom_scene")
                finally:
                    svc_override.close()

    def test_web_database_args_use_config_and_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_ws = Path(tmp) / "ws_web_cfg"
            cli_ws = Path(tmp) / "ws_web_cli"
            parser = argparse.ArgumentParser()
            parser.add_argument("--host", default="127.0.0.1")
            parser.add_argument("--port", type=int, default=8980)
            parser.add_argument("--db", type=Path, default=None)
            add_workspace_arguments(parser)

            with (
                mock.patch.dict(os.environ, self._clean_env(), clear=True),
                mock.patch.object(config, "WORKSPACE_ROOT", cfg_ws),
                mock.patch.object(config, "RUNTIME_NAME", "rt_cfg"),
                mock.patch.object(config, "SCENE_NAME", "scene_cfg"),
            ):
                root, _pref, db_path = resolve_web_database_args("d", parser.parse_args([]))
                self.assertEqual(root, cfg_ws.resolve())
                self.assertEqual(db_path, default_database_path("d", cfg_ws, "rt_cfg", "scene_cfg"))

                root2, _pref2, db_path2 = resolve_web_database_args(
                    "d",
                    parser.parse_args(["--workspace", str(cli_ws), "--scene", "scene_cli"]),
                )
                self.assertEqual(root2, cli_ws.resolve())
                self.assertEqual(db_path2, default_database_path("d", cli_ws, "rt_cfg", "scene_cli"))

    def test_all_cli_entrypoints_expose_workspace_and_scene_options(self):
        """校验全部模块入口与脚本直跑入口均支持 --workspace / --scene 参数。"""
        commands = [
            [sys.executable, "-B", "-m", "scada_portal", "--help"],
            [sys.executable, "-B", "-m", "scada_portal.server", "--help"],
            [sys.executable, "-B", str(REPO_ROOT / "scada_portal" / "server.py"), "--help"],
            [sys.executable, "-B", "-m", "scada_mcp", "--help"],
            [sys.executable, "-B", "-m", "scdfe_d", "--help"],
            [sys.executable, "-B", "-m", "scdfe_d.web.server", "--help"],
            [sys.executable, "-B", str(REPO_ROOT / "scdfe_d" / "web" / "server.py"), "--help"],
            [sys.executable, "-B", str(REPO_ROOT / "tools" / "rebuild_scdfe_d.py"), "--help"],
            [sys.executable, "-B", str(REPO_ROOT / "tools" / "build_manual.py"), "--help"],
        ]
        for cmd in commands:
            with self.subTest(cmd=cmd):
                proc = subprocess.run(
                    cmd,
                    cwd=str(REPO_ROOT),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, msg=f"cmd={cmd} stderr={proc.stderr}")
                self.assertIn("--workspace", proc.stdout)
                self.assertIn("--scene", proc.stdout)
                self.assertIn("config.py", proc.stdout)


if __name__ == "__main__":
    unittest.main()
