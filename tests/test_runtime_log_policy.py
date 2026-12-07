"""SCADA 运行日志文件保留（默认 90 天可配置）与后台异常落盘回归测试。"""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import time
import unittest

from core.runtime_log_policy import (
    DEFAULT_LOG_RETENTION_DAYS,
    get_log_retention_days,
    maybe_cleanup_log_dir,
    set_log_retention_days,
)
from scada_portal.service import PortalService


class RuntimeLogPolicyTests(unittest.TestCase):
    def test_default_90_days_and_cleanup_expired(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "logs"
            log_dir.mkdir(parents=True)
            self.assertEqual(get_log_retention_days(log_dir), DEFAULT_LOG_RETENTION_DAYS)
            self.assertEqual(DEFAULT_LOG_RETENTION_DAYS, 90)

            old_dir = log_dir / "2025/01/01/00"
            old_dir.mkdir(parents=True)
            old_file = old_dir / "scdfe_d-web-20250101-00.log"
            old_file.write_text("00:00:01 [错误] old error\n", encoding="utf-8")
            old_ts = time.time() - 100 * 86400
            os.utime(old_file, (old_ts, old_ts))

            new_dir = log_dir / "2026/12/07/18"
            new_dir.mkdir(parents=True)
            new_file = new_dir / "scdfe_d-web-20261207-18.log"
            new_file.write_text("18:00:01 [错误] new error\n", encoding="utf-8")

            res = maybe_cleanup_log_dir(log_dir, force=True)
            self.assertEqual(res["removed_files"], 1)
            self.assertFalse(old_file.exists())
            self.assertTrue(new_file.exists())

            cfg = set_log_retention_days(log_dir, 30)
            self.assertEqual(cfg["retention_days"], 30)
            self.assertEqual(get_log_retention_days(log_dir), 30)

            with self.assertRaises(ValueError):
                set_log_retention_days(log_dir, 0)

    def test_portal_runtime_issue_throttled_and_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            svc = PortalService(
                workspace_root=root,
                d_db=root / "scdfe_d.db",
                c_db=root / "scdfe_c.db",
                history_db=root / "history.db",
                enable_sampler=False,
                skip_history_init=True,
            )
            try:
                svc._log_runtime_issue("demo_key", "ERROR", "模拟后台计算失败", cooldown_sec=60.0)
                svc._log_runtime_issue("demo_key", "ERROR", "模拟后台计算失败", cooldown_sec=60.0)
                logs = list(svc.d_log_dir.rglob("scdfe_d-web-*.log"))
                self.assertEqual(len(logs), 1)
                lines = [ln for ln in logs[0].read_text(encoding="utf-8").splitlines() if "模拟后台计算失败" in ln]
                self.assertEqual(len(lines), 1)
            finally:
                svc.close()


if __name__ == "__main__":
    unittest.main()
