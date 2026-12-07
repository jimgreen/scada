"""SCADA 仓库（scdfe_d / scada_portal / scada_mcp）后台脱离运行回归测试。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.request import urlopen

from core import web_daemon
from scada_mcp import server as mcp_server
from scada_portal import server as portal_server
from scdfe_d.web import server as d_server

ROOT = Path(__file__).resolve().parents[1]


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _terminate_pid(pid: int) -> None:
    if pid <= 0:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.kill(pid, 15)
        except ProcessLookupError:
            return
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if os.name == "nt":
            probe = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                check=False,
            )
            if str(pid) not in (probe.stdout or ""):
                return
        else:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
        time.sleep(0.1)


def _wait_health(port: int, path: str, timeout: float = 12.0) -> dict:
    deadline = time.monotonic() + timeout
    last_err: Exception | None = None
    url = f"http://127.0.0.1:{port}{path}"
    while time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_err = exc
            time.sleep(0.15)
    raise AssertionError(f"等待 {url} 就绪超时: {last_err}")


class ScadaWebDaemonTests(unittest.TestCase):
    def test_start_scripts_exist_and_support_daemon_and_foreground(self):
        for rel in (
            "scdfe_d/web/start.bat",
            "scdfe_d/web/start.sh",
            "scada_portal/start.bat",
            "scada_portal/start.ps1",
        ):
            path = ROOT / rel
            self.assertTrue(path.is_file(), f"缺少启动脚本: {rel}")
            text = path.read_text(encoding="utf-8")
            self.assertIn("--daemon", text, rel)
            self.assertIn("--foreground", text, rel)

    def test_scada_mcp_stdio_never_daemonizes(self):
        """stdio 模式的 MCP 即使误传 --daemon 也绝不可脱离 stdin/stdout。"""
        with tempfile.TemporaryDirectory(prefix="scada-mcp-stdio-") as tmp_dir:
            with patch.object(mcp_server, "maybe_daemonize") as mock_daemon, \
                    patch.object(mcp_server, "serve_stdio", return_value=0) as mock_stdio:
                rc = mcp_server.main([
                    "--transport", "stdio",
                    "--daemon",
                    "--workspace-root", tmp_dir,
                    "--runtime-name", "realtime",
                    "--scene-name", "qinling",
                ])
            self.assertEqual(rc, 0)
            mock_daemon.assert_not_called()
            mock_stdio.assert_called_once()

    def test_scdfe_d_portal_and_mcp_http_daemon_mode(self):
        with tempfile.TemporaryDirectory(prefix="scada-daemon-test-") as tmp_dir:
            ws = Path(tmp_dir)
            (ws / "qinling" / "realtime" / "sqldb" / "scada").mkdir(parents=True, exist_ok=True)
            (ws / "qinling" / "realtime" / "sqldb" / "fes").mkdir(parents=True, exist_ok=True)
            (ws / "qinling" / "realtime" / "sqldb" / "model").mkdir(parents=True, exist_ok=True)
            (ws / "qinling" / "realtime" / "model").mkdir(parents=True, exist_ok=True)

            cases = (
                (
                    "scdfe_d.web.server",
                    ["--daemon", "--host", "127.0.0.1", "--workspace-root", str(ws), "--db", "scdfe_d.db"],
                    "/api/health",
                ),
                (
                    "scada_portal",
                    [
                        "--daemon",
                        "--host", "127.0.0.1",
                        "--workspace-root", str(ws),
                        "--runtime-name", "realtime",
                        "--scene-name", "qinling",
                    ],
                    "/api/health",
                ),
                (
                    "scada_mcp.server",
                    [
                        "--transport", "http",
                        "--daemon",
                        "--host", "127.0.0.1",
                        "--workspace-root", str(ws),
                        "--runtime-name", "realtime",
                        "--scene-name", "qinling",
                    ],
                    "/health",
                ),
            )

            for module_name, extra_args, health_path in cases:
                with self.subTest(module=module_name):
                    port = _pick_free_port()
                    env = dict(os.environ)
                    env.pop("PYTEST_CURRENT_TEST", None)
                    env.pop("SCADA_FOREGROUND", None)
                    env.pop("_SCADA_WEB_DAEMON_CHILD", None)
                    cmd = [
                        sys.executable,
                        "-X", "utf8",
                        "-B",
                        "-m", module_name,
                        "--port", str(port),
                        *extra_args,
                    ]
                    daemon_pid = 0
                    try:
                        res = subprocess.run(
                            cmd,
                            cwd=str(ROOT),
                            env=env,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            timeout=20,
                            check=False,
                        )
                        self.assertEqual(
                            res.returncode,
                            0,
                            f"{module_name} 退出异常: stdout={res.stdout!r}, stderr={res.stderr!r}",
                        )
                        match = re.search(r"PID=(\d+)", res.stdout or "")
                        self.assertIsNotNone(match, f"未输出后台 PID: {res.stdout!r}")
                        daemon_pid = int(match.group(1))
                        payload = _wait_health(port, health_path, timeout=12.0)
                        self.assertEqual(payload.get("status"), "ok")
                    finally:
                        if daemon_pid:
                            _terminate_pid(daemon_pid)

    def test_foreground_stays_in_process(self):
        self.assertEqual(web_daemon.strip_daemon_flags(["--foreground", "--port", "0"]), (["--port", "0"], False, True))
        with patch.object(d_server, "make_server") as fake_d:
            srv = fake_d.return_value
            srv.server_address = ("127.0.0.1", 12345)
            srv.server_port = 12345
            srv.tls_enabled = False
            srv.serve_forever.side_effect = KeyboardInterrupt()
            d_server.main(["--foreground", "--host", "127.0.0.1", "--port", "0"])
            fake_d.assert_called_once()
        with patch.object(portal_server, "make_server") as fake_p:
            srv = fake_p.return_value
            srv.server_address = ("127.0.0.1", 12346)
            srv.server_port = 12346
            srv.tls_enabled = False
            srv.serve_forever.side_effect = KeyboardInterrupt()
            rc = portal_server.main(["--foreground", "--host", "127.0.0.1", "--port", "0"])
            self.assertEqual(rc, 0)
            fake_p.assert_called_once()


if __name__ == "__main__":
    unittest.main()
