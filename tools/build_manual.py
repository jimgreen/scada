"""南极秦岭站综合能量管理系统（SCADA）软件说明书构建工具。

将 docs/manual_shots/*.jpg（21 张全功能实景图 + 32 张示例教学逐步骤实景图，共 53 张）
以 Base64 Data URI 离线内嵌，生成两份完全自包含的正式文档至 docs/ 目录：
1. docs/scada_software_manual.html  —— 独立离线 HTML（支持在线阅读、侧栏目录与直接下载）
2. docs/scada_software_manual.pdf   —— 基于本机 Chrome/Edge 无头打印生成的 A4 矢量 PDF
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.workspace_paths import add_workspace_arguments, resolve_workspace_args
DOCS_DIR = ROOT / "docs"
SHOTS_DIR = DOCS_DIR / "manual_shots"
HTML_PATH = DOCS_DIR / "scada_software_manual.html"
PDF_PATH = DOCS_DIR / "scada_software_manual.pdf"


def _embed_img(filename: str, alt: str) -> str:
    """将单张真实截图编码为离线 Base64 img 标签。"""
    fp = SHOTS_DIR / filename
    if not fp.is_file():
        return f'<div class="callout warn">缺少截图文件：<code>{filename}</code>（请先执行 <code>node tools/capture_manual_shots.mjs</code>）</div>'
    b64 = base64.b64encode(fp.read_bytes()).decode("ascii")
    return f'<img src="data:image/jpeg;base64,{b64}" alt="{alt}" loading="lazy" />'


def shot_figure(filename: str, caption: str) -> str:
    """生成章节功能说明用的大图块。"""
    fp = SHOTS_DIR / filename
    if not fp.is_file():
        return f'<div class="callout warn">缺少截图文件：<code>{filename}</code></div>'
    return (
        '<figure class="shot-fig">'
        f"{_embed_img(filename, caption)}"
        f"<figcaption>{caption}</figcaption>"
        "</figure>"
    )


def render_lab_section(
    lab_id: str,
    title: str,
    tag: str,
    intro: str,
    steps: list[tuple[str, str, str, str]],
    expect: str,
) -> str:
    """渲染一个“每一步都带独立实景截图”的实战示例教学卡片。

    steps 每项格式为：(步骤标题, 操作说明 HTML, 截图文件名, 截图说明)
    """
    blocks: list[str] = []
    for idx, (st_title, st_body, img_file, img_cap) in enumerate(steps, 1):
        blocks.append(
            '<div class="step-item">'
            '<div class="step-head">'
            f'<span class="step-num">第 {idx} 步</span>'
            f'<strong class="step-title">{st_title}</strong>'
            "</div>"
            f'<p class="step-desc">{st_body}</p>'
            '<figure class="shot-fig step-fig">'
            f"{_embed_img(img_file, img_cap)}"
            f"<figcaption>{img_cap}</figcaption>"
            "</figure>"
            "</div>"
        )
    return (
        f'<section class="lab-card" id="{lab_id}">'
        '<div class="lab-head">'
        f"<strong>{title}</strong>"
        f'<span class="lab-tag">{tag}</span>'
        "</div>"
        f'<p class="lab-intro">{intro}</p>'
        f'<div class="step-list">{"".join(blocks)}</div>'
        f'<div class="lab-expect"><strong>怎么算做成了：</strong>{expect}</div>'
        "</section>"
    )


def build_labs_html() -> str:
    """构建第 5 章全部 8 个实战示例教学（共 32 步，每步均配独立真实操作截图）。"""
    labs = [
        render_lab_section(
            lab_id="lab-1",
            title="示例 1：年/月/日逐层查电量、跨年同期对比、桑基流向与月报归档",
            tag="统计归档 · 5 步",
            intro="月底或年底要做发电量台账，想先看全年大盘，再一层层点进去查具体某天每小时发了多少电、对比去年同期涨跌，最后把整月 A4 运行归档报表存下来，按下面 5 步走就行。",
            steps=[
                (
                    "进入统计报表，先看「按年」全年柱状图",
                    "打开监控门户 <code>http://127.0.0.1:8981/</code>，直接按键盘 <code>0</code>（或点左侧「监控大屏 → 统计报表」）。点顶部周期栏的 <strong>「按年」</strong>，就能看到今年 12 个月每个月发了多少风、光、柴、储电量，没跑采集的月份表里老老实实显示 <code>—</code>。",
                    "lab1_s1_year.jpg",
                    "图 5-1（第 1 步）切换「按年」查看全年 12 个月电量对比与明细表",
                ),
                (
                    "直接点有数据的月份，下钻到「按月」逐日视图",
                    "不用再手工选日期，直接在图里点一下有柱子的月份（比如 <code>12月</code>），或者点下面表格里对应那一行，页面会自动钻进该月的 <strong>「按月」</strong> 视图，把当月每天的电量摊开。",
                    "lab1_s2_month.jpg",
                    "图 5-2（第 2 步）下钻至「按月」视图，查看当月逐日发电、负荷与绿电占比",
                ),
                (
                    "再点具体某天进「按日」，切换「峰荷绿电」看双轴走势",
                    "继续点一下某一天（如 <code>12-02</code>）钻进 24 小时逐时表；再点上面图例栏的 <strong>「峰荷绿电」</strong>，左轴看每小时峰值发电和峰值负荷（kW），右轴同步看绿电占比和储能 SOC（%），高峰低谷一眼就能对上。",
                    "lab1_s3_day_peak.jpg",
                    "图 5-3（第 3 步）下钻至「按日」并切到「峰荷绿电」双 Y 轴联动曲线",
                ),
                (
                    "切「能流桑基」查电量去向，点「导出 CSV」留底",
                    "点一下 <strong>「能流桑基」</strong>，左边列着风电、光伏、柴发、储能放电，右边列着常规负荷和制氢耗电，线条越粗代表电量越多。核对没问题后，点右上角高亮框出来的 <strong>「导出 CSV」</strong>，直接用 Excel 打开就是带合计行的成品表。",
                    "lab1_s4_sankey_csv.jpg",
                    "图 5-4（第 4 步）切换「能流桑基」核对去向，并从右上角「导出 CSV」导出台账",
                ),
                (
                    "勾「同期对比」看跨年涨跌，点「月报归档」一键预览与下载 A4 月报",
                    "勾上工具栏 <strong>「同期对比」</strong>，指标条立即给出去年同期发电/用电/绿电同比涨跌（无去年数据时明确显示「去年同期无记录」），图表叠加去年同期总发电紫色虚线；点击 <strong>「月报归档」</strong> 打开归档管理窗，可查看系统自动归档的已完结历史月，也可手动选择任意月份「立即归档」，直接在线预览或下载 A4 打印版 HTML 与 CSV。",
                    "lab1_s5_monthly_archive.jpg",
                    "图 5-5（第 5 步）开启跨年同期对比，并在「月度运行报表归档」弹窗中一键归档与下载 A4 月报",
                ),
            ],
            expect="年、月、日三层总账完全一致；跨年同期无数据时不造假；月报归档弹窗准确列出总发电、总用电、完整率与历史告警数，并支持一键预览/下载 A4 HTML 与 CSV。",
        ),
        render_lab_section(
            lab_id="lab-2",
            title="示例 2：现场缺气温表时单补一个数，顺手演练「暴雪覆冰」怎么保供",
            tag="极地气象 · 4 步",
            intro="南极现场有时风速仪和辐照仪在线，但气温表没接上；或者预报明天要刮大暴雪，想提前算算风机降容和电储保暖压力。下面 4 步教你只补缺的那一项，不覆盖已有实测。",
            steps=[
                (
                    "点顶栏右上角气象胶囊，打开配置弹窗",
                    "在门户任意页面，点顶部右侧显示风速气温的小胶囊（例如 <code>--°C · 10.2m/s</code>），会弹出「南极气象与环境工况」窗口。默认处于「现场实测」态，已接传感器的项标着绿色 <code>实测</code>，没接的标着 <code>未接入</code>。",
                    "lab2_s1_open.jpg",
                    "图 5-6（第 1 步）打开气象工况弹窗，清楚区分已接入传感器与未接入项",
                ),
                (
                    "只改「环境气温」一项，让风速和辐照继续走实测",
                    "保持瞬时风速（<code>10.24 m/s</code>）和太阳辐照（<code>294.3 W/m²</code>）原封不动，只在「环境气温」里填入 <code>-25</code>（或直接点下面快捷按钮 <code>-20°</code>）。你会看到气温变成 <code>手工</code>，风速/辐照仍保持 <code>实测</code>，底栏马上算出风寒体感 <code>-40.3 °C</code>、电储温容 <code>80.8%</code>、采暖增荷 <code>+44.0 kW</code>。",
                    "lab2_s2_single_field.jpg",
                    "图 5-7（第 2 步）单字段补录气温 -25°C，风速与辐照仍维持现场实测不覆盖",
                ),
                (
                    "切「工况推演」并点「暴雪」预设，提前看极端天气压力",
                    "点右上角 <strong>「工况推演」</strong>，再点快捷预设 <strong>「暴雪」</strong>（自动填入 -31°C、21 m/s、重度覆冰、暴雪积雪）。底栏立刻翻红提示「极端气候保供 · 极寒重冰保供 · 启动采暖与柴发备载」，风寒压到 <code>-53.4 °C</code>、采暖增荷飙到 <code>+71.0 kW</code>，点「应用生效」即可让全站大屏按推演口径联动显示。",
                    "lab2_s3_blizzard.jpg",
                    "图 5-8（第 3 步）加载「暴雪」极端预设，底部实时给出风电覆冰、温容与采暖评估",
                ),
                (
                    "演练结束点左下角「恢复实测」，还原真实状态",
                    "推演看完了千万别忘还原：点左下角绿色框标出的 <strong>「恢复实测」</strong>，所有手工填过的数字会立刻清掉，未接传感器的项重新回到 <code>--</code>，绝不把演练假数留在值班大屏上。",
                    "lab2_s4_restore.jpg",
                    "图 5-9（第 4 步）点击左下角「恢复实测」一键清空手工推演值",
                ),
            ],
            expect="补录单项时不冻结其它在线传感器；推演时预警与采暖增荷立即重算；点「恢复实测」后全站立刻退回纯实测口径。",
        ),
        render_lab_section(
            lab_id="lab-3",
            title="示例 3：从潮流图看异常 → 悬停看微趋势 → 设备图改限值与拉多曲线对比",
            tag="值班排障 · 4 步",
            intro="值班时如果看到一次接线图上哪条支路不对劲，不用到处切菜单，按这 4 步顺着点下去，几分钟就能查清历史波形、调好越限阈值、再拉几台设备放一块对比。",
            steps=[
                (
                    "进潮流图放大局部，点击目标设备弹详情卡片",
                    "按快捷键 <code>5</code> 打开「潮流图」，用滚轮或顶栏 <code>+</code> 放大关心的母线与风机/变流器支路，直接点击图元，旁边会弹出该设备的实时卡片，支持图钉钉住，也能点 <strong>「日曲线 →」</strong> 一键跳到设备图。",
                    "lab3_s1_pf_zoom.jpg",
                    "图 5-10（第 1 步）潮流图放大并点击设备图元，弹出实时状态与跳转卡片",
                ),
                (
                    "把鼠标停在任意量测数字上，直接看微趋势浮窗",
                    "不想离开接线图时，直接把鼠标挪到接线图上任意一行量测数值上（比如直流母线 <code>750.00 V</code>），马上弹出迷你趋势窗口。窗口里能直接点 <strong>「当分 / 当时 / 当日」</strong> 和左右箭头翻看波动，同时把 RTU 点号和上下限一起列出来。",
                    "lab3_s2_pf_microtrend.jpg",
                    "图 5-11（第 2 步）鼠标悬停量测数值呼出微趋势浮窗，原地切换分/时/日看波形",
                ),
                (
                    "进设备图搜设备，点量测卡片上的限值胶囊在线改阈值",
                    "按 <code>6</code> 进「设备图」，在左侧框里搜 <code>风电</code> 并点选 <code>交流风电-1</code>。右侧「有功功率」卡片右下角有个写着 <code>-5 ~ 12.12</code> 的小胶囊，点一下就会弹出上下限修改框，改完点「保存」直接写回 <code>scdfe_d.db</code> 并记入审计（后端会自动拦截下限 ≥ 上限的误输入）。",
                    "lab3_s3_dev_limit.jpg",
                    "图 5-12（第 3 步）点击量测卡片限值按钮弹出上下限编辑窗（演示界面未改库）",
                ),
                (
                    "勾「昨日同比」并点「+ 对比」，把多台设备曲线叠在一张图里",
                    "切到光伏或其他设备后，点右上角 <strong>「+ 对比」</strong> 把关心的设备加入对比池（最多 8 条），再勾上曲线区顶部的 <strong>「昨日同比」</strong>。画布会自动开左右双 Y 轴适配不同单位，鼠标在图上按住一拖就能框选放大细节。",
                    "lab3_s4_dev_compare.jpg",
                    "图 5-13（第 4 步）叠加多台设备曲线并开启「昨日同比」与自动双 Y 轴对比",
                ),
            ],
            expect="悬停微趋势不跳页即可查近况；限值修改立即在曲线中画出警戒虚线；多设备叠加与昨日同比在同一时间轴对齐。",
        ),
        render_lab_section(
            lab_id="lab-4",
            title="示例 4：3D 极夜巡检站区 → 查储能均衡与氢能工艺 → 6 联小多图同步读数",
            tag="专题诊断 · 4 步",
            intro="交接班巡检或排查储能/氢能系统状态时，可以先在 3D 画面里绕站看一圈，再进「专项分析」细查 8 组电池有没有偏充、制氢压力稳不稳，最后用小多图把 6 个关键量排在一起同步对表。",
            steps=[
                (
                    "进「3D 站区」点「极夜」，在全景下看 7 大区域实时功率",
                    "点左侧「监控大屏 → 3D 站区」，等约 1 秒离线 3D 引擎加载完，点右上角 <strong>「极夜」</strong>。南极星空飘雪和暖光南十字星主楼立马切出来，7 个悬浮标签实时显示总发、总荷、绿电率、风机、光伏、储能 SOC 和储氢压力。",
                    "lab4_s1_3d_night.jpg",
                    "图 5-14（第 1 步）3D 站区切换「极夜」全景，一屏查看 7 大区域实时浮标",
                ),
                (
                    "点顶栏「储能」机位（或直接点储能舱），右侧滑出 8 组电池明细",
                    "点击顶部机位 <strong>「储能」</strong> 或直接用鼠标点场景里的电化学储能舱，镜头会平滑推近，右侧自动滑出检视面板，列出储能总功率（<code>164.4 kW</code>）、平均 SOC（<code>79.9%</code>）以及 8 套交/直流电池各自功率；点其中任意一行可直接跳去设备图。",
                    "lab4_s2_3d_bess.jpg",
                    "图 5-15（第 2 步）切至储能舱视角，右侧面板直接列出 8 套储能单元 SOC 与功率",
                ),
                (
                    "进「专项分析 → 储能与氢能」，核查 ΔSOC 压差与制氢工艺链",
                    "切到左侧「监控大屏 → 专项分析」，点 <strong>「储能与氢能」</strong> 页签。左上看 8 套储能柱条和全站最大 <code>ΔSOC</code>（判断有没有单组掉队），右上看动态 SVG 工艺图里电制氢功率、产氢流量、储氢罐压力（MPa）和燃料电池状态，下面看 24 小时双轴走势。",
                    "lab4_s3_an_h2bess.jpg",
                    "图 5-16（第 3 步）同屏核对 8 组储能均衡矩阵、氢能工艺流向与 24h 曲线",
                ),
                (
                    "切「多测点小多图」，移动光标触发 6 张图同步十字准星读数",
                    "点第三个页签 <strong>「多测点小多图」</strong>，左边目录树已经默认勾好 6 个核心测点（最多可勾 8 个）。把鼠标挪到任意一条曲线上，<strong>全部 6 张小图会同时出现竖向虚线十字准星</strong>，右上角标出精确时刻（如 <code>05:58:33</code>），每一行左侧同步刷新那个时刻的数值；右上角点「导出 CSV」就能把对齐好的数据带走。",
                    "lab4_s4_an_multi_crosshair.jpg",
                    "图 5-17（第 4 步）多测点小多图联动十字准星，6 项关键物理量同一时刻对齐读数",
                ),
            ],
            expect="3D 抽屉里的数字与专项分析、设备图完全一致；切离 3D 页面后浏览器自动停掉 3D 渲染循环，不占风扇和电量。",
        ),
        render_lab_section(
            lab_id="lab-5",
            title="示例 5：告警按 RTU 折叠、带备注确认、解锁值班控调与查审计记录",
            tag="安全闭环 · 4 步",
            intro="现场一旦某台 RTU 断线，瞬间可能冒出几百条告警把屏幕刷爆；而远程合分闸或调定值又属于高危动作。这 4 步演示怎么先把告警理顺，再按安全流程解锁控调并查留痕。",
            steps=[
                (
                    "进告警中心勾「按 RTU 折叠」，把告警风暴压成清晰摘要",
                    "按快捷键 <code>7</code> 进入「告警中心」，勾上顶栏的 <strong>「按 RTU 折叠」</strong>。原本几百条同一 RTU 的通信异常会立刻收拢成一条汇总行（显示涉及台数和点位数），想看细项随时点行末展开，也可以勾「隐藏挂牌」把正在检修的设备暂时滤掉。",
                    "lab5_s1_alarm_filter.jpg",
                    "图 5-18（第 1 步）启用「按 RTU 折叠」把批量通信异常归并，避免刷屏干扰判断",
                ),
                (
                    "点单条告警的「确认」，填上操作人和处置备注",
                    "展开或取消折叠后，点某条告警右侧的 <strong>「确认」</strong>，会弹出备注对话框。填上自己的名字（如 <code>值班员-张工</code>）和现场核实说明，点确认就会持久化写进 <code>alarm_events</code> 表，就算重启服务这条确认记录也不会丢。",
                    "lab5_s2_alarm_ack_dlg.jpg",
                    "图 5-19（第 2 步）单条告警确认弹窗，强制记录操作人与现场核实备注",
                ),
                (
                    "点左下角小锁解锁「值班控调」，切到设备「就地指令」页签",
                    "平时门户默认锁在「只读监盘」态，防止手滑误点。真要发指令时，先点左侧栏最下方那把 <strong>锁形按钮</strong>（变橙色代表已解锁），再进「设备图」选中设备点 <strong>「就地指令」</strong>，就能看到该设备的遥控（YK 合/分）和遥调（YT 设定值及限值范围）。点下发前还会再弹一次确认框。",
                    "lab5_s3_ctrl_unlock.jpg",
                    "图 5-20（第 3 步）解锁值班控调后进入「就地指令」，查看遥控合分与遥调限值",
                ),
                (
                    "点左下角时钟图标，拉开「操作审计」抽屉核对流水",
                    "操作完后，点锁形按钮旁边的 <strong>时钟图标</strong>，右侧会滑出「操作审计」抽屉。谁在什么时间改了哪台设备的限值、发了哪条遥控/遥调、回执成没成功，这里按时间倒序一笔一笔全记着，点右上角「刷新」随时核对。",
                    "lab5_s4_audit_drawer.jpg",
                    "图 5-21（第 4 步）打开右侧「操作审计」抽屉，回溯每一笔控调与改限留痕",
                ),
            ],
            expect="锁着时发不出任何控制指令；告警确认与控调操作全部落盘留痕，重启不丢；交接班直接拉审计抽屉就能对账。",
        ),
        render_lab_section(
            lab_id="lab-6",
            title="示例 6：进 scdfe_d（8980）调采集节拍、批量查量测参数与核对控调闭锁",
            tag="工程维护 · 3 步",
            intro="如果你是自动化工程师，想改底层采集频率、核对源库点号质量，或者批量屏蔽几个坏表测点，不用敲命令，直接从门户右上角齿轮进 <code>scdfe_d</code> 工作台干就行。",
            steps=[
                (
                    "进「设备采集总览」，调整采集周期并盯紧单批耗时",
                    "点门户顶栏齿轮图标打开 <code>http://127.0.0.1:8980/</code>。首页顶部卡片一眼列出 222 台设备、650 项点表映射和 395 项控调点；在高亮框出来的周期框里可改 <code>1–60 秒</code> 采集间隔并保存，下方曲线实时画出最近 40 批采集耗时（ms），确保采集节拍远大于实际耗时。",
                    "lab6_s1_d_interval.jpg",
                    "图 5-22（第 1 步）在 scdfe_d 设备采集总览检查点表规模、周期设置与批次耗时",
                ),
                (
                    "进「量测与参数」，按设备表筛选并勾选批量改参数",
                    "点左侧「设备量测 → 量测与参数」，选好设备表（如 <code>ACGenerator</code>）和设备名，能直接看到当前值、前次值、源时标、质量状态、人工禁用与权重。想批量调多个测点时，先在行内勾选或改完，点「仅看待保存」核对一遍草稿，确认无误再整批提交。",
                    "lab6_s2_d_meas_batch.jpg",
                    "图 5-23（第 2 步）按实体宽表核查测点质量与源时标，支持勾选草稿整批提交",
                ),
                (
                    "进「设备控制 → 指令下发」，核对 YK/YT 闭锁与回执状态",
                    "切到左侧「设备控制 → 指令下发」，可以集中看到所有可控点的当前禁用闭锁开关、上下限边界和下发队列状态。调测前先确认禁用位有没有放开、限值有没有设反，下发后在同一张表里就能看到回执结果。",
                    "lab6_s3_d_controls.jpg",
                    "图 5-24（第 3 步）集中核查遥控/遥调闭锁状态、限值边界与执行回执",
                ),
            ],
            expect="采集周期改完立即按新节拍跑且写库持久化；量测批量修改前可只看改动草稿防误改；超限或禁用闭锁指令会被后端直接拦住。",
        ),
        render_lab_section(
            lab_id="lab-7",
            title="示例 7：通信图核对 RTU 与四遥点、14 天完整率查丢包、年-月日志树找错",
            tag="通信排障 · 4 步",
            intro="发现页面数据不动、告警提示通信异常，或者统计表某一天缺了几个小时时，最快的排障路线就是「通信图看链路 → 查四遥原始点 → 看 14 天热力图 → 去日志树搜错」。",
            steps=[
                (
                    "进「通信图 → RTU 与通信通道」，先看哪台 RTU 掉线或错帧多",
                    "按快捷键 <code>8</code> 进入「通信图」，最上面几张卡片直接标出每台 RTU 在线还是离线、健康率多少；下面两张表分别列出每个 RTU 的规约（如 IEC-104）、点数以及对应通信通道的收发帧数、错帧数和最近心跳时间。",
                    "lab7_s1_comm_rtu.jpg",
                    "图 5-25（第 1 步）在通信图总览检查各 RTU 在线状态、收发错帧与心跳",
                ),
                (
                    "切「四遥数据」页签，逐点核对 YC / YX 原始值与刷新时间",
                    "点第二个页签 <strong>「四遥数据」</strong>，顶部可以按 RTU、按 <code>YC / YX / YT / YK</code> 分类以及关键字搜点号。点进去直接看到每个点的原始值、工程值、质量状态和最后一次更新时间戳，一眼分清是现场没发数，还是换算系数配错了。",
                    "lab7_s2_comm_points.jpg",
                    "图 5-26（第 2 步）按 RTU 与四遥类型逐点核对原始值、工程值与刷新时标",
                ),
                (
                    "切「数据完整率」，看 14 天彩色热力图定位哪天丢了数据",
                    "点第三个页签 <strong>「数据完整率」</strong>（支持切近 7 / 14 / 30 天）。行是 15 组核心设备，列是日期：绿色 <code>≥95%</code> 代表全天采样很稳，黄色 <code>80–95%</code> 说明断过一阵，红色 <code>&lt;80%</code> 要重点查，没开采集的日期灰显 <code>—</code>。鼠标停在任意格上能看到具体采了多少分钟。",
                    "lab7_s3_comm_heat.jpg",
                    "图 5-27（第 3 步）用 14 天采样完整率热力矩阵一眼定位异常日期与设备组",
                ),
                (
                    "进「运行日志」，在左侧「年 → 月」目录树里按文件名过滤日志",
                    "按快捷键 <code>9</code> 进「运行日志」，左侧自动把历史日志按 <strong>年份 → 月份</strong> 归好类。直接在左上角文件名框里敲关键词（比如 <code>portal</code> 或 <code>control</code>），树里瞬间只剩匹配文件，点开即可按进程、级别、RX/TX 报文方向和关键字继续细查。",
                    "lab7_s4_logs_filter.jpg",
                    "图 5-28（第 4 步）在年-月目录树输入文件名关键词快速锁定并检索目标日志",
                ),
            ],
            expect="顺着链路 → 四遥 → 完整率 → 日志 4 步走下来，几分钟内就能说清楚是网络断了、RTU 没报数，还是程序报错。",
        ),
        render_lab_section(
            lab_id="lab-8",
            title="示例 8：用 Ctrl+K 秒搜、切 14 套主题与三语、折叠侧栏下载手册，并用 AI 副驾做巡检诊断",
            tag="提效与 AI · 4 步",
            intro="平时盯屏屏幕小、光线亮或暗、外籍队员要看英文/俄文界面，或者想直接让 AI 副驾帮着做全站巡检与风机劣化诊断，用下面 4 步顺手就能用起来。",
            steps=[
                (
                    "按 Ctrl+K 呼出命令面板，打两个字直达页面、设备或说明书",
                    "不管当前在哪个页面，按 <code>Ctrl + K</code>（或点左下角 <code>&gt;_</code> 图标）就会弹出全局命令面板。输入设备名、页面名或者 <code>说明</code>，上下方向键选中按 <code>Enter</code> 就能秒跳页面，甚至直接触发 HTML / PDF 说明书下载。",
                    "lab8_s1_cmd_palette.jpg",
                    "图 5-29（第 1 步）按 Ctrl+K 打开命令面板，输入关键词直达视图、设备或说明书下载",
                ),
                (
                    "点顶栏地球图标，随时切中文 / EN / RU 和 14 套亮暗主题",
                    "点右上角地球图标，马上展开语言和主题面板：上面一行一键切 <code>中文 / EN / RU</code> 三语且页面不刷新；下面下拉框里有 6 套浅色主题（白天大太阳用极地冰蓝、护眼暖纸不反光）和 8 套暗色主题（夜班值守用科幻电光青、北欧极夜不刺眼）。",
                    "lab8_s2_theme_lang.jpg",
                    "图 5-30（第 2 步）展开顶栏语言与主题面板，实时切换三语与 14 套亮/暗配色",
                ),
                (
                    "把侧边栏缩成 58px 图标轨腾出屏幕，并从顶栏书本图标下说明书",
                    "笔记本或窄屏盯大屏时，点左侧栏顶部第三个图标把侧栏收成 58px 极窄图标轨（鼠标靠上去照样会弹出二级菜单），右侧监控画面立刻宽出一大截；想查手册或发给同事看时，点顶栏右上角 <strong>书本图标</strong>，就能直接在线看，或者一键下载离线 HTML / PDF。",
                    "lab8_s3_rail_manual.jpg",
                    "图 5-31（第 3 步）侧边栏折叠为 58px 图标轨，并展开顶栏「软件说明书」下载菜单",
                ),
                (
                    "按 Ctrl+J 打开 AI 运维工作台，验证浅色主题跟随与独立结果页",
                    "点击顶栏右上角 <strong>「AI 助手」</strong>（或按 <code>Ctrl + J</code>）呼出 AI 运维工作台；切换主画面为浅色「极地冰蓝」主题时 AI 窗口 100% 同步跟随。点分页栏 <strong>「结果」</strong>（<code>Alt + 2</code>）全宽直览 11 台风机 <code>PR%</code> 劣化大表，并支持上下份翻阅、打印/另存 PDF 与导出 Markdown。",
                    "lab8_s4_ai_copilot.jpg",
                    "图 5-32（第 4 步）AI 运维工作台随主画面切换浅色「极地冰蓝」主题，并在独立「结果」直览页全宽展示诊断大表",
                ),
            ],
            expect="侧栏模式、主题、语言与 AI 窗口尺寸/位置偏好自动记住；主画面切换 14 套亮暗主题时 AI 工作台零延迟同步。",
        ),
        render_lab_section(
            lab_id="lab-9",
            title="示例 9：AI 运维工作台全流程实战（配模型、排队插队、历史删查与停靠联动）",
            tag="AI 工作台 · 4 步",
            intro="上手掌握新版 AI 运维工作台的每一项高频操作：配置 DeepSeek / 离网巡检、执行指令排队与实时插队、筛选并安全删除历史指令，以及切换右侧停靠副驾边看大屏边问答（支持 ≥50 人独立并发不冲突）。",
            steps=[
                (
                    "展开设置抽屉选择 DeepSeek / 离网预设并点击「测试连接」",
                    "按 <code>Ctrl + J</code> 打开 AI 运维工作台，点击右上角齿轮图标展开设置抽屉：可直接选择「DeepSeek 官方 V3/R1」「本地 Ollama」或「本地离线巡检 Harness」预设，填入 API Key（脱敏存储）与最大工具步数，点击 <strong>「测试连接」</strong> 确认出现绿色「连通成功」后保存。",
                    "22_ai_settings.jpg",
                    "图 5-33（第 1 步）展开 AI 工作台设置抽屉，选择模型预设并点击「测试连接」验证就绪",
                ),
                (
                    "切「分屏」对照日志与结果，体验指令排队、排序与「插入当前」",
                    "点击分页栏 <strong>「分屏」</strong>（<code>Alt + S</code>），连续触发巡检任务；当前任务执行期间继续发送的新指令会自动落入底部 <strong>「等候序列」</strong> 托盘，可拖拽或点 <code>↑ / ↓</code> 调整顺序，点 <code>↳ 插入当前</code>（或 <code>Ctrl + Enter</code>）可实时注入正在执行的推理循环，也能一键 <strong>「中止」</strong> 或移除队列项。",
                    "21_ai_assistant.jpg",
                    "图 5-34（第 2 步）分屏模式下同时查看结构化步骤日志与结果页，并在底部「等候序列」管理排队、插队与中止",
                ),
                (
                    "在左侧历史指令栏按关键词筛选，通过右键/删除按钮二次确认清理",
                    "在左侧「历史指令」搜索框输入关键字（如「风机」），可叠加时间段与状态下拉快速定位历史记录；悬停单条点 <code>×</code> 或右键呼出菜单选择「删除该条 / 删除当前筛选 / 清空全部历史」，均会弹出内置安全确认框（默认聚焦「取消」防误触，且自动保护运行中任务不可删）。",
                    "23_ai_history_ctx.jpg",
                    "图 5-35（第 3 步）左侧历史指令栏关键词筛选，并弹出默认聚焦「取消」的删除历史二次确认对话框",
                ),
                (
                    "切换右侧停靠副驾态，拖拽左缘调宽并边看大屏边用联动胶囊跳转",
                    "点击顶栏停靠图标将 AI 工作台贴靠到屏幕右侧（不遮挡左侧监控大屏，鼠标放左缘可自由拖宽，双击复位 580px），点击结果底部的 <strong>「打开专项分析 ↗」「定位 交流风电-1 ↗」</strong> 即可在左侧大屏即时联动切换目标设备。",
                    "25_ai_docked.jpg",
                    "图 5-36（第 4 步）AI 工作台右侧停靠副驾态：左侧完整保留运行态势大屏，右侧直览诊断大表与一键跳转按钮",
                ),
            ],
            expect="每位值班员浏览器独立携带 X-AI-Client-Id，后端支持 ≥50 人同时流式问答、排队插队与删除各自历史零冲突；所有写操作与历史删除均受人工二次确认保护。",
        ),
    ]
    return "\n".join(labs)


def build_manual_html() -> str:
    """构建 11 章平实通俗、含 70 张真实高清截图的离线 HTML 软件说明书。"""
    build_date = datetime.now().strftime("%Y-%m-%d")

    shots = {
        "home": shot_figure("01_home.jpg", "图 3-1 系统首页：南极秦岭站全息底图、顶部 5 项累计指标、中央绿电占比环、左右 7 路实时功率与顶栏 AI 助手入口"),
        "cockpit": shot_figure("02_cockpit.jpg", "图 3-2 极地管控：极地保供指标、风光发电汇总、储能调度与 6h/24h 源荷趋势"),
        "weather": shot_figure("03_weather_dialog.jpg", "图 3-3 南极气象与环境工况弹窗：区分现场实测与未接入项，支持单字段补录与 5 套极端工况推演"),
        "dispatch": shot_figure("04_dispatch.jpg", "图 3-4 运行态势：电气安全裕度、主设备矩阵、实时源荷平衡、趋势曲线与告警/通信快报"),
        "energyflow": shot_figure("05_energyflow.jpg", "图 3-5 全景流向：风电、光伏、电储、氢能、柴发与科考负荷 6 大节点双向能量流动"),
        "scene3d": shot_figure("06_scene3d.jpg", "图 3-6 3D 站区：南十字星主楼、旋转风机、光伏阵、储能舱、储氢站与右侧实时检视抽屉"),
        "stat_bar": shot_figure("07_statistics_bar.jpg", "图 3-7 统计报表（电量柱线）：24 小时逐时发电柱、总负荷红线、顶部紧凑指标条与吸底合计表"),
        "stat_yoy_multi": shot_figure("26_stat_yoy_multi.jpg", "图 3-8 统计报表（多源曲线 + 跨年同期对比）：勾选「同期对比」并切多源折线，去年无记录时如实提示不造假"),
        "stat_sankey": shot_figure("08_statistics_sankey.jpg", "图 3-9 统计报表（能流桑基）：一眼看清各路电源电量分别流向常规负荷与制氢的比例"),
        "an_gen": shot_figure("09_analytics_gen.jpg", "图 3-10 专项分析（源荷特性）：风速-风电与辐照-光伏真实历史散点图，以及单机实时出力条"),
        "an_storage": shot_figure("10_analytics_storage.jpg", "图 3-11 专项分析（储能与氢能）：8 套电化学储能均衡条、氢能工艺 SVG 实时流向与 24h 走势"),
        "an_multi": shot_figure("11_analytics_multi.jpg", "图 3-12 专项分析（多测点小多图）：左侧勾选最多 8 项测点，右侧独立子图同轴并列联动读数"),
        "powerflow": shot_figure("12_powerflow.jpg", "图 3-13 潮流图：真实 devices.svg 一次接线图、支路动态潮流箭头、实时量测与左下角小地图"),
        "devices": shot_figure("13_devices.jpg", "图 3-14 设备图：全站 222 台设备分类台账、实时量测、限值修改与就地控调"),
        "device_trend": shot_figure("27_device_trend.jpg", "图 3-15 设备图（单机历史曲线与昨日同比）：支持选日期、昨日同比、自动双轴、1h–24h 窗与 CSV 导出"),
        "alarms": shot_figure("14_alarms.jpg", "图 3-16 告警中心：活动/历史告警筛选、按 RTU 折叠、隐藏挂牌、确认留痕与 CSV 导出"),
        "alarm_maint": shot_figure("28_alarm_maintenance.jpg", "图 3-17 告警中心（检修挂牌操作弹窗）：填写值班操作人与挂牌原因，计划检修期间屏蔽误报刷屏"),
        "comm_ov": shot_figure("15_comm_overview.jpg", "图 3-18 通信图（RTU 与通道）：主站链路健康卡片、RTU 连接心跳与通道收发错帧监视"),
        "comm_cp": shot_figure("16_comm_completeness.jpg", "图 3-19 通信图（数据完整率）：近 14 天核心设备组每日采样分钟占比热力矩阵"),
        "logs": shot_figure("17_logs.jpg", "图 3-20 运行日志：左侧年-月两级可折叠目录树与文件名过滤，右侧多条件筛选与导出"),
        "ai_assistant": shot_figure("21_ai_assistant.jpg", "图 3-21 AI 运维工作台（居中分屏 + 等候序列）：左侧历史筛选栏、日志/结果分屏、实时送达状态与排队/插队/中止控件"),
        "ai_settings": shot_figure("22_ai_settings.jpg", "图 3-22 AI 工作台（DeepSeek 模型配置与测试连接）：预设切换、API Base URL、脱敏 Key、步数与高危控调开关"),
        "ai_history_ctx": shot_figure("23_ai_history_ctx.jpg", "图 3-23 AI 工作台（历史筛选与二次确认删除）：关键字筛选历史指令并弹出默认聚焦「取消」的安全确认框"),
        "ai_docked": shot_figure("25_ai_docked.jpg", "图 3-24 AI 工作台（右侧停靠副驾与大屏联动）：左缘可拖宽，边盯运行态势大屏边查看风机诊断并一键跳转"),
        "d_ov": shot_figure("18_scdfe_d_overview.jpg", "图 4-1 scdfe_d 设备采集总览：设备/点表/控调点统计、采集周期设置与最近 40 批耗时曲线"),
        "d_meas": shot_figure("19_scdfe_d_measurements.jpg", "图 4-2 scdfe_d 量测与参数（/measurements）：按设备表核对当前值/源时标/质量字，支持批量修改与草稿核对"),
        "d_mappings": shot_figure("29_scdfe_d_mappings.jpg", "图 4-3 scdfe_d 量测定义（/mappings）：管理设备量测属性与前置 scdfe_c.db YC/YX 点号及换算系数的映射"),
        "d_ctrl": shot_figure("20_scdfe_d_controls.jpg", "图 4-4 scdfe_d 指令下发（/controls）：遥控/遥调状态监视、闭锁校验、上下限拦截与回执追踪"),
        "d_ctrl_map": shot_figure("30_scdfe_d_control_mappings.jpg", "图 4-5 scdfe_d 指令定义（/control-mappings）：维护全站 395 个 YK/YT 控制点的前置点号与上下限定义"),
        "d_logs": shot_figure("31_scdfe_d_logs.jpg", "图 4-6 scdfe_d 运行日志与记录（/logs）：年-月日志归档树、采集/控调日志流水与配置变更记录"),
        "d_diag": shot_figure("32_scdfe_d_diagnostics.jpg", "图 4-7 scdfe_d 运行诊断（/diagnostics）：单批采集 P50/P95/P99 分段耗时与慢写库/异常监控"),
        "d_trends": shot_figure("33_scdfe_d_point_trends.jpg", "图 4-8 scdfe_d 采样管理（/point-trends）：按单个测点添加实时采样曲线、双轴缩放与 CSV 导出"),
        "ui_sidebar": shot_figure("lab8_s3_rail_manual.jpg", "图 6-1 侧边栏折叠为 58px 极窄图标轨与顶栏「软件说明书」下拉入口"),
        "ui_theme": shot_figure("lab8_s2_theme_lang.jpg", "图 6-2 顶栏语言与主题面板：一键切换中/英/俄三语与 14 套亮/暗配色主题"),
    }

    template = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>南极秦岭站综合能量管理系统（SCADA）软件说明书</title>
  <style>
    :root {
      --bg: #f5f7fb;
      --paper: #ffffff;
      --subtle: #f1f5f9;
      --ink: #0f172a;
      --ink-2: #334155;
      --ink-3: #64748b;
      --line: #dbe4ef;
      --line-strong: #cbd5e1;
      --accent: #0284c7;
      --accent-soft: #e0f2fe;
      --ok: #059669;
      --ok-soft: #ecfdf5;
      --warn: #d97706;
      --warn-soft: #fffbeb;
      --mono: "JetBrains Mono", "Cascadia Code", Consolas, ui-monospace, monospace;
      --sans: "Microsoft YaHei", "PingFang SC", "Segoe UI", system-ui, sans-serif;
    }
    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }
    body {
      margin: 0;
      font-family: var(--sans);
      font-size: 13.8px;
      line-height: 1.72;
      color: var(--ink);
      background: var(--bg);
    }
    /* 顶部悬浮工具栏（打印/PDF 时自动隐藏） */
    .m-topbar {
      position: sticky;
      top: 0;
      z-index: 30;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      height: 50px;
      padding: 0 20px;
      background: rgba(15, 23, 42, 0.96);
      color: #f8fafc;
      border-bottom: 1px solid rgba(148, 163, 184, 0.24);
      backdrop-filter: blur(10px);
    }
    .m-brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 600;
      font-size: 14.5px;
    }
    .m-badge {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 24px;
      height: 24px;
      border-radius: 6px;
      background: linear-gradient(135deg, #38bdf8, #0284c7);
      color: #fff;
      font-weight: 800;
      font-size: 13px;
    }
    .m-bar-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
    .m-btn {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      height: 30px;
      padding: 0 12px;
      border-radius: 7px;
      border: 1px solid rgba(148, 163, 184, 0.36);
      background: rgba(255, 255, 255, 0.08);
      color: #f8fafc;
      font-size: 12.5px;
      font-weight: 500;
      text-decoration: none;
      white-space: nowrap;
      flex-shrink: 0;
    }
    .m-btn:hover { background: rgba(255, 255, 255, 0.16); border-color: #38bdf8; }
    .m-btn.primary { background: #0284c7; border-color: #38bdf8; color: #ffffff; }
    .m-btn.primary:hover { background: #0369a1; }

    /* 主体左右分栏：左侧快捷目录 + 右侧标准 A4（210mm）所见即所得纸面 */
    .m-shell {
      display: grid;
      grid-template-columns: 248px minmax(0, 210mm);
      justify-content: center;
      max-width: calc(248px + 210mm + 52px);
      margin: 18px auto 44px;
      gap: 20px;
      padding: 0 16px;
    }
    .m-toc {
      position: sticky;
      top: 66px;
      align-self: start;
      max-height: calc(100vh - 84px);
      overflow-y: auto;
      padding: 14px 12px;
      background: var(--paper);
      border: 1px solid var(--line);
      border-radius: 10px;
      box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
    }
    .m-toc h3 {
      margin: 0 0 8px;
      padding: 0 8px 6px;
      font-size: 12px;
      letter-spacing: 0.06em;
      color: var(--ink-3);
      border-bottom: 1px solid var(--line);
    }
    .m-toc a {
      display: block;
      margin-top: 6px;
      padding: 4px 8px 4px 9px;
      border-left: 2.5px solid var(--accent);
      border-radius: 0 6px 6px 0;
      font-size: 13.5px;
      font-weight: 700;
      line-height: 1.42;
      color: var(--ink);
      text-decoration: none;
      background: rgba(2, 132, 199, 0.04);
    }
    .m-toc a:first-of-type { margin-top: 2px; }
    .m-toc a:hover { background: var(--accent-soft); color: var(--accent); }
    .m-toc a.sub {
      margin-top: 1px;
      padding: 2.5px 8px 2.5px 18px;
      border-left: 0;
      border-radius: 5px;
      background: transparent;
      font-size: 11.8px;
      font-weight: 500;
      line-height: 1.42;
      color: var(--ink-2);
    }
    .m-toc a.sub:hover { background: var(--accent-soft); color: var(--accent); }
    .m-toc a.sub2 {
      margin-top: 0;
      padding: 2px 8px 2px 30px;
      border-left: 0;
      border-radius: 5px;
      background: transparent;
      font-size: 10.6px;
      font-weight: 400;
      line-height: 1.38;
      color: var(--ink-3);
    }
    .m-toc a.sub2:hover { background: var(--accent-soft); color: var(--accent); }

    /* 正文 A4 纸张容器（210mm 宽，预留左 20mm 装订边） */
    .m-doc {
      width: 210mm;
      max-width: 100%;
      background: var(--paper);
      border: 1px solid #cbd5e1;
      border-radius: 4px;
      padding: 18mm 16mm 20mm 20mm;
      box-shadow: 0 8px 28px rgba(15, 23, 42, 0.09);
      min-width: 0;
    }

    /* A4 正式独立封面（第 1 页） */
    .m-cover {
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      min-height: 248mm;
      padding: 16mm 14mm 14mm;
      border-radius: 6px;
      border: 1.5px solid #0c4a6e;
      background:
        linear-gradient(180deg, #0b192f 0%, #0b192f 42mm, #ffffff 42mm, #ffffff 100%);
      color: var(--ink);
      margin-bottom: 18px;
      page-break-after: always;
      break-after: page;
    }
    .m-cover-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      color: #e0f2fe;
      padding-bottom: 8mm;
    }
    .m-cover-tag {
      display: inline-block;
      padding: 3px 10px;
      border-radius: 999px;
      background: rgba(56, 189, 248, 0.22);
      border: 1px solid rgba(56, 189, 248, 0.5);
      color: #7dd3fc;
      font-size: 10.5px;
      font-weight: 600;
      letter-spacing: 0.06em;
    }
    .m-cover-docno {
      font-family: var(--mono);
      font-size: 11px;
      color: #cbd5e1;
    }
    .m-cover-main {
      padding: 20mm 0 12mm;
      text-align: left;
    }
    .m-cover-kicker {
      font-size: 13px;
      font-weight: 600;
      color: #0284c7;
      letter-spacing: 0.08em;
      margin-bottom: 10px;
    }
    .m-cover h1 {
      margin: 0 0 14px;
      font-size: 27px;
      line-height: 1.32;
      color: #0b192f;
      border-left: 5px solid #0284c7;
      padding-left: 14px;
    }
    .m-cover-sub {
      margin: 0 0 22px;
      font-size: 13.5px;
      line-height: 1.75;
      color: #334155;
    }
    .m-meta-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 9px;
      margin-bottom: 16px;
    }
    .m-meta-item {
      padding: 9px 12px;
      border-radius: 6px;
      background: #f8fafc;
      border: 1px solid var(--line);
    }
    .m-meta-item span { display: block; font-size: 11px; color: #64748b; }
    .m-meta-item strong { display: block; font-size: 12.8px; color: #0f172a; margin-top: 2px; font-family: var(--mono); }
    .m-sign-table {
      width: 100%;
      border-collapse: collapse;
      margin: 8px 0 0;
      font-size: 11.8px;
    }
    .m-sign-table th, .m-sign-table td {
      border: 1px solid #cbd5e1;
      padding: 6px 8px;
      text-align: center;
    }
    .m-sign-table th { background: #f1f5f9; width: 16%; font-weight: 600; }
    .m-sign-table td { width: 34%; height: 28px; background: #ffffff; }
    .m-cover-foot {
      margin-top: 12px;
      padding-top: 10px;
      border-top: 1px solid var(--line);
      display: flex;
      justify-content: space-between;
      font-size: 11.2px;
      color: #64748b;
    }

    /* 纸质打印专用目录页（第 2 页，便于装订后直接翻阅） */
    .print-toc {
      padding: 6px 0 12px;
      page-break-after: always;
      break-after: page;
    }
    .print-toc-title {
      margin: 0 0 12px;
      padding-bottom: 7px;
      font-size: 18px;
      color: #0b192f;
      border-bottom: 2px solid var(--accent);
      display: flex;
      justify-content: space-between;
      align-items: baseline;
    }
    .print-toc-title span { font-size: 11.5px; font-weight: 400; color: var(--ink-3); }
    .print-toc-cols {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 4px 18px;
    }
    .ptoc-item {
      display: flex;
      align-items: baseline;
      gap: 6px;
      margin-top: 6px;
      padding: 3.5px 6px 3.5px 7px;
      border-left: 3px solid var(--accent);
      border-bottom: 1px solid #cbd5e1;
      background: #f8fafc;
      text-decoration: none;
      color: #0b192f;
      font-size: 13.6px;
      font-weight: 700;
      line-height: 1.38;
    }
    .print-toc-cols > div > .ptoc-item:first-child { margin-top: 0; }
    .ptoc-item.sub {
      margin-top: 0;
      padding: 2.8px 4px 2.8px 18px;
      border-left: 0;
      border-bottom: 1px dotted #cbd5e1;
      background: transparent;
      font-size: 11.4px;
      font-weight: 400;
      line-height: 1.38;
      color: var(--ink-2);
    }
    .ptoc-item.sub2 {
      margin-top: 0;
      padding: 2px 4px 2px 30px;
      border-left: 0;
      border-bottom: 1px dotted #e2e8f0;
      background: transparent;
      font-size: 10.2px;
      font-weight: 400;
      line-height: 1.34;
      color: var(--ink-3);
    }
    .ptoc-item:hover { color: var(--accent); }

    /* 标题与正文 */
    h2 {
      margin: 28px 0 11px;
      padding-bottom: 7px;
      font-size: 18px;
      color: #0b192f;
      border-bottom: 2px solid var(--accent);
      scroll-margin-top: 66px;
    }
    h3 {
      margin: 20px 0 8px;
      font-size: 14.8px;
      color: #0369a1;
      scroll-margin-top: 66px;
    }
    p { margin: 0 0 10px; color: var(--ink-2); overflow-wrap: anywhere; word-break: break-word; }
    ul, ol { margin: 0 0 12px; padding-left: 20px; color: var(--ink-2); overflow-wrap: anywhere; word-break: break-word; }
    li { margin-bottom: 5px; }
    li strong { color: var(--ink); }

    code {
      font-family: var(--mono);
      font-size: 12px;
      padding: 1px 4px;
      border-radius: 4px;
      background: var(--subtle);
      color: #0f172a;
      border: 1px solid #e2e8f0;
      overflow-wrap: anywhere;
      word-break: break-word;
    }
    pre {
      margin: 10px 0 14px;
      padding: 12px 14px;
      border-radius: 8px;
      background: #0f172a;
      color: #e2e8f0;
      max-width: 100%;
      overflow-x: auto;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      word-break: break-word;
      font-family: var(--mono);
      font-size: 11.8px;
      line-height: 1.55;
    }
    pre code { background: none; border: 0; color: inherit; padding: 0; overflow-wrap: anywhere; }

    /* 提示框 */
    .callout {
      margin: 12px 0 14px;
      padding: 11px 14px;
      border-radius: 8px;
      border-left: 4px solid var(--accent);
      background: var(--accent-soft);
      color: #0c4a6e;
      font-size: 13.2px;
    }
    .callout.ok { border-left-color: var(--ok); background: var(--ok-soft); color: #065f46; }
    .callout.warn { border-left-color: var(--warn); background: var(--warn-soft); color: #78350f; }

    /* 特点卡片网格 */
    .feat-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      margin: 10px 0 14px;
    }
    .feat-card {
      padding: 12px 14px;
      border-radius: 9px;
      border: 1px solid var(--line);
      background: #f8fafc;
    }
    .feat-card strong {
      display: block;
      margin-bottom: 4px;
      font-size: 13.6px;
      color: #0b192f;
    }
    .feat-card p {
      margin: 0;
      font-size: 12.8px;
      line-height: 1.6;
      color: var(--ink-2);
    }

    /* 表格（固定布局 + 强制长串折行，严防超出 A4 纸面版心） */
    table {
      width: 100%;
      max-width: 100%;
      table-layout: fixed;
      border-collapse: collapse;
      margin: 10px 0 16px;
      font-size: 12.4px;
    }
    th, td {
      padding: 7px 9px;
      border: 1px solid var(--line);
      text-align: left;
      vertical-align: middle;
      overflow-wrap: anywhere;
      word-break: break-word;
    }
    th { background: #f1f5f9; color: #0f172a; font-weight: 600; }
    tbody tr:nth-child(even) td { background: #f8fafc; }
    .mono {
      font-family: var(--mono);
      font-size: 11.6px;
      overflow-wrap: anywhere;
      word-break: break-word;
    }
    td code {
      font-size: 11.4px;
      white-space: normal;
      overflow-wrap: anywhere;
      word-break: break-all;
    }

    /* 架构 SVG 框 */
    .arch-figure {
      margin: 12px 0 18px;
      padding: 14px;
      border: 1px solid var(--line);
      border-radius: 10px;
      background: #f8fafc;
      text-align: center;
      max-width: 100%;
      overflow: hidden;
    }
    .arch-figure svg { display: block; margin: 0 auto; width: 100%; max-width: 100%; height: auto; }
    .arch-cap { margin-top: 6px; font-size: 12px; color: var(--ink-3); }

    /* 实景截图块（严格锁死版心宽度防超宽，按 A4 纸面黄金高度控高居中） */
    .shot-fig {
      margin: 8px 0 14px;
      padding: 6px;
      max-width: 100%;
      width: 100%;
      overflow: hidden;
      border: 1px solid var(--line-strong);
      border-radius: 8px;
      background: #f8fafc;
      text-align: center;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .shot-fig img {
      display: block;
      margin: 0 auto;
      max-width: 100%;
      width: auto;
      max-height: 90mm;
      height: auto;
      object-fit: contain;
      border-radius: 5px;
      border: 1px solid #cbd5e1;
      background: #040a17;
    }
    .shot-fig.step-fig img {
      max-width: 100%;
      max-height: 74mm;
    }
    .shot-fig figcaption {
      margin-top: 5px;
      font-size: 11.4px;
      color: var(--ink-3);
      text-align: center;
      line-height: 1.4;
      overflow-wrap: anywhere;
    }

    /* 实战示例教学卡片（每步带图） */
    .lab-card {
      margin: 16px 0 24px;
      padding: 16px 18px;
      max-width: 100%;
      overflow: hidden;
      border: 1px solid #bae6fd;
      border-radius: 11px;
      background: #f8fbff;
      scroll-margin-top: 66px;
    }
    .lab-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding-bottom: 9px;
      margin-bottom: 10px;
      border-bottom: 1px solid #dbeafe;
    }
    .lab-head strong { font-size: 15px; color: #0c4a6e; }
    .lab-tag {
      display: inline-block;
      padding: 2px 9px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 600;
      background: #e0f2fe;
      color: #0369a1;
      white-space: nowrap;
    }
    .lab-intro {
      margin: 0 0 12px;
      font-size: 13.2px;
      color: var(--ink-2);
    }
    .step-list {
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .step-item {
      padding: 12px 14px 10px;
      border: 1px solid var(--line);
      border-radius: 9px;
      background: #ffffff;
      break-inside: avoid;
      page-break-inside: avoid;
    }
    .step-head {
      display: flex;
      align-items: center;
      gap: 9px;
      margin-bottom: 6px;
    }
    .step-num {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 1px 9px;
      border-radius: 999px;
      background: #0284c7;
      color: #ffffff;
      font-size: 11.5px;
      font-weight: 700;
      white-space: nowrap;
    }
    .step-title {
      font-size: 13.6px;
      color: #0f172a;
    }
    .step-desc {
      margin: 0 0 8px;
      font-size: 13px;
      color: var(--ink-2);
    }
    .step-fig {
      margin: 4px 0 2px;
      padding: 6px;
    }
    .lab-expect {
      margin-top: 12px;
      padding: 9px 12px;
      border-radius: 7px;
      background: #ecfdf5;
      border: 1px solid #a7f3d0;
      color: #065f46;
      font-size: 12.8px;
      break-inside: avoid;
    }

    .m-footer {
      margin-top: 28px;
      padding-top: 14px;
      border-top: 1px solid var(--line);
      font-size: 12px;
      color: var(--ink-3);
      display: flex;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }

    @media screen and (max-width: 1120px) {
      .m-shell { grid-template-columns: 1fr; max-width: 210mm; }
      .m-toc { position: static; max-height: none; }
      .m-doc { width: 100%; padding: 20px 18px 28px; }
      .m-cover { min-height: auto; }
      .print-toc-cols, .m-meta-grid, .feat-grid { grid-template-columns: 1fr; }
    }

    /* ==================== 标准 A4 纵向印刷/打印规则 ==================== */
    @page {
      size: A4 portrait;
      /* 上 19mm / 右 15mm / 下 18mm / 左 20mm（左侧预留装订余量） */
      margin: 19mm 15mm 18mm 20mm;
      @top-left {
        content: "南极秦岭站综合能量管理系统（SCADA）软件说明书";
        font-family: "Microsoft YaHei", "PingFang SC", sans-serif;
        font-size: 8.5pt;
        color: #64748b;
        border-bottom: 0.6pt solid #cbd5e1;
        padding-bottom: 3px;
        margin-bottom: 6px;
      }
      @top-right {
        content: "A4 打印版 · QINLING-SCADA";
        font-family: Consolas, "Microsoft YaHei", sans-serif;
        font-size: 8.5pt;
        color: #64748b;
        border-bottom: 0.6pt solid #cbd5e1;
        padding-bottom: 3px;
        margin-bottom: 6px;
      }
      @bottom-left {
        content: "南极秦岭站综合能源微电网运维手册";
        font-family: "Microsoft YaHei", "PingFang SC", sans-serif;
        font-size: 8.5pt;
        color: #64748b;
        border-top: 0.6pt solid #cbd5e1;
        padding-top: 3px;
        margin-top: 6px;
      }
      @bottom-right {
        content: "第 " counter(page) " 页 / 共 " counter(pages) " 页";
        font-family: "Microsoft YaHei", "PingFang SC", sans-serif;
        font-size: 8.5pt;
        font-weight: 600;
        color: #334155;
        border-top: 0.6pt solid #cbd5e1;
        padding-top: 3px;
        margin-top: 6px;
      }
    }
    @page :first {
      margin: 14mm 15mm 14mm 20mm;
      @top-left { content: none; border: none; }
      @top-right { content: none; border: none; }
      @bottom-left { content: none; border: none; }
      @bottom-right { content: none; border: none; }
    }

    @media print {
      body {
        background: #ffffff;
        font-size: 10pt;
        line-height: 1.56;
        color: #0f172a;
      }
      .m-topbar, .m-toc { display: none !important; }
      .m-shell { display: block; margin: 0; padding: 0; max-width: 100%; width: 100%; }
      .m-doc {
        width: 100%;
        max-width: 100%;
        border: 0;
        border-radius: 0;
        box-shadow: none;
        padding: 0;
      }
      .m-cover {
        min-height: 265mm;
        margin: 0;
        padding: 14mm 12mm 12mm;
      }
      .m-cover, .shot-fig, th, tbody tr:nth-child(even) td, .callout, .feat-card,
      .lab-card, .lab-tag, .lab-expect, .step-item, .step-num, .arch-figure, pre, .ptoc-item {
        -webkit-print-color-adjust: exact;
        print-color-adjust: exact;
      }
      .print-toc { padding: 2px 0 6px; }
      .print-toc-title { margin-bottom: 8px; padding-bottom: 5px; font-size: 15pt; }
      .print-toc-cols { gap: 2px 14px; }
      .ptoc-item {
        margin-top: 4px;
        padding: 2.5px 5px 2.5px 6px;
        font-size: 10.2pt;
        font-weight: 700;
        line-height: 1.32;
      }
      .ptoc-item.sub {
        margin-top: 0;
        padding: 2px 3px 2px 15px;
        font-size: 8.4pt;
        font-weight: 400;
        line-height: 1.3;
      }
      .ptoc-item.sub2 {
        margin-top: 0;
        padding: 1.5px 3px 1.5px 26px;
        font-size: 7.6pt;
        font-weight: 400;
        line-height: 1.28;
      }
      h2 {
        margin: 14px 0 8px;
        font-size: 13.5pt;
        break-after: avoid;
        page-break-after: avoid;
      }
      h3 {
        margin: 10px 0 6px;
        font-size: 11.2pt;
        break-after: avoid;
        page-break-after: avoid;
      }
      p, ul, ol { margin-bottom: 7px; overflow-wrap: anywhere; }
      li { margin-bottom: 3px; }
      code { font-size: 8.2pt; padding: 0.5px 3px; }
      table {
        width: 100%;
        max-width: 100%;
        table-layout: fixed;
        font-size: 8.4pt;
        margin: 7px 0 11px;
      }
      thead { display: table-header-group; }
      tr { break-inside: avoid; page-break-inside: avoid; }
      th, td { padding: 4px 5.5px; overflow-wrap: anywhere; word-break: break-word; }
      .mono { font-size: 8pt; }
      td code { font-size: 7.9pt; word-break: break-all; }
      pre, .callout, .feat-card, .arch-figure { break-inside: avoid; page-break-inside: avoid; max-width: 100%; }
      pre { font-size: 8pt; padding: 7px 9px; white-space: pre-wrap; overflow-wrap: anywhere; word-break: break-all; }
      .shot-fig { margin: 5px 0 9px; padding: 4px; max-width: 100% !important; width: 100% !important; overflow: hidden !important; }
      .shot-fig img { max-width: 100% !important; width: auto !important; max-height: 88mm !important; height: auto !important; object-fit: contain; }
      .shot-fig.step-fig img { max-width: 100% !important; max-height: 72mm !important; }
      .shot-fig figcaption { font-size: 8.5pt; margin-top: 3px; }
      .lab-card { margin: 8px 0 14px; padding: 10px 12px; }
      .lab-head { break-after: avoid; page-break-after: avoid; margin-bottom: 6px; padding-bottom: 6px; }
      .lab-intro { margin-bottom: 8px; font-size: 9.4pt; }
      .step-list { gap: 8px; }
      .step-item { padding: 7px 9px 6px; }
      .step-head { margin-bottom: 3px; }
      .step-desc { margin-bottom: 5px; font-size: 9.2pt; }
      .lab-expect { margin-top: 8px; padding: 6px 9px; font-size: 9pt; }
      .page-break { page-break-before: always; break-before: page; }
    }
  </style>
</head>
<body>
  <header class="m-topbar">
    <div class="m-brand">
      <span class="m-badge">Q</span>
      <span>南极秦岭站综合能量管理系统（SCADA）· 软件说明书（A4 打印版）</span>
    </div>
    <div class="m-bar-actions">
      <span style="font-size:11.5px;color:#94a3b8;margin-right:4px">按 Ctrl+P 可直接 A4 打印</span>
      <a class="m-btn primary" href="/api/manual/download?format=pdf">下载 A4 PDF</a>
      <a class="m-btn" href="/api/manual/download?format=html">下载 HTML</a>
      <a class="m-btn" href="/">返回门户</a>
    </div>
  </header>

  <div class="m-shell">
    <nav class="m-toc" aria-label="说明书目录">
      <h3>目录导航</h3>
      <a href="#sec-1">1. 项目背景、设计目的与产品特点</a>
      <a class="sub" href="#sec-1-1">1.1 项目背景：为什么要做这套软件</a>
      <a class="sub" href="#sec-1-2">1.2 设计目的：解决哪几件实事</a>
      <a class="sub" href="#sec-1-3">1.3 产品特点：和普通看板的区别</a>
      <a href="#sec-2">2. 软件怎么搭的、数据怎么流</a>
      <a href="#sec-3">3. 综合监控门户（8981）逐页说明</a>
      <a class="sub" href="#sec-3-1">3.1 系统首页</a>
      <a class="sub" href="#sec-3-2">3.2 极地管控与气象推演</a>
      <a class="sub" href="#sec-3-3">3.3 运行态势</a>
      <a class="sub" href="#sec-3-4">3.4 全景流向</a>
      <a class="sub" href="#sec-3-5">3.5 3D 站区</a>
      <a class="sub" href="#sec-3-6">3.6 统计报表与能流桑基</a>
      <a class="sub" href="#sec-3-7">3.7 专项分析（散点/氢储/小多图）</a>
      <a class="sub" href="#sec-3-8">3.8 潮流图</a>
      <a class="sub" href="#sec-3-9">3.9 设备图</a>
      <a class="sub" href="#sec-3-10">3.10 告警中心</a>
      <a class="sub" href="#sec-3-11">3.11 通信图与数据完整率</a>
      <a class="sub" href="#sec-3-12">3.12 运行日志</a>
      <a class="sub" href="#sec-3-13">3.13 AI 运维助手工作台（DeepSeek + Harness）</a>
      <a href="#sec-4">4. 设备量测工作台（8980）逐页说明</a>
      <a class="sub" href="#sec-4-1">4.1 设备采集总览</a>
      <a class="sub" href="#sec-4-2">4.2 量测与参数 / 量测定义</a>
      <a class="sub" href="#sec-4-3">4.3 设备控制（下发与定义）</a>
      <a class="sub" href="#sec-4-4">4.4 日志 / 诊断 / 采样管理</a>
      <a href="#sec-5">5. 手把手示例教学（9 讲 · 36 步全配图）</a>
      <a class="sub" href="#lab-1">示例 1：年/月/日下钻、同期对比与月报归档</a>
      <a class="sub" href="#lab-2">示例 2：气象单字段补录与暴雪推演</a>
      <a class="sub" href="#lab-3">示例 3：潮流微趋势、改限与曲线对比</a>
      <a class="sub" href="#lab-4">示例 4：3D 极夜、氢储与小多图联动</a>
      <a class="sub" href="#lab-5">示例 5：告警折叠、确认、控调与审计</a>
      <a class="sub" href="#lab-6">示例 6：scdfe_d 改周期、核量测与控调</a>
      <a class="sub" href="#lab-7">示例 7：通信四遥、14天完整率与日志树</a>
      <a class="sub" href="#lab-8">示例 8：Ctrl+K、14主题/三语与浅色结果页</a>
      <a class="sub" href="#lab-9">示例 9：AI 工作台全流程（配置/排队/删查/停靠）</a>
      <a href="#sec-6">6. 界面怎么调顺手（侧栏/主题/快捷键）</a>
      <a href="#sec-7">7. 数据存在哪、为什么不补假数</a>
      <a href="#sec-8">8. 常用 HTTP 接口与 AI MCP 服务</a>
      <a class="sub" href="#sec-8-1">8.1 综合监控门户（scada_portal · 8981）</a>
      <a class="sub" href="#sec-8-2">8.2 设备量测工作台（scdfe_d · 8980）</a>
      <a class="sub" href="#sec-8-3">8.3 AI 接入：MCP 服务（Stdio / 8982）</a>
      <a href="#sec-9">9. 怎么安装启动、文件放哪</a>
      <a href="#sec-10">10. 出了常见毛病怎么查</a>
      <a href="#sec-11">11. 项目总结</a>
      <a class="sub" href="#sec-11-1">11.1 目前已经扎扎实实做完的事</a>
      <a class="sub" href="#sec-11-2">11.2 现场使用时需要注意的边界</a>
      <a class="sub" href="#sec-11-3">11.3 后续可以继续打磨的方向</a>
    </nav>

    <article class="m-doc">
      <!-- 第 1 页：A4 纵向正式封面 -->
      <section class="m-cover">
        <div>
          <div class="m-cover-top">
            <span class="m-cover-tag">SCADA BRIDGE · A4 标准打印版</span>
            <span class="m-cover-docno">文档编号：QINLING-SCADA-MAN-01</span>
          </div>
          <div class="m-cover-main">
            <div class="m-cover-kicker">南极秦岭站综合能源微电网监控与运维平台</div>
            <h1>南极秦岭站综合能量管理系统（SCADA）<br/>软件使用说明书</h1>
            <p class="m-cover-sub">面向南极秦岭站值班运行人员与自动化维护工程师的 A4 装订实用手册：涵盖项目背景与特点、双端系统架构、监控门户 12 大页面与 DeepSeek + Harness 多用户 AI 运维工作台、工程工作台 8 大模块逐项全图解、9 个高频场景共 36 步全配图手把手实战教学（全书内嵌 70 张真机实景截图，每项操作均有图可查），以及标准 MCP 服务接入指南。</p>
            <div class="m-meta-grid">
              <div class="m-meta-item"><span>值班监控门户（scada_portal）</span><strong>http://127.0.0.1:8981/</strong></div>
              <div class="m-meta-item"><span>工程配置工作台（scdfe_d）</span><strong>http://127.0.0.1:8980/</strong></div>
              <div class="m-meta-item"><span>默认运行场景 / 纸张版式</span><strong>realtime / qinling · A4 纵向</strong></div>
              <div class="m-meta-item"><span>版本状态 / 编制与截图日期</span><strong>V2.0 正式版 · __BUILD_DATE__</strong></div>
            </div>
          </div>
        </div>
        <div>
          <table class="m-sign-table" aria-label="文档归档签审栏">
            <tbody>
              <tr><th>编 写</th><td></td><th>校 核</th><td></td></tr>
              <tr><th>审 核</th><td></td><th>批 准</th><td></td></tr>
            </tbody>
          </table>
          <div class="m-cover-foot">
            <span>纯离线局域网运行 · 100% 真实数据库与一次接线图驱动</span>
            <span>编制日期：__BUILD_DATE__</span>
          </div>
        </div>
      </section>

      <!-- 第 2 页：纸质装订专用目录页 -->
      <section class="print-toc" aria-label="纸质打印目录">
        <h2 class="print-toc-title">目 录<span>全书 11 章 · 70 张实景截图 · 9 讲 36 步全配图教学</span></h2>
        <div class="print-toc-cols">
          <div>
            <a class="ptoc-item" href="#sec-1">1. 项目背景、设计目的与产品特点</a>
            <a class="ptoc-item sub" href="#sec-1-1">1.1 项目背景：为什么要做这套软件</a>
            <a class="ptoc-item sub" href="#sec-1-2">1.2 设计目的：解决哪几件实事</a>
            <a class="ptoc-item sub" href="#sec-1-3">1.3 产品特点：和普通看板的区别</a>
            <a class="ptoc-item" href="#sec-2">2. 软件怎么搭的、数据怎么流</a>
            <a class="ptoc-item" href="#sec-3">3. 综合监控门户（8981）逐页说明</a>
            <a class="ptoc-item sub" href="#sec-3-1">3.1 系统首页</a>
            <a class="ptoc-item sub" href="#sec-3-2">3.2 极地管控与气象工况</a>
            <a class="ptoc-item sub" href="#sec-3-3">3.3 运行态势</a>
            <a class="ptoc-item sub" href="#sec-3-4">3.4 全景流向</a>
            <a class="ptoc-item sub" href="#sec-3-5">3.5 3D 站区</a>
            <a class="ptoc-item sub" href="#sec-3-6">3.6 统计报表与能流桑基</a>
            <a class="ptoc-item sub" href="#sec-3-7">3.7 专项分析（散点/氢储/小多图）</a>
            <a class="ptoc-item sub" href="#sec-3-8">3.8 潮流图</a>
            <a class="ptoc-item sub" href="#sec-3-9">3.9 设备图</a>
            <a class="ptoc-item sub" href="#sec-3-10">3.10 告警中心</a>
            <a class="ptoc-item sub" href="#sec-3-11">3.11 通信图与数据完整率</a>
            <a class="ptoc-item sub" href="#sec-3-12">3.12 运行日志</a>
            <a class="ptoc-item sub" href="#sec-3-13">3.13 AI 运维助手工作台（DeepSeek）</a>
          </div>
          <div>
            <a class="ptoc-item" href="#sec-4">4. 设备量测工作台（8980）逐页说明</a>
            <a class="ptoc-item sub" href="#sec-4-1">4.1 设备采集总览</a>
            <a class="ptoc-item sub" href="#sec-4-2">4.2 量测与参数 / 量测定义</a>
            <a class="ptoc-item sub" href="#sec-4-3">4.3 设备控制（下发与定义）</a>
            <a class="ptoc-item sub" href="#sec-4-4">4.4 日志 / 诊断 / 采样管理</a>
            <a class="ptoc-item" href="#sec-5">5. 手把手示例教学（9 讲 · 36 步全配图）</a>
            <a class="ptoc-item sub" href="#lab-1">示例 1：年/月/日下钻、同期对比与月报归档</a>
            <a class="ptoc-item sub" href="#lab-2">示例 2：气象单字段补录与暴雪推演</a>
            <a class="ptoc-item sub" href="#lab-3">示例 3：潮流微趋势、改限与曲线对比</a>
            <a class="ptoc-item sub" href="#lab-4">示例 4：3D 极夜、氢储与小多图联动</a>
            <a class="ptoc-item sub" href="#lab-5">示例 5：告警折叠、确认、控调与审计</a>
            <a class="ptoc-item sub" href="#lab-6">示例 6：scdfe_d 改周期、核量测与控调</a>
            <a class="ptoc-item sub" href="#lab-7">示例 7：通信四遥、完整率与日志树</a>
            <a class="ptoc-item sub" href="#lab-8">示例 8：Ctrl+K、主题三语与浅色结果页</a>
            <a class="ptoc-item sub" href="#lab-9">示例 9：AI 工作台全流程（配置/排队/删查/停靠）</a>
            <a class="ptoc-item" href="#sec-6">6. 界面怎么调顺手（侧栏/主题/快捷键）</a>
            <a class="ptoc-item" href="#sec-7">7. 数据存在哪、为什么不补假数</a>
            <a class="ptoc-item" href="#sec-8">8. 常用 HTTP 接口与 AI MCP 服务</a>
            <a class="ptoc-item sub" href="#sec-8-1">8.1 综合监控门户（8981）</a>
            <a class="ptoc-item sub" href="#sec-8-2">8.2 设备量测工作台（8980）</a>
            <a class="ptoc-item sub" href="#sec-8-3">8.3 AI 接入：MCP 服务（Stdio / 8982）</a>
            <a class="ptoc-item" href="#sec-9">9. 怎么安装启动、文件放哪</a>
            <a class="ptoc-item" href="#sec-10">10. 出了常见毛病怎么查</a>
            <a class="ptoc-item" href="#sec-11">11. 项目总结</a>
            <a class="ptoc-item sub" href="#sec-11-1">11.1 已完成功能与架构落地</a>
            <a class="ptoc-item sub" href="#sec-11-2">11.2 现场使用边界与安全规范</a>
            <a class="ptoc-item sub" href="#sec-11-3">11.3 后续演进方向</a>
          </div>
        </div>
      </section>

      <!-- 1. 项目背景、设计目的与产品特点 -->
      <h2 id="sec-1">1. 项目背景、设计目的与产品特点</h2>

      <h3 id="sec-1-1">1.1 项目背景：为什么要做这套软件</h3>
      <p>南极秦岭站建在罗斯海恩克斯堡岛，远离大陆，没有外面的大电网可以搭线。全站科考、生活、供暖、通信要用的电，全靠站里自己建的一套离网微电网撑着——里面既有 11 台风机、4 组光伏，又有 8 套交直流电化学储能、一套电制氢加燃料电池氢能系统，还有 4 台柴油发电机做最后兜底，再加上母线、变流器、开关、线路，大大小小一共 <strong>222 台设备、650 多项实时量测和 395 个遥控遥调点</strong>。</p>
      <p>在南极管这么一套离网系统，和内地普通变电站差别很大，现场有几个实打实的难处：</p>
      <ul>
        <li><strong>天气脾气极怪，发用电波动剧烈</strong>：夏天极昼太阳一直挂着、光伏和风电出力足，冬天极夜没太阳、气温掉到零下三十多度，下降风一刮能超 20 m/s，风机可能覆冰切出，电池在低温下能放出来的电量会打折，站里采暖用电还要猛涨。</li>
        <li><strong>柴油运一趟极贵，得尽量多吃绿电</strong>：柴油靠破冰船补给，每多烧一吨都是真金白银，但也绝不能为了省油把站里断电，必须在「多用风光氢储」和「保供电不断」之间时刻算账。</li>
        <li><strong>站内是纯离线局域网</strong>：极地卫星带宽很紧张，任何依赖外网字体、外网地图、外网 JS 库（CDN）的网页到站里根本打不开。</li>
        <li><strong>现场人手少，值班员和工程师都得兼顾多摊活</strong>：以前查一次故障往往要在数据库命令行、接线图软件、日志文件之间来回切，看统计还要手工导原始点表用 Excel 算半天，既费劲又容易算错。</li>
      </ul>

      <h3 id="sec-1-2">1.2 设计目的：解决哪几件实事</h3>
      <p>做这套软件，目标非常实在，不搞花架子，重点把现场最常干的四件事理顺：</p>
      <ol>
        <li><strong>让值班员一眼看清“站里电够不够、哪出毛病了”</strong>：打开浏览器，发电多少、用电多少、电池还剩多少、氢罐压力多大、哪台 RTU 掉线、哪台设备越限，在一个画面里明明白白摆出来。</li>
        <li><strong>让发电量、节油量和历史曲线随时对得上账</strong>：后台自动按分钟、按小时把真实采样汇总好，查今天、查上个月、查全年都能秒开，点一下直接导 CSV 表格给科考站留底汇报。</li>
        <li><strong>让工程师改配置、查点表不用再啃黑框命令行</strong>：专门单独做一个 8980 工作台，把采集周期、点表映射、测点质量、人工屏蔽、控调下发测试全搬到网页里，改完还能看草稿对比和审计记录。</li>
        <li><strong>把高危操作管严，绝不让手滑酿事故</strong>：平时值班默认锁在「只读监盘」状态，真要远程合分闸、调定值或改越限阈值，必须先手动解锁、过二次确认弹窗，并且谁改的、什么时候改的、改成了多少，全部写进数据库留证。</li>
      </ol>

      <h3 id="sec-1-3">1.3 产品特点：和普通大屏看板有什么不一样</h3>
      <div class="feat-grid">
        <div class="feat-card">
          <strong>1. 双端分开，值班和工程各干各的活</strong>
          <p><code>8981</code> 门户专门给值班员盯盘、查曲线、看 3D、出报表；<code>8980</code> 工作台专门给工程师配点表、调周期、测控调。互相不干扰，右上角点一下又能秒跳。</p>
        </div>
        <div class="feat-card">
          <strong>2. 没数就画横杠，绝不编假数糊弄人</strong>
          <p>所有数字都直接从现场 SQLite 库和真实一次接线图 <code>devices.svg</code> 里来。哪个传感器没接上、哪天没开采集，界面就干干净净显示 <code>—</code>，曲线直接断开留白，绝不拿 0 或模拟数顶替。</p>
        </div>
        <div class="feat-card">
          <strong>3. 纯离线单机可跑，零外网依赖</strong>
          <p>后端只用 Python 标准库 + SQLite WAL，前端连 Three.js 3D 引擎和图标都打包在本地，不装第三方数据库、不连互联网，在南极局域网插上电就能稳跑。</p>
        </div>
        <div class="feat-card">
          <strong>4. 加载快、不卡顿、省机器资源</strong>
          <p>首页首屏不加载笨重的 3D 引擎（点进 3D 页才按需加载，切走自动停渲染）；历史统计走永久小时汇总表，查一整年电量只要几毫秒；支持 HTTP 长连接与 SSE 推送。</p>
        </div>
        <div class="feat-card">
          <strong>5. 页面紧凑实用，屏幕 80% 留给图和表</strong>
          <p>去掉无意义的营销大留白，把核心指标压成单行窄条，表格行高紧凑，一屏就能看清几十台设备和多条曲线；支持 <code>Ctrl+K</code> 全局快搜和数字键 <code>0~9</code> 秒切画面。</p>
        </div>
        <div class="feat-card">
          <strong>6. 14 套亮/暗主题 + 中/英/俄三语无缝切</strong>
          <p>白天强光值班切浅色主题不反光，夜班盯屏切暗色主题不刺眼；国际联合科考交流时，右上角点一下就能无刷新切成英文或俄文界面。</p>
        </div>
      </div>

      <!-- 2. 总体架构与数据流 -->
      <h2 id="sec-2" class="page-break">2. 软件怎么搭的、数据怎么流</h2>
      <p>这套系统不用装 MySQL 或 Redis 这类重型数据库，核心就是三张分工明确的 SQLite 文件库，加上两份只读静态资料（设备模型库 <code>devices.db</code> 和一次接线图 <code>devices.svg</code>），整条链路一眼就能顺下来：</p>
      <ol>
        <li>前置通信程序把现场 IEC-104 / Modbus 采上来的四遥原始点写进 <strong><code>scdfe_c.db</code></strong>；</li>
        <li><strong><code>scdfe_d</code>（8980 端口）</strong> 按设定周期（默认 5 秒）从 <code>scdfe_c.db</code> 读数，按点表换算成工程值、算好质量字和越限状态，存进按设备分类的实体宽表 <strong><code>scdfe_d.db</code></strong>；遥控/遥调指令也是通过它校验闭锁后再交给前置执行；</li>
        <li><strong><code>scada_portal</code>（8981 端口）</strong> 一边实时读 <code>scdfe_d.db</code> 给网页看当前工况，一边把采样按「秒级原始 → 1 分钟聚合 → 1 小时全站永久汇总」三级存进 <strong><code>scada_portal_history.db</code></strong>，告警确认、检修挂牌、控调审计和气象补录也都存这里。</li>
      </ol>
      <div class="arch-figure">
        <svg viewBox="0 0 820 250" xmlns="http://www.w3.org/2000/svg">
          <defs>
            <marker id="arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M0,1 L9,5 L0,9 z" fill="#0284c7" />
            </marker>
          </defs>
          <rect x="14" y="20" width="166" height="58" rx="8" fill="#e0f2fe" stroke="#0284c7" stroke-width="1.4"/>
          <text x="97" y="44" text-anchor="middle" font-size="12.5" font-weight="700" fill="#0c4a6e">前置采集库 scdfe_c.db</text>
          <text x="97" y="64" text-anchor="middle" font-size="11" fill="#0369a1">IEC-104 / Modbus 四遥点</text>

          <rect x="14" y="96" width="166" height="58" rx="8" fill="#f1f5f9" stroke="#64748b" stroke-width="1.4"/>
          <text x="97" y="120" text-anchor="middle" font-size="12.5" font-weight="700" fill="#1e293b">设备模型库 devices.db</text>
          <text x="97" y="140" text-anchor="middle" font-size="11" fill="#475569">额定容量 / 切出风速 / 油耗</text>

          <rect x="14" y="172" width="166" height="58" rx="8" fill="#fef3c7" stroke="#d97706" stroke-width="1.4"/>
          <text x="97" y="196" text-anchor="middle" font-size="12.5" font-weight="700" fill="#78350f">一次接线图 devices.svg</text>
          <text x="97" y="216" text-anchor="middle" font-size="11" fill="#92400e">真实支路拓扑与量测槽位</text>

          <rect x="236" y="34" width="186" height="106" rx="10" fill="#ecfdf5" stroke="#059669" stroke-width="1.6"/>
          <text x="329" y="60" text-anchor="middle" font-size="13" font-weight="700" fill="#065f46">scdfe_d 工作台 (:8980)</text>
          <text x="329" y="81" text-anchor="middle" font-size="11" fill="#047857">• 周期采集与质量/越限判定</text>
          <text x="329" y="99" text-anchor="middle" font-size="11" fill="#047857">• 实体宽表 scdfe_d.db</text>
          <text x="329" y="117" text-anchor="middle" font-size="11" fill="#047857">• 遥控/遥调闭锁与回执回写</text>

          <rect x="236" y="164" width="186" height="66" rx="10" fill="#f5f3ff" stroke="#7c3aed" stroke-width="1.4"/>
          <text x="329" y="188" text-anchor="middle" font-size="12" font-weight="700" fill="#4c1d95">scada_portal_history.db</text>
          <text x="329" y="206" text-anchor="middle" font-size="10.5" fill="#5b21b6">秒级明细 / 分钟聚合 / 小时永久表</text>
          <text x="329" y="221" text-anchor="middle" font-size="10.5" fill="#5b21b6">告警确认 / 检修挂牌 / 控调审计</text>

          <rect x="480" y="20" width="194" height="210" rx="10" fill="#eff6ff" stroke="#2563eb" stroke-width="1.8"/>
          <text x="577" y="46" text-anchor="middle" font-size="13.5" font-weight="700" fill="#1e3a8a">scada_portal 门户 (:8981)</text>
          <text x="577" y="70" text-anchor="middle" font-size="11" fill="#1d4ed8">HTTP/1.1 Keep-Alive + SSE 推送</text>
          <rect x="494" y="82" width="166" height="32" rx="5" fill="#ffffff" stroke="#93c5fd"/>
          <text x="577" y="102" text-anchor="middle" font-size="11" fill="#0f172a">监控大屏（7 页 · 含 3D/统计）</text>
          <rect x="494" y="122" width="166" height="32" rx="5" fill="#ffffff" stroke="#93c5fd"/>
          <text x="577" y="142" text-anchor="middle" font-size="11" fill="#0f172a">拓扑资产（潮流图 / 设备图）</text>
          <rect x="494" y="162" width="166" height="32" rx="5" fill="#ffffff" stroke="#93c5fd"/>
          <text x="577" y="182" text-anchor="middle" font-size="11" fill="#0f172a">运维诊断（告警 / 通信 / 日志）</text>
          <text x="577" y="216" text-anchor="middle" font-size="10.5" fill="#475569">14 主题 · 中/英/俄 · 说明书下载</text>

          <rect x="716" y="76" width="90" height="96" rx="10" fill="#0f172a" stroke="#38bdf8" stroke-width="1.5"/>
          <text x="761" y="114" text-anchor="middle" font-size="12" font-weight="700" fill="#f8fafc">Web 浏览器</text>
          <text x="761" y="135" text-anchor="middle" font-size="10.5" fill="#94a3b8">值班监控端</text>
          <text x="761" y="152" text-anchor="middle" font-size="10.5" fill="#38bdf8">纯离线运行</text>

          <line x1="180" y1="49" x2="234" y2="66" stroke="#0284c7" stroke-width="1.6" marker-end="url(#arr)"/>
          <line x1="180" y1="125" x2="234" y2="106" stroke="#0284c7" stroke-width="1.6" marker-end="url(#arr)"/>
          <line x1="180" y1="201" x2="478" y2="165" stroke="#d97706" stroke-width="1.4" stroke-dasharray="5 3" marker-end="url(#arr)"/>
          <line x1="422" y1="86" x2="478" y2="86" stroke="#0284c7" stroke-width="1.8" marker-end="url(#arr)"/>
          <line x1="422" y1="196" x2="478" y2="160" stroke="#7c3aed" stroke-width="1.6" marker-end="url(#arr)"/>
          <line x1="674" y1="124" x2="714" y2="124" stroke="#0284c7" stroke-width="1.8" marker-end="url(#arr)"/>
        </svg>
        <div class="arch-cap">图 2-1 南极秦岭站 SCADA 双端协同架构与数据流向</div>
      </div>

      <!-- 3. 综合监控门户 12 大视图逐页说明 -->
      <h2 id="sec-3" class="page-break">3. 综合监控门户（scada_portal · 8981）逐页说明</h2>
      <p>浏览器打开 <code>http://127.0.0.1:8981/</code> 就是值班监控门户。顶栏左边控制自动刷新频率（<code>2秒 / 5秒 / 10秒 / 暂停</code>）、手动刷新和在线心跳；右边依次是气象胶囊、工程配置齿轮（去 <code>8980</code>）、<strong>书本图标（软件说明书在线看 / 下 HTML / 下 PDF）</strong>、地球图标（切语言和 14 套主题）和全屏按钮。左侧菜单按用途分成「监控大屏」「拓扑与资产」「运维诊断」三组，一共 12 个页面。</p>

      <h3 id="sec-3-1">3.1 系统首页（地址 <code>/</code>，快捷键 <code>1</code>）</h3>
      <p>这个页面用来一眼看全站大局，适合平时投在大屏上或接待汇报：</p>
      <ul>
        <li><strong>最上面 5 块累计卡</strong>：直接从永久小时表里算出来，依次是运行总天数、负荷总用电、柴油总发电、新能源总发电和柴油总节约量（按模型库真实油耗率折算成吨）。</li>
        <li><strong>正中间绿电占比环</strong>：显示此刻站里风电 + 光伏 + 氢发加起来占全站总发电的百分比，下面跟着具体的绿电功率和总发电功率。</li>
        <li><strong>左右 7 路实时功率浮标</strong>：左边列光伏、风机、制氢、氢电，右边列柴发、电储（带 SOC 百分比）、负荷，带发光流线连到中间，储能充电和放电时箭头方向会自动反过来。</li>
        <li><strong>最下面 4 项分类累计</strong>：分别统计风机、光伏、储能和氢能各自累计发了多少万度电；右上方气象条点一下就能打开极地气象弹窗。</li>
      </ul>
      __SHOT_HOME__

      <h3 id="sec-3-2" class="page-break">3.2 极地管控与气象工况（地址 <code>/cockpit</code>，快捷键 <code>2</code>）</h3>
      <p>这个页面专门盯着极地气候对供电安全的影响，适合寒潮、大风或极夜值班时常开：</p>
      <ul>
        <li><strong>保供韧性指标</strong>：用模型库里真实的储能容量和当前 SOC，算出电池还能单独顶几个小时（孤网自持时长），同时列出储氢压力（MPa）和量测数据健康率。</li>
        <li><strong>风光与储能调度区</strong>：把风电和光伏的在线台数、今日发电和实时出力拆开看；下方逐组追踪电化学储能的实时充放功率。</li>
        <li><strong>源荷趋势图（<code>6h / 12h / 24h</code>）</strong>：把风、光、柴、储和总负荷叠在同一张图上，点图例能单关某一条线，鼠标滑上去能看精确时刻数值。</li>
        <li><strong>南极气象与环境工况弹窗</strong>：点顶栏气象胶囊就能开，标题旁直接标出当前自动在线的传感器数（如 <code>实测 2/6</code>）。后端已全面支持从风/光设备及独立气象站表自动识别室外气温、风速、辐照、大气气压（hPa）、叶片覆冰等级（0~3）和积雪天气，一旦现场在 <code>scdfe_d</code> 补齐点表映射便自动升级为「全量自动实测」；未接全时仍支持按需单字段补录或 5 套极端预设推演，演练完点「恢复实测」一键还原。</li>
      </ul>
      __SHOT_COCKPIT__
      __SHOT_WEATHER__

      <h3 id="sec-3-3" class="page-break">3.3 运行态势（地址 <code>/dispatch</code>，快捷键 <code>3</code>）</h3>
      <p>这是当班调度员最常停驻的工作台，信息密但不乱，不用切页面就能把核心情况看全：</p>
      <ul>
        <li><strong>左上电气安全裕度</strong>：4 个仪表盘盯着交流母线（380V）、直流母线（750V）、电储能 SOC 和储氢余量。</li>
        <li><strong>左下实时源荷构成</strong>：把发电侧（风/光/柴/储能放电/氢电）和用电侧（交直流负荷/制氢/储能充电）排成进度条，谁扛大梁一目了然。</li>
        <li><strong>中间主设备矩阵 + 趋势图</strong>：上面按发电、储氢、变流、开关分类筛设备，每台卡上标着运行状态和告警数；下面盯着总发电、总负荷和绿电率走势。</li>
        <li><strong>右侧实时快报</strong>：上面滚着最新高优告警（可以直接点定位或确认），下面列着各 RTU 链路健康条。</li>
      </ul>
      __SHOT_DISPATCH__

      <h3 id="sec-3-4">3.4 全景流向（地址 <code>/energy-flow</code>，快捷键 <code>4</code>）</h3>
      <p>如果你想抛开繁杂的一次开关细节，只看风、光、储、氢、柴、负荷六大块之间电是怎么流来流去的，点这个页面最直白：线条方向和粗细跟实时功率联动，同时附带气象耦合状态和全站摘要。</p>
      __SHOT_ENERGYFLOW__

      <h3 id="sec-3-5" class="page-break">3.5 3D 站区（地址 <code>/scene3d</code>）</h3>
      <p>把秦岭站站区做成可自由转动的离线三维模型，而且做了按需懒加载——不点开这个页面时不会下载 3D 库，切到别的页面会自动停渲染省显卡：</p>
      <ul>
        <li><strong>7 块站区建筑全按真数据联动</strong>：南十字星三翼主楼、风机群（叶片转速跟真实风速和风电出力走）、光伏阵、电化学储能舱（舱外竖条液位颜色随 SOC 变）、储氢瓶组、柴发舱和母线中枢，通道里的发光粒子按真实功率正负反向流动。</li>
        <li><strong>看图很顺手</strong>：顶部 7 个机位一键切视角，支持<strong>极昼 / 极夜</strong>切换、自动环绕、多机位巡游、隐藏浮标和复位；鼠标左键转视角、右键平移、滚轮拉近，键盘 <code>W A S D</code> 前后左右漫游、<code>Q / E</code> 上下升降。</li>
        <li><strong>点建筑出设备清单</strong>：点任意建筑群或 3D 标签，右边滑出实时检视栏列出该区所有设备功率/SOC，点其中哪台直接跳去「设备图」。</li>
      </ul>
      __SHOT_SCENE3D__

      <h3 id="sec-3-6" class="page-break">3.6 统计报表与能流桑基（地址 <code>/statistics</code>，快捷键 <code>0</code>）</h3>
      <p>专门用来查日报、月报、年报和对账导出，背后走永久保留的 <code>station_hourly_stats</code> 汇总表，查全年也只要几毫秒：</p>
      <ul>
        <li><strong>顶部工具栏、跨年同期对比与月报归档</strong>：切按日 / 按月 / 按年、前后翻页、日历或已有日期快选（有数据月份标 <code>•</code>）；勾选 <strong>「同期对比」</strong> 即在指标条展示去年同期发电/用电/绿电同比涨跌，并在柱线/多源曲线叠加去年同期总发电紫色虚线（去年无记录时明确提示不造假）；点击 <strong>「月报归档」</strong> 可管理后台自动归档的已完结历史月报或手动立即归档任意月份，支持在线预览与下载 A4 打印版 HTML / CSV。</li>
        <li><strong>单行核心指标条</strong>：一排写清本期总发电、总用电、绿电占比、各路电源电量、峰值负荷、储能均值 SOC 和有效统计时段数。</li>
        <li><strong>4 种图随便切</strong>：
          <ol>
            <li><strong>电量柱线</strong>：各电源堆叠柱 + 总用电红线 + 制氢虚线，点图例可单藏任意项；</li>
            <li><strong>多源曲线</strong>：各路电源拆成折线并排比，缺采集时段自动断开；</li>
            <li><strong>峰荷绿电</strong>：左轴看峰值功率（kW），右轴看绿电占比和储能 SOC（%）；</li>
            <li><strong>能流桑基</strong>：左右两列贝塞尔流带，一眼看清发出来的电多少给了常规负荷、多少去制氢、多少充进电池。</li>
          </ol>
        </li>
        <li><strong>逐级下钻与合计行</strong>：按年点某月直接钻进按月，按月点某天直接钻进按日；下方明细表带固定表头和吸底合计行，空白时段灰显 <code>—</code>。</li>
      </ul>
      __SHOT_STAT_BAR__
      __SHOT_STAT_YOY_MULTI__
      __SHOT_STAT_SANKEY__

      <h3 id="sec-3-7" class="page-break">3.7 专项分析（地址 <code>/analytics</code>）</h3>
      <p>想深挖设备干活好不好、电池偏不偏、几个不同单位的量怎么对比，就来专项分析（顶栏可切 <code>6h / 12h / 24h</code>）：</p>
      <ul>
        <li><strong>源荷特性与风机功率曲线劣化预警</strong>：画「风速 vs 风电总出力」和「辐照 vs 光伏总出力」真实散点图，并在风电散点图叠加<strong>理论分段三次参考曲线（虚线）</strong>与紧凑图例；下方按每台风机真实单机额定容量计算性能比 <code>PR</code> 与劣化偏差，标题栏给出全风场均值 <code>PR</code> 与健康评价，单机行右侧标出「正常 / 关注 / 劣化预警」徽标（悬停对比实测与理论参考 kW），<strong>点击任意风机或储能行可直接跳到「设备图」定位该设备</strong>。</li>
        <li><strong>储能与氢能</strong>：左上看 8 套储能的 SOC 进度条、交直流类型和最大 <code>ΔSOC</code> 压差；右上是动态 SVG 工艺图，从电制氢到储氢罐再到燃料电池全流程实时走数；下方是 24h SOC 与储氢压力双轴曲线。</li>
        <li><strong>多测点小多图</strong>：当风电（kW）、电压（V）、SOC（%）挤在一张图里看不清时，来这里左边勾最多 8 个测点，右边纵向各画一条独立小图但共用同一时间轴，鼠标滑上去<strong>全图同步竖线十字准星</strong>一起报数，还能直接导 CSV。</li>
      </ul>
      __SHOT_AN_GEN__
      __SHOT_AN_STORAGE__
      __SHOT_AN_MULTI__

      <h3 id="sec-3-8" class="page-break">3.8 潮流图（地址 <code>/powerflow</code>，快捷键 <code>5</code>）</h3>
      <p>直接拿站里的真实一次系统矢量图 <code>devices.svg</code> 往上贴实时数据，跟平时画的电气接线图一模一样：</p>
      <ul>
        <li><strong>看大图不费劲</strong>：滚轮对着光标缩放、左键拖着走、点「适应」一键回全图、勾「仅异常/分闸」快速高亮问题设备，左下角小地图能拖框定位。</li>
        <li><strong>潮流方向会动</strong>：支路箭头方向按真实有功正负实时流动，送电还是倒送一眼就明。</li>
        <li><strong>鼠标悬停出微趋势</strong>：把鼠标停在图上任意一个量测数值上，当场弹出小趋势窗，在窗里就能切「当分 / 当时 / 当日」翻波形，不用来回跳页面。</li>
      </ul>
      __SHOT_POWERFLOW__

      <h3 id="sec-3-9">3.9 设备图（地址 <code>/devices</code>，快捷键 <code>6</code>）</h3>
      <p>查单台设备细账、改量测上下限、发就地控调指令、拉历史对比曲线都在这儿：</p>
      <ul>
        <li><strong>快速找设备</strong>：上面按大类切（风电/光伏/柴发/储能/氢能/变流器/负荷/线路/母线/开关），左边支持按异常、运行、星标收藏和关键字过滤。</li>
        <li><strong>实时监控 + 在线改限值</strong>：右侧一张张卡片列全该设备所有测点的实时值、RTU 点号、质量状态和上下限；点限值小胶囊直接弹窗改 <code>min / max</code> 并回写库。</li>
        <li><strong>就地指令（控调）</strong>：先点左下角小锁解锁「值班控调」，切到「就地指令」页签就能下发遥控合分或遥调设定值。</li>
        <li><strong>历史曲线与对比</strong>：支持选日期、选 <code>1h / 6h / 12h / 24h</code>、自动双 Y 轴、鼠标拖框放大、勾「昨日同比」，还能点「+ 对比」把最多 8 台设备拉到同一张图里比。</li>
      </ul>
      __SHOT_DEVICES__
      __SHOT_DEVICE_TREND__

      <h3 id="sec-3-10" class="page-break">3.10 告警中心（地址 <code>/alarms</code>，快捷键 <code>7</code>）</h3>
      <p>集中看和处理站里所有异常报警，避免漏掉重要故障：</p>
      <ul>
        <li><strong>筛选与防刷屏</strong>：支持切「活动告警 / 历史告警」、按类型和确认状态筛选、关键字搜设备；某台 RTU 掉线时勾上 <strong>「按 RTU 折叠」</strong>，瞬间把几百条同一源头的通信告警收拢成一条。</li>
        <li><strong>检修挂牌</strong>：某台设备计划停机检修时，先挂个检修牌写清原因和时长，再勾「隐藏挂牌」，免得检修期间一直刷假报警。</li>
        <li><strong>带备注确认 + 声音提醒</strong>：确认告警时填上值班员姓名和核查备注，直接存进库里重启不丢；顶栏可开新告警声音提示，也能导 CSV 交接班。</li>
      </ul>
      __SHOT_ALARMS__
      __SHOT_ALARM_MAINT__

      <h3 id="sec-3-11">3.11 通信图与数据完整率（地址 <code>/comm</code>，快捷键 <code>8</code>）</h3>
      <p>查前置通信通不通、原始点号对不对、最近半个月有没有偷偷丢数据，看这三个页签就够了：</p>
      <ul>
        <li><strong>RTU 与通信通道</strong>：顶部卡片看各 RTU 健康百分比（<strong>点击任意 RTU 卡片可直接跳至「四遥数据」并自动筛出该 RTU 测点</strong>），下面双表列清规约、IP、连接状态、四遥点数、收发错帧和最近心跳。</li>
        <li><strong>四遥数据</strong>：按 RTU 和 <code>YC / YX / YT / YK</code> 分类分页查原始点，原始值、工程值、质量状态和刷新时间摆在一起对。</li>
        <li><strong>数据完整率</strong>：切近 <code>7 / 14 / 30 天</code> 看彩色热力表，15 组核心设备每天实际采了多少分钟一眼看穿（绿 <code>≥95%</code>、黄 <code>80–95%</code>、红 <code>&lt;80%</code>、没采集日灰显 <code>—</code>）。</li>
      </ul>
      __SHOT_COMM_OV__
      __SHOT_COMM_CP__

      <h3 id="sec-3-12" class="page-break">3.12 运行日志（地址 <code>/logs</code>，快捷键 <code>9</code>）</h3>
      <p>把系统运行日志、通信报文日志、控调审计日志归到一起查，不再用记事本翻大文件：</p>
      <ul>
        <li><strong>年 → 月目录树 + 文件名过滤</strong>：所有日志文件按 <code>年 / 月</code> 两级目录归好，支持一键全展/全收，左上角打几个字就能按文件名过滤，首项「全部最新日志」方便直接搜最近记录。</li>
        <li><strong>多条件筛日志</strong>：支持按进程名、级别（日志/警告/错误/报文/进程）、收发方向（RX/TX）和关键字过滤，可勾「跟随最新」实时滚动，也能导出当前过滤结果。</li>
      </ul>
      __SHOT_LOGS__

      <h3 id="sec-3-13" class="page-break">3.13 AI 运维助手工作台（DeepSeek + Agent Harness，快捷键 <code>Ctrl + J</code>）</h3>
      <p>点击顶栏右上角 <strong>「AI 助手」</strong>（或任意页面按 <code>Ctrl + J</code>、或在 <code>Ctrl + K</code> 命令面板里搜「AI」）即可呼出内置的实用化 AI 运维工作台。它直接挂在 29 个真实 SCADA MCP 工具和界面联动能力之上，支持 <strong>≥50 名值班员独立并发交互互不冲突</strong>：</p>
      <ul>
        <li><strong>窗口大小自由调节 + 14 套主画面主题 100% 跟随</strong>：居中悬浮态支持顶栏拖拽移动、双击顶栏最大化/还原、四边与四角 8 向自由拉伸缩放（尺寸与位置记忆至 <code>localStorage</code>）；切右侧停靠副驾态时支持左缘拖拽调宽（双击复位 <code>580px</code>）。全部样式复用 <code>ui-theme.css</code> 主题变量（零未定义变量），主画面切换 14 套亮/暗/科幻/毛玻璃主题时 AI 窗口即时同步。</li>
        <li><strong>左侧历史指令栏（浏览 / 筛选 / 右键菜单 / 保护删除）</strong>：支持一键显隐与右缘拖拽调宽（双击复位 <code>240px</code>），内置关键词高亮 + 时间段（今天/近 24h/7d/30d）+ 状态（已完成/处理中/失败/已中止）筛选与滑动指示器；悬停单条或右键菜单可「查看结果」「填入编辑重发」「删除该条」「删除当前筛选」或「清空全部历史」（全部经内置模态确认框二次确认且默认聚焦取消，运行中任务自动保护禁删）；底部输入框支持 <code>↑ / ↓</code> 翻查历史指令。</li>
        <li><strong>独立结果直览页 + 日志/结果/分屏三态</strong>：顶部单行分页栏支持 <strong>日志（<code>Alt+1</code>）</strong>、<strong>结果（<code>Alt+2</code>）</strong> 与 <strong>分屏（<code>Alt+S</code>，带中间可拖拽分隔条）</strong>；独立结果页全宽展示大表格与完整结构化报告，支持 <strong>上一份/下一份（<code>Alt+←/→</code>）</strong>、打印/另存 PDF、导出 Markdown 与结果全屏；日志页配备结构化步骤卡片（状态图标、<code>✓ 已达后端</code> 送达胶囊、耗时、<code>↳</code> 补充子指令树与工具调用轨迹）。</li>
        <li><strong>指令排队、实时插入当前（Steer）、排序与中止</strong>：任务执行中继续发送指令会自动进入底部可折叠「等候序列」托盘，每条排队指令支持 <strong>拖拽/上下移排序</strong>、<strong><code>↳ 插入当前</code>（或 <code>Ctrl+Enter</code> 实时注入正在运行的 DeepSeek / Harness 循环）</strong>、<strong>撤回编辑</strong> 与 <strong>直接删除</strong>；执行中可随时一键 <strong>「中止」</strong> 安全停止并落盘，当前任务结束后自动顺次拉起下一条排队指令。</li>
        <li><strong>DeepSeek 双模型 + 离网巡检兜底 + 50+ 人并发强隔离与工控审批门禁</strong>：支持 <code>DeepSeek-V3 / R1</code> 与 Ollama / vLLM 私有端点及纯离网巡检兜底；每个浏览器终端自动携带持久 <code>X-AI-Client-Id</code>，服务端基于 SQLite WAL 免锁并发读、线程局部 <code>allow_control</code> 隔离与 <code>128</code> 并发任务池，确保 50 人以上独立并发零锁库零串台；所有运维写与高危控调依然强制触发 Human-in-the-Loop 审批卡片，人工批准后才落盘并写入 <code>control_audit</code>。</li>
      </ul>
      __SHOT_AI_ASSISTANT__
      __SHOT_AI_SETTINGS__
      __SHOT_AI_HISTORY_CTX__
      __SHOT_AI_DOCKED__

      <!-- 4. scdfe_d 工作台逐页说明 -->
      <h2 id="sec-4" class="page-break">4. 设备量测与控调工作台（scdfe_d · 8980）逐页说明</h2>
      <p>浏览器打开 <code>http://127.0.0.1:8980/</code>（或在监控门户顶栏点齿轮图标）就是工程师用的配置工作台。顶栏可以切换设备库、看连接状态，右边同样放了「监控门户 ↗」和「软件说明书 ↗」快捷入口。</p>

      <h3 id="sec-4-1">4.1 设备采集总览（地址 <code>/</code>）</h3>
      <p>进来就能核对当前加载了多少台设备（222 台）、多少项量测映射（650 项）、可用多少、控调点多少（395 点）。工具栏可直接改采集周期（1–60 秒，改完存进库重启照样生效）、点一次手动采集或启停后台线程；下面实时画最近 40 批采集耗时（ms）和有效率曲线，以及每批流水。</p>
      __SHOT_D_OV__

      <h3 id="sec-4-2">4.2 量测与参数（<code>/measurements</code>）及量测定义（<code>/mappings</code>）</h3>
      <ul>
        <li><strong>量测与参数</strong>：按实体表（如 <code>ACGenerator</code>、<code>DCStorageGen</code>、<code>HydroStorage</code>）和设备名查看每个量测属性的当前值、上次值、源时标和质量状态。支持表格内批量改启用、人工禁用、权重和超时时间，提交前可以点「仅看待保存」逐条核对草稿。</li>
        <li><strong>量测定义</strong>：工程实施配点表时用，可以直接浏览前置只读源库 <code>scdfe_c.db</code> 的 YC/YX 点，新增、修改或删除设备属性跟源 RTU/点号、系数、偏移的映射关系，保存后自动同步宽表结构。</li>
      </ul>
      __SHOT_D_MEAS__
      __SHOT_D_MAPPINGS__

      <h3 id="sec-4-3" class="page-break">4.3 设备控制：指令下发（<code>/controls</code>）与指令定义（<code>/control-mappings</code>）</h3>
      <ul>
        <li><strong>指令下发</strong>：集中管理全站遥控（YK）与遥调（YT）点，发指令前后台会先查禁用闭锁有没有打开、设定值有没有越上下限，下发后实时跟踪进入 <code>scdfe_c</code> 队列、发送和回执确认状态。</li>
        <li><strong>指令定义</strong>：维护设备控制属性对应的前置点号、动作枚举值和上下限范围。</li>
      </ul>
      __SHOT_D_CTRL__
      __SHOT_D_CTRL_MAP__

      <h3 id="sec-4-4" class="page-break">4.4 运行日志（<code>/logs</code>）、运行诊断（<code>/diagnostics</code>）与采样管理（<code>/point-trends</code>）</h3>
      <ul>
        <li><strong>运行日志与记录</strong>：和门户一样用「年 → 月」目录树加文件名过滤查日志，还能切「采集批次」和「修改记录」核对每一次历史配置变更。</li>
        <li><strong>运行诊断</strong>：把单批采集拆成读源库、换算、写宽表几段看耗时，用来排查采集变慢到底卡在哪一段。</li>
        <li><strong>采样管理</strong>：按单个测点单独查实时采样曲线。</li>
      </ul>
      __SHOT_D_LOGS__
      __SHOT_D_DIAG__
      __SHOT_D_TRENDS__

      <!-- 5. 手把手示例教学（9 讲 · 36 步全配图） -->
      <h2 id="sec-5" class="page-break">5. 手把手示例教学（9 个常见场景 · 共 36 步全配图）</h2>
      <p>光看功能说明容易忘，这一章挑出值班员和工程师平时最常干的 <strong>9 件实事</strong>，拆成 <strong>36 个具体步骤</strong>，<strong>每一步都配上真机操作截图</strong>。新同事照着图点一遍，十几分钟就能独立上岗。</p>
      __LABS_HTML__

      <!-- 6. 界面怎么调顺手 -->
      <h2 id="sec-6" class="page-break">6. 界面怎么调顺手（侧边栏、主题、语言与快捷键）</h2>
      <ul>
        <li><strong>侧边栏 6 个顺手设计（8981 和 8980 共用记忆偏好）</strong>：
          <ol>
            <li><strong>滑动高亮条</strong>：切页面时左侧主题色竖条平滑跟过去，一眼知道自己在哪页。</li>
            <li><strong>三种展开方式</strong>：顶上按钮支持「悬浮展开 / 内嵌固定 / 58px 图标轨」，还能完全收起来，收起后把鼠标移到屏幕最左边缘就会弹出来。</li>
            <li><strong>分组手风琴</strong>：三个导航分组可以各自折叠，切去别的页时所属分组会自动展开。</li>
            <li><strong>窄轨浮出菜单</strong>：收成 58px 图标轨后，鼠标停在图标上会在旁边弹出文字菜单，按 <code>Esc</code> 关闭。</li>
            <li><strong>拖拽调宽</strong>：展开态把鼠标放侧栏右边沿可以拖宽拖窄（<code>172–340px</code>），<strong>双击右边沿直接恢复默认 216px</strong>。</li>
            <li><strong>菜单自己排序</strong>：鼠标停在门户菜单项上会出现 <code>⋮⋮</code> 小把手，拖着换顺序或者按 <code>Alt + ↑ / ↓</code> 微调，调完永久记住。</li>
          </ol>
        </li>
        <li><strong>14 套主题 + 中/英/俄三语</strong>：点右上角地球图标，6 套浅色（极简明亮、极地冰蓝、护眼暖纸、冷灰工程、便当盒网格、编辑杂志）和 8 套暗色（精密暗黑、深海工业蓝、北欧极夜、碳黑琥珀、毛玻璃拟态、科幻电光青、科幻赛博紫、科幻矩阵绿）随便换，中/英/俄三语实时切换不刷新页面。</li>
      </ul>
      __SHOT_UI_SIDEBAR__
      __SHOT_UI_THEME__
      <table>
        <thead>
          <tr><th style="width:19%">快捷键</th><th style="width:31%">干嘛用</th><th style="width:19%">快捷键</th><th style="width:31%">干嘛用</th></tr>
        </thead>
        <tbody>
          <tr><td class="mono">1 ~ 9</td><td>依次切首页 / 极地管控 / 态势 / 流向 / 潮流 / 设备 / 告警 / 通信 / 日志</td><td class="mono">0 / R</td><td><code>0</code> 直达「统计报表」，<code>R</code> 立即刷新当前页</td></tr>
          <tr><td class="mono">Ctrl + K</td><td>开全局命令面板（搜页面、搜 222 台设备、呼出 AI 助手、下载说明书）</td><td class="mono">Ctrl + J / /</td><td><code>Ctrl+J</code> 开/关 AI 运维助手，<code>/</code> 聚焦搜索框</td></tr>
          <tr><td class="mono">Alt + ↑ / ↓</td><td>调整侧边栏当前分组内菜单顺序</td><td class="mono">Esc</td><td>关弹窗、菜单、全屏结果与审计抽屉</td></tr>
          <tr><td class="mono">Alt + 1 / 2 / S</td><td>AI 工作台切日志 / 独立结果页 / 分屏（<code>Alt+←/→</code> 翻结果）</td><td class="mono">Ctrl + Enter / ↑↓</td><td>AI 运行中实时插入当前指令 / 输入框翻历史指令</td></tr>
          <tr><td class="mono">W A S D / Q E</td><td>在「3D 站区」前后左右漫游、上下升降</td><td class="mono">双击侧栏右缘</td><td>侧边栏宽度一键复位 216px</td></tr>
        </tbody>
      </table>

      <!-- 7. 数据存在哪、为什么不补假数 -->
      <h2 id="sec-7">7. 数据存在哪、为什么不补假数</h2>
      <p>写这条规矩是因为监控软件最怕「表面看着全有数，其实全是默认值或估算假数」。在本软件里，数据分四层存，每一层只存真采上来的记录：</p>
      <table>
        <thead>
          <tr><th style="width:28%">库 / 表名</th><th style="width:16%">粒度 / 留多久</th><th style="width:56%">存什么东西</th></tr>
        </thead>
        <tbody>
          <tr><td class="mono">scdfe_d.db 实体宽表</td><td>最新快照</td><td>按设备类型建表（如 <code>ACGenerator</code>、<code>DCStorageGen</code>、<code>HydroStorage</code>），每个量测带 8 列（当前值/质量/上次值/源时标/人工禁用/权重/RTU/点号）加 2 列上下限，控调点带 9 列闭锁和回执状态。</td></tr>
          <tr><td class="mono">device_daily_samples</td><td>秒级 / 14 天</td><td>用 <code>WITHOUT ROWID</code> 聚簇主键存高频采样，支撑单设备与多设备短时精细曲线。</td></tr>
          <tr><td class="mono">device_minute_rollup</td><td>1 分钟 / 365 天</td><td>采样落盘时顺手按分钟算好均值、最值和样本数，给风/光散点图和 30 天通信完整率热力图用。</td></tr>
          <tr><td class="mono">station_hourly_stats</td><td>1 小时 / 永久</td><td>全站每小时能源汇总（一年才 8,760 行），后台按单日分片补历史并准实时刷新，让统计报表和首页累计 <strong>&lt;5 ms</strong> 秒开。</td></tr>
          <tr><td class="mono">alarm_events / device_maintenance / control_audit / polar_weather_profile / monthly_report_archives</td><td>长期留存</td><td>分别存告警确认备注、设备检修挂牌、控调和改限审计、南极气象实测/补录配置（未接物理量老实存 <code>NULL</code>），以及自动化/手动月度归档报表索引与磁盘路径。</td></tr>
        </tbody>
      </table>
      <div class="callout ok">
        <strong>防锁库与提速机制：</strong>历史库启用 SQLite WAL 模式、<code>synchronous=NORMAL</code>、<code>wal_autocheckpoint=8000</code> 和后台非阻塞检查点；只读查询走线程局部只读连接池，多台浏览器同时开着高频刷新也不会卡死或报 <code>database is locked</code>。
      </div>

      <!-- 8. 常用 HTTP 接口与 AI MCP 服务 -->
      <h2 id="sec-8" class="page-break">8. 常用 HTTP 接口与 AI MCP 服务</h2>
      <p>如果站里其它程序想读这里的聚合数据，或者想让 AI 助手直接协助查工况、排故障、出交接班报告，既可以直接调下面的标准 JSON/CSV HTTP 接口，也可以直接接入内置的标准 MCP（Model Context Protocol）服务：</p>
      <h3 id="sec-8-1">8.1 综合监控门户（scada_portal · 8981）</h3>
      <table>
        <thead>
          <tr><th style="width:12%">方法</th><th style="width:36%">接口路径</th><th style="width:52%">用途与常用参数</th></tr>
        </thead>
        <tbody>
          <tr><td class="mono">GET</td><td class="mono">/api/health</td><td>查服务活没活、当前场景、各数据库就绪态、SSE 连接数与历史库摘要。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/events</td><td>SSE 推送流，有新采样、告警、挂牌、控调或气象变更时主动通知网页。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/overview</td><td>首页实时功率、累计电量、气象耦合和通信健康摘要。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/polar-cockpit?hours=6</td><td>极地管控 7 块卡片数据和源荷/储能曲线。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/energy-flow</td><td>全景流向 6 节点实时双向功率。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/statistics</td><td>全站日/月/年统计与导表：<code>?period=day|month|year&amp;date=...&amp;compare=prev_year&amp;format=json|csv</code>。</td></tr>
          <tr><td class="mono">GET/POST</td><td class="mono">/api/reports/monthly &amp; /archive &amp; /download</td><td>查月报归档列表、手动触发月报归档、在线预览或下载 A4 月报 HTML / CSV。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/analytics?hours=24</td><td>专项分析（风/光散点、单机条、8 储能均衡、氢能工艺和测点目录）。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/powerflow/meta &amp; /live</td><td>潮流图接线图元数据（带 ETag 缓存）与实时量测/箭头矢量。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/devices/{table}/{idx}/trend</td><td>单设备历史曲线：支持 <code>hours</code> / <code>date</code> / <code>metric</code> / <code>compare=prev_day</code>。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/trends/compare</td><td>最多 8 条跨设备测点曲线对比：<code>?targets=Table:idx:metric,...&amp;hours=24</code>。</td></tr>
          <tr><td class="mono">PUT/POST</td><td class="mono">/api/devices/{table}/{idx}/limits|control</td><td>改量测上下限（PUT）或发设备遥控/遥调（POST）。</td></tr>
          <tr><td class="mono">GET/POST</td><td class="mono">/api/alarms &amp; /api/alarms/ack</td><td>查活动/历史告警，以及单条或批量带备注确认。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/comm/completeness?days=14</td><td>近 7/14/30 天核心设备组每日采样完整率矩阵。</td></tr>
          <tr><td class="mono">GET/PUT</td><td class="mono">/api/weather</td><td>查或更新南极气象实测/补录与工况推演设置。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/api/logs/files &amp; /api/logs/read</td><td>年-月归档日志文件列表（支持 <code>?name=</code> 过滤）和日志检索。</td></tr>
          <tr><td class="mono">GET/PUT/POST</td><td class="mono">/api/ai/config &amp; /test &amp; /sessions</td><td>AI 助手 DeepSeek 配置（Key 脱敏）、连通性测试与按 <code>X-AI-Client-Id</code> 隔离的多会话增删查。</td></tr>
          <tr><td class="mono">POST</td><td class="mono">/api/ai/chat/stream &amp; /approve</td><td>DeepSeek + Harness SSE 流式对话（支持 ≥50 人独立并发）与高危/运维写操作人工审批执行。</td></tr>
          <tr><td class="mono">POST/GET/DEL</td><td class="mono">/api/ai/steer &amp; /cancel &amp; /history</td><td>运行中任务实时插队（Steer）、安全中止、并发态查询（<code>/status</code>）及指令级历史筛选/单删/批删/清空。</td></tr>
          <tr><td class="mono">GET</td><td class="mono">/manual &amp; /api/manual/download</td><td>在线看软件说明书，或加 <code>?format=html|pdf</code> 直接下载离线文件。</td></tr>
        </tbody>
      </table>

      <h3 id="sec-8-2">8.2 设备量测工作台（scdfe_d · 8980）</h3>
      <p>常用接口：<code>GET /api/health</code>、<code>GET /api/overview</code>、<code>GET /api/device-catalog</code>、<code>GET /api/device-measurements</code>、<code>PUT /api/device-parameters</code>、<code>GET/POST/PUT/DELETE /api/measurements</code>、<code>POST /api/collector/start|stop|once</code>、<code>PUT /api/collector/interval</code>、<code>GET/POST /api/controls</code>、<code>GET /api/logs</code>。</p>

      <h3 id="sec-8-3" class="page-break">8.3 AI 接入：MCP 服务（scada_mcp · Stdio / 8982）</h3>
      <p>为了方便值班员和工程师用 AI 助手直接“用大白话查站区发用电、诊断风机劣化、排查告警丢包、生成交接班与月度复盘报告”，系统内置了纯 Python 标准库实现（零第三方依赖）的标准 <strong>MCP（Model Context Protocol，兼容 <code>2025-03-26</code> / <code>2024-11-05</code>）</strong> 服务端包 <code>scada_mcp</code>，把 <code>8981</code> 门户与 <code>8980</code> 工作台的全部核心能力统一封装为 <strong>29 个工具（Tools）、7 个静态资源 + 2 个动态模板（Resources）和 5 套极地运维专家提示词（Prompts）</strong>。</p>
      <ul>
        <li><strong>双传输方式，按需接入</strong>：默认走 <strong>Stdio</strong>（供本地 Antigravity、Claude Desktop、Cursor、VS Code 等 AI 客户端直接拉起，日志严守 <code>stderr</code> 不污染协议通道）；加 <code>--transport http</code> 后启动 <strong>Streamable HTTP</strong>（默认 <code>http://127.0.0.1:8982/mcp</code>，带 <code>/health</code> 探活、<code>Mcp-Session-Id</code> 会话管理与可选 <code>--auth-token</code> Bearer 鉴权，供局域网 Agent / Dify / n8n 远程调用）。</li>
        <li><strong>在线协同 + 离线直连自动切换</strong>：只要本机 <code>8981</code>/<code>8980</code> 正在跑，MCP 会优先复用它们的内存热缓存，并在执行告警确认、挂牌、气象推演等操作时自动通过 SSE 实时刷新值班大屏；如果 Web 没开或传了 <code>--direct-only</code>，则无缝回退直连本地 SQLite 工作区，依然 100% 可用。</li>
        <li><strong>AI 友好数据整形</strong>：设备台账默认返回分页精简摘要，长历史曲线与散点自动做保留极值特征的降采样并附带 <code>min / max / avg / latest</code> 统计，防止撑爆大模型上下文，同时恪守「零造假原则」，缺传感器或无数据时段老实返回 <code>null</code>。</li>
      </ul>
      <table>
        <thead>
          <tr><th style="width:17%">能力域</th><th style="width:45%">核心 MCP Tools（共 29 个）</th><th style="width:14%">权限级别</th><th style="width:24%">典型 AI 用途</th></tr>
        </thead>
        <tbody>
          <tr><td>态势与极地总览（4）</td><td class="mono">scada_health / scada_get_overview / scada_get_polar_cockpit / scada_get_energy_flow</td><td>只读</td><td>实时发用电、绿电率、孤网自持时长、6 节点流向</td></tr>
          <tr><td>统计、劣化与归档（6）</td><td class="mono">scada_get_statistics / scada_get_analytics / scada_get_daily_report / scada_list_monthly_archives / scada_generate_monthly_archive / scada_read_monthly_archive</td><td>只读 / 运维写</td><td>日/月/年电量与跨年同比、11 台风机 PR 劣化、A4 月报归档读取</td></tr>
          <tr><td>设备与一次潮流（5）</td><td class="mono">scada_list_devices / scada_get_device_detail / scada_get_device_trend / scada_compare_trends / scada_get_powerflow_live</td><td>只读</td><td>222 台设备检索、昨日同比、8 曲线对比、一次接线潮流与分闸筛查</td></tr>
          <tr><td>告警、挂牌与审计（5）</td><td class="mono">scada_get_alarms / scada_get_alarm_history / scada_ack_alarms / scada_manage_maintenance / scada_get_control_audit</td><td>只读 / 运维写</td><td>活动/历史告警核查、带备注确认、设备检修挂牌、控调留痕审计</td></tr>
          <tr><td>通信、气象与日志（5）</td><td class="mono">scada_get_comm_status / scada_get_comm_points / scada_get_comm_completeness / scada_weather_control / scada_search_logs</td><td>只读 / 运维写</td><td>RTU/通道错帧、四遥点核对、14 天完整率、6 项气象补录推演、日志检索</td></tr>
          <tr><td>工程与物理控调（4）</td><td class="mono">scdfe_d_get_status / scada_update_device_limits / scada_dispatch_device_control / scdfe_d_collector_control</td><td>只读 / 高危双锁</td><td>8980 采集监控、量测改限、YK/YT 控调下发、采集器启停与改周期</td></tr>
        </tbody>
      </table>
      <ul>
        <li><strong>只读上下文资源（Resources）</strong>：静态资源含 <code>scada://overview</code>、<code>scada://alarms/active</code>、<code>scada://weather</code>、<code>scada://comm/status</code>、<code>scada://devices/catalog</code>、<code>scada://reports/monthly</code>、<code>scada://manual/summary</code>；动态模板支持 <code>scada://devices/{table_name}/{idx}</code> 与 <code>scada://reports/monthly/{month}</code>。</li>
        <li><strong>内置运维专家提示词（Prompts）</strong>：提供 <code>polar_shift_handover</code>（交接班巡检）、<code>troubleshoot_alarm_or_comm</code>（告警与通信排障）、<code>wind_degradation_diagnosis</code>（风机劣化诊断）、<code>extreme_weather_drill</code>（极端天气保供推演）与 <code>monthly_energy_review</code>（月度运行复盘）。</li>
      </ul>
      <div class="callout warn">
        <strong>AI 工控三层安全护栏：</strong>默认状态下高危物理控调（<code>scada_dispatch_device_control</code>）、改限（<code>scada_update_device_limits</code>）和采集器写控制处于安全闭锁态（等同于门户左下角「只读监盘锁」）。调用时默认 <code>confirm=false</code> 仅做预检返回当前值与限值范围预览；真正执行必须同时满足「启动时显式添加 <code>--allow-control</code>」与「人工授权后传 <code>confirm=true</code>」。若只需纯监控问答，可附加 <code>--read-only</code> 一键锁死全部写操作。
      </div>
      <pre><code>// 本地 AI 客户端（Antigravity / Claude Desktop / Cursor）Stdio 接入配置示例（详见 docs/mcp_setup.md）
{
  "mcpServers": {
    "qinling-scada": {
      "command": "python",
      "args": ["-B", "-m", "scada_mcp", "--workspace-root", "D:\\codex\\workspace", "--runtime-name", "realtime", "--scene-name", "qinling"],
      "cwd": "D:\\codex\\scada"
    }
  }
}</code></pre>

      <!-- 9. 怎么安装启动、文件放哪 -->
      <h2 id="sec-9">9. 怎么安装启动、文件放哪</h2>
      <ul>
        <li><strong>机器与 Python 要求</strong>：Windows 10/11/Server 或 Linux 都能跑，依赖基线已通过 <code>pyproject.toml</code> 与 <code>.python-version</code> 正式锁定在 <strong>Python 3.11+</strong>（核心监控门户、工程工作台、MCP 与 AI 助手均仅用标准库，不需要额外 <code>pip install</code> 第三方包）；看网页用新版 Chrome 或 Edge。</li>
      </ul>
      <pre><code># 1. 启动 scdfe_d 工程工作台（端口 8980，带上 --collect 启动后台周期采集；多版本环境可用 py -3.11）
py -3.11 -B -m scdfe_d.web.server --port 8980 --workspace-root D:\codex\workspace --runtime-name realtime --scene-name qinling --collect

# 2. 启动 scada_portal 监控门户（端口 8981，内置 DeepSeek + Harness AI 助手弹窗）
py -3.11 -B -m scada_portal.server --port 8981 --workspace-root D:\codex\workspace --runtime-name realtime --scene-name qinling

# 3. 启动外部 AI MCP 服务（默认 Stdio；加 --transport http --port 8982 可供局域网 Agent 调用）
py -3.11 -B -m scada_mcp --transport http --host 127.0.0.1 --port 8982 --workspace-root D:\codex\workspace --runtime-name realtime --scene-name qinling

# 4. 跑一遍全量 29 项自动化回归测试（改代码后推荐跑）
py -3.11 -m unittest tests.test_ai_harness tests.test_scada_mcp tests.test_scada_portal tests.test_scdfe_d_controls tests.test_scdfe_d_interval -v</code></pre>
      <pre><code>&lt;workspace_root&gt;/&lt;scene_name&gt;/&lt;runtime_name&gt;/
├── model/devices.svg                  # 站里的一次系统矢量接线图
└── sqldb/
    ├── fes/scdfe_c.db                 # 前置四遥源库（只读）
    ├── model/devices.db               # 静态设备参数与额定容量库
    └── scada/
        ├── scdfe_d.db                 # 设备量测与控调宽表库
        ├── scada_portal_history.db    # 门户分级历史与审计库（WAL 模式）
        └── logs/YYYY/MM/*.log         # 统一按「年/月」分目录放好的运行/报文/控制日志</code></pre>

      <!-- 10. 出了常见毛病怎么查 -->
      <h2 id="sec-10">10. 出了常见毛病怎么查</h2>
      <table>
        <thead>
          <tr><th style="width:26%">看到的现象</th><th style="width:32%">多半是什么原因</th><th style="width:42%">按什么顺序排查</th></tr>
        </thead>
        <tbody>
          <tr><td>全站数字都显示 <code>—</code>，或量测健康率掉到 <code>0%</code></td><td><code>scdfe_d</code> 后台采集没开，或者源库 <code>scdfe_c.db</code> 太久没刷时间戳被判超时无效。</td><td>先开 <code>http://127.0.0.1:8980/</code> 看采集是不是停了；再进门户「通信图」查哪台 RTU 断链或心跳停走。</td></tr>
          <tr><td>气温 / 气压 / 覆冰显示 <code>—</code></td><td>现场还没接对应传感器，程序按规矩留空不编数。</td><td>真需要评估采暖或覆冰时，点顶栏气象胶囊单独补填那一项就行，不想补就让它保持 <code>—</code>。</td></tr>
          <tr><td>统计报表里某几个小时或某几天是空的</td><td>那段时间没开采集，或者刚升级完后台还在补算历史小时表。</td><td>稍等几秒刷新一下，再去「通信图 → 数据完整率」看看那几天到底采了多少分钟。</td></tr>
          <tr><td>更新代码后网页样子没变</td><td>浏览器还缓存着旧版 JS/CSS 文件。</td><td>按 <code>Ctrl + F5</code> 强刷缓存，并确认 <code>8980</code> 和 <code>8981</code> 两个后台进程都重启过了。</td></tr>
          <tr><td>改完功能想重新生成说明书和截图</td><td>界面更新后需要同步刷新全套操作截图与离线文档。</td><td>确保双端开着，依次跑 <code>node tools/capture_manual_shots.mjs</code> 和 <code>py -3.11 -B tools/build_manual.py</code>，<code>docs/</code> 里的 HTML 和 PDF 就会自动更新。</td></tr>
        </tbody>
      </table>

      <div class="callout warn">
        <strong>安全提醒：</strong>做遥控合分、遥调改定值或改量测上下限之前，先看清左下角是不是真的需要解锁、设备有没有挂检修牌。每一次下发和修改都会记操作人和时间进 <code>control_audit</code> 和控制日志，操作完记得顺手把小锁重新锁回「只读监盘」。
      </div>

      <!-- 11. 项目总结 -->
      <h2 id="sec-11" class="page-break">11. 项目总结</h2>
      <p>回头看整个南极秦岭站综合能量管理系统（SCADA）从搭底座到今天能顺畅跑在浏览器里，我们一直咬死一条底线：<strong>所有画面、曲线、报表和 3D 模型必须老老实实挂在真实数据库和真实接线图上，值班员用着顺手，工程师排障有据可查，断了外网也照样稳稳干活。</strong></p>

      <h3 id="sec-11-1">11.1 目前已经扎扎实实做完的事</h3>
      <ul>
        <li><strong>把“值班盯盘”和“工程维护”彻底理清</strong>：<code>8981</code> 监控门户覆盖了首页大屏、极地气象推演、运行态势、全景流向、离线 3D 站区、按日/月/年统计与桑基图、专项分析（散点/氢储工艺/小多图）、一次潮流图、设备图、告警中心、通信完整率与年-月日志树共 12 个页面；<code>8980</code> 工作台把采集节拍、点表映射、批量调参、指令下发和诊断全部网页化。</li>
        <li><strong>把高阶运维分析、自动归档、MCP 与站内多用户 AI 工作台一并落地</strong>：全面支持全量 6 项环境传感器自动识别；统计报表内置跨年同期对比（YoY）与自动化/手动 A4 月报归档；专项分析内置风机分段三次理论基准与单机性能比 <code>PR</code> 劣化预警；新增纯 Python 3.11 标准库 <code>scada_mcp</code> 服务（Stdio / Streamable HTTP 8982，29 Tools + 7+2 Resources + 5 Prompts），并在门户顶栏内置基于 <strong>DeepSeek（V3/R1）+ Agent Harness</strong> 的全功能 AI 运维工作台（支持窗口自由缩放与停靠调宽、14 套主画面主题 100% 跟随、左侧历史指令筛选/右键/二次确认删除、独立结果直览页与分屏模式、等候序列排队/排序/实时插队/安全中止，以及基于 <code>X-AI-Client-Id</code> + SQLite WAL 免锁并发读的 ≥50 人独立并发隔离与 Human-in-the-Loop 工控审批门禁）。</li>
        <li><strong>把性能和体验卡点一个个抠掉了</strong>：依赖基线正式固化为 Python 3.11（<code>pyproject.toml</code> / <code>.python-version</code>），首页首屏不加载 3D 库，HTTP 开启长连接且静态大图免重复压缩，历史库做了 WAL 防阻塞、分批清理和永久小时汇总表，AI 会话独立存储于轻量 WAL 库 <code>scada_ai_assistant.db</code> 零写锁争抢；前端修复了徽标语义色、视图裁切、表头透字、弹窗快捷键穿透与控调竞态，并把国际化增量翻译和 14 套亮/暗主题调顺。</li>
        <li><strong>把文档和培训直接嵌进系统里</strong>：把这本带 70 张真机实景截图、9 讲 36 步手把手教学（每项操作均有图可查）的标准 A4 打印版说明书直接挂在双端顶栏与 <code>Ctrl+K</code> 命令面板里，随时能在线看，也能点一下导出离线 HTML 或 A4 PDF 打印装订。</li>
      </ul>

      <h3 id="sec-11-2">11.2 现场使用时需要注意的边界</h3>
      <ul>
        <li><strong>本软件负责监视、记录、分析与经确认后的控调下发，不替代底层继电保护与微网控制器（EMS）的毫秒级闭环保护</strong>；遇到设备硬故障或保护动作，仍以一次保护装置和现场规程为准。</li>
        <li><strong>数据质量完全依赖前置采集链路</strong>：如果 <code>scdfe_c.db</code> 长时间未刷新或现场传感器离线，系统会如实标红质量异常或显示 <code>—</code>，需要结合「通信图」和前置规约程序一起排查。</li>
        <li><strong>离线浏览器、AI MCP 与控调权限</strong>：建议值班机统一安装新版 Chrome 或 Edge；平时值班保持门户「只读监盘」锁定态，AI 接入 MCP 时默认保持高危控调闭锁（仅预检不落盘），确需下发控调后再临时解锁并复核 <code>control_audit</code> 审计记录。</li>
      </ul>

      <h3 id="sec-11-3">11.3 后续可以继续打磨的方向</h3>
      <ul>
        <li>随着站里陆续补装更多室外气温、大气气压和叶片覆冰传感器，只需在 <code>scdfe_d</code> 里配好点表映射，系统即可零改代码自动亮出「全量自动实测」。</li>
        <li>后续可结合站内调度规程，继续扩展多用户角色分级权限、站间多微网汇总看板以及基于长周期历史数据的短期风光发电预测与柴发经济启停建议。</li>
      </ul>

      <footer class="m-footer">
        <span>南极秦岭站综合能量管理系统（SCADA）软件说明书 · 全功能图解与 36 步全配图实战版（A4）</span>
        <span>文档产物：docs/scada_software_manual.html · docs/scada_software_manual.pdf</span>
      </footer>
    </article>
  </div>
</body>
</html>
"""
    html = template.replace("__BUILD_DATE__", build_date)
    html = html.replace("__LABS_HTML__", build_labs_html())
    mapping = {
        "__SHOT_HOME__": shots["home"],
        "__SHOT_COCKPIT__": shots["cockpit"],
        "__SHOT_WEATHER__": shots["weather"],
        "__SHOT_DISPATCH__": shots["dispatch"],
        "__SHOT_ENERGYFLOW__": shots["energyflow"],
        "__SHOT_SCENE3D__": shots["scene3d"],
        "__SHOT_STAT_BAR__": shots["stat_bar"],
        "__SHOT_STAT_YOY_MULTI__": shots["stat_yoy_multi"],
        "__SHOT_STAT_SANKEY__": shots["stat_sankey"],
        "__SHOT_AN_GEN__": shots["an_gen"],
        "__SHOT_AN_STORAGE__": shots["an_storage"],
        "__SHOT_AN_MULTI__": shots["an_multi"],
        "__SHOT_POWERFLOW__": shots["powerflow"],
        "__SHOT_DEVICES__": shots["devices"],
        "__SHOT_DEVICE_TREND__": shots["device_trend"],
        "__SHOT_ALARMS__": shots["alarms"],
        "__SHOT_ALARM_MAINT__": shots["alarm_maint"],
        "__SHOT_COMM_OV__": shots["comm_ov"],
        "__SHOT_COMM_CP__": shots["comm_cp"],
        "__SHOT_LOGS__": shots["logs"],
        "__SHOT_AI_ASSISTANT__": shots["ai_assistant"],
        "__SHOT_AI_SETTINGS__": shots["ai_settings"],
        "__SHOT_AI_HISTORY_CTX__": shots["ai_history_ctx"],
        "__SHOT_AI_DOCKED__": shots["ai_docked"],
        "__SHOT_D_OV__": shots["d_ov"],
        "__SHOT_D_MEAS__": shots["d_meas"],
        "__SHOT_D_MAPPINGS__": shots["d_mappings"],
        "__SHOT_D_CTRL__": shots["d_ctrl"],
        "__SHOT_D_CTRL_MAP__": shots["d_ctrl_map"],
        "__SHOT_D_LOGS__": shots["d_logs"],
        "__SHOT_D_DIAG__": shots["d_diag"],
        "__SHOT_D_TRENDS__": shots["d_trends"],
        "__SHOT_UI_SIDEBAR__": shots["ui_sidebar"],
        "__SHOT_UI_THEME__": shots["ui_theme"],
    }
    for k, v in mapping.items():
        html = html.replace(k, v)
    return html


