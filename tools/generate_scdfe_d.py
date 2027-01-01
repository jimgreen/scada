"""根据模型库（sqldb/model/devices.db 或 device.db）与量测定义文件（model/devices.meas）
生成设备宽表库 sqldb/scada/scdfe_d.db。

设计原则：
1. 每类设备一张宽表，一条记录对应一个设备（idx INTEGER PRIMARY KEY, name TEXT NOT NULL）；
2. 去掉旧版独立的 device / device_measurement / scada_point_mapping 关联表，
   直接将四遥量测组内嵌为设备宽表字段，每组均自带 rtu / pnt 关联列用于对接 scdfe_c；
3. 各设备的四遥量测清单统一由 JSON 文件 ``model/devices.meas`` 定义
   （如 ``D:\\qinling\\workspace\\realtime\\model\\devices.meas``、
   ``<workspace>/<scene>/model/devices.meas`` 或
   ``<workspace>/<scene>/<runtime>/model/devices.meas``）；
4. 按遥测（YC）、遥信（YX）、遥控（YK）、遥调（YT）四种类型区分不同的字段组与数据类型：
   - 遥测 YC（10 列）：<m> REAL, <m>_qual, <m>_pre REAL, <m>_time, <m>_notuse,
                       <m>_weight, <m>_rtu, <m>_pnt, <m>_max, <m>_min
   - 遥信 YX（10 列）：<m> INTEGER, <m>_qual, <m>_pre INTEGER, <m>_time, <m>_notuse,
                       <m>_weight, <m>_rtu, <m>_pnt, <m>_max, <m>_min
   - 遥控 YK（9 列）： <c> INTEGER, <c>_cmd_time, <c>_cmd_status, <c>_cmd_ack_time,
                       <c>_cmd_notuse, <c>_cmd_rtu, <c>_cmd_pnt, <c>_cmd_max, <c>_cmd_min
   - 遥调 YT（9 列）： <c> REAL, <c>_cmd_time, <c>_cmd_status, <c>_cmd_ack_time,
                       <c>_cmd_notuse, <c>_cmd_rtu, <c>_cmd_pnt, <c>_cmd_max, <c>_cmd_min
5. 严格兼容 scdfe_d 现行采集引擎、Web 工作台及 scada_portal，同步写入 RTDB 元数据表
   （rtdb_schema_*，含 devices.meas 中的中文名）及 PRAGMA application_id / user_version。

用法示例：
    # 1. 仅生成/导出标准 devices.meas 模板文件（JSON 格式）
    python -m tools.generate_scdfe_d --init-meas
    python -m tools.generate_scdfe_d --workspace D:/qinling/workspace --runtime realtime --scene "" --init-meas

    # 2. 按 config.py 默认配置从 model/devices.meas + sqldb/model/devices.db 生成 scdfe_d.db
    python -m tools.generate_scdfe_d

    # 3. 指定无 scene 层级的 workspace（对应 D:\\qinling\\workspace\\realtime\\model\\devices.meas）
    python tools/generate_scdfe_d.py --workspace D:/qinling/workspace --runtime realtime --scene "" --force

    # 4. 显式指定 devices.meas、模型库与输出路径
    python tools/generate_scdfe_d.py --meas D:/qinling/workspace/realtime/model/devices.meas \\
        --model D:/qinling/workspace/realtime/sqldb/model/device.db \\
        --output D:/qinling/workspace/realtime/sqldb/scada/scdfe_d.db --force
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config as app_config
from core.rtdb_schema import sync_embedded_schema
from scdfe_d.measurement_layout import (
    CTRL_STATUS_DISP_MENU,
    CTRL_STATUS_DISP_TYPE,
    QUAL_DISP_MENU,
    QUAL_DISP_TYPE,
    RESERVED_METRIC_SUFFIXES,
    control_columns,
    control_order,
    measurement_columns,
    metric_order,
)
from scdfe_d.service import (
    APPLICATION_ID,
    EXTENSIONS,
    SCHEMA_USER_VERSION,
    DeviceStore,
    _METRIC_NAME_RE,
    _quote_col,
    _quote_table,
    discover_device_table_layouts,
    validate_database,
)

# 模型库中非设备实体的元数据/公共字典表
SKIP_MODEL_TABLES = frozenset({"Model", "basevoltage", "HydroMedium"})


@dataclass(frozen=True)
class FieldSpec:
    """单个四遥量测/控调属性定义（来源于 devices.meas JSON）。"""

    name: str
    kind: str  # 'yc' | 'yx' | 'yk' | 'yt'
    chn_name: str = ""
    unit: str = ""
    min_value: float | None = None
    max_value: float | None = None
    min_field: str = ""
    max_field: str = ""


@dataclass(frozen=True)
class DeviceMeasProfile:
    """单类设备表的完整四遥定义。"""

    table_name: str
    chn_name: str
    metrics: tuple[FieldSpec, ...]   # yc + yx
    controls: tuple[FieldSpec, ...]  # yk + yt
    always_create: bool = False
    default_rows: tuple[tuple[int, str], ...] = ()


# ==================== 标准默认 devices.meas 模板构建 ====================
def _m(
    name: str,
    chn_name: str,
    unit: str = "",
    *,
    min_field: str = "",
    max_field: str = "",
) -> dict[str, Any]:
    item: dict[str, Any] = {"name": name, "chn_name": chn_name}
    if unit:
        item["unit"] = unit
    if min_field:
        item["min_field"] = min_field
    if max_field:
        item["max_field"] = max_field
    return item


def _ac_power_yc(prefix: str = "", title: str = "") -> list[dict[str, Any]]:
    return [
        _m(f"{prefix}p", f"{title}有功功率", "kW"),
        _m(f"{prefix}q", f"{title}无功功率", "kvar"),
        _m(f"{prefix}s", f"{title}视在功率", "kVA"),
        _m(f"{prefix}pf", f"{title}功率因数"),
        _m(f"{prefix}uab", f"{title}UAB线电压", "V"),
        _m(f"{prefix}ubc", f"{title}UBC线电压", "V"),
        _m(f"{prefix}uca", f"{title}UCA线电压", "V"),
        _m(f"{prefix}ua", f"{title}UA相电压", "V"),
        _m(f"{prefix}ub", f"{title}UB相电压", "V"),
        _m(f"{prefix}uc", f"{title}UC相电压", "V"),
        _m(f"{prefix}ia", f"{title}IA相电流", "A"),
        _m(f"{prefix}ib", f"{title}IB相电流", "A"),
        _m(f"{prefix}ic", f"{title}IC相电流", "A"),
        _m(f"{prefix}f", f"{title}频率", "Hz"),
    ]


def _ac_bus_yc() -> list[dict[str, Any]]:
    return [
        _m("uab", "UAB线电压", "V"),
        _m("ubc", "UBC线电压", "V"),
        _m("uca", "UCA线电压", "V"),
        _m("f", "频率", "Hz"),
    ]


def _dc_power_yc(prefix: str = "", title: str = "") -> list[dict[str, Any]]:
    return [
        _m(f"{prefix}p", f"{title}有功功率", "kW"),
        _m(f"{prefix}u", f"{title}电压", "V"),
        _m(f"{prefix}i", f"{title}电流", "A"),
    ]


def _storage_yc() -> list[dict[str, Any]]:
    return [
        _m("soc", "SOC荷电状态", "%"),
        _m("soh", "SOH健康状态", "%"),
        _m("battery_u", "电池组总电压", "V"),
        _m("battery_i", "电池组总电流", "A"),
        _m("battery_temp_max", "电池最高温度", "°C"),
        _m("battery_temp_min", "电池最低温度", "°C"),
    ]


def _storage_yx() -> list[dict[str, Any]]:
    return [
        _m("charging", "充电状态"),
        _m("discharging", "放电状态"),
        _m("bms_fault", "BMS故障"),
        _m("soc_low", "SOC低告警"),
        _m("soc_high", "SOC高告警"),
    ]


def build_default_meas_document() -> dict[str, Any]:
    """生成标准 devices.meas JSON 文档（覆盖全部 29 类电力、新能源、储能与氢能设备表）。"""
    devices: dict[str, dict[str, Any]] = {
        "ACGenerator": {
            "chn_name": "交流电源",
            "yc": _ac_power_yc() + [
                _m("energy_import", "累计输入电能", "kWh"),
                _m("energy_export", "累计输出电能", "kWh"),
                _m("p_set_readback", "有功设定回读", "kW"),
                _m("q_set_readback", "无功设定回读", "kvar"),
                _m("v_set_readback", "电压设定回读", "V"),
            ],
            "yx": [_m("run", "运行状态"), _m("fault", "综合故障"), _m("remote", "远方控制允许")],
            "yk": [_m("run_stat", "启停控制")],
            "yt": [
                _m("p_set", "有功设定", "kW", min_field="p_min", max_field="p_max"),
                _m("q_set", "无功设定", "kvar", min_field="q_min", max_field="q_max"),
                _m("v_set", "电压设定", "V", min_field="v_min", max_field="v_max"),
            ],
        },
        "DCGenerator": {
            "chn_name": "直流电源",
            "yc": _dc_power_yc() + [
                _m("energy_import", "累计输入电能", "kWh"),
                _m("energy_export", "累计输出电能", "kWh"),
                _m("p_set_readback", "有功设定回读", "kW"),
                _m("v_set_readback", "电压设定回读", "V"),
                _m("i_set_readback", "电流设定回读", "A"),
            ],
            "yx": [_m("run", "运行状态"), _m("fault", "综合故障"), _m("remote", "远方控制允许")],
            "yk": [_m("run_stat", "启停控制")],
            "yt": [
                _m("p_set", "有功设定", "kW", min_field="p_min", max_field="p_max"),
                _m("v_set", "电压设定", "V", min_field="v_min", max_field="v_max"),
                _m("i_set", "电流设定", "A", min_field="i_min", max_field="i_max"),
            ],
        },
        "ACLoad": {
            "chn_name": "交流负荷",
            "yc": _ac_power_yc() + [
                _m("energy_import", "累计输入电能", "kWh"),
                _m("energy_export", "累计输出电能", "kWh"),
                _m("p_set_readback", "有功设定回读", "kW"),
                _m("q_set_readback", "无功设定回读", "kvar"),
            ],
            "yx": [_m("run", "运行状态"), _m("fault", "综合故障"), _m("remote", "远方控制允许")],
            "yk": [_m("run_stat", "启停控制")],
            "yt": [
                _m("p_set", "有功设定", "kW", min_field="p_min", max_field="p_max"),
                _m("q_set", "无功设定", "kvar", min_field="q_min", max_field="q_max"),
            ],
        },
        "DCLoad": {
            "chn_name": "直流负荷",
            "yc": _dc_power_yc() + [
                _m("energy_import", "累计输入电能", "kWh"),
                _m("energy_export", "累计输出电能", "kWh"),
                _m("p_set_readback", "有功设定回读", "kW"),
            ],
            "yx": [_m("run", "运行状态"), _m("fault", "综合故障"), _m("remote", "远方控制允许")],
            "yk": [_m("run_stat", "启停控制")],
            "yt": [_m("p_set", "有功设定", "kW", min_field="p_min", max_field="p_max")],
        },
        "ACBreak": {
            "chn_name": "交流断路器",
            "yc": [
                _m("uab", "UAB线电压", "V"),
                _m("ubc", "UBC线电压", "V"),
                _m("uca", "UCA线电压", "V"),
                _m("ua", "UA相电压", "V"),
                _m("ub", "UB相电压", "V"),
                _m("uc", "UC相电压", "V"),
                _m("ia", "IA相电流", "A"),
                _m("ib", "IB相电流", "A"),
                _m("ic", "IC相电流", "A"),
            ],
            "yx": [_m("position", "开关位置"), _m("trip", "保护跳闸"), _m("remote", "远方控制允许"), _m("fault", "开关故障")],
            "yk": [_m("status", "分合闸控制"), _m("run_stat", "投退控制")],
            "yt": [],
        },
        "DCBreak": {
            "chn_name": "直流断路器",
            "yc": [_m("u", "直流电压", "V"), _m("i", "直流电流", "A")],
            "yx": [_m("position", "开关位置"), _m("trip", "保护跳闸"), _m("remote", "远方控制允许"), _m("fault", "开关故障")],
            "yk": [_m("status", "分合闸控制"), _m("run_stat", "投退控制")],
            "yt": [],
        },
        "ACBranch": {
            "chn_name": "交流支路",
            "yc": _ac_power_yc("i_", "首端") + _ac_power_yc("j_", "末端"),
            "yx": [_m("run", "运行状态"), _m("overload", "过载告警")],
            "yk": [_m("run_stat", "投退控制")],
            "yt": [],
        },
        "ACZeroBranch": {
            "chn_name": "交流零阻抗支路",
            "yc": _ac_power_yc("i_", "首端") + _ac_power_yc("j_", "末端"),
            "yx": [_m("run", "运行状态"), _m("overload", "过载告警")],
            "yk": [_m("run_stat", "投退控制")],
            "yt": [],
        },
        "DCBranch": {
            "chn_name": "直流支路",
            "yc": _dc_power_yc("i_", "首端") + _dc_power_yc("j_", "末端"),
            "yx": [_m("run", "运行状态"), _m("overload", "过载告警")],
            "yk": [_m("run_stat", "投退控制")],
            "yt": [],
        },
        "ACNode": {
            "chn_name": "交流节点",
            "yc": _ac_bus_yc(),
            "yx": [_m("run", "运行状态")],
            "yk": [_m("run_stat", "投退控制")],
            "yt": [],
        },
        "ACRealBs": {
            "chn_name": "交流平衡母线",
            "yc": _ac_bus_yc(),
            "yx": [_m("run", "运行状态")],
            "yk": [_m("run_stat", "投退控制")],
            "yt": [],
        },
        "DCNode": {
            "chn_name": "直流节点",
            "yc": [_m("u", "直流电压", "V")],
            "yx": [_m("run", "运行状态")],
            "yk": [_m("run_stat", "投退控制")],
            "yt": [],
        },
        "DCRealBs": {
            "chn_name": "直流平衡母线",
            "yc": [_m("u", "直流电压", "V")],
            "yx": [_m("run", "运行状态")],
            "yk": [_m("run_stat", "投退控制")],
            "yt": [],
        },
        "DCACConverter": {
            "chn_name": "交直流变流器",
            "yc": _ac_power_yc("ac_", "交流侧") + _dc_power_yc("dc_", "直流侧") + [
                _m("temperature", "散热器温度", "°C"),
                _m("p_ac_set_readback", "交流有功设定回读", "kW"),
                _m("q_ac_set_readback", "交流无功设定回读", "kvar"),
                _m("v_ac_set_readback", "交流电压设定回读", "V"),
                _m("p_dc_set_readback", "直流功率设定回读", "kW"),
                _m("v_dc_set_readback", "直流电压设定回读", "V"),
            ],
            "yx": [_m("run", "运行状态"), _m("fault", "综合故障"), _m("remote", "远方控制允许"), _m("blocked", "闭锁状态")],
            "yk": [_m("run_stat", "启停控制"), _m("block", "闭锁控制")],
            "yt": [
                _m("p_ac_set", "交流有功设定", "kW", min_field="ac_p_min", max_field="ac_p_max"),
                _m("q_ac_set", "交流无功设定", "kvar"),
                _m("v_ac_set", "交流电压设定", "V", min_field="ac_v_min", max_field="ac_v_max"),
                _m("p_dc_set", "直流功率设定", "kW", min_field="dc_p_min", max_field="dc_p_max"),
                _m("v_dc_set", "直流电压设定", "V", min_field="dc_v_min", max_field="dc_v_max"),
            ],
        },
        "DCDCConverter": {
            "chn_name": "直直流变流器",
            "yc": _dc_power_yc("i_", "I侧") + _dc_power_yc("j_", "J侧") + [
                _m("temperature", "散热器温度", "°C"),
                _m("p_set_readback", "有功设定回读", "kW"),
                _m("i_set_readback", "电流设定回读", "A"),
                _m("v_set_readback", "电压设定回读", "V"),
            ],
            "yx": [_m("run", "运行状态"), _m("fault", "综合故障"), _m("remote", "远方控制允许"), _m("blocked", "闭锁状态")],
            "yk": [_m("run_stat", "启停控制"), _m("block", "闭锁控制")],
            "yt": [
                _m("p_set", "有功设定", "kW", min_field="i_p_min", max_field="i_p_max"),
                _m("i_set", "电流设定", "A"),
                _m("v_set", "电压设定", "V"),
            ],
        },
        # 扩展设备表
        "ACWindGen": {
            "chn_name": "交流风机扩展",
            "yc": [_m("wind_speed", "风速", "m/s"), _m("rotor_speed", "风轮转速", "rpm")],
            "yx": [],
            "yk": [],
            "yt": [],
        },
        "ACPVGen": {
            "chn_name": "交流光伏扩展",
            "yc": [_m("irradiance", "太阳辐照度", "W/m²"), _m("module_temp", "光伏组件温度", "°C")],
            "yx": [],
            "yk": [],
            "yt": [],
        },
        "DCPVGen": {
            "chn_name": "直流光伏扩展",
            "yc": [_m("irradiance", "太阳辐照度", "W/m²"), _m("module_temp", "光伏组件温度", "°C")],
            "yx": [],
            "yk": [],
            "yt": [],
        },
        "ACDieselGen": {
            "chn_name": "交流柴发扩展",
            "yc": [
                _m("speed", "柴油机转速", "rpm"),
                _m("oil_pressure", "机油压力", "MPa"),
                _m("coolant_temp", "冷却液温度", "°C"),
                _m("fuel_level", "燃油液位", "%"),
            ],
            "yx": [],
            "yk": [],
            "yt": [],
        },
        "ACStorageGen": {
            "chn_name": "交流储能扩展",
            "yc": _storage_yc(),
            "yx": _storage_yx(),
            "yk": [],
            "yt": [],
        },
        "DCStorageGen": {
            "chn_name": "直流储能扩展",
            "yc": _storage_yc(),
            "yx": _storage_yx(),
            "yk": [],
            "yt": [],
        },
        # 氢能工艺设备表
        "HydroNode": {
            "chn_name": "氢能节点",
            "yc": [_m("pressure", "压力", "MPa")],
            "yx": [_m("run", "运行状态")],
            "yk": [_m("run_stat", "投退控制")],
            "yt": [],
        },
        "HydroSource": {
            "chn_name": "氢源",
            "yc": [_m("pressure", "压力", "MPa"), _m("flow", "流量", "Nm³/h")],
            "yx": [_m("run", "运行状态"), _m("fault", "故障状态")],
            "yk": [_m("run_stat", "启停控制")],
            "yt": [_m("flow_set", "流量设定", "Nm³/h", min_field="flow_min", max_field="flow_max")],
        },
        "HydroLoad": {
            "chn_name": "氢负荷",
            "yc": [_m("pressure", "压力", "MPa"), _m("flow", "流量", "Nm³/h")],
            "yx": [_m("run", "运行状态")],
            "yk": [_m("run_stat", "启停控制")],
            "yt": [_m("flow_set", "流量设定", "Nm³/h", min_field="flow_min", max_field="flow_max")],
        },
        "HydroValve": {
            "chn_name": "氢阀",
            "yc": [_m("i_pressure", "入口压力", "MPa"), _m("j_pressure", "出口压力", "MPa"), _m("flow", "流量", "Nm³/h")],
            "yx": [_m("open", "开启状态"), _m("fault", "故障状态")],
            "yk": [_m("status", "开关控制")],
            "yt": [],
        },
        "HydroCompressor": {
            "chn_name": "氢压缩机",
            "yc": [
                _m("i_pressure", "入口压力", "MPa"),
                _m("j_pressure", "出口压力", "MPa"),
                _m("flow", "流量", "Nm³/h"),
                _m("p", "功率", "kW"),
            ],
            "yx": [_m("run", "运行状态"), _m("fault", "故障状态")],
            "yk": [_m("run_stat", "启停控制")],
            "yt": [],
        },
        "HydroStorage": {
            "chn_name": "储氢罐",
            "yc": [_m("pressure", "压力", "MPa"), _m("flow", "流量", "Nm³/h"), _m("soc", "储氢比例", "%")],
            "yx": [_m("run", "运行状态"), _m("fault", "故障状态")],
            "yk": [_m("run_stat", "投退控制")],
            "yt": [],
        },
        "AcE2Hydro": {
            "chn_name": "交流电制氢",
            "yc": [_m("p", "制氢功率", "kW"), _m("flow", "产氢流量", "Nm³/h"), _m("pressure", "出口压力", "MPa")],
            "yx": [_m("run", "运行状态"), _m("fault", "故障状态")],
            "yk": [_m("run_stat", "启停控制")],
            "yt": [],
        },
        "Hydro2DcE": {
            "chn_name": "氢燃料电池",
            "yc": [_m("p", "发电功率", "kW"), _m("flow", "耗氢流量", "Nm³/h"), _m("pressure", "入口压力", "MPa")],
            "yx": [_m("run", "运行状态"), _m("fault", "故障状态")],
            "yk": [_m("run_stat", "启停控制")],
            "yt": [],
        },
        # 环境气象监测表（模型库无该表时仍自动创建，用于保存风速、气温、太阳辐射、气压等环境量测）
        "Environment": {
            "chn_name": "环境气象监测",
            "always_create": True,
            "default_rows": [
                {"idx": 1, "name": "weather"},
            ],
            "yc": [
                _m("wind_speed", "风速", "m/s"),
                _m("air_temp", "气温", "°C"),
                _m("solar_irradiance", "太阳辐射", "W/m²"),
                _m("air_pressure", "气压", "hPa"),
                _m("humidity", "相对湿度", "%"),
                _m("wind_direction", "风向", "°"),
                _m("icing_level", "覆冰等级"),
                _m("snow_condition", "积雪天气状态"),
            ],
            "yx": [
                _m("run", "运行状态"),
                _m("fault", "传感器故障"),
            ],
            "yk": [],
            "yt": [],
        },
    }
    return {
        "version": 1,
        "description": (
            "各设备宽表四遥量测定义文件（JSON）。"
            "yc=遥测(10列REAL), yx=遥信(10列INTEGER), yk=遥控(9列INTEGER), yt=遥调(9列REAL)；"
            "每组均自带 rtu 与 pnt 关联字段用于对接 scdfe_c。"
        ),
        "devices": devices,
    }


def write_default_meas_file(meas_path: Path, *, force: bool = False) -> Path:
    """将标准默认四遥量测定义写入 devices.meas（JSON 格式）。"""
    target = meas_path.resolve()
    if target.exists() and not force:
        raise FileExistsError(f"量测定义文件已存在：{target}（如需覆盖请显式添加 --force）")
    target.parent.mkdir(parents=True, exist_ok=True)
    doc = build_default_meas_document()
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _finite_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return num if math.isfinite(num) else None


def _parse_field_entry(entry: Any, kind: str, table_name: str) -> FieldSpec:
    """解析单条量测/控调定义：兼容字符串简写（如 'p'）与完整对象（如 {'name': 'p', 'chn_name': '有功功率'}）。"""
    if isinstance(entry, str):
        raw_name = entry.strip()
        chn_name = ""
        unit = ""
        min_val = None
        max_val = None
        min_field = ""
        max_field = ""
    elif isinstance(entry, dict):
        raw_name = str(entry.get("name") or entry.get("metric") or entry.get("attr") or "").strip()
        chn_name = str(entry.get("chn_name") or entry.get("label") or "").strip()
        unit = str(entry.get("unit") or "").strip()
        min_val = _finite_number(entry.get("min"))
        max_val = _finite_number(entry.get("max"))
        min_field = str(entry.get("min_field") or "").strip()
        max_field = str(entry.get("max_field") or "").strip()
    else:
        raise ValueError(f"devices.meas 中 {table_name}.{kind} 条目格式无效：{entry!r}")

    if (
        not _METRIC_NAME_RE.fullmatch(raw_name)
        or raw_name in {"idx", "name"}
        or raw_name.endswith(RESERVED_METRIC_SUFFIXES)
    ):
        raise ValueError(
            f"devices.meas 中 {table_name}.{kind} 字段名不合法或使用了保留后缀：{raw_name!r}"
        )
    return FieldSpec(
        name=raw_name,
        kind=kind,
        chn_name=chn_name,
        unit=unit,
        min_value=min_val,
        max_value=max_val,
        min_field=min_field,
        max_field=max_field,
    )


def load_meas_definitions(meas_path: Path) -> dict[str, DeviceMeasProfile]:
    """加载并校验 JSON 格式的 devices.meas 量测定义文件。"""
    if not meas_path.is_file():
        raise FileNotFoundError(f"设备量测定义文件不存在：{meas_path}")
    try:
        raw = json.loads(meas_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"无法解析 JSON 量测定义文件 {meas_path}：{exc}") from exc

    if not isinstance(raw, dict):
        raise ValueError(f"devices.meas 顶层必须为 JSON 对象：{meas_path}")
    devices_map = raw.get("devices") if isinstance(raw.get("devices"), dict) else raw

    profiles: dict[str, DeviceMeasProfile] = {}
    for table_name, spec in devices_map.items():
        if table_name in {"version", "description", "$schema", "comment"}:
            continue
        if not isinstance(spec, dict):
            raise ValueError(f"devices.meas 中设备表 {table_name!r} 定义必须为对象")
        _quote_table(table_name)
        chn_name = str(spec.get("chn_name") or spec.get("label") or table_name).strip()

        metrics: list[FieldSpec] = []
        controls: list[FieldSpec] = []
        seen_metrics: set[str] = set()
        seen_controls: set[str] = set()

        for kind in ("yc", "yx"):
            entries = spec.get(kind, [])
            if entries is None:
                entries = []
            if not isinstance(entries, list):
                raise ValueError(f"devices.meas 中 {table_name}.{kind} 必须为数组")
            for entry in entries:
                fs = _parse_field_entry(entry, kind, table_name)
                if fs.name in seen_metrics:
                    raise ValueError(f"devices.meas 中 {table_name} 量测字段重复：{fs.name}")
                seen_metrics.add(fs.name)
                metrics.append(fs)

        for kind in ("yk", "yt"):
            entries = spec.get(kind, [])
            if entries is None:
                entries = []
            if not isinstance(entries, list):
                raise ValueError(f"devices.meas 中 {table_name}.{kind} 必须为数组")
            for entry in entries:
                fs = _parse_field_entry(entry, kind, table_name)
                if fs.name in seen_controls:
                    raise ValueError(f"devices.meas 中 {table_name} 控调字段重复：{fs.name}")
                seen_controls.add(fs.name)
                controls.append(fs)

        overlap = seen_metrics & seen_controls
        if overlap:
            raise ValueError(
                f"devices.meas 中 {table_name} 的量测（yc/yx）与控调（yk/yt）属性名不能冲突：{sorted(overlap)}"
            )

        always_create = bool(spec.get("always_create", False))
        raw_default_rows = spec.get("default_rows") or []
        if not isinstance(raw_default_rows, list):
            raise ValueError(f"devices.meas 中 {table_name}.default_rows 必须为数组")
        default_rows: list[tuple[int, str]] = []
        seen_idx: set[int] = set()
        for row_entry in raw_default_rows:
            if not isinstance(row_entry, dict) or "idx" not in row_entry or "name" not in row_entry:
                raise ValueError(f"devices.meas 中 {table_name}.default_rows 条目必须包含 idx 与 name")
            r_idx = int(row_entry["idx"])
            r_name = str(row_entry["name"])
            if r_idx in seen_idx:
                raise ValueError(f"devices.meas 中 {table_name}.default_rows 存在重复 idx：{r_idx}")
            seen_idx.add(r_idx)
            default_rows.append((r_idx, r_name))

        # 保留 devices.meas 中用户声明的字段展示顺序（yc -> yx，yk -> yt）
        profiles[table_name] = DeviceMeasProfile(
            table_name=table_name,
            chn_name=chn_name,
            metrics=tuple(metrics),
            controls=tuple(controls),
            always_create=always_create or bool(default_rows),
            default_rows=tuple(default_rows),
        )

    return profiles


def resolve_meas_path(
    cfg: app_config.RuntimeConfig,
    model_path: Path,
    explicit_meas: str | Path | None = None,
) -> tuple[Path, bool]:
    """解析 devices.meas 路径，返回 (resolved_path, exists)。

    查找顺序：
    1. 显式 --meas 参数；
    2. <scene_dir>/model/devices.meas（完整路径为 <workspace>/<scene>/<runtime>/model/devices.meas；无 scene 时即 <workspace>/<runtime>/model/devices.meas）；
    3. <scene_root_dir>/model/devices.meas（即 <workspace>/<scene>/model/devices.meas）；
    4. <model_path.parent>/devices.meas（即 sqldb/model/devices.meas）。
    """
    if explicit_meas is not None:
        candidate = Path(explicit_meas)
        if candidate.is_absolute():
            p = candidate.resolve()
            return p, p.is_file()
        for base in (cfg.scene_dir, cfg.scene_root_dir, cfg.workspace, Path.cwd()):
            p = (base / candidate).resolve()
            if p.is_file():
                return p, True
        p = (cfg.scene_dir / candidate).resolve()
        return p, p.is_file()

    candidates: list[Path] = [cfg.scene_dir / "model" / "devices.meas"]
    scene_root_meas = cfg.scene_root_dir / "model" / "devices.meas"
    if scene_root_meas not in candidates:
        candidates.append(scene_root_meas)
    sibling_meas = model_path.parent / "devices.meas"
    if sibling_meas not in candidates:
        candidates.append(sibling_meas)

    for path in candidates:
        if path.is_file():
            return path.resolve(), True
    # 默认新建落点：<scene_dir>/model/devices.meas
    return candidates[0].resolve(), False


def resolve_model_path(
    cfg: app_config.RuntimeConfig,
    explicit_model: str | Path | None = None,
) -> Path:
    """解析模型库路径：支持显式路径，未指定时自动在 sqldb/model/ 下依次查找 devices.db / device.db。"""
    if explicit_model is not None:
        candidate = Path(explicit_model)
        if candidate.is_absolute():
            return candidate.resolve()
        for base in (cfg.scene_dir, cfg.scene_root_dir, cfg.workspace, Path.cwd()):
            resolved = (base / candidate).resolve()
            if resolved.is_file():
                return resolved
        return (cfg.scene_dir / candidate).resolve()

    model_dir = cfg.sqldb_dir / "model"
    candidates = (
        model_dir / "devices.db",
        model_dir / "device.db",
        model_dir / "devices.sqlite3",
        model_dir / "device.sqlite3",
    )
    for path in candidates:
        if path.is_file():
            return path.resolve()
    return candidates[0].resolve()


def read_model_database(model_path: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[str]]]:
    """只读加载设备模型库，同时兼容 RTDB 编码格式（rtdb_data_*）与标准 SQLite 普通表格式。"""
    if not model_path.is_file():
        raise FileNotFoundError(f"设备模型库不存在：{model_path}")

    tables_rows: dict[str, list[dict[str, Any]]] = {}
    tables_columns: dict[str, list[str]] = {}
    with closing(sqlite3.connect(model_path.as_uri() + "?mode=ro", uri=True, timeout=10)) as src:
        src.execute("PRAGMA temp_store=MEMORY")
        src.execute("BEGIN")
        raw_tables = {
            r[0]
            for r in src.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*'"
            )
        }

        if {"rtdb_schema_tables", "rtdb_schema_columns"} <= raw_tables:
            cols_by_table: dict[str, list[tuple[int, str]]] = defaultdict(list)
            for tbl_name, ordinal, eng_name in src.execute(
                "SELECT table_name, ordinal, eng_name FROM rtdb_schema_columns ORDER BY table_name, ordinal"
            ):
                cols_by_table[str(tbl_name)].append((int(ordinal), str(eng_name)))

            for (table,) in src.execute("SELECT table_name FROM rtdb_schema_tables ORDER BY ordinal"):
                table_name = str(table)
                if table_name in SKIP_MODEL_TABLES:
                    continue
                data_table = f"rtdb_data_{table_name}"
                if data_table not in raw_tables:
                    continue
                fields = cols_by_table.get(table_name, [])
                keys = [name for _, name in fields]
                if "idx" not in keys or ("name" not in keys and table_name not in EXTENSIONS):
                    continue
                _quote_table(table_name)
                col_sql = ", ".join(f'"c{ordinal}"' for ordinal, _ in fields)
                rows = [
                    dict(zip(keys, row))
                    for row in src.execute(f'SELECT {col_sql} FROM "{data_table}" ORDER BY _pos')
                ]
                tables_rows[table_name] = rows
                tables_columns[table_name] = keys
        else:
            for table_name in sorted(raw_tables):
                if table_name in SKIP_MODEL_TABLES or table_name.startswith(("rtdb_", "_")):
                    continue
                info = src.execute(f'PRAGMA table_info("{table_name}")').fetchall()
                keys = [str(r[1]) for r in info]
                if "idx" not in keys or ("name" not in keys and table_name not in EXTENSIONS):
                    continue
                _quote_table(table_name)
                col_sql = ", ".join(_quote_col(k) for k in keys)
                rows = [
                    dict(zip(keys, row))
                    for row in src.execute(f'SELECT {col_sql} FROM "{table_name}" ORDER BY idx')
                ]
                tables_rows[table_name] = rows
                tables_columns[table_name] = keys

    if not tables_rows:
        raise ValueError(f"模型库 {model_path} 中未找到包含 idx/name 的合法设备表")
    return tables_rows, tables_columns


def _fallback_profile_for_table(table_name: str, model_columns: list[str]) -> DeviceMeasProfile:
    """当某张模型设备表未在 devices.meas 中声明时的安全兜底配置。"""
    col_set = set(model_columns)
    metrics: list[FieldSpec] = [
        FieldSpec("p", "yc", "有功功率", "kW"),
        FieldSpec("run", "yx", "运行状态"),
        FieldSpec("fault", "yx", "故障状态"),
    ]
    controls: list[FieldSpec] = [FieldSpec("run_stat", "yk", "启停控制")]
    for ctrl, chn in (
        ("p_set", "有功设定"),
        ("q_set", "无功设定"),
        ("v_set", "电压设定"),
        ("i_set", "电流设定"),
        ("flow_set", "流量设定"),
    ):
        if ctrl in col_set:
            metrics.append(FieldSpec(f"{ctrl}_readback", "yc", f"{chn}回读"))
            controls.append(FieldSpec(ctrl, "yt", chn))
    metrics.sort(key=lambda item: metric_order((item.name, item.kind)))
    controls.sort(key=lambda item: control_order((item.name, item.kind)))
    return DeviceMeasProfile(
        table_name=table_name,
        chn_name=table_name,
        metrics=tuple(metrics),
        controls=tuple(controls),
    )


class _MeasSchemaCatalog:
    """将 devices.meas 中的中文表名、量测中文名及状态菜单提示写入 RTDB 嵌入元数据。"""

    _METRIC_SUFFIX_LABELS = (
        ("", ""),
        ("_qual", "状态"),
        ("_pre", "前值"),
        ("_time", "时标"),
        ("_notuse", "禁用"),
        ("_weight", "权重"),
        ("_rtu", "RTU"),
        ("_pnt", "点号"),
        ("_max", "上限"),
        ("_min", "下限"),
    )
    _CTRL_SUFFIX_LABELS = (
        ("", ""),
        ("_cmd_time", "下发时标"),
        ("_cmd_status", "执行状态"),
        ("_cmd_ack_time", "回执时标"),
        ("_cmd_notuse", "控制禁用"),
        ("_cmd_rtu", "控调RTU"),
        ("_cmd_pnt", "控调点号"),
        ("_cmd_max", "控调上限"),
        ("_cmd_min", "控调下限"),
    )

    def __init__(self, table_layouts: list[tuple[Any, ...]], profiles: dict[str, DeviceMeasProfile]):
        self._layouts = {item[0]: (item[1], item[2]) for item in table_layouts}
        self._profiles = profiles

    def names(self) -> list[str]:
        return list(self._layouts.keys())

    def get(self, table_name: str) -> dict[str, Any]:
        metrics, controls = self._layouts.get(table_name, ((), ()))
        profile = self._profiles.get(table_name)
        metric_specs = {fs.name: fs for fs in profile.metrics} if profile else {}
        ctrl_specs = {fs.name: fs for fs in profile.controls} if profile else {}

        columns: list[dict[str, Any]] = [
            {"eng_name": "idx", "chn_name": "设备编号", "data_type": "int"},
            {"eng_name": "name", "chn_name": "设备名称", "data_type": "str"},
        ]
        for attr, kind in metrics:
            fs = metric_specs.get(attr)
            base_label = (fs.chn_name if fs and fs.chn_name else attr)
            unit_suffix = f"({fs.unit})" if fs and fs.unit else ""
            for suffix, s_label in self._METRIC_SUFFIX_LABELS:
                col_name = f"{attr}{suffix}"
                entry: dict[str, Any] = {
                    "eng_name": col_name,
                    "chn_name": f"{base_label}{unit_suffix}" if not suffix else f"{base_label}{s_label}",
                }
                if suffix == "_qual":
                    entry["data_type"] = "int"
                    entry["disp_type"] = QUAL_DISP_TYPE
                    entry["disp_menu"] = QUAL_DISP_MENU
                columns.append(entry)

        for attr, kind in controls:
            fs = ctrl_specs.get(attr)
            base_label = (fs.chn_name if fs and fs.chn_name else attr)
            unit_suffix = f"({fs.unit})" if fs and fs.unit else ""
            for suffix, s_label in self._CTRL_SUFFIX_LABELS:
                col_name = f"{attr}{suffix}"
                entry = {
                    "eng_name": col_name,
                    "chn_name": f"{base_label}{unit_suffix}" if not suffix else f"{base_label}{s_label}",
                }
                if suffix == "_cmd_status":
                    entry["data_type"] = "int"
                    entry["disp_type"] = CTRL_STATUS_DISP_TYPE
                    entry["disp_menu"] = CTRL_STATUS_DISP_MENU
                columns.append(entry)

        return {
            "head": {"chn_name": profile.chn_name if profile and profile.chn_name else table_name},
            "columns": columns,
        }


def _sync_rtdb_with_profiles(con: sqlite3.Connection, profiles: dict[str, DeviceMeasProfile]) -> list[str]:
    discovered = discover_device_table_layouts(con)
    dev_tables = [t for t, *_ in discovered]
    catalog = _MeasSchemaCatalog(discovered, profiles)
    sync_embedded_schema(con, catalog=catalog, include_tables=dev_tables)
    return dev_tables


def _create_device_table(con: sqlite3.Connection, profile: DeviceMeasProfile) -> None:
    """按 devices.meas 定义创建单张设备宽表（每组量测/控调均含 rtu 与 pnt 关联字段）。"""
    quoted = _quote_table(profile.table_name)
    defs = ["idx INTEGER PRIMARY KEY", "name TEXT NOT NULL"]
    for fs in profile.metrics:
        for col, col_type, default in measurement_columns(fs.name, fs.kind):
            defs.append(f'"{col}" {col_type}{default}')
    for fs in profile.controls:
        for col, col_type, default in control_columns(fs.name, fs.kind):
            defs.append(f'"{col}" {col_type}{default}')
    con.execute(f"CREATE TABLE {quoted} ({', '.join(defs)})")


def _resolve_field_limits(fs: FieldSpec, raw_row: dict[str, Any]) -> tuple[float | None, float | None]:
    """解析单条量测/控调的上下限：优先取模型行对应 min_field/max_field，其次取 devices.meas 静态 min/max。"""
    lo = _finite_number(raw_row.get(fs.min_field)) if fs.min_field else None
    hi = _finite_number(raw_row.get(fs.max_field)) if fs.max_field else None
    if lo is None:
        lo = fs.min_value
    if hi is None:
        hi = fs.max_value
    if lo is not None and hi is not None and hi > lo:
        return lo, hi
    return None, None


def _insert_device_rows(
    con: sqlite3.Connection,
    profile: DeviceMeasProfile,
    rows: list[tuple[int, str, dict[str, Any]]],
) -> int:
    """向设备宽表写入设备记录（每条记录即一个设备），并按需填入有效限值。"""
    if not rows:
        return 0
    quoted = _quote_table(profile.table_name)
    limit_specs: list[tuple[FieldSpec, str, str]] = []
    for fs in profile.metrics:
        if fs.min_field or fs.max_field or (fs.min_value is not None and fs.max_value is not None):
            limit_specs.append((fs, f"{fs.name}_min", f"{fs.name}_max"))
    for fs in profile.controls:
        if fs.min_field or fs.max_field or (fs.min_value is not None and fs.max_value is not None):
            limit_specs.append((fs, f"{fs.name}_cmd_min", f"{fs.name}_cmd_max"))

    if not limit_specs:
        con.executemany(
            f"INSERT INTO {quoted}(idx, name) VALUES(?, ?)",
            [(idx, name) for idx, name, _ in rows],
        )
        return len(rows)

    extra_cols: list[str] = []
    for _, c_min, c_max in limit_specs:
        extra_cols.extend((c_min, c_max))
    col_sql = ", ".join(["idx", "name"] + [_quote_col(c) for c in extra_cols])
    placeholders = ", ".join("?" for _ in range(2 + len(extra_cols)))
    payload = []
    for idx, name, raw_row in rows:
        values: list[Any] = [idx, name]
        for fs, _, _ in limit_specs:
            lo, hi = _resolve_field_limits(fs, raw_row)
            values.extend((lo, hi))
        payload.append(tuple(values))
    con.executemany(f"INSERT INTO {quoted}({col_sql}) VALUES({placeholders})", payload)
    return len(payload)


def generate_scdfe_d(
    model_path: str | Path,
    output_path: str | Path,
    meas_path: str | Path,
    *,
    force: bool = False,
    auto_init_meas: bool = False,
    workspace_root: str | Path | None = None,
    bind_source: bool = False,
    source_database: str | Path | None = None,
    rtu_id: int | None = None,
) -> dict[str, Any]:
    """根据模型库与 devices.meas（JSON）生成完整合法的 scdfe_d.db。"""
    model_file = Path(model_path).resolve()
    target_file = Path(output_path).resolve()
    meas_file = Path(meas_path).resolve()
    target_file.parent.mkdir(parents=True, exist_ok=True)

    meas_created = False
    if not meas_file.is_file():
        if auto_init_meas:
            write_default_meas_file(meas_file, force=False)
            meas_created = True
        else:
            raise FileNotFoundError(
                f"设备量测定义文件不存在：{meas_file}（可先执行 --init-meas 生成默认模板）"
            )

    if not force and any(
        Path(str(target_file) + suffix).exists()
        for suffix in ("", "-wal", "-shm", "-journal")
    ):
        raise FileExistsError(f"目标数据库已存在，拒绝覆盖：{target_file}（如需覆盖请显式添加 --force）")

    loaded_profiles = load_meas_definitions(meas_file)
    tables_rows, tables_columns = read_model_database(model_file)

    parent_names: dict[tuple[str, int], str] = {}
    ordered_primary_tables = [t for t in tables_rows if t not in EXTENSIONS]
    ordered_ext_tables = [t for t in EXTENSIONS if t in tables_rows]

    active_profiles: dict[str, DeviceMeasProfile] = {}
    fallback_tables: list[str] = []
    summary_tables: list[dict[str, Any]] = []
    total_devices = 0
    total_groups = {"yc": 0, "yx": 0, "yk": 0, "yt": 0}

    with tempfile.TemporaryDirectory(prefix=".gen-scdfe-d-", dir=target_file.parent) as tmp_dir:
        staged_path = Path(tmp_dir) / target_file.name
        with closing(sqlite3.connect(staged_path, timeout=30)) as con:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("PRAGMA temp_store=MEMORY")
            con.execute("PRAGMA synchronous=NORMAL")
            con.execute("PRAGMA journal_mode=WAL")
            with con:
                con.execute("BEGIN IMMEDIATE")

                def build_table(table_name: str, prepared_rows: list[tuple[int, str, dict[str, Any]]], *, is_primary: bool) -> None:
                    nonlocal total_devices
                    profile = loaded_profiles.get(table_name)
                    if profile is None:
                        profile = _fallback_profile_for_table(table_name, tables_columns[table_name])
                        fallback_tables.append(table_name)
                    active_profiles[table_name] = profile
                    _create_device_table(con, profile)
                    inserted = _insert_device_rows(con, profile, prepared_rows)
                    if is_primary:
                        total_devices += inserted
                    yc_cnt = sum(1 for fs in profile.metrics if fs.kind == "yc")
                    yx_cnt = sum(1 for fs in profile.metrics if fs.kind == "yx")
                    yk_cnt = sum(1 for fs in profile.controls if fs.kind == "yk")
                    yt_cnt = sum(1 for fs in profile.controls if fs.kind == "yt")
                    total_groups["yc"] += yc_cnt
                    total_groups["yx"] += yx_cnt
                    total_groups["yk"] += yk_cnt
                    total_groups["yt"] += yt_cnt
                    summary_tables.append(
                        {
                            "table": table_name,
                            "chn_name": profile.chn_name,
                            "devices": inserted,
                            "yc": yc_cnt,
                            "yx": yx_cnt,
                            "yk": yk_cnt,
                            "yt": yt_cnt,
                            "columns": 2 + (yc_cnt + yx_cnt) * 10 + (yk_cnt + yt_cnt) * 9,
                        }
                    )

                # 1. 创建主设备宽表并写入设备记录
                for table_name in ordered_primary_tables:
                    prepared_rows: list[tuple[int, str, dict[str, Any]]] = []
                    for item in sorted(tables_rows[table_name], key=lambda r: int(r["idx"])):
                        idx = int(item["idx"])
                        name = "" if item.get("name") is None else str(item["name"])
                        parent_names[(table_name, idx)] = name
                        prepared_rows.append((idx, name, item))
                    build_table(table_name, prepared_rows, is_primary=True)

                # 2. 创建扩展设备宽表并按外键关联父设备名称
                for table_name in ordered_ext_tables:
                    parent_table, fk_col = EXTENSIONS[table_name]
                    prepared_rows = []
                    for item in sorted(tables_rows[table_name], key=lambda r: int(r["idx"])):
                        idx = int(item["idx"])
                        parent_idx = int(item[fk_col])
                        owner_name = parent_names.get((parent_table, parent_idx))
                        if owner_name is None:
                            raise ValueError(
                                f"扩展表 {table_name}[{idx}] 引用的父设备 {parent_table}[{parent_idx}] 不存在"
                            )
                        prepared_rows.append((idx, owner_name, item))
                    build_table(table_name, prepared_rows, is_primary=False)

                # 3. 创建 devices.meas 中声明的独立补充表（如 Environment 环境气象表，不依赖模型库存在）
                for table_name, profile in loaded_profiles.items():
                    if table_name in active_profiles or not profile.always_create:
                        continue
                    prepared_rows = [
                        (r_idx, r_name, {"idx": r_idx, "name": r_name})
                        for r_idx, r_name in profile.default_rows
                    ]
                    build_table(table_name, prepared_rows, is_primary=True)

                # 4. 写入 RTDB 内置元数据（含 devices.meas 中文名与状态菜单）与 scdfe_d 库标识
                _sync_rtdb_with_profiles(con, active_profiles)
                con.execute(f"PRAGMA application_id={APPLICATION_ID}")
                con.execute(f"PRAGMA user_version={SCHEMA_USER_VERSION}")

            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            con.execute("PRAGMA journal_mode=DELETE")
            integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise ValueError(f"生成的数据库完整性检查失败：{integrity}")

        validation = validate_database(staged_path)
        if not validation["valid"]:
            raise ValueError(validation["message"])

        if force:
            sidecar_locked = False
            for suffix in ("-wal", "-shm", "-journal"):
                sidecar = Path(str(target_file) + suffix)
                if sidecar.exists():
                    try:
                        sidecar.unlink(missing_ok=True)
                    except OSError as exc:
                        if isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in {5, 32, 33}:
                            sidecar_locked = True
                        else:
                            raise
            replaced = False
            if not sidecar_locked:
                try:
                    os.replace(staged_path, target_file)
                    replaced = True
                except OSError as exc:
                    if not (isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in {5, 32, 33}):
                        raise
            if not replaced:
                # Windows 下若目标库正被运行中的 scdfe_d / scada_portal 打开，回退 SQLite 在线事务热替换
                with closing(sqlite3.connect(staged_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10.0)) as src_con:
                    src_con.execute("PRAGMA busy_timeout=10000")
                    with closing(sqlite3.connect(str(target_file), timeout=10.0, isolation_level=None)) as dst_con:
                        dst_con.execute("PRAGMA busy_timeout=10000")
                        dst_con.execute("BEGIN IMMEDIATE")
                        dst_con.execute("ROLLBACK")
                        src_con.backup(dst_con, pages=128, sleep=0.05)
                        try:
                            dst_con.execute("PRAGMA wal_checkpoint(PASSIVE)")
                        except sqlite3.Error:
                            pass
        else:
            os.link(staged_path, target_file)

    bind_result = None
    if bind_source:
        root = Path(workspace_root).resolve() if workspace_root is not None else target_file.parent
        store = DeviceStore(target_file, workspace_root=root)
        try:
            src_arg = str(source_database) if source_database is not None else None
            bind_result = store.sync_bindings_from_source(
                scope="all",
                rtu_id=rtu_id,
                dry_run=False,
                source_database=src_arg,
            )
        finally:
            store.close()

    result: dict[str, Any] = {
        "model": str(model_file),
        "meas_file": str(meas_file),
        "meas_created": meas_created,
        "output": str(target_file),
        "device_tables": len(summary_tables),
        "primary_devices": total_devices,
        "measurement_groups": total_groups,
        "fallback_tables": fallback_tables,
        "validation": validation,
        "tables": summary_tables,
    }
    if bind_result is not None:
        result["bind_source"] = bind_result
    return result


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="根据 sqldb/model/devices.db（或 device.db）及 model/devices.meas 生成设备宽表库 sqldb/scada/scdfe_d.db"
    )
    app_config.add_config_arguments(parser, include_server=False)
    parser.add_argument(
        "--meas",
        type=Path,
        default=None,
        help="设备量测定义 JSON 文件路径（默认查找 <scene_dir>/model/devices.meas，如 D:\\codex\\workspace\\qinling\\realtime\\model\\devices.meas）",
    )
    parser.add_argument(
        "--init-meas",
        action="store_true",
        help="生成标准默认 devices.meas（JSON 格式）并退出；可配合 --force 覆盖已有文件",
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=None,
        help="模型库路径（默认自动查找 <scene_dir>/sqldb/model/devices.db 或 device.db）",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="输出 scdfe_d.db 路径（默认 <scene_dir>/sqldb/scada/scdfe_d.db）",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="允许覆盖已存在的目标文件（默认拒绝覆盖以防误删）",
    )
    parser.add_argument(
        "--bind-source",
        action="store_true",
        help="生成后自动按 <Table>.<Device>.<attr> 规范从 scdfe_c.db 回填匹配的 rtu/pnt 绑定",
    )
    parser.add_argument(
        "--source",
        type=str,
        default=None,
        help="配合 --bind-source 使用，指定源 scdfe_c 数据库的工作区相对路径",
    )
    parser.add_argument(
        "--rtu",
        type=int,
        default=None,
        help="配合 --bind-source 使用，仅同步指定 RTU 编号的测点",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    cfg = app_config.resolve_config(
        workspace=args.workspace,
        runtime=args.runtime,
        scene=args.scene,
    )

    model_path = resolve_model_path(cfg, args.model)
    meas_path, meas_exists = resolve_meas_path(cfg, model_path, args.meas)

    if args.init_meas:
        try:
            written = write_default_meas_file(meas_path, force=args.force)
        except (FileExistsError, OSError) as exc:
            parser.exit(1, f"生成 devices.meas 失败：{exc}\n")
        print(json.dumps({"meas_file": str(written), "status": "created"}, ensure_ascii=False, indent=2))
        return 0

    if args.output is not None:
        output_path = args.output if args.output.is_absolute() else (cfg.scene_dir / args.output).resolve()
    else:
        output_path = (cfg.scada_db_dir / "scdfe_d.db").resolve()

    # 若未显式指定 --meas 且默认路径不存在，自动初始化一份标准 devices.meas 便于后续直接修改
    auto_init = args.meas is None and not meas_exists
    try:
        result = generate_scdfe_d(
            model_path,
            output_path,
            meas_path,
            force=args.force,
            auto_init_meas=auto_init,
            workspace_root=cfg.workspace,
            bind_source=args.bind_source,
            source_database=args.source,
            rtu_id=args.rtu,
        )
    except (FileExistsError, FileNotFoundError, OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"生成 scdfe_d.db 失败：{exc}\n")

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
