"""Exercise selected-point trend sampling for scdfe_d HTTP server."""
from contextlib import closing, contextmanager, nullcontext
import http.client
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import time
import unittest

from scdfe_d.web.server import make_server as make_d

MISSING = {"value": None, "quality": None, "time_ms": None}
MANAGEMENT = "/point-trends"


@contextmanager
def running_server(factory, root=None):
    workspace = tempfile.TemporaryDirectory() if root is None else nullcontext(root)
    with workspace as directory:
        root = Path(directory)
        server = factory("127.0.0.1", 0, db_path=root / "trend.db", workspace_root=root)
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        try:
            yield server, root
        finally:
            server.shutdown()
            worker.join(timeout=5)
            server.server_close()


def request(server, body=None, *, method="POST", path="/api/point-trend", headers=None):
    with closing(http.client.HTTPConnection(*server.server_address, timeout=5)) as connection:
        payload = json.dumps(body) if body is not None else None
        connection.request(method, path, payload, {"Content-Type": "application/json", **(headers or {})})
        response = connection.getresponse()
        if response.getheader("Content-Type", "").startswith("application/json"):
            result = json.load(response)
        else:
            result = response.read().decode("utf-8")
        return response.status, result


class DevicePointTrendTests(unittest.TestCase):
    def test_d_samples_scaled_value_and_reports_missing_measurement(self):
        with running_server(make_d) as (server, root):
            source = root / "source.db"
            stamp = time.time_ns() // 1_000_000
            with closing(sqlite3.connect(source)) as connection, connection:
                for kind in ("yc", "yx"):
                    connection.execute(
                        f"CREATE TABLE fes_{kind}_define (rtu_id INTEGER,pnt_no INTEGER,name TEXT,"
                        "value REAL,status INTEGER,refresh_time INTEGER)"
                    )
                connection.execute("INSERT INTO fes_yc_define VALUES (1,7,'源',10,0,?)", (stamp,))
            store = server.store
            device = store.create_device({"name": "发电机 1", "category": "generator"})
            measurement = store.save_measurement({
                "device_id": device["device_id"], "metric": "p", "kind": "yc", "name": "有功功率",
                "unit": "kW", "source_database": source.name, "rtu_id": 1, "pnt_no": 7,
            })
            mid = measurement["measurement_id"]
            store.collect_once()
            status, result = request(server, {"points": [{"measurement_id": mid + 1}, {"measurement_id": mid}]})
            self.assertEqual(status, 200, result)
            self.assertEqual(result["values"], [MISSING, {"value": 10.0, "quality": 0, "time_ms": stamp}])
            status, homepage = request(server, method="GET", path="/")
            self.assertEqual(status, 200)
            self.assertIn(f'href="{MANAGEMENT}"', homepage)
            status, page = request(server, method="GET", path=MANAGEMENT)
            self.assertEqual(status, 200)
            self.assertRegex(page, r"<h1\b[^>]*>\s*采样管理\s*</h1>")

    def test_history_always_returns_server_time_ms(self):
        """验证实时曲线历史接口在空库、空列表与保存配置后均返回服务端毫秒时间戳。"""
        with running_server(make_d) as (server, _root):
            before = time.time_ns() // 1_000_000 - 1000
            status, empty_resp = request(server, method="GET", path="/api/point-trend/history?after_ms=0")
            self.assertEqual(status, 200, empty_resp)
            self.assertIsInstance(empty_resp.get("server_time_ms"), int)
            self.assertGreaterEqual(empty_resp["server_time_ms"], before)

            status, put_resp = request(
                server,
                {"series": [], "view": {"mode": "rolling", "duration_minutes": 10}},
                method="PUT",
                path="/api/point-trend/history",
            )
            self.assertEqual(status, 200, put_resp)
            self.assertIsInstance(put_resp.get("server_time_ms"), int)
            self.assertGreaterEqual(put_resp["server_time_ms"], before)

            status, after_put = request(server, method="GET", path="/api/point-trend/history?after_ms=0")
            self.assertEqual(status, 200, after_put)
            self.assertIsInstance(after_put.get("server_time_ms"), int)
            self.assertGreaterEqual(after_put["server_time_ms"], before)


if __name__ == "__main__":
    unittest.main()
