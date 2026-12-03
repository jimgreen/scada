"""南极秦岭站 SCADA 运维专家 MCP Prompts 模板集合。"""
from __future__ import annotations

from scada_mcp.protocol import McpServer, PromptDef


def register_prompts(server: McpServer) -> None:
    """向 MCP 服务端注册 5 个极地微电网场景提示词模板。"""

    def _shift_handover(args: dict[str, str]) -> list[dict]:
        shift = args.get("shift") or "当前班次"
        hours = args.get("hours") or "12"
        text = (
            f"请作为南极秦岭站综合能源微电网值班工程师，为「{shift}」生成一份严谨、数据真实的交接班巡检报告。\n"
            f"执行步骤：\n"
            f"1. 调用 `scada_get_overview` 和 `scada_get_polar_cockpit(hours={hours})` 获取全站发用电功率、绿电占比、累计节油、储能 SOC、储氢压力与极地孤网自持时长。\n"
            f"2. 调用 `scada_get_alarms` 与 `scada_manage_maintenance(action='list')` 核查未确认高优告警与当前挂牌检修设备。\n"
            f"3. 调用 `scada_get_comm_status` 与 `scada_get_comm_completeness(days=7)` 检查各 RTU 在线状态、错帧和近 7 天采样完整率。\n"
            f"4. 调用 `scada_get_analytics(hours=24)` 核查风电场单机性能比（PR）劣化预警及 8 套储能最大 ΔSOC 均衡状态。\n"
            f"5. 调用 `scada_get_control_audit(limit=20)` 汇总本班次控调与改限留痕。\n"
            f"输出要求：用中文结构化 Markdown 输出（运行总览、关键异常与挂牌、通信与设备健康、交接注意事项），"
            f"严格引用工具返回的真实数据，缺失传感器或空白时段必须如实写「未接入/无记录」，严禁编造数字。"
        )
        return [{"role": "user", "content": {"type": "text", "text": text}}]

    server.register_prompt(
        PromptDef(
            name="polar_shift_handover",
            description="生成南极秦岭站值班交接班巡检报告（串联总览、告警、通信完整率、风机劣化与审计流水）。",
            arguments=[
                {"name": "shift", "description": "班次名称（如 早班/夜班/2026-12-03 值班）", "required": False},
                {"name": "hours", "description": "回顾时长（小时，默认 12）", "required": False},
            ],
            handler=_shift_handover,
        )
    )

    def _troubleshoot(args: dict[str, str]) -> list[dict]:
        symptom = args.get("symptom") or "通信异常或批量告警"
        text = (
            f"现场反馈异常现象：「{symptom}」。请按秦岭站 SCADA 标准排障链路逐层定位根因：\n"
            f"1. 调用 `scada_get_alarms` 查看活动告警，判断是否为单台设备越限还是整台 RTU 批量通信告警。\n"
            f"2. 调用 `scada_get_comm_status` 检查各 RTU 在线率、通道错帧与最近心跳时间。\n"
            f"3. 针对疑似异常 RTU，调用 `scada_get_comm_points` 核查 YC/YX 原始值、质量字和刷新时标，再调用 `scada_get_comm_completeness(days=14)` 确认丢数起止日期。\n"
            f"4. 调用 `scada_search_logs(level='error')` 检索对应时间窗口内的报错与报文日志。\n"
            f"5. 给出清晰的根因判断、影响设备清单和可执行处置建议（严禁未经用户确认擅自下发控调）。"
        )
        return [{"role": "user", "content": {"type": "text", "text": text}}]

    server.register_prompt(
        PromptDef(
            name="troubleshoot_alarm_or_comm",
            description="告警风暴与 RTU 通信中断的标准 4 步排障引导。",
            arguments=[
                {"name": "symptom", "description": "观察到的异常现象或设备/RTU 名称", "required": False},
            ],
            handler=_troubleshoot,
        )
    )

    def _wind_diagnosis(args: dict[str, str]) -> list[dict]:
        hours = args.get("hours") or "24"
        text = (
            f"请对南极秦岭站 11 台风机进行功率曲线劣化与单机性能诊断（分析窗口：近 {hours} 小时）：\n"
            f"1. 调用 `scada_get_analytics(hours={hours})` 读取 `wind_degradation` 中的全风场均值性能比（PR）、健康评价与 11 台单机明细。\n"
            f"2. 结合 `scada_weather_control(action='get')` 确认当前风速、气温、叶片覆冰等级，区分「气象覆冰/低风速」与「机械/变流器异常劣化」。\n"
            f"3. 对标记为「关注」或「劣化预警」的重点风机，调用 `scada_get_device_detail` 与 `scada_get_device_trend(compare='prev_day')` 复核单机测点质量、越限与昨日对比曲线。\n"
            f"4. 按优先级输出排查建议清单。"
        )
        return [{"role": "user", "content": {"type": "text", "text": text}}]

    server.register_prompt(
        PromptDef(
            name="wind_degradation_diagnosis",
            description="风电场功率曲线劣化、单机性能比（PR）与覆冰耦合诊断。",
            arguments=[
                {"name": "hours", "description": "分析时长（小时，6/12/24，默认 24）", "required": False},
            ],
            handler=_wind_diagnosis,
        )
    )

    def _weather_drill(args: dict[str, str]) -> list[dict]:
        preset = args.get("preset") or "blizzard"
        text = (
            f"请基于南极极端天气场景（预设：{preset}）进行保供压力分析与演练评估：\n"
            f"1. 先调用 `scada_weather_control(action='get')` 和 `scada_get_polar_cockpit(hours=6)` 记录当前现场实测气象（标注 6 项传感器的实测覆盖率）、实时负荷、电池 SOC、孤网自持时长与储氢余量。\n"
            f"2. 分析在 `{preset}` 极端工况下（参考预设参数与当前保供余量）的风电覆冰降容、光伏积雪遮挡、电储低温容量折减、站区采暖增荷以及柴发启机备载需求。\n"
            f"3. 如需真实切换大屏至推演模式，必须先征得操作员同意后再调用 `scada_weather_control(action='update', mode='simulation', preset='{preset}')`，演练结束后务必提醒调用 `restore_measured` 还原实测。"
        )
        return [{"role": "user", "content": {"type": "text", "text": text}}]

    server.register_prompt(
        PromptDef(
            name="extreme_weather_drill",
            description="南极暴雪/极夜/强下降风极端天气保供推演与风险评估。",
            arguments=[
                {
                    "name": "preset",
                    "description": "极端工况预设（polar_summer / polar_night / blizzard / katabatic / mild_cold）",
                    "required": False,
                },
            ],
            handler=_weather_drill,
        )
    )

    def _monthly_review(args: dict[str, str]) -> list[dict]:
        month = args.get("month") or ""
        target_desc = f"{month} 月" if month else "当月（或最近有数据月份）"
        text = (
            f"请为南极秦岭站编写 {target_desc} 综合能源运行复盘报告：\n"
            f"1. 调用 `scada_get_statistics(period='month', date='{month}', compare='prev_year')` 获取逐日发用电明细、绿电占比、累计节油与去年同期同比涨跌（若去年无记录须如实说明）。\n"
            f"2. 调用 `scada_list_monthly_archives` 检查该月是否已生成 A4 归档月报；如已归档可读取摘要复核完整率与月度告警总数。\n"
            f"3. 调用 `scada_get_analytics(hours=24)` 补充风电性能比与储能/氢能运行健康评价。\n"
            f"4. 输出可直接用于科考站月度例会的精炼总结（能源结构、绿电与节油成效、薄弱环节与下月运行建议）。"
        )
        return [{"role": "user", "content": {"type": "text", "text": text}}]

    server.register_prompt(
        PromptDef(
            name="monthly_energy_review",
            description="月度发电量、绿电占比、跨年同比与节油运行复盘。",
            arguments=[
                {"name": "month", "description": "月份（YYYY-MM，留空表示当月）", "required": False},
            ],
            handler=_monthly_review,
        )
    )
