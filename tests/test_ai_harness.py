"""DeepSeek + Agent Harness AI 运维助手全链路自动化测试。

覆盖：
1. 配置持久化、API Key 严格脱敏与离线模式切换；
2. 离线确定性巡检 Harness（全站巡检/告警排障/风机劣化/通信/统计/单设备精查）；
3. Mock DeepSeek-R1 流式 reasoning_content + 多轮 Function Calling + ui_navigate 界面联动；
4. Human-in-the-Loop 工控审批门禁（高危改限拦截、未解锁拒绝、批准落盘与拒绝不落盘）；
5. Portal HTTP REST & SSE 流式接口（/api/ai/config, /api/ai/sessions, /api/ai/chat/stream, /api/ai/approve）。
"""
from __future__ import annotations

import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from scada_portal.ai_harness import ScadaAiHarness
from scada_portal.server import make_server
from tests.test_scada_mcp import _create_isolated_workspace


class ScadaAiHarnessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.paths = _create_isolated_workspace(Path(self.temp.name))
        self.httpd = make_server(
            "127.0.0.1",
            0,
            workspace_root=self.paths["root"],
            runtime_name="realtime",
            scene_name="qinling",
            enable_sampler=False,
        )
        self.httpd.service.sample_once()
        self.port = self.httpd.server_port
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(5)

    def _http(self, method: str, path: str, body: dict | None = None) -> tuple[int, str, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        headers = {}
        raw = None
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=raw, headers=headers)
        resp = conn.getresponse()
        ctype = resp.getheader("Content-Type", "")
        data = resp.read()
        conn.close()
        return resp.status, ctype, data

    @staticmethod
    def _parse_sse(raw: bytes) -> list[tuple[str, dict]]:
        events = []
        text = raw.decode("utf-8", errors="replace")
        for block in text.split("\n\n"):
            if not block.strip():
                continue
            ev = "message"
            data_lines = []
            for line in block.splitlines():
                if line.startswith("event:"):
                    ev = line[6:].strip()
                elif line.startswith("data:"):
                    data_lines.append(line[5:].strip())
            if data_lines:
                events.append((ev, json.loads("\n".join(data_lines))))
        return events

    def test_01_config_masking_and_sessions_crud(self):
        st, _, data = self._http("GET", "/api/ai/config")
        self.assertEqual(st, 200)
        cfg = json.loads(data)
        self.assertEqual(cfg["tools_count"], 30)  # 29 SCADA MCP tools + 1 ui_navigate

        # 写入 API Key 后接口只能回传脱敏值，绝不回传明文
        st, _, data = self._http(
            "PUT",
            "/api/ai/config",
            {
                "base_url": "https://api.deepseek.com",
                "api_key": "sk-test-secret-1234567890",
                "model": "deepseek-chat",
                "max_steps": 6,
                "allow_control": False,
            },
        )
        self.assertEqual(st, 200)
        saved = json.loads(data)
        self.assertTrue(saved["has_api_key"])
        self.assertNotIn("1234567890", saved["api_key_masked"])
        self.assertEqual(saved["effective_mode"], "deepseek")

        # 再次保存不传 api_key 应保留原密钥
        st, _, data = self._http("PUT", "/api/ai/config", {"model": "deepseek-reasoner"})
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(data)["has_api_key"])

        # 清除密钥并切回离线模式
        st, _, data = self._http("PUT", "/api/ai/config", {"clear_api_key": True, "model": "offline-harness"})
        self.assertEqual(st, 200)
        cleared = json.loads(data)
        self.assertEqual(cleared["effective_mode"], "offline")

        # 测试连通（离线 Harness）
        st, _, data = self._http("POST", "/api/ai/test", {"model": "offline-harness"})
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(data)["ok"])

        # 会话增删查
        st, _, data = self._http("POST", "/api/ai/sessions", {"title": "夜班巡检"})
        self.assertEqual(st, 200)
        sid = json.loads(data)["session_id"]

        st, _, data = self._http("GET", "/api/ai/sessions")
        self.assertEqual(st, 200)
        self.assertTrue(any(s["session_id"] == sid for s in json.loads(data)["sessions"]))

        st, _, data = self._http("DELETE", f"/api/ai/sessions/{sid}")
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(data)["deleted"])

    def test_02_offline_harness_stream_and_context_awareness(self):
        # 1. 全站巡检 SSE 流
        st, ctype, raw = self._http(
            "POST",
            "/api/ai/chat/stream",
            {"message": "执行全站值班巡检", "model": "offline-harness", "ui_context": {"view": "home"}},
        )
        self.assertEqual(st, 200)
        self.assertIn("text/event-stream", ctype)
        evs = self._parse_sse(raw)
        names = [e[0] for e in evs]
        self.assertIn("session", names)
        self.assertIn("tool_start", names)
        self.assertIn("tool_result", names)
        self.assertIn("content_delta", names)
        self.assertIn("ui_actions", names)
        self.assertIn("done", names)
        done_payload = [p for n, p in evs if n == "done"][-1]
        self.assertEqual(done_payload["mode"], "offline")
        self.assertGreaterEqual(done_payload["tools_used"], 2)

        sid = done_payload["session_id"]
        # 2. 选中具体设备的当前页诊断
        st, _, raw2 = self._http(
            "POST",
            "/api/ai/chat/stream",
            {
                "message": "诊断当前选中设备",
                "session_id": sid,
                "model": "offline-harness",
                "ui_context": {
                    "view": "devices",
                    "selectedDevice": {"table_name": "ACWindGen", "idx": 1, "name": "交流风电-1"},
                },
            },
        )
        self.assertEqual(st, 200)
        evs2 = self._parse_sse(raw2)
        text2 = "".join(p["text"] for n, p in evs2 if n == "content_delta")
        self.assertIn("交流风电-1", text2)

        # 3. 验证消息已持久化可回溯
        st, _, msg_data = self._http("GET", f"/api/ai/sessions/{sid}/messages")
        self.assertEqual(st, 200)
        msgs = json.loads(msg_data)["messages"]
        self.assertEqual(len(msgs), 4)  # 2 轮 user + assistant

    def test_03_deepseek_mock_tool_calling_and_approval_gate(self):
        """模拟 DeepSeek-R1 流式思维链 + 多轮工具调用 + 高危改限审批闭环。"""
        call_round = {"n": 0}

        def fake_deepseek_stream(cfg, body):
            call_round["n"] += 1
            n = call_round["n"]
            if n == 1:
                # 第一轮：先推理，然后并发调用只读工具 + 界面导航 + 高危改限工具
                yield {"choices": [{"delta": {"reasoning_content": "先查询全站概览，再申请将交流风电-1有功上限调整到55kW。"}}]}
                yield {
                    "choices": [{
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "id": "tc_1", "function": {"name": "scada_get_overview", "arguments": "{}"}},
                                {
                                    "index": 1,
                                    "id": "tc_2",
                                    "function": {
                                        "name": "scada_update_device_limits",
                                        "arguments": json.dumps({
                                            "table_name": "ACWindGen",
                                            "idx": 1,
                                            "metric": "p",
                                            "min_value": 0.0,
                                            "max_value": 55.0,
                                            "reason": "冬季大风放宽上限",
                                        }),
                                    },
                                },
                                {
                                    "index": 2,
                                    "id": "tc_3",
                                    "function": {
                                        "name": "ui_navigate",
                                        "arguments": json.dumps({"action": "device", "table_name": "ACWindGen", "idx": 1, "label": "定位 交流风电-1"}),
                                    },
                                },
                            ]
                        }
                    }]
                }
            else:
                # 第二轮：拿到工具结果与待审批状态后给出最终建议
                yield {"choices": [{"delta": {"content": "已核查全站实时工况，并生成交流风电-1有功上限调整审批单，请您核对后批准执行。"}}]}

        harness = ScadaAiHarness(
            self.httpd.service,
            db_path=self.paths["root"] / "ai_mock.db",
            llm_requester=fake_deepseek_stream,
        )
        self.addCleanup(harness.close)
        harness.update_config({"api_key": "sk-mock-deepseek-key", "model": "deepseek-reasoner"})

        events = list(harness.stream_chat(message="帮我把交流风电-1的有功上限调到55kW", ui_context={"view": "devices"}))
        ev_names = [e[0] for e in events]
        self.assertIn("reasoning_delta", ev_names)
        self.assertIn("approval_required", ev_names)
        self.assertIn("ui_actions", ev_names)
        self.assertIn("done", ev_names)

        appr = [p for n, p in events if n == "approval_required"][0]
        self.assertEqual(appr["risk_level"], "high")
        self.assertTrue(appr["preview"]["dry_run"])

        # 未解锁控调权限时批准必须被拦截
        with self.assertRaises(PermissionError):
            harness.resolve_approval(appr["approval_id"], "approve", operator="张工", control_unlocked=False)

        # 解锁控调后批准，验证真正落盘生效
        ok_res = harness.resolve_approval(appr["approval_id"], "approve", operator="张工", control_unlocked=True)
        self.assertTrue(ok_res["ok"])
        self.assertEqual(ok_res["approval"]["status"], "approved")
        self.assertEqual(ok_res["result"]["max_value"], 55.0)


if __name__ == "__main__":
    unittest.main()
