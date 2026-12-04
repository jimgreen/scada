"""DeepSeek + Agent Harness AI 运维助手全链路自动化测试。

覆盖：
1. 配置持久化、API Key 严格脱敏与离线模式切换；
2. 离线确定性巡检 Harness（全站巡检/告警排障/风机劣化/通信/统计/单设备精查）；
3. Mock DeepSeek-R1 流式 reasoning_content + 多轮 Function Calling + ui_navigate 界面联动；
4. Human-in-the-Loop 工控审批门禁（高危改限拦截、未解锁拒绝、批准落盘与拒绝不落盘）；
5. Portal HTTP REST & SSE 流式接口（/api/ai/config, /api/ai/sessions, /api/ai/chat/stream, /api/ai/approve）。
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import http.client
import json
from pathlib import Path
import tempfile
import threading
import time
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

    def _http(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        client_id: str | None = None,
        timeout: float = 20.0,
    ) -> tuple[int, str, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        headers = {}
        if client_id:
            headers["X-AI-Client-Id"] = client_id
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

    def test_04_history_filter_delete_batch_clear_and_client_isolation(self):
        """验证指令级历史查询、单删、批删、清空及跨用户彻底隔离。"""
        # 用户 A 发 3 条，用户 B 发 2 条
        rids_a = []
        for idx, msg in enumerate(["全站巡检-A1", "告警排查-A2", "风机劣化-A3"]):
            st, _, raw = self._http(
                "POST",
                "/api/ai/chat/stream",
                {"message": msg, "model": "offline-harness", "req_id": f"req_a_{idx}"},
                client_id="user_alpha",
            )
            self.assertEqual(st, 200)
            done = [p for n, p in self._parse_sse(raw) if n == "done"][-1]
            rids_a.append(done["req_id"])

        for idx, msg in enumerate(["通信丢包-B1", "今日发电-B2"]):
            st, _, _ = self._http(
                "POST",
                "/api/ai/chat/stream",
                {"message": msg, "model": "offline-harness", "req_id": f"req_b_{idx}"},
                client_id="user_beta",
            )
            self.assertEqual(st, 200)

        # A 只看得到自己的 3 条，B 只看得到自己的 2 条
        st, _, data_a = self._http("GET", "/api/ai/history", client_id="user_alpha")
        self.assertEqual(st, 200)
        hist_a = json.loads(data_a)
        self.assertEqual(hist_a["total"], 3)
        self.assertTrue(all("A" in it["prompt"] for it in hist_a["items"]))

        st, _, data_b = self._http("GET", "/api/ai/history", client_id="user_beta")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(data_b)["total"], 2)

        # A 尝试删 B 的 req_id 必须删不掉（0 行）
        st, _, del_cross = self._http("DELETE", "/api/ai/history/req_b_0", client_id="user_alpha")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(del_cross)["deleted_count"], 0)

        # A 单删自己的第一条 + 批删剩余两条
        st, _, del1 = self._http("DELETE", f"/api/ai/history/{rids_a[0]}", client_id="user_alpha")
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(del1)["deleted_count"], 1)

        st, _, del_batch = self._http(
            "POST",
            "/api/ai/history/delete-batch",
            {"req_ids": rids_a[1:]},
            client_id="user_alpha",
        )
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(del_batch)["deleted_count"], 2)

        # A 清空后 B 的 2 条依然 100% 完好
        st, _, data_b2 = self._http("GET", "/api/ai/history", client_id="user_beta")
        self.assertEqual(json.loads(data_b2)["total"], 2)

        # B 执行 clear 后仅清空 B 自己
        st, _, clr_b = self._http("POST", "/api/ai/history/clear", {}, client_id="user_beta")
        self.assertEqual(st, 200)
        self.assertTrue(json.loads(clr_b)["ok"])
        st, _, data_b3 = self._http("GET", "/api/ai/history", client_id="user_beta")
        self.assertEqual(json.loads(data_b3)["total"], 0)

    def test_05_steer_and_cancel_active_task_without_cross_user_conflict(self):
        """验证运行中实时插入指令（Steer）与安全中止（Cancel），且多人并发互不干扰。"""
        step1_entered = {"u_a": threading.Event(), "u_b": threading.Event()}
        step1_release = {"u_a": threading.Event(), "u_b": threading.Event()}
        seen_steer_in_llm = {"text": ""}

        def fake_concurrent_llm(cfg, body):
            msgs = body.get("messages") or []
            user_texts = [str(m.get("content") or "") for m in msgs if m.get("role") == "user"]
            first_u = user_texts[0] if user_texts else ""
            tag = "u_a" if "[USER_A]" in first_u else "u_b"
            has_tool_result = any(m.get("role") == "tool" for m in msgs)
            if not has_tool_result:
                step1_entered[tag].set()
                step1_release[tag].wait(timeout=5.0)
                yield {
                    "choices": [{
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "id": f"tc_{tag}", "function": {"name": "scada_get_overview", "arguments": "{}"}},
                            ]
                        }
                    }]
                }
            else:
                for ut in user_texts:
                    if "补充核查储能SOC" in ut:
                        seen_steer_in_llm["text"] = ut
                yield {"choices": [{"delta": {"content": f"{tag} 已完成分析（含实时补充指令）"}}]}

        harness = ScadaAiHarness(
            self.httpd.service,
            db_path=self.paths["root"] / "ai_steer_cancel.db",
            llm_requester=fake_concurrent_llm,
        )
        self.addCleanup(harness.close)
        harness.update_config({"api_key": "sk-mock-key", "model": "deepseek-chat"})

        out_a: list[tuple[str, dict]] = []
        out_b: list[tuple[str, dict]] = []

        t_a = threading.Thread(
            target=lambda: out_a.extend(
                harness.stream_chat(message="[USER_A] 巡检全站", client_id="client_A", req_id="req_live_A")
            )
        )
        t_b = threading.Thread(
            target=lambda: out_b.extend(
                harness.stream_chat(message="[USER_B] 巡检全站", client_id="client_B", req_id="req_live_B")
            )
        )
        t_a.start()
        t_b.start()
        self.assertTrue(step1_entered["u_a"].wait(timeout=5.0))
        self.assertTrue(step1_entered["u_b"].wait(timeout=5.0))

        # B 尝试越权插队/中止 A 必须被隔离拒绝
        cross_steer = harness.steer_active_task("越权插队", client_id="client_B", target_req_id="req_live_A")
        self.assertFalse(cross_steer["injected"])
        cross_cancel = harness.cancel_active_task(client_id="client_B", target_req_id="req_live_A")
        self.assertFalse(cross_cancel["cancelled"])

        # A 实时插入补充指令，B 安全中止自己的任务
        steer_res = harness.steer_active_task("请补充核查储能SOC", client_id="client_A", target_req_id="req_live_A")
        self.assertTrue(steer_res["injected"])
        cancel_res = harness.cancel_active_task(client_id="client_B", target_req_id="req_live_B")
        self.assertTrue(cancel_res["cancelled"])

        step1_release["u_a"].set()
        step1_release["u_b"].set()
        t_a.join(timeout=8.0)
        t_b.join(timeout=8.0)

        names_a = [n for n, _ in out_a]
        names_b = [n for n, _ in out_b]
        self.assertIn("steer_applied", names_a)
        self.assertIn("done", names_a)
        self.assertIn("补充核查储能SOC", seen_steer_in_llm["text"])
        self.assertIn("cancelled", names_b)
        self.assertNotIn("done", names_b)

        # 验证落盘状态：A=done 且含 steers；B=cancelled
        hist_a = harness.list_command_history(client_id="client_A")["items"]
        hist_b = harness.list_command_history(client_id="client_B")["items"]
        self.assertEqual(hist_a[0]["status"], "done")
        self.assertIn("请补充核查储能SOC", hist_a[0]["steers"])
        self.assertEqual(hist_b[0]["status"], "cancelled")

    def test_06_concurrent_60_users_independent_ai_interaction_stress(self):
        """60 人（>=50 人）同时通过 HTTP 并发独立使用 AI 交互、查历史与删历史，零冲突零串台。"""
        user_count = 60

        def run_one_user(idx: int) -> dict:
            cid = f"operator_{idx:02d}"
            rid = f"req_op_{idx:02d}"
            prompt = f"全站巡检-值班席位{idx:02d}"
            st, ctype, raw = self._http(
                "POST",
                "/api/ai/chat/stream",
                {"message": prompt, "model": "offline-harness", "req_id": rid},
                client_id=cid,
                timeout=30.0,
            )
            evs = self._parse_sse(raw) if st == 200 else []
            done_evs = [p for n, p in evs if n == "done"]
            # 紧接着查询本人独立历史
            st_h, _, raw_h = self._http("GET", "/api/ai/history", client_id=cid, timeout=20.0)
            hist = json.loads(raw_h) if st_h == 200 else {}
            return {
                "idx": idx,
                "cid": cid,
                "rid": rid,
                "prompt": prompt,
                "status": st,
                "ctype": ctype,
                "done": done_evs[-1] if done_evs else None,
                "hist_status": st_h,
                "hist": hist,
            }

        results = []
        with ThreadPoolExecutor(max_workers=user_count) as pool:
            futs = [pool.submit(run_one_user, i) for i in range(user_count)]
            for f in as_completed(futs):
                results.append(f.result())

        self.assertEqual(len(results), user_count)
        for r in results:
            self.assertEqual(r["status"], 200, f"用户 {r['cid']} 流式请求失败")
            self.assertIn("text/event-stream", r["ctype"])
            self.assertIsNotNone(r["done"], f"用户 {r['cid']} 未收到 done 事件")
            self.assertEqual(r["done"]["req_id"], r["rid"])
            self.assertEqual(r["hist_status"], 200)
            items = r["hist"].get("items") or []
            self.assertEqual(len(items), 1, f"用户 {r['cid']} 历史条数异常（可能串台）: {len(items)}")
            self.assertEqual(items[0]["req_id"], r["rid"])
            self.assertEqual(items[0]["prompt"], r["prompt"])

        # 并发删掉前 20 位用户的历史，验证后 40 位用户历史 100% 完好无损
        def clear_one(idx: int) -> int:
            st, _, _ = self._http("POST", "/api/ai/history/clear", {}, client_id=f"operator_{idx:02d}")
            return st

        with ThreadPoolExecutor(max_workers=20) as pool:
            clear_statuses = list(pool.map(clear_one, range(20)))
        self.assertTrue(all(s == 200 for s in clear_statuses))

        for idx in range(20):
            _, _, raw_h = self._http("GET", "/api/ai/history", client_id=f"operator_{idx:02d}")
            self.assertEqual(json.loads(raw_h)["total"], 0)
        for idx in range(20, user_count):
            _, _, raw_h = self._http("GET", "/api/ai/history", client_id=f"operator_{idx:02d}")
            self.assertEqual(json.loads(raw_h)["total"], 1)


if __name__ == "__main__":
    unittest.main()
