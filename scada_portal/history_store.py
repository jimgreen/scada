"""SCADA 综合门户 SQLite 连接复用池、分级降采样与辅助业务持久化存储。"""
from __future__ import annotations

from contextlib import contextmanager
import logging
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any

LOG = logging.getLogger("scada.portal.store")


class ReadOnlyConnPool:
    """线程局部只读 SQLite 连接复用池，支持死线程与空闲 TTL 自动回收，避免句柄泄漏与锁文件。"""

    def __init__(self, *, idle_ttl_seconds: float = 30.0, reap_interval_seconds: float = 10.0) -> None:
        self._local = threading.local()
        self._lock = threading.Lock()
        self._all_conns: set[sqlite3.Connection] = set()
        # 连接元数据：conn -> (owner_tid, last_used_mono, in_use)
        self._meta: dict[sqlite3.Connection, list[Any]] = {}
        self._idle_ttl = max(2.0, float(idle_ttl_seconds))
        self._reap_interval = max(1.0, float(reap_interval_seconds))
        self._last_reap_mono = 0.0
        self._closed = False

    def _file_identity(self, db_path: Path) -> tuple[int, int]:
        st = db_path.stat()
        return (getattr(st, "st_ino", 0), getattr(st, "st_dev", 0))

    def _reap_stale(self, *, force: bool = False) -> None:
        """回收已退出请求线程遗留或空闲超时的只读连接（适配 ThreadingHTTPServer）。"""
        now = time.monotonic()
        with self._lock:
            if not force and len(self._meta) <= 8 and (now - self._last_reap_mono) < self._reap_interval:
                return
            self._last_reap_mono = now
            alive_tids = {t.ident for t in threading.enumerate() if t.ident is not None}
            stale: list[sqlite3.Connection] = []
            for c, info in list(self._meta.items()):
                owner_tid, last_used, in_use = info[0], info[1], info[2]
                if owner_tid not in alive_tids or (not in_use and (now - last_used) >= self._idle_ttl):
                    stale.append(c)
                    self._meta.pop(c, None)
                    self._all_conns.discard(c)
        for c in stale:
            try:
                if c.in_transaction:
                    c.rollback()
                c.close()
            except Exception:
                pass

    @contextmanager
    def acquire(self, db_path: Path, *, timeout: float = 10.0, pooled: bool = True):
        """获取只读连接；pooled=False 时使用一次性短连接读完即关（适用于 devices.db 等低频/易替换共享库）。"""
        if not db_path.is_file():
            raise FileNotFoundError(f"数据库不存在：{db_path}")
        if self._closed or not pooled:
            tmp = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=timeout)
            try:
                tmp.row_factory = sqlite3.Row
                tmp.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
                tmp.execute("PRAGMA query_only=ON")
                yield tmp
            finally:
                tmp.close()
            return

        self._reap_stale()
        key = str(db_path.resolve())
        ident = self._file_identity(db_path)
        cache: dict[str, tuple[tuple[int, int], sqlite3.Connection]] = getattr(self._local, "conns", None)
        if cache is None:
            cache = {}
            self._local.conns = cache

        entry = cache.get(key)
        conn: sqlite3.Connection | None = None
        if entry is not None:
            cached_ident, cached_conn = entry
            if cached_ident == ident:
                with self._lock:
                    still_open = cached_conn in self._all_conns
                    if still_open and cached_conn in self._meta:
                        self._meta[cached_conn][1] = time.monotonic()
                        self._meta[cached_conn][2] = True
                if still_open:
                    conn = cached_conn
                else:
                    cache.pop(key, None)
            else:
                self._discard_conn(cache, key, cached_conn)

        if conn is None:
            # 按线程局部隔离复用，绝不跨线程并发使用；开启 check_same_thread=False 仅用于死线程回收与停机释放句柄
            conn = sqlite3.connect(
                f"{db_path.resolve().as_uri()}?mode=ro",
                uri=True,
                timeout=timeout,
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row
            conn.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
            conn.execute("PRAGMA temp_store=MEMORY")
            # 为 GB 级历史只读查询提供 32 MiB 页缓存，显著降低 B-Tree 磁盘冷页抖动
            conn.execute("PRAGMA cache_size=-32768")
            conn.execute("PRAGMA query_only=ON")
            cache[key] = (ident, conn)
            tid = threading.get_ident()
            with self._lock:
                if self._closed:
                    cache.pop(key, None)
                else:
                    self._all_conns.add(conn)
                    self._meta[conn] = [tid, time.monotonic(), True]

        try:
            yield conn
        except sqlite3.Error:
            self._discard_conn(cache, key, conn)
            raise
        finally:
            if self._closed:
                self._discard_conn(cache, key, conn)
            else:
                try:
                    if conn.in_transaction:
                        conn.rollback()
                except sqlite3.Error:
                    self._discard_conn(cache, key, conn)
                else:
                    with self._lock:
                        info = self._meta.get(conn)
                        if info is not None:
                            info[1] = time.monotonic()
                            info[2] = False

    def _discard_conn(
        self,
        cache: dict[str, tuple[tuple[int, int], sqlite3.Connection]],
        key: str,
        conn: sqlite3.Connection,
    ) -> None:
        cache.pop(key, None)
        with self._lock:
            self._all_conns.discard(conn)
            self._meta.pop(conn, None)
        try:
            conn.close()
        except Exception:
            pass

    def close_all(self) -> None:
        """关闭所有线程已缓存的只读连接（用于服务停机或单元测试清理）。"""
        with self._lock:
            self._closed = True
            conns = list(self._all_conns)
            self._all_conns.clear()
            self._meta.clear()
        for conn in conns:
            try:
                if conn.in_transaction:
                    conn.rollback()
                conn.close()
            except Exception:
                pass
        cache = getattr(self._local, "conns", None)
        if isinstance(cache, dict):
            cache.clear()


def ensure_extended_history_schema(conn: sqlite3.Connection) -> None:
    """平滑初始化分级降采样表、检修挂牌表、控调审计表及告警操作人字段。"""
    # 1. 1 分钟级自动降采样汇总表（加速跨日/长时段查询并支撑长期保留）
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS device_minute_rollup (
            bucket_ms INTEGER NOT NULL,
            table_name TEXT NOT NULL,
            idx INTEGER NOT NULL,
            metric TEXT NOT NULL,
            avg_val REAL NOT NULL,
            min_val REAL NOT NULL,
            max_val REAL NOT NULL,
            sample_count INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (table_name, idx, metric, bucket_ms)
        ) WITHOUT ROWID
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_minute_rollup_bucket ON device_minute_rollup(bucket_ms)"
    )

    # 2. 设备检修挂牌 / 告警屏蔽表
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS device_maintenance (
            dev_id TEXT PRIMARY KEY,
            table_name TEXT NOT NULL,
            idx INTEGER NOT NULL,
            device_name TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            operator TEXT NOT NULL DEFAULT '',
            created_ms INTEGER NOT NULL,
            expires_ms INTEGER
        )
        """
    )

    # 3. 控调指令审计回执表
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS control_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts_ms INTEGER NOT NULL,
            table_name TEXT NOT NULL,
            idx INTEGER NOT NULL,
            device_name TEXT NOT NULL,
            control TEXT NOT NULL,
            control_label TEXT NOT NULL,
            kind TEXT NOT NULL,
            target_value TEXT NOT NULL,
            operator TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'submitted',
            detail TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_control_audit_ts ON control_audit(ts_ms DESC)")

    # 4. 为 alarm_events 平滑补充 ack_operator / ack_note 列
    cols = {r[1] for r in conn.execute("PRAGMA table_info(alarm_events)").fetchall()}
    if cols:
        if "ack_operator" not in cols:
            conn.execute("ALTER TABLE alarm_events ADD COLUMN ack_operator TEXT NOT NULL DEFAULT ''")
        if "ack_note" not in cols:
            conn.execute("ALTER TABLE alarm_events ADD COLUMN ack_note TEXT NOT NULL DEFAULT ''")

    # 5. 南极气象条件与环境工况输入持久化配置表（单行 id=1，所有环境物理量允许 NULL，绝不内置假默认值）
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS polar_weather_profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            mode TEXT NOT NULL DEFAULT 'measured',
            preset TEXT NOT NULL DEFAULT 'live',
            temperature_c REAL,
            wind_speed_ms REAL,
            irradiance_wm2 REAL,
            pressure_hpa REAL,
            icing_level INTEGER,
            snow_condition TEXT,
            updated_ms INTEGER NOT NULL DEFAULT 0,
            operator TEXT NOT NULL DEFAULT ''
        )
        """
    )
    # 兼容旧库：若旧版 polar_weather_profile 存在 NOT NULL 约束，平滑迁移为允许 NULL
    wx_info = conn.execute("PRAGMA table_info(polar_weather_profile)").fetchall()
    if any(r[1] in {"pressure_hpa", "icing_level", "snow_condition"} and int(r[3] or 0) == 1 for r in wx_info):
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS polar_weather_profile_v2 (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                mode TEXT NOT NULL DEFAULT 'measured',
                preset TEXT NOT NULL DEFAULT 'live',
                temperature_c REAL,
                wind_speed_ms REAL,
                irradiance_wm2 REAL,
                pressure_hpa REAL,
                icing_level INTEGER,
                snow_condition TEXT,
                updated_ms INTEGER NOT NULL DEFAULT 0,
                operator TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO polar_weather_profile_v2 (
                id, mode, preset, temperature_c, wind_speed_ms, irradiance_wm2,
                pressure_hpa, icing_level, snow_condition, updated_ms, operator
            )
            SELECT id, mode, preset,
                   CASE WHEN mode='measured' THEN NULL ELSE temperature_c END,
                   CASE WHEN mode='measured' THEN NULL ELSE wind_speed_ms END,
                   CASE WHEN mode='measured' THEN NULL ELSE irradiance_wm2 END,
                   CASE WHEN mode='measured' THEN NULL ELSE pressure_hpa END,
                   CASE WHEN mode='measured' THEN NULL ELSE icing_level END,
                   CASE WHEN mode='measured' THEN NULL ELSE snow_condition END,
                   updated_ms, operator
            FROM polar_weather_profile
            """
        )
        conn.execute("DROP TABLE polar_weather_profile")
        conn.execute("ALTER TABLE polar_weather_profile_v2 RENAME TO polar_weather_profile")
        conn.commit()

    # 6. 全站小时级能源统计汇总表（永久保留，每小时 1 行，支撑毫秒级按日/按月/按年统计与曲线）
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS station_hourly_stats (
            hour_ms INTEGER PRIMARY KEY,
            wind_kwh REAL NOT NULL DEFAULT 0.0,
            pv_kwh REAL NOT NULL DEFAULT 0.0,
            diesel_kwh REAL NOT NULL DEFAULT 0.0,
            storage_discharge_kwh REAL NOT NULL DEFAULT 0.0,
            storage_charge_kwh REAL NOT NULL DEFAULT 0.0,
            hydrogen_gen_kwh REAL NOT NULL DEFAULT 0.0,
            electrolyzer_kwh REAL NOT NULL DEFAULT 0.0,
            load_kwh REAL NOT NULL DEFAULT 0.0,
            peak_load_kw REAL,
            peak_gen_kw REAL,
            avg_wind_kw REAL,
            avg_pv_kw REAL,
            avg_diesel_kw REAL,
            avg_storage_kw REAL,
            avg_load_kw REAL,
            avg_storage_soc REAL,
            avg_hydro_soc REAL,
            sample_minutes INTEGER NOT NULL DEFAULT 0,
            updated_ms INTEGER NOT NULL DEFAULT 0
        )
        """
    )

    # 7. 自动化与手动月度运行报表归档索引表（永久保留，记录磁盘 A4 HTML / CSV 归档路径与核心指标）
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS monthly_report_archives (
            month_key TEXT PRIMARY KEY,
            created_ms INTEGER NOT NULL,
            updated_ms INTEGER NOT NULL,
            auto_generated INTEGER NOT NULL DEFAULT 0,
            total_gen_kwh REAL,
            total_load_kwh REAL,
            renewable_kwh REAL,
            green_ratio_pct REAL,
            diesel_saved_t REAL,
            valid_days INTEGER NOT NULL DEFAULT 0,
            completeness_pct REAL,
            alarm_count INTEGER NOT NULL DEFAULT 0,
            html_path TEXT NOT NULL DEFAULT '',
            csv_path TEXT NOT NULL DEFAULT '',
            summary_json TEXT NOT NULL DEFAULT '{}'
        )
        """
    )


def upsert_minute_rollup(
    conn: sqlite3.Connection,
    sample_rows: list[tuple[int, str, int, str, float]],
) -> None:
    """在写入原始秒级样本的同时增量聚合 1 分钟级汇总表。"""
    if not sample_rows:
        return
    rollup_rows = [
        ((ts_ms // 60000) * 60000, tbl, idx, metric, val, val, val)
        for ts_ms, tbl, idx, metric, val in sample_rows
    ]
    conn.executemany(
        """
        INSERT INTO device_minute_rollup(
            bucket_ms, table_name, idx, metric, avg_val, min_val, max_val, sample_count
        ) VALUES(?, ?, ?, ?, ?, ?, ?, 1)
        ON CONFLICT(table_name, idx, metric, bucket_ms) DO UPDATE SET
            avg_val = (device_minute_rollup.avg_val * device_minute_rollup.sample_count + excluded.avg_val)
                      / (device_minute_rollup.sample_count + 1),
            min_val = MIN(device_minute_rollup.min_val, excluded.min_val),
            max_val = MAX(device_minute_rollup.max_val, excluded.max_val),
            sample_count = device_minute_rollup.sample_count + 1
        """,
        rollup_rows,
    )


def prune_history_samples(
    conn: sqlite3.Connection,
    *,
    raw_retention_days: int = 14,
    rollup_retention_days: int = 365,
    batch_limit: int = 20000,
) -> dict[str, int]:
    """按保留期分批滚动清理过期历史样本，避免长事务锁库。"""
    now_ms = int(time.time() * 1000)
    raw_cutoff = now_ms - max(1, int(raw_retention_days)) * 86400 * 1000
    rollup_cutoff = now_ms - max(7, int(rollup_retention_days)) * 86400 * 1000

    # 分批删除过期原始点，限制单次写入时长
    cur_raw = conn.execute(
        """
        DELETE FROM device_daily_samples
        WHERE (table_name, idx, metric, ts_ms) IN (
            SELECT table_name, idx, metric, ts_ms
            FROM device_daily_samples
            WHERE ts_ms < ?
            LIMIT ?
        )
        """,
        (raw_cutoff, int(batch_limit)),
    )
    cur_roll = conn.execute(
        """
        DELETE FROM device_minute_rollup
        WHERE (table_name, idx, metric, bucket_ms) IN (
            SELECT table_name, idx, metric, bucket_ms
            FROM device_minute_rollup
            WHERE bucket_ms < ?
            LIMIT ?
        )
        """,
        (rollup_cutoff, int(batch_limit)),
    )
    return {
        "raw_deleted": max(0, int(cur_raw.rowcount or 0)),
        "rollup_deleted": max(0, int(cur_roll.rowcount or 0)),
    }


def upsert_station_hourly_stats(
    conn: sqlite3.Connection,
    rows: list[tuple[Any, ...]],
) -> None:
    """批量写入或覆盖全站小时级能源统计记录。"""
    if not rows:
        return
    conn.executemany(
        """
        INSERT INTO station_hourly_stats(
            hour_ms, wind_kwh, pv_kwh, diesel_kwh,
            storage_discharge_kwh, storage_charge_kwh,
            hydrogen_gen_kwh, electrolyzer_kwh, load_kwh,
            peak_load_kw, peak_gen_kw,
            avg_wind_kw, avg_pv_kw, avg_diesel_kw, avg_storage_kw, avg_load_kw,
            avg_storage_soc, avg_hydro_soc,
            sample_minutes, updated_ms
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(hour_ms) DO UPDATE SET
            wind_kwh = excluded.wind_kwh,
            pv_kwh = excluded.pv_kwh,
            diesel_kwh = excluded.diesel_kwh,
            storage_discharge_kwh = excluded.storage_discharge_kwh,
            storage_charge_kwh = excluded.storage_charge_kwh,
            hydrogen_gen_kwh = excluded.hydrogen_gen_kwh,
            electrolyzer_kwh = excluded.electrolyzer_kwh,
            load_kwh = excluded.load_kwh,
            peak_load_kw = excluded.peak_load_kw,
            peak_gen_kw = excluded.peak_gen_kw,
            avg_wind_kw = excluded.avg_wind_kw,
            avg_pv_kw = excluded.avg_pv_kw,
            avg_diesel_kw = excluded.avg_diesel_kw,
            avg_storage_kw = excluded.avg_storage_kw,
            avg_load_kw = excluded.avg_load_kw,
            avg_storage_soc = excluded.avg_storage_soc,
            avg_hydro_soc = excluded.avg_hydro_soc,
            sample_minutes = excluded.sample_minutes,
            updated_ms = excluded.updated_ms
        """,
        rows,
    )


def get_history_stats(conn: sqlite3.Connection, db_path: Path) -> dict[str, Any]:
    """返回历史库体量与分级降采样状态摘要。"""
    try:
        size_mb = round(db_path.stat().st_size / (1024 * 1024), 2)
    except OSError:
        size_mb = 0.0
    rollup_cnt = 0
    hourly_cnt = 0
    maint_cnt = 0
    audit_cnt = 0
    try:
        # 优先统计轻量小时汇总行数，避免在 GB 级 device_minute_rollup 表上全扫 COUNT(*)
        hourly_cnt = int(conn.execute("SELECT COUNT(*) FROM station_hourly_stats").fetchone()[0])
        rollup_cnt = hourly_cnt
    except sqlite3.Error:
        pass
    try:
        now_ms = int(time.time() * 1000)
        maint_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM device_maintenance WHERE expires_ms IS NULL OR expires_ms > ?",
                (now_ms,),
            ).fetchone()[0]
        )
    except sqlite3.Error:
        pass
    try:
        audit_cnt = int(conn.execute("SELECT COUNT(*) FROM control_audit").fetchone()[0])
    except sqlite3.Error:
        pass
    return {
        "db_size_mb": size_mb,
        "minute_rollup_rows": rollup_cnt,
        "maintenance_active": maint_cnt,
        "control_audit_rows": audit_cnt,
    }
