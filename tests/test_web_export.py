"""SCADA（scdfe_d 与 scada_portal）统一工作区文件导出 API 单元测试。"""
from __future__ import annotations

import base64
from contextlib import closing, contextmanager
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

from scdfe_d.web.server import make_server as make_d


@contextmanager
def running_scdfe_d():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        server = make_d("127.0.0.1", 0, db_path=root / "scdfe_d.db", workspace_root=root)
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        worker.start()
        try:
            yield server, root
        finally:
            server.shutdown()
            worker.join(timeout=5)
            server.server_close()


def request(server, path, *, method="GET", body=None):
    with closing(http.client.HTTPConnection(*server.server_address, timeout=5)) as conn:
        payload = json.dumps(body) if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        conn.request(method, path, payload, headers)
        resp = conn.getresponse()
        raw = resp.read()
        ctype = resp.getheader("Content-Type", "")
        if ctype.startswith("application/json"):
            return resp.status, json.loads(raw.decode("utf-8"))
        return resp.status, raw.decode("utf-8", errors="replace")


class ScadaWebExportTests(unittest.TestCase):
    def test_scdfe_d_export_api_and_security(self):
        with running_scdfe_d() as (server, root):
            for asset in ("/static/file-export.js", "/static/file-export.css"):
                st, text = request(server, asset)
                self.assertEqual(st, 200, asset)
                self.assertTrue(len(text) > 100)

            st, listing = request(server, "/api/export/dirs")
            self.assertEqual(st, 200, listing)
            self.assertEqual(listing["dir"], "")
            self.assertIsNone(listing["parent"])

            st, mk = request(server, "/api/export/mkdir", method="POST", body={"dir": "", "name": "exports"})
            self.assertEqual(st, 201, mk)
            self.assertEqual(mk["dir"], "exports")

            st, saved = request(
                server,
                "/api/export/save",
                method="POST",
                body={"dir": "exports/scada", "filename": "daily.csv", "content": "a,b\n1,2\n"},
            )
            self.assertEqual(st, 200, saved)
            target = root / "exports" / "scada" / "daily.csv"
            self.assertEqual(target.read_text(encoding="utf-8"), "a,b\n1,2\n")

            st, conflict = request(
                server,
                "/api/export/save",
                method="POST",
                body={"dir": "exports/scada", "filename": "daily.csv", "content": "v2"},
            )
            self.assertEqual(st, 409, conflict)
            self.assertEqual(conflict["error"]["code"], "file_exists")

            st, overwritten = request(
                server,
                "/api/export/save",
                method="POST",
                body={"dir": "exports/scada", "filename": "daily.csv", "content": "v2", "overwrite": True},
            )
            self.assertEqual(st, 200, overwritten)
            self.assertEqual(target.read_text(encoding="utf-8"), "v2")

            raw_bin = b"%PDF-1.4\n\x00\x01demo"
            st, bin_saved = request(
                server,
                "/api/export/save",
                method="POST",
                body={
                    "dir": "exports",
                    "filename": "manual.pdf",
                    "content": base64.b64encode(raw_bin).decode("ascii"),
                    "encoding": "base64",
                },
            )
            self.assertEqual(st, 200, bin_saved)
            self.assertEqual((root / "exports" / "manual.pdf").read_bytes(), raw_bin)

            for bad_body in (
                {"dir": "../outside", "filename": "a.txt", "content": "x"},
                {"dir": "C:/temp", "filename": "a.txt", "content": "x"},
                {"dir": ".scdfe", "filename": "a.txt", "content": "x"},
                {"dir": "exports", "filename": "scdfe_d.db", "content": "x"},
            ):
                st, err = request(server, "/api/export/save", method="POST", body=bad_body)
                self.assertEqual(st, 400, msg=f"应拦截非法请求 {bad_body}，实际 {st} {err}")

    def test_portal_server_compiles_and_routes_exist(self):
        from scada_portal import server as portal_server

        src = Path(portal_server.__file__).read_text(encoding="utf-8")
        for route in ("/api/export/dirs", "/api/export/mkdir", "/api/export/save"):
            self.assertIn(route, src)


if __name__ == "__main__":
    unittest.main()
