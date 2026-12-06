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
        env.pop(ENV_WORKSPACE_ROOT, None)
        env.pop(ENV_RUNTIME_NAME, None)
        env.pop(ENV_SCENE_NAME, None)
        return env

    def test_config_dynamic_aliases_and_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom_ws = Path(tmp) / "ws_alias"
            with (
                mock.patch.object(config, "WORKSPACE_ROOT", custom_ws),
                mock.patch.object(config, "RUNTIME_NAME", "simulation"),
                mock.patch.object(config, "SCENE_NAME", "antarctica"),
            ):
                self.assertEqual(config.WORKSPACE, custom_ws)
                self.assertEqual(config.RUNTIME, "simulation")
                self.assertEqual(config.SCENE, "antarctica")
                snap = config.get_workspace_config()
                self.assertEqual(snap["workspace_root"], custom_ws.resolve())
                self.assertEqual(snap["runtime_name"], "simulation")
                self.assertEqual(snap["scene_name"], "antarctica")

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
