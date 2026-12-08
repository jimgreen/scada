"""验证 tools/generate_scdfe_d.py：根据模型库与 model/devices.meas 生成 scdfe_d.db。"""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import config as app_config
from scdfe_d.measurement_layout import CTRL_SUFFIXES, SUFFIXES
from scdfe_d.service import (
    LEGACY_AUX_TABLES,
    DeviceStore,
    discover_device_table_layouts,
    validate_database,
)
from tools.generate_scdfe_d import (
    build_default_meas_document,
    generate_scdfe_d,
    main as generate_main,
    resolve_meas_path,
    resolve_model_path,
    write_default_meas_file,
)


def _create_plain_model_db(path: Path) -> None:
    """创建标准 SQLite 普通表格式的简化 device.db（含主设备与扩展子表）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute(
            "CREATE TABLE ACGenerator ("
            "idx INTEGER PRIMARY KEY, name TEXT NOT NULL, dev_type TEXT, "
            "p_min REAL, p_max REAL, q_min REAL, q_max REAL, v_min REAL, v_max REAL)"
        )
        con.execute(
            "INSERT INTO ACGenerator VALUES (1, '交流风电-1', 'wind', 0.0, 100.0, -50.0, 50.0, 360.0, 420.0)"
        )
        con.execute(
            "INSERT INTO ACGenerator VALUES (2, '交流光伏-1', 'pv', 0.0, 80.0, -40.0, 40.0, 360.0, 420.0)"
        )
        con.execute(
            "CREATE TABLE ACWindGen (idx INTEGER PRIMARY KEY, idx_acgenerator INTEGER NOT NULL)"
        )
        con.execute("INSERT INTO ACWindGen VALUES (1, 1)")
        con.execute("CREATE TABLE ACBreak (idx INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        con.execute("INSERT INTO ACBreak VALUES (1, '交流开关-1')")
        con.execute("CREATE TABLE basevoltage (idx INTEGER PRIMARY KEY, name TEXT)")
        con.execute("INSERT INTO basevoltage VALUES (1, '380V')")


def _create_rtdb_model_db(path: Path) -> None:
    """创建 RTDB 编码格式（rtdb_schema_* + rtdb_data_*）的 devices.db。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("CREATE TABLE rtdb_schema_tables (table_name TEXT PRIMARY KEY, chn_name TEXT, ordinal INTEGER)")
        con.execute(
            "CREATE TABLE rtdb_schema_columns (table_name TEXT, ordinal INTEGER, eng_name TEXT, chn_name TEXT)"
        )
        con.execute("INSERT INTO rtdb_schema_tables VALUES ('ACNode', '交流节点', 0)")
        con.execute("INSERT INTO rtdb_schema_columns VALUES ('ACNode', 0, 'idx', '编号')")
        con.execute("INSERT INTO rtdb_schema_columns VALUES ('ACNode', 1, 'name', '名称')")
        con.execute("CREATE TABLE rtdb_data_ACNode (_pos INTEGER PRIMARY KEY, c0 INTEGER, c1 TEXT)")
        con.execute("INSERT INTO rtdb_data_ACNode VALUES (0, 1, '交流母线-1')")
        con.execute("INSERT INTO rtdb_data_ACNode VALUES (1, 2, '交流母线-2')")