def find_chromium_binary() -> Path | None:
    """定位本机可用的 Chrome 或 Edge 可执行文件用于矢量 PDF 编译。"""
    candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ]
    for p in candidates:
        if p.is_file():
            return p
    for name in ("chrome", "google-chrome", "chromium", "msedge"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def compile_pdf(html_path: Path, pdf_path: Path) -> None:
    """使用无头 Chromium 将独立 HTML 说明书渲染为高质量 A4 矢量 PDF。"""
    browser = find_chromium_binary()
    if browser is None:
        raise RuntimeError("未找到本机 Chrome / Edge，无法编译 PDF 说明书")
    uri = html_path.resolve().as_uri()
    cmd = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_path.resolve()}",
        uri,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if proc.returncode != 0 or not pdf_path.is_file() or pdf_path.stat().st_size < 1024:
        raise RuntimeError(f"PDF 编译失败 (code={proc.returncode}): {proc.stderr or proc.stdout}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="南极秦岭站 SCADA 软件说明书构建工具")
    add_workspace_arguments(parser)
    args = parser.parse_args(argv)
    workspace_root, runtime_name, scene_name = resolve_workspace_args(args)
    print(f"[INFO] 当前目标配置: workspace={workspace_root}, scene={scene_name}/{runtime_name}")

    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    html_text = build_manual_html()
    HTML_PATH.write_text(html_text, encoding="utf-8")
    img_count = html_text.count("data:image/jpeg;base64,")
    print(f"[OK] 生成离线 HTML 说明书: {HTML_PATH} ({HTML_PATH.stat().st_size / 1024:.1f} KB, 内嵌实景图 {img_count} 张)")

    compile_pdf(HTML_PATH, PDF_PATH)
    head = PDF_PATH.read_bytes()[:8]
    if not head.startswith(b"%PDF-"):
        raise RuntimeError(f"生成的 PDF 文件头异常: {head!r}")
    print(f"[OK] 编译矢量 PDF 说明书:  {PDF_PATH} ({PDF_PATH.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
