"""SCADA 工程全局默认工作区（workspace）与场景（scene）配置模块。

所有入口程序（scada_portal、scada_mcp、scdfe_d 及 tools 脚本）与业务服务均从此模块
读取默认配置，严禁在各业务代码中硬编码路径或场景名称。

配置优先级（由高到低）：
1. 命令行显式参数：`--workspace` / `--workspace-root`、`--runtime` / `--runtime-name`、`--scene` / `--scene-name`
2. 环境变量：`SCDFE_WORKSPACE_ROOT`、`SCDFE_RUNTIME_NAME`、`SCDFE_SCENE_NAME`
3. 本文件 `config.py` 中的默认配置值
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

# 工作区根目录（默认指向仓库同级目录 ../workspace，可按部署环境直接修改）
WORKSPACE_ROOT: Path = Path(__file__).resolve().parent.parent / "workspace"

# 默认运行态名称（如 realtime / simulation）
RUNTIME_NAME: str = "realtime"

# 默认场景名称（如 qinling）
SCENE_NAME: str = "qinling"


def get_workspace_config() -> dict[str, Any]:
    """返回当前 config.py 中的工作区、运行态与场景配置快照。"""
    return {
        "workspace_root": Path(WORKSPACE_ROOT).resolve(),
        "runtime_name": str(RUNTIME_NAME),
        "scene_name": str(SCENE_NAME),
    }


def __getattr__(name: str) -> Any:
    """提供 WORKSPACE / RUNTIME / SCENE 动态别名，确保修改主配置项后始终同步。"""
    if name == "WORKSPACE":
        return WORKSPACE_ROOT
    if name == "RUNTIME":
        return RUNTIME_NAME
    if name == "SCENE":
        return SCENE_NAME
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