class GenerateScdfeDTests(unittest.TestCase):
    """覆盖 devices.meas 读取、四遥列组结构、Environment 表及无 scene 路径解析。"""

    def test_plain_model_and_default_meas_with_environment_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model_db = root / "realtime" / "sqldb" / "model" / "device.db"
            meas_file = root / "realtime" / "model" / "devices.meas"
            output_db = root / "realtime" / "sqldb" / "scada" / "scdfe_d.db"
            _create_plain_model_db(model_db)
            write_default_meas_file(meas_file)

            res = generate_scdfe_d(model_db, output_db, meas_file, workspace_root=root)
            self.assertTrue(output_db.is_file())
            self.assertTrue(res["validation"]["valid"])

            with closing(sqlite3.connect(output_db)) as con:
                tables = {
                    r[0]
                    for r in con.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*'"
                    )
                }
                # 不应创建任何旧版独立关联表
                self.assertEqual(tables & LEGACY_AUX_TABLES, set())
                # 应包含模型设备表、扩展表及独立 Environment 环境表，跳过 basevoltage
                self.assertIn("ACGenerator", tables)
                self.assertIn("ACWindGen", tables)
                self.assertIn("ACBreak", tables)
                self.assertIn("Environment", tables)
                self.assertNotIn("basevoltage", tables)

                # 验证 ACGenerator 四遥字段组差异化列与类型
                cols = {r[1]: str(r[2]).upper() for r in con.execute('PRAGMA table_info("ACGenerator")')}
                # 遥测 YC（10 列，REAL）
                self.assertEqual(cols["p"], "REAL")
                for suffix in SUFFIXES:
                    self.assertIn("p" + suffix, cols)
                self.assertIn("p_rtu", cols)
                self.assertIn("p_pnt", cols)
                # 遥信 YX（10 列，INTEGER）
                self.assertEqual(cols["run"], "INTEGER")
                self.assertEqual(cols["run_pre"], "INTEGER")
                self.assertIn("run_rtu", cols)
                self.assertIn("run_pnt", cols)
                # 遥控 YK（9 列，INTEGER）
                self.assertEqual(cols["run_stat"], "INTEGER")
                for suffix in CTRL_SUFFIXES:
                    self.assertIn("run_stat" + suffix, cols)
                self.assertIn("run_stat_cmd_rtu", cols)
                self.assertIn("run_stat_cmd_pnt", cols)
                # 遥调 YT（9 列，REAL）且已填入模型库限值
                self.assertEqual(cols["p_set"], "REAL")
                self.assertIn("p_set_cmd_rtu", cols)
                self.assertIn("p_set_cmd_pnt", cols)
                lim_row = con.execute(
                    'SELECT idx, name, p_set_cmd_min, p_set_cmd_max FROM "ACGenerator" WHERE idx=1'
                ).fetchone()
                self.assertEqual(lim_row, (1, "交流风电-1", 0.0, 100.0))

                # 验证扩展表自动关联父设备名称
                ext_row = con.execute('SELECT idx, name FROM "ACWindGen" WHERE idx=1').fetchone()
                self.assertEqual(ext_row, (1, "交流风电-1"))

                # 验证 Environment 环境表结构与默认记录
                env_cols = {r[1]: str(r[2]).upper() for r in con.execute('PRAGMA table_info("Environment")')}
                for env_metric in ("wind_speed", "air_temp", "solar_irradiance", "air_pressure", "humidity"):
                    self.assertEqual(env_cols[env_metric], "REAL")
                    self.assertIn(f"{env_metric}_rtu", env_cols)
                    self.assertIn(f"{env_metric}_pnt", env_cols)
                env_rows = con.execute('SELECT idx, name FROM "Environment" ORDER BY idx').fetchall()
                self.assertEqual(env_rows, [(1, "weather")])

                # 验证 RTDB 中文元数据已写入
                tbl_chn = con.execute(
                    "SELECT chn_name FROM rtdb_schema_tables WHERE table_name='Environment'"
                ).fetchone()[0]
                self.assertEqual(tbl_chn, "环境气象监测")
                ws_chn = con.execute(
                    "SELECT chn_name FROM rtdb_schema_columns WHERE table_name='Environment' AND eng_name='wind_speed'"
                ).fetchone()[0]
                self.assertEqual(ws_chn, "风速(m/s)")

            # 验证 DeviceStore 与 validate_database 100% 兼容
            self.assertTrue(validate_database(output_db)["valid"])
            store = DeviceStore(output_db, workspace_root=root)
            try:
                tbl_list = {t["table_name"]: t["count"] for t in store.device_tables()}
                self.assertEqual(tbl_list["ACGenerator"], 2)
                self.assertEqual(tbl_list["Environment"], 1)
            finally:
                store.close()

    def test_custom_meas_json_and_empty_scene_cli_layout(self):
        """验证无 scene 目录（<workspace>/realtime/model/devices.meas）及自定义 JSON 精简写法。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model_db = root / "realtime" / "sqldb" / "model" / "devices.db"
            meas_file = root / "realtime" / "model" / "devices.meas"
            output_db = root / "realtime" / "sqldb" / "scada" / "scdfe_d.db"
            _create_rtdb_model_db(model_db)

            # 使用极简字符串 + 对象混合的自定义 devices.meas
            meas_file.parent.mkdir(parents=True, exist_ok=True)
            meas_file.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "devices": {
                            "ACNode": {
                                "chn_name": "自定义节点",
                                "yc": ["uab", {"name": "f", "chn_name": "频率", "unit": "Hz"}],
                                "yx": ["run"],
                                "yk": ["run_stat"],
                                "yt": [],
                            },
                            "Environment": {
                                "chn_name": "环境站",
                                "always_create": True,
                                "default_rows": [{"idx": 1, "name": "气象站A"}],
                                "yc": ["wind_speed", "air_temp", "solar_irradiance", "air_pressure"],
                                "yx": ["run"],
                                "yk": [],
                                "yt": [],
                            },
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            cfg = app_config.resolve_config(workspace=root, runtime="realtime", scene="", use_env=False)
            self.assertEqual(resolve_model_path(cfg), model_db.resolve())
            resolved_meas, exists = resolve_meas_path(cfg, model_db)
            self.assertTrue(exists)
            self.assertEqual(resolved_meas, meas_file.resolve())

            # 通过 CLI 入口直接运行
            rc = generate_main(["--workspace", str(root), "--runtime", "realtime", "--scene", ""])
            self.assertEqual(rc, 0)
            self.assertTrue(output_db.is_file())

            with closing(sqlite3.connect(output_db)) as con:
                layouts = {t: (m, c) for t, m, c, _, _ in discover_device_table_layouts(con)}
                self.assertEqual(set(layouts.keys()), {"ACNode", "Environment"})
                self.assertEqual(layouts["ACNode"][0], [("uab", "yc"), ("f", "yc"), ("run", "yx")])
                self.assertEqual(layouts["ACNode"][1], [("run_stat", "yk")])
                self.assertEqual(
                    [m for m, _ in layouts["Environment"][0]],
                    ["wind_speed", "air_temp", "solar_irradiance", "air_pressure", "run"],
                )

            # 不加 --force 再次生成应拒绝覆盖
            with self.assertRaises(FileExistsError):
                generate_scdfe_d(model_db, output_db, meas_file, force=False)
            # 加 --force 允许原子覆盖
            res2 = generate_scdfe_d(model_db, output_db, meas_file, force=True)
            self.assertTrue(res2["validation"]["valid"])

    def test_default_meas_document_has_environment_and_all_29_model_tables(self):
        doc = build_default_meas_document()
        devices = doc["devices"]
        self.assertIn("Environment", devices)
        self.assertIn("ACGenerator", devices)
        self.assertIn("DCACConverter", devices)
        self.assertIn("HydroStorage", devices)
        env_yc = {item["name"] for item in devices["Environment"]["yc"]}
        self.assertTrue({"wind_speed", "air_temp", "solar_irradiance", "air_pressure"} <= env_yc)

        # 验证交流发电机/负荷/开关均含三相线电压、三相相电压与三相电流
        ac_expected = {"uab", "ubc", "uca", "ua", "ub", "uc", "ia", "ib", "ic"}
        for tbl in ("ACGenerator", "ACLoad", "ACBreak"):
            yc_names = {item["name"] for item in devices[tbl]["yc"]}
            self.assertTrue(ac_expected <= yc_names, f"{tbl} 缺少交流电压/电流：{ac_expected - yc_names}")

        # 验证直流发电机/负荷/开关均含直流电压与电流
        for tbl in ("DCGenerator", "DCLoad", "DCBreak"):
            yc_names = {item["name"] for item in devices[tbl]["yc"]}
            self.assertTrue({"u", "i"} <= yc_names, f"{tbl} 缺少直流电压/电流")

        # 验证变流器交流端三相线电压/相电压/相电流与直流端电压/电流
        dcac_yc = {item["name"] for item in devices["DCACConverter"]["yc"]}
        self.assertTrue(
            {"ac_uab", "ac_ubc", "ac_uca", "ac_ua", "ac_ub", "ac_uc", "ac_ia", "ac_ib", "ac_ic", "dc_u", "dc_i"}
            <= dcac_yc
        )
        dcdc_yc = {item["name"] for item in devices["DCDCConverter"]["yc"]}
        self.assertTrue({"i_u", "i_i", "j_u", "j_i"} <= dcdc_yc)

    def test_scene_level_meas_fallback_in_scene_runtime_layout(self):
        """验证 <workspace>/<scene>/<runtime> 布局下可回退查找 <workspace>/<scene>/model/devices.meas。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model_db = root / "qinling" / "realtime" / "sqldb" / "model" / "devices.db"
            scene_meas = root / "qinling" / "model" / "devices.meas"
            _create_rtdb_model_db(model_db)
            write_default_meas_file(scene_meas)

            cfg = app_config.resolve_config(workspace=root, runtime="realtime", scene="qinling", use_env=False)
            self.assertEqual(cfg.scene_dir, (root / "qinling" / "realtime").resolve())
            self.assertEqual(cfg.scene_root_dir, (root / "qinling").resolve())
            self.assertEqual(resolve_model_path(cfg), model_db.resolve())
            resolved_meas, exists = resolve_meas_path(cfg, model_db)
            self.assertTrue(exists)
            self.assertEqual(resolved_meas, scene_meas.resolve())


if __name__ == "__main__":
    unittest.main()
