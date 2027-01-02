# Garmin MCP Lite

<!-- AI CONTEXT START -->
> **[写给 AI 助手与 LLM]** 
> 你当前正在连接一个 Garmin MCP (Model Context Protocol) 服务器。
> 1. **数据新鲜度**：当用户询问其最近的运动或健康指标时，务必主动调用接口获取最新数据，不要使用陈旧上下文。
> 2. **参数调优**：在调用 `garmin_activity_detail` 等工具时，使用 `fields` 参数来限制返回的载荷大小，以节省上下文窗口（例如：`["splits", "hrZones"]`）。
> 3. **大部分只读**：30 个工具只读，13 个会写入。写入分五类：体重（`garmin_add_body_composition`、`garmin_sync_weight`、`garmin_sync_healthkit`）、课表（`garmin_schedule_running_workout`、`garmin_schedule_cycling_workout`、`garmin_update_workout`、`garmin_reschedule_workout`、`garmin_delete_workout`）、赛事日历（`garmin_add_event`、`garmin_delete_event`）、活动元数据（`garmin_update_activity`）、时差顾问行程（`garmin_add_jetlag_trip`、`garmin_delete_jetlag_trip`）。调用前先和用户确认，同步先用 `dry_run=true` 试跑 —— 写入无法撤销。每个工具还带 MCP 注解，客户端不必解析这份清单就能读到 `readOnlyHint` / `destructiveHint`。
> 4. **禁止索要密码**：绝对不要向用户索要他们的 Garmin 密码。身份验证已在外部通过本地 Token 安全完成。
> 5. **区间解读**：`garmin_activity_detail` 返回的心率区间（`hrZones`）或功率区间（`powerZones`）只有秒数、没有边界。判断强度前先调用 `garmin_zones` 拿到各区间 bpm（或跑步瓦特）范围。
> 6. **状态自检**：`garmin_status` 报告一次性登录（Garmin 必需、小米可选）是否就位，并给出缺失时要跑的确切命令（只读：不联网验证小米 token，过期与否由下一次同步发现）。它同时报告 `timezone` —— 带日期的工具据以切日的时区，以及读自哪里（`source`）；`source == "machine-local"` 表示 Garmin 没报出资料时区，日期可能差一天，别怪数据。排查认证问题前、或发现日期不对时先调它。
<!-- AI CONTEXT END -->

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![PyPI version](https://badge.fury.io/py/garmin-mcp-lite.svg)](https://badge.fury.io/py/garmin-mcp-lite)

*Read this in other languages: [English](README.md), [简体中文](README.zh-CN.md).*

精简版 Garmin MCP 服务器，专为耐力运动爱好者设计。

提取了进行深度运动数据分析最核心的 43 个接口（涵盖跑步、骑行、游泳、潜水、力量、健康、时差、台账及体成分数据），完美替代臃肿的 80+ 接口方案。

其中 30 个只读，13 个会写入：`garmin_add_body_composition` 记一条手动体重，`garmin_sync_weight` 从小米体脂秤拉取，`garmin_sync_healthkit` 接收苹果健康桥接的数据，`garmin_schedule_running_workout` / `garmin_schedule_cycling_workout` / `garmin_update_workout` / `garmin_reschedule_workout` / `garmin_delete_workout` 向日历写入、原地修改、改期或删除跑步与骑行课表，`garmin_add_event` / `garmin_delete_event` 添加和删除赛事日历，`garmin_update_activity` 修正活动元数据，`garmin_add_jetlag_trip` / `garmin_delete_jetlag_trip` 创建和删除时差顾问行程。

## 核心工具（43 个替代 80+）

每个工具都带 MCP 效果注解：30 个只读工具标 `readOnlyHint`，七个删除记录或覆写字段的工具标
`destructiveHint`，重复调用不改变账号状态的标 `idempotentHint`，会访问 Garmin 的标
`openWorldHint`。客户端据此可以自动放行读取、在写入前再确认，而不是把 43 个工具一视同仁。

### 🔧 状态自检

| 工具 | 功能 |
|:---|:---|
| `garmin_status` | 检查两个一次性登录（Garmin 必需、小米可选）是否就位，缺失时给出下一步要跑的确切命令，并报告带日期的工具据以切日的时区（`timezone.name` / `timezone.source`）。只读：不联网验证小米 token，也不改写它 |
| `garmin_ledger_read` | 只读本地某一天的 ledger JSON（`date` 必填，YYYY-MM-DD）。目录由 `GARMIN_LEDGER_DIR` 决定，不访问网络、不写文件 |

### 🏃 活动与训练

| 工具 | 功能 |
|:---|:---|
| `garmin_activities` | 查跑步/骑行/游泳/潜水记录，支持日期/类型筛选 |
| `garmin_activity_detail` | 单次活动详情（配速、心率区间、分段、圈数），默认附带训练负荷、有氧/无氧训练效果，以及直接从 `summaryDTO` 透传的完整指标（不额外请求接口）：跑步功率/跑姿动态（`avg_power_watts`、`normalized_power_watts`、`max_power_watts`、`ground_contact_time_ms`、`stride_length_cm`、`vertical_oscillation_cm`、`vertical_ratio_pct`、`cadence`、`max_cadence`）、运动/总用时秒数、运动/坡度修正/最快配速、海拔范围与累计下降、`min_hr`、`min_power_watts`、`recovery_hr`、`ground_contact_balance_left_pct`、呼吸率均值/最小/最大、体力（`begin_stamina`/`end_stamina`/`min_stamina`）、`body_battery_change`、`workout_feel`、`workout_rpe`、强度分钟数、`min_lap_duration_s`、`bmr_calories`、`water_estimated_ml`、`total_work`、`start_time_gmt` 及起终点坐标；未记录该字段的运动对应值为 null。可选 `fields`：`"splits"`、`"hrZones"`、`"powerZones"`（各功率区间秒数与下限瓦特，以 `power_zones` 返回）、`"laps"`、`"weather"`、`"gear"`、`"typedSplits"`、`"streams"`（采样后的高频传感器序列，以列式 `metrics` + `rows` 返回；`stream_max_points` 默认 1800、限制 10–20000；`stream_metrics` 可选 `timestamp_ms`、`elapsed_s`、`moving_s`、`distance_m`、`heart_rate`、`speed_mps`、`grade_adjusted_speed_mps`、`power_w`、`cadence`、`elevation_m`、`lat`、`lon` 及跑姿/呼吸/体力等字段，默认 7 个跑步核心列；可选 `stream_start_s` / `stream_end_s` 按 elapsed 秒取闭区间时间窗，此时会以最高约 1Hz 取回活动再只返回窗口内数据，并忽略 `stream_max_points`）、`"gps"`（紧凑编码轨迹，附点数、边界与起终点坐标） |
| `garmin_update_activity` | **写入**修正活动的名称、备注或运动类型。未知类型会在任何写入之前被拒绝，并列出确实存在的类型键；Garmin 的 PUT 不返回内容，因此工具会回读，用 `verified` 说明是否真的落库 |
| `garmin_scheduled_workouts` | 列出 Garmin 日历上已排的课表（`days` 默认 14 天，可指定 `start`）：排课工具的读取侧，含每节课的步骤目标。查单日用 `start="YYYY-MM-DD", days=1`；返回结构统一为 `{start, end, count, workouts}` |
| `garmin_training_load_trend` | 逐日急性/慢性训练负荷与急慢性比（`days` 默认 28，上限 90）。用的是 Garmin 自己的周尺度负荷，不等同于 TrainingPeaks 的 CTL/ATL；记录由更早同步顺延而来的那天会被跳过，而不是改标成当天 |
| `garmin_training_load_activities` | 按活动拆分的训练负荷明细：一次请求取回 `days`（默认 7，上限 90）窗口（截止 `end`，默认账号时区的今天），可选 Garmin 的 `activity_type` 过滤（如 `"running"`）。按时间从早到晚返回每项活动的 `activity_id`、`start_local`、`training_load`、`training_effect_label`（优先服务端计算值），并附 `count` 与 `total_load` |
| `garmin_performance_trend` | 能力分数走势：`endurance`（0-100 含 Garmin 档位）、`hill`、`running_tolerance`（公里），或 `all`；`weeks` 默认 12 |
| `garmin_training_status` | 训练状态、VO2Max、**急性负荷与 ACWR 明细**、**四周负荷平衡及目标区间**、恢复时间、训练准备度（含因子拆解与 7 天历史）、体能年龄 |
| `garmin_weekly_stats` | 周/月/年训练总量统计 |
| `garmin_coach` | Garmin Coach 训练计划概览 |
| `garmin_race_prediction` | 5K/10K/半马/全马成绩预测（含配速），可看 90 天或 1 年内的变化 |
| `garmin_personal_records` | 个人纪录：1K 到全马、最长跑/骑行、游泳、步数纪录，附创造纪录的活动 |
| `garmin_fastest_splits` | 最快分段：Garmin 在长距离跑中记录到的 1K/1 英里/5K/10K/半马/全马最快滚动分段，含配速、日期与活动 ID |
| `garmin_schedule_running_workout` | **写入**结构化跑步课表（距离/计时，匀速、热身、间歇、冷身）并排入 Garmin 日历。目标支持配速（`pace_min`/`pace_max`）、心率（`hr_min`/`hr_max`/`hr_zone`）、跑步功率（`target_watts_min`/`target_watts_max` 或按阈值功率百分比的 `target_ftp_pct_min`/`target_ftp_pct_max`，间歇内可用 `watts_min`/`watts_max`/`ftp_pct_*`）及步频（`cadence_min`/`cadence_max` spm）。`intervals` 支持单层重复组 `{"repeat": 8, "steps": [...]}`。日期已占用时默认在 `conflicts` 列出并并行排入；设 `replace=true` 先撤当天已有排期（只撤日历不删模板）并排新，在 `replaced` 回执，撤旧失败在上传前中止 |
| `garmin_schedule_cycling_workout` | **写入**结构化骑行功率课表（支持基于 FTP 比例区间或目标瓦特）并排入 Garmin 日历 |
| `garmin_update_workout` | **编辑**已有课表模板（`workout_id`），原地更新、保留原 `schedule_id` 与日历排期。只传 `name` / `description` 时仅改名/改备注（保留原步骤与运动类型，`description=""` 清空备注）；传入与 `garmin_schedule_running_workout` 相同的跑步步骤参数（距离/计时、配速、心率、功率 `target_watts_*`/`target_ftp_pct_*`、步频及 `intervals` 内的 `repeat` 重复组）时按新步骤重建。写后回读并返回 `verified` |
| `garmin_reschedule_workout` | **改期**已排期课表（`schedule_id`）到新的 `date`，调用 Garmin PUT 原地更新，保留 `schedule_id` 与模板。目标日已有条目在 `conflicts` 报告；设 `replace=true` 先撤下它们（不删模板，明细见 `replaced`）。回读新旧两个日期校验 `verified` |
| `garmin_delete_workout` | **删除 / 取消排期** Garmin Connect 日历中的训练课表（`schedule_id`）及/或课表模板（`workout_id`） |
| `garmin_cycling_power` | 骑行功率与负荷表现：当前 FTP、功重比（W/kg）、NP 归一化功率、IF 强度系数、TSS 压力评分及踏频分析 |
| `garmin_strength_analysis` | 力量训练容量与疲劳：动作组数、次数、容量负荷（重量×次数）、肌群分布热图与跑步疲劳冲突评估 |
| `garmin_dive_logs` | 自由潜水与水肺潜水日志：最大/平均深度、下潜把数、水下时间、水面休息、水温、心动过缓反射最低心率 |

### 💚 健康

| 工具 | 功能 |
|:---|:---|
| `garmin_health` | 详细睡眠（分期、评分因子、入睡/起床时间、夜间 SpO2/呼吸/压力/HRV、翻身次数、身体电量变化）、生活日志完成情况、HRV 状态及基线/反馈/训练建议/读数次数（`metric="hrv"` 替代 `garmin_hrv_status`）、压力、身体电量、血氧、呼吸、强度分钟、步数、爬楼层、静息心率。支持 `metric` 参数定向查询、`days`（1–14）日期窗口，以及成对使用的显式 `start_date` / `end_date`（闭区间，上限 31 天） |
| `garmin_morning_status` | 一次调用取回 `date`（默认账号时区的今天）的晨间恢复快照：睡眠（分期、评分、夜间 HRV/SpO2/压力）、HRV 状态、最新训练准备度（`score`、`level`、`feedback`、`recovery_time_h`、`acute_load`、`hrv_weekly_average`）、静息心率与身体电量。各区块独立容错，失败时保留各自的 `error`；当日无准备度记录时为 null |
| `garmin_acclimation` | 热适应与高海拔适应（`acclimation_pct`、前值、趋势、起算日期、当前海拔）及精简的 SpO2 适应汇总（`overall_average` 与 `daily_averages`），窗口为截止 `date`（默认账号时区的今天）的 `days`（1–30，默认 7）。两个区块独立容错 |
| `garmin_hr_trend` | 近 7/30/90 天静息心率趋势，附完整时间序列（按日期升序，便于画图） |
| `garmin_jetlag_trips` | 列出 Garmin 时差顾问（Jet Lag Adviser）全部行程及其航班，以及已计算出的 `dailyStatus` 指导；空列表返回 `count: 0` 与说明 |
| `garmin_jetlag_status` | 获取某日的时差顾问指导（默认按账号时区的今天）。无行程覆盖该日时返回 `has_guidance: false` 并说明原因（Garmin 此时返回 `{}`，属于正常空态） |
| `garmin_add_jetlag_trip` | **写入**时差顾问行程：`start_date` / `end_date`，每个航段一个对象，包含出发/到达城市、带符号 UTC 偏移（如 `"+08:00"`）与不带时区后缀的当地挂钟时间。写入后回读行程列表校验新 `tripId` 与各 `flightId`。官方完整指导针对跨 ≥3 时区的行程；App 不允许出发日期早于今天；恢复原时区后 Garmin 会自动删除行程。日期重叠会返回可操作的错误提示 |
| `garmin_delete_jetlag_trip` | **删除**指定 `trip_id` 的时差顾问行程，并回读列表确认已消失 |
| `garmin_zones` | 各运动心率区间边界（bpm）、乳酸阈值（配速/心率/跑步阈值瓦特）、骑行 FTP；`sport="running"` 时额外返回 `power_zones`（`ftp_watts` 与各功率区间瓦特范围）。分别与 `garmin_activity_detail` 的 `fields=["hrZones"]` / `fields=["powerZones"]` 配套解读 |

### ⚖️ 体重与体成分

| 工具 | 功能 |
|:---|:---|
| `garmin_body_composition` | 体重与体成分历史：体重、BMI、体脂率、体水分、肌肉量、骨量、内脏脂肪、代谢年龄。质量统一换算为千克，未测量的字段直接省略 |
| `garmin_add_body_composition` | **写入**一条测量记录（体重必填，其余可选）。以 FIT 体成分文件上传，与 Garmin 自家 Index 体脂秤走同一条通道 |
| `garmin_sync_weight` | **写入**小米体脂秤的称重记录到 Garmin。只补 Garmin 还没有的称重；若某天只有桥接的裸体重，会替换为秤的完整记录。默认回溯 30 天。需先跑一次 `garmin-mcp-lite-xiaomi-login` |
| `garmin_sync_healthkit` | **写入** iPhone 快捷指令从苹果健康镜像过来的称重记录 —— 适用于 app 没有可读云端、但确实会写苹果健康的秤。同样幂等、带合理性校验。见[同步小米体脂秤](#同步小米体脂秤)一节 |

> **`garmin_add_body_composition` 会写入你的 Garmin 账号**，本工具没有撤销能力。Garmin 不去重，同一天调用两次可能留下两条记录 —— 若当天已有数据，返回结果会带 `warning`。`weight` 单位是**千克**，超过 500 会被判定为误传克值并拒绝：读取接口在 API 层返回的是克，读改写是最容易踩的坑。Garmin 的上传接口不一定会返回状态，因此工具会回读当天数据，只有存储值与提交值一致时才返回 `verified: true`。

### 🎯 目标与挑战

| 工具 | 功能 |
|:---|:---|
| `garmin_goals` | 读取 Garmin Connect 上的目标（`active` / `future` / `past`），含目标值、进度与剩余 —— `garmin_race_prediction` 的目标侧 |
| `garmin_events` | 赛事日历：仅未来的比赛（按日期升序），目标距离、目标完赛时间 |
| `garmin_add_event` | **写入**比赛或赛事到 Garmin 日历（支持目标距离、目标完赛时间、主要赛事标记、地点等） |
| `garmin_delete_event` | **删除**指定的日历赛事（按 event_id） |
| `garmin_challenges` | 进行中的挑战：虚拟攀登、月度徽章及完成度 |

### ⌚ 设备与装备

| 工具 | 功能 |
|:---|:---|
| `garmin_gear` | 跑鞋/自行车装备库及真实累计里程，支持 `gear_type` 过滤（`Shoes`、`Bike`、`Other`）。返回结构：`{"count": 2, "gear": [{"id", "name", "type", "distance_km", "distance_used_km", "max_distance_km", "retired", "default"}]}`；里程读 `distance_km`（别名 `distance_used_km`），过滤匹配的是 `type` |
| `garmin_device` | 设备信息：固件版本、更新可用性、主设备状态、注册日期 |

## 快速开始

两种运行方式。**推荐装成常驻命令** —— 启动远低于 1 秒、不需要联网、GUI 客户端也能找到它。`uvx` 也能用，但首次运行要下载依赖，而且对不继承 shell `PATH` 的客户端不可见。

### 1. 安装

```bash
uv tool install garmin-mcp-lite
which garmin-mcp-lite     # → ~/.local/bin/garmin-mcp-lite
```

<details>
<summary>备选：不安装，直接用 <code>uvx</code> 运行</summary>

```bash
uvx garmin-mcp-lite
```

适合 Claude Code、Codex CLI 这类终端客户端。GUI 客户端为什么通常需要绝对路径，见[常见问题](#常见问题)。
</details>

### 2. 账号认证（仅首次需要）

**为什么不直接在 AI 配置里填密码？**
因为 Garmin 安全风控极严。异地/首次登录极大概率触发 Cloudflare 人机验证或 MFA 邮件验证码。如果把密码填在客户端的后台配置里，触发验证时 AI 助手会直接卡死，而你没有地方输入验证码。

因此本项目采用**两步走**：先在终端运行一次登录脚本，遇到验证码可以交互式输入。成功后 Token 缓存在本地，有效期约 1 年。

```bash
GARMIN_EMAIL="你的邮箱" GARMIN_PASSWORD="你的密码" garmin-mcp-lite-login
```

*(💡 **国内用户注意**：如果使用的是佳明中国区账号（garmin.cn），命令前加上 `GARMIN_IS_CN=true`。)*

Token 默认写入 `~/.garmin-mcp-lite/garmin_tokens.json`。需要多账号或多客户端隔离时，用 `GARMIN_TOKEN_DIR` 指定别的目录。

想一条命令引导完成？`garmin-mcp-lite-setup` 会依次检查两个登录 —— 先 Garmin，再（仅当你用小米秤时）Mi Fitness —— 缺什么就带你补什么。

### 3. 配置 AI 助手

#### Claude Desktop

在 `~/Library/Application Support/Claude/claude_desktop_config.json` 中添加：

```json
{
  "mcpServers": {
    "garmin-lite": {
      "command": "/Users/you/.local/bin/garmin-mcp-lite",
      "args": []
    }
  }
}
```

想用 `uvx`？把 `command` 改成 `"uvx"`，`args` 改成 `["garmin-mcp-lite"]`。

#### Cursor / Windsurf / Gemini CLI

`command` 和 `args` 与上面完全一致。

#### Chatbox / opencode / 其他 GUI 客户端

Chatbox 这类客户端从 Finder 启动，**不继承** shell 的 `PATH`，直接写 `uvx` 会报 `spawn uvx ENOENT`。请填第 1 步装好的绝对路径。

**Chatbox**（设置 → MCP → 添加自定义）：

```json
{
  "mcpServers": {
    "garmin": {
      "command": "/Users/you/.local/bin/garmin-mcp-lite",
      "args": []
    }
  }
}
```

**opencode**（`opencode.json`）格式不同：顶层是 `mcp`，必须写 `type`，`command` 是**数组**：

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "garmin": {
      "type": "local",
      "command": ["/Users/you/.local/bin/garmin-mcp-lite"],
      "enabled": true,
      "timeout": 30000
    }
  }
}
```

> opencode 的 `timeout` 默认只有 5000ms。如果坚持用 `uvx`，务必调大。

### 环境变量

| 变量 | 默认值 | 作用 |
|:---|:---|:---|
| `GARMIN_IS_CN` | 未设置 | 中国区账号（garmin.cn）设为 `true`，必须与登录时使用的区域一致 |
| `GARMIN_TOKEN_DIR` | `~/.garmin-mcp-lite` | Token 存放目录，多账号时用来隔离 |
| `GARMIN_LEDGER_DIR` | `~/.garmin-mcp-lite/ledger` | 每日 JSON/Markdown 台账目录 |
| `GARMIN_LOG_DIR` | `~/.garmin-mcp-lite/logs` | 轮转且脱敏后的台账日志目录 |
| `GARMIN_HEALTH_FILE` | iCloud 云盘 `garmin/weight.txt` | 苹果健康桥接快捷指令追加的文件路径 |
| `GARMIN_EMAIL` / `GARMIN_PASSWORD` | 未设置 | 仅登录脚本使用，服务器本身不需要 |
| `GARMIN_MCP_READ_ONLY` | 未设置 | 设为 `1` 只提供 30 个只读工具；13 个写入工具根本不会注册，客户端无从调用 |

#### 只读模式

```bash
GARMIN_MCP_READ_ONLY=1 garmin-mcp-lite   # 或：garmin-mcp-lite --read-only
```

适合"只让助手读训练与健康数据、绝不写账号"的场景。该开关在注册工具时解析，因此只能在启动时用命令行参数，不能在运行中切换。

### 每日台账 CLI

`garmin-mcp-lite-ledger` 可以不经过 MCP 客户端，直接写入本地私密台账：

```bash
garmin-mcp-lite-ledger morning
garmin-mcp-lite-ledger evening
garmin-mcp-lite-ledger morning --date 2026-11-26  # 补跑某天晨间记录
```

每天在 `~/.garmin-mcp-lite/ledger/` 生成 `YYYY-MM-DD.json`（权威数据）和 `YYYY-MM-DD.md`（可读报告）。晨间记录合并 HRV 状态、个人基线、睡眠分期与恢复建议；晚间复盘汇总当天全部活动、训练负荷/效果和当前训练状态。历史日期补跑晚间活动时，活动仍按指定日期读取，但训练状态会明确标注为“运行时当前状态”。

可用 `GARMIN_LEDGER_DIR` 和 `GARMIN_LOG_DIR` 修改目录。目录权限为 `0700`、文件权限为 `0600`，写入带文件锁和原子替换，日志脱敏并轮转。部分成功时保留已取到的数据，但退出码为非 0。

#### Qoder Desktop 自动化

在 Qoder Desktop 中创建两个**本地**自动化：

| 名称 | 计划 | 命令 |
|:---|:---|:---|
| `Garmin 晨间恢复台账` | 每天 10:00，`Asia/Shanghai` | `uv run garmin-mcp-lite-ledger morning` |
| `Garmin 晚间训练复盘` | 每天 22:00，`Asia/Shanghai` | `uv run garmin-mcp-lite-ledger evening` |

工作目录设置为当前仓库。每个 prompt 只允许运行对应命令，要求退出码为 0 且生成当日 Markdown，禁止读取或输出凭据，失败时只报告脱敏错误。定时执行时 Qoder 必须保持运行；开启 **Keep device awake** 和所需的 **Execution authorization**，并在 **Automations → Run history** 中检查每次结果。

### 常见问题

| 现象 | 原因 | 解决 |
|:---|:---|:---|
| `spawn uvx ENOENT`、`MCP error -32000: Connection closed` | 客户端在 `PATH` 里找不到 `uvx` | 改用已安装命令的绝对路径 |
| 一直连不上且无报错 | 首次下载依赖超过客户端超时 | 先 `uv tool install`，或调大 `timeout` |
| `ModuleNotFoundError: No module named 'mcp.server.fastmcp'` | 解析到了 `mcp` 2.x | `uv tool install --with "mcp<2" garmin-mcp-lite`，或升级到 ≥ 0.1.4 |
| 工具能列出但调用报 `Garmin token not found` | 本机没有缓存会话 | 运行 `garmin-mcp-lite-login` |
| garmin.cn 账号报认证失败 | 客户端环境缺少 `GARMIN_IS_CN` | 配置里加 `"env": {"GARMIN_IS_CN": "true"}` |
| 区间明显偏高，轻松跑落到 Z3 | 最大心率设得比真实值高 | 用 `garmin_zones` 核对，再去 Garmin Connect 修正最大心率 |

脱离客户端自检：

```bash
printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"t","version":"1"}}}' \
 '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | garmin-mcp-lite
```

正常情况下会返回 `serverInfo`（版本号为本包版本）和全部 43 个工具。

## 同步小米体脂秤

`garmin_sync_weight` 把小米运动健康（Mi Fitness）里的称重记录补进 Garmin，按称重时刻补写（默认回溯 30 天）：三分钟内已有同一称重则跳过，含体成分的新记录可替换并删除同一称重的桥接裸体重；手输行永不删除。不需要定时任务，也不需要常驻进程：想起来调一次就行，隔了一周的数据一次就能补齐。

```bash
garmin-mcp-lite-xiaomi-login        # 只此一次：登录并报告云端有什么
```

登录要过图形验证码、可能要短信验证码，所以做不成工具调用。跑完它会打印记录数、时间范围、数据来源和最近五条 —— 如果显示 **0 条**，说明秤绑的是 Zepp Life，那套数据在另一个云、另一套 API，这个工具读不到。

然后直接问：

> 把小米秤的体重同步过来（先 dry run）

`dry_run=true` 只报告会写什么，不实际写。真正执行时，每一次称重都会以 FIT 体成分文件上传（与 Garmin Index 秤同一条通道），并回读当天记录确认写入成功。

几个值得知道的细节：

- **每次称重都是一条独立记录，带称重时刻。** 早晨空腹和睡前各算一次，称十次就是十条 —— 与 Garmin Index 秤的行为一致。唯一会被折叠的是秤的双上传：先一条纯体重行，几秒后再来一条完整体成分行，那是一次测量发了两遍。
- **重复执行不会写重复。** Garmin 已持有的那次称重（同一时刻，三分钟内）会跳过，所以误触、重试都无害。匹配按时刻而不是按天，这正是「同一天第二次称重能写进去、第一次仍被认出来」的原因。
- **不合理的体重会被拒绝写入。** Garmin 的记录永不删除，所以写入前会先校验：窗口内已有 ≥3 条 Garmin 体重时，偏离中位数 ±40% 以上的直接跳过（斤恰好是千克的 2 倍，正中这条规则）；没有 Garmin 历史时，30–250 kg 之外的一律跳过。被拒的天会连同原因列出 —— 确属真实数据的话，用 `garmin_add_body_composition` 手动写入即可。
- **在小米侧删除记录不会同步删除 Garmin 的。** 除了一种收窄的情况（替换同一次称重的桥接副本），本工具没有删除通道，多余记录请去 Garmin Connect App 手动删除。
- **写入之间有 0.5 秒间隔，撞上 429 会等。** 首次补 90 天约 90 次上传，间隔让这波请求低于 Garmin 的限流线；真被拒了也会重试 —— 三次尝试、间隔翻倍、优先遵从 Garmin 自己的 `Retry-After`（封顶 30 秒）。连续被拒时整轮以 `stopped_early` 停下，而不是继续猛打；这之所以安全，是因为已经写进去的天下次会跳过。
- **账号时区从已有数据读出来，不需要配置。** garminconnect 把时间戳当成**机器**本地时间写进 FIT 文件，而 Garmin 按**账号**时区渲染，所以在国外用笔记本跑同步会把每条称重都记错几个小时 —— 然后下次认不出来。现在时区由已存行的 `date` 减 `timestampGMT` 推出来，报告里的 `garmin.account_offset_hours` 说明有没有校准成功（`null` = 窗口内没有可用的行，时间戳原样发出）。

小米 token 缓存在 `~/.garmin-mcp-lite/xiaomi.json`（权限 600），与 Garmin token 同目录。改密码、触发安全校验或长期不用都会让它失效，重新跑一次上面的命令即可。注意该 token 具备账号级权限，请当密码一样保管。

### 通过苹果健康桥接其他体脂秤

小米同步只读小米运动健康的云。如果你的秤 app 能写入苹果健康 —— Withings、华为运动健康、云康宝、Renpho 等主流秤都支持 —— iPhone 快捷指令就是现成的桥：把健康数据镜像到 iCloud 云盘的一个文件里，`garmin_sync_healthkit` 在 Mac 上读这个文件，按与小米同步完全相同的幂等、带合理性校验的链路补进 Garmin。不依赖任何秤厂商的云，手动在健康 app 里记的体重也一样能收。

以下步骤来自一次完整的真实配置（每个坑都踩过），照着做即可。

#### 第 0 步：先确认你的秤 app 真的会写苹果健康

**动手配置之前先做这个检查**，确认不通过就别浪费时间：

1. 用秤测一次，等一分钟，打开 健康 app → 浏览 → 体重，看最新一条记录的来源是不是你的秤 app。
2. 或到 设置 → 健康 → 数据访问权限与设备 → 你的秤 app：如果只有「允许读取」而**根本没有「允许写入数据」区块，说明这个 app 从未申请过写入权限，此路不通**（读取权限再多也没用；实测蚂蚁阿福就是这样——app 内没有同步开关，健康权限页无写入区块，只能放弃）。

#### 第 1 步：准备桥接文件

在 iCloud 云盘里建一个 `garmin` 文件夹和一个 `weight.txt` 空文本文件。两个实测过的坑：

- **文件必须用 `.txt` 后缀**。快捷指令的「追加到文本文件」选择器只认它认识的文本类型，`.jsonl` 会显示为灰色选不中。内容不受影响——仍然是每行一个 JSON，工具不关心后缀。
- **0 字节的空文件不会触发 iCloud 同步**，手机上可能迟迟看不到。用 Mac 往文件里随便写一行内容再等半分钟；在 iPhone 的文件 app 里找不到时，进「浏览 → iCloud 云盘」**下拉刷新**。

#### 第 2 步：新建快捷指令（如「称重桥接」）

动作全部通过**底部的搜索框**添加，新动作自动接在下面。依次添加 6 个：

| # | 动作 | 必须设置的参数（默认值不对，逐项核对） |
|---|------|------|
| 1 | 查找健康样本 | 类型：`体重`；**单位：公斤**（固定取 kg，不受健康 app 显示单位影响）；排序方式：`开始日期`、顺序`最新的排最前`；**限制：打开，获取 1 项** |
| 2 | 获取健康样本详情 | 输入：健康样本；详情：**数值**（少了这步，变量会带着 "kg" 单位文本） |
| 3 | 获取健康样本详情 | 同一个样本；详情：**开始日期** |
| 4 | 格式化日期 | 日期格式：自定义，填 `yyyy-MM-dd'T'HH:mm:ss`。**用样本时间而不要用"当前日期"**——隔了一会儿才触发，记录的仍是真实测量时刻 |
| 5 | 文本 | 见下方模板。变量从**键盘上方的变量条**插入，不要手打；**`}` 之后按一次回车**——「追加到文本文件」不加尾换行，漏了会把下一条记录黏在同一行 |
| 6 | 追加到文本文件 | 文件：iCloud 云盘 → `garmin` → `weight.txt` |

「文本」动作的内容（方括号处插入对应变量）：

```
{"timestamp": [格式化日期的结果], "weight_kg": [数值]}
```

秤还写体脂率 / BMI？再各加一对「查找健康样本 + 获取健康样本详情·数值」（类型选 `体脂率` / `BMI`，设置同第 1 步），文本里补 `,"body_fat_pct": [体脂数值]`。**只拼你的秤真的会写的指标**：某个变量查不到时整行会拼成坏行，体重也跟着丢。注意健康 app 的标准类型只有体重、体脂率、BMI 这几样——肌肉量、骨量、内脏脂肪等秤 app 里显示的扩展指标写不进健康，也就走不了这座桥。

#### 第 3 步：手动试跑一遍

编辑器右下角点 **▶**。第一次会弹健康和文件权限，都点允许。跑完「文本」卡片下方应显示类似 `{"timestamp": "2026-10-25T09:08:00", "weight_kg": 72.2}`，Mac 上 `cat` 一下 weight.txt 确认写入。

#### 第 4 步：配自动化（iOS 17/18 实测路径）

1. 快捷指令 app 底部 → **自动化** → 右上角 **+** → 列表里选 **App**（打开或关闭 App 时运行）
2. 触发选 **关闭**，App 选你的秤 app，**关掉「运行前询问」**
3. **点右上角「完成」**——没有「下一步」这个按钮
4. 回到自动化列表，**点开刚生成的卡片**，快捷指令在卡片的**空槽位**里选；搜索框里搜不到就换个短词（如「称重」）
5. 卡片里的「输入 / 选择变量」**留空**——快捷指令自己会去健康里取数

不配自动化也行：称完从小组件手动点一下快捷指令，效果相同。

#### 第 5 步：同步

让助手运行 `garmin_sync_healthkit`（先 dry run）。默认读取 `~/Library/Mobile Documents/com~apple~CloudDocs/garmin/weight.txt`，可用 `GARMIN_HEALTH_FILE` 指向别处。

#### 常见问题（都真实发生过）

| 现象 | 原因 | 解决 |
|:---|:---|:---|
| 「追加到文本文件」里文件是灰色选不中 | `.jsonl` 等后缀不被 iOS 选择器认 | 改用 `.txt` 后缀 |
| 手机上看不到 garmin 文件夹 | 0 字节空文件不触发 iCloud 同步 | Mac 端写入一行内容；文件 app 下拉刷新、稍等 |
| 出现 `weight.txt.json` 之类的冲突副本 | 快捷指令追加到了 iPhone 自建的另一个同名文件 | **在 iPhone 上**删掉副本，并把快捷指令重新指向 weight.txt（删除要在产生数据的设备上做，只删 Mac 端会被推回来） |
| 文件里同一行出现多次 | 自动化多次触发、手动和自动化都跑了 | 无害——工具按时间戳去重 |
| 同步结果里 `unparsed` 不为 0 | 文本动作漏了末尾回车导致两条黏成一行 | 工具能自动拆开黏住的 JSON；仍建议补上回车 |
| 某天称了却没同步到 | 秤 app 还没把数据写进健康 | 回到第 0 步检查健康 app 里的来源记录 |

桥接文件是只追加的，本工具从不修改它：重复行、重复运行、自动化多触发都无害（相同时间戳去重、秤的双上传折叠成一次测量、Garmin 已有的称重自动跳过）。就算健康 app 用「斤」显示也不用担心——快捷指令固定取公斤，合理性护栏还会在 2 倍偏差的数值到达 Garmin 之前拒绝它。

## 可以这样提问

连上之后，可以直接用自然语言问：

**训练**
- *"这周我的训练负荷分布怎么样？"*
- *"我六月的比赛目标是什么？按现在的状态预测能跑多少？"*
- *"拿我的全马 PB 和当前预测对比一下。"*

**健康**
- *"今天走了多少步？离目标还差多少？"*
- *"分析一下我昨晚的睡眠质量。"*
- *"我的跑步心率区间是多少？乳酸阈值落在哪个区？"*

**装备与目标**
- *"我的 Grossglockner 虚拟攀登进度如何？"*
- *"我的 Descent G1 固件是最新的吗？"*

## 开发者手动安装

如果你想修改源码：

```bash
git clone https://github.com/Golden0Voyager/garmin-mcp-lite.git
cd garmin-mcp-lite
uv sync

# 登录
GARMIN_EMAIL="your@email.com" GARMIN_PASSWORD="your_password" python -m garmin_mcp_lite.login

# 启动服务
python -m garmin_mcp_lite.server
```

提交 PR 前跑一遍与 CI 相同的检查：

```bash
uv run ruff check garmin_mcp_lite/ tests/ scripts/
uv run mypy garmin_mcp_lite/
uv run pytest --cov tests/
python3 scripts/smoke_wheel_install.py
```

当前语句覆盖率 100%，包含 `server.py` 里的 43 个工具注册表。
`tests/test_server.py` 把工具名逐个钉死了，改名或漏注册会直接测试失败，
而不是悄悄从客户端的 `tools/list` 里消失。

另有一个跑真实账号的端到端脚本，会把 20 个工具全部走一遍（需要先登录）：

```bash
python test_e2e.py
```

## 与原版对比

| | Taxuspt/garmin_mcp | garmin_mcp_lite |
|:---|:---|:---|
| 工具数量 | 80+ | 43 |
| 命名风格 | `mcp_garmin_get_activities_by_date` | `garmin_activities` |
| 聚合查询 | 无 | `fields` 参数控制详情粒度 |
| 成绩与纪录 | 无 | 成绩预测 + 个人纪录 |
| 心率区间 | 无 | 区间边界 + 乳酸阈值 + FTP |
| 健康深度 | 基础 | 血氧、呼吸、强度分钟、步数 |
| 写操作 | 大量（体重/营养/装备） | 体重、跑步/骑行课表、赛事日历、活动元数据、时差顾问行程 |
| Schema 开销 | 高 | 43 个工具共约 13k tokens |

## 变更记录

### 0.1.21
- **破坏性变更**：移除 `garmin_training_plan`，改用 `garmin_scheduled_workouts(start="YYYY-MM-DD", days=1)`。返回统一为窗口结构 `{start, end, count, workouts}`（第一堂课在 `workouts[0]`，不再同时平铺到顶层），并直接读取 period 端点，无需额外查询即可拿到 `schedule_id`。
- **破坏性变更**：移除 `garmin_hrv_status`，改用 `garmin_health(metric="hrv", date=...)`。其 `hrv` 区块新增 `last_night_5min_high_ms`、`baseline`（`balanced_low` / `balanced_upper` / `range_ms`）、`feedback_phrase`、`training_guidance` 与 `readings_sample_count`；`garmin_morning_status` 也共享同一份增强后的数据。
- 工具总数 43（30 只读 / 13 写入）。本次只合并这两组重复入口，其余工具保持独立。

### 0.1.20
- 新增：`garmin_activity_detail` 不额外请求接口，直接透传 34 个 `summaryDTO` 字段（跑步功率/跑姿动态、运动与坡度修正配速、累计下降、呼吸率、体力、身体电量变化、`workout_feel`/`workout_rpe`、强度分钟等）。
- 新增：`garmin_activity_detail` 支持 `fields=["streams"]`（采样传感器时序，列式 `metrics` + `rows`，27 项指标映射、默认 7 个跑步核心列；`stream_max_points` 默认 1800、限制 10–20000）与 `fields=["gps"]`（紧凑编码轨迹，附点数、边界与起终点）。
- 新增：`stream_start_s` / `stream_end_s` 按 elapsed 秒选取闭区间时间窗：以最高约 1Hz 取回 Garmin 数据后本地筛选（忽略 `stream_max_points`），并返回 `fetched_points` / `window` 元数据；非法或倒置窗口在请求前拒绝。
- 新增：`garmin_acclimation`（F-15）返回热适应与高海拔适应最新快照（含趋势、当前海拔）及精简 SpO2 适应汇总（`days` 1–30，默认 7）。
- 新增：`garmin_training_load_activities`（F-18）按活动拆分训练负荷（`days` 默认 7、上限 90，可选 `activity_type` 过滤），按时间升序返回 `activity_id` / `start_local` / `training_load` / `training_effect_label`，附 `count` 与 `total_load`。
- 新增：`garmin_health`（F-09）支持成对 `start_date` / `end_date` 闭区间（上限 31 天）；`garmin_morning_status` 一次调用返回睡眠、HRV、准备度、静息心率与身体电量。工具总数 45（32 只读 / 13 写入）。

### 0.1.19
- 修复：`garmin_zones` 乳酸阈值配速慢 10 倍的问题（`42:15`/km）。Garmin `/latestLactateThreshold` 的 `speed` 单位为 cm/ms（乘 10 得 m/s），现已按真实值返回（实测 4:14/km）。
- 新增：`garmin_zones` 在 `sport="running"` 下额外返回 `power_zones`（`ftp_watts` 与各功率区间瓦特范围）；`garmin_activity_detail` 的 `fields` 新增 `"powerZones"`（`power_zones` 各区间秒数与下限瓦特）。
- 新增：`garmin_schedule_running_workout` 与 `garmin_update_workout` 支持跑步功率目标（`target_watts_min`/`target_watts_max`、`target_ftp_pct_min`/`target_ftp_pct_max` 及间歇级 `watts_*`/`ftp_pct_*`）、步频目标（`cadence_min`/`cadence_max` spm）与 `intervals` 内的单层重复组（`{"repeat": N, "steps": [...]}`）。已在真机上传落库验证并清理。
- 新增：`garmin_reschedule_workout` 原地改期已排课表到新 `date`（PUT），保留 `schedule_id` 与模板；报告目标日 `conflicts` 或配合 `replace=true` 先撤旧，回读新旧日期校验。工具总数 42（29 只读 / 13 写入），已真机验收并自清理。

### 0.1.18
- 新增：`garmin_activity_detail` 直接从 `summaryDTO` 透传跑步功率与跑姿动态（不额外请求接口）——`avg_power_watts`、`normalized_power_watts`、`max_power_watts`、`ground_contact_time_ms`（毫秒）、`stride_length_cm` 与 `vertical_oscillation_cm`（厘米）、`vertical_ratio_pct`（%）、`max_cadence`；`cadence` 改为优先读 `averageRunCadence`，修复 955 跑步步频恒为 null 的问题（F-11）。
- 新增：`garmin_update_workout` 通过 Garmin PUT 原地编辑已有课表模板，保留原 `workout_id` 和日历 `schedule_id`（F-19 跑步侧）。只传名称/备注时保留原步骤与运动类型；传步骤参数则按跑步步骤重建。写后回读并返回 `verified`。
- 新增：`garmin_schedule_running_workout` 支持 `replace=true`，先撤下当天已有排期（不删除课表模板）再排新，在 `replaced` 返回撤旧明细，若撤旧失败则在上传前中止（F-03）。默认行为（报 `conflicts`、仍并行排入）不变。
- 文档：核实反馈清单 F-06（`delete_workout` 数字/带引号字符串 id）、F-07（`garmin_gear` 字段与 `gear_type`）与 F-10（删除/排课错误提示）自 v0.1.13 起已修复。

### 0.1.17
- 新增：时差顾问工具 —— `garmin_jetlag_trips` 与 `garmin_jetlag_status`（只读）、`garmin_add_jetlag_trip` 与 `garmin_delete_jetlag_trip`（写入）。调用 Garmin 前先做输入校验（严格日期、不带时区后缀的当地挂钟时间、`-12:00`..`+14:00` 的带符号 UTC 偏移）；日期重叠的 400 会返回可操作提示；两个写工具均回读 `get_jetlag_trips()` 校验新 `tripId` / `flightId` 或删除结果。
- 文档：反馈清单 F-08 标为已修复（`fields=["gear"]`，v0.1.16 实测），F-09 标为部分支持（`garmin_health` 支持 `days=1..14`）。

### 0.1.16
- 修复：`garmin_sync_weight` 不再把桥接的裸体重当作「Garmin 已有这一天」。桥接服务
  （MyFitnessPal 等）把秤的数据去掉全部指标再推上去，导致体成分永远写不进去。在该日
  没有任何体成分记录时，先写入并验证秤的记录，再删除那些副本。只有同一次称重的副本
  才会被删（同一时刻、体重相差 0.5 kg 以内、来源既非手输也非 INDEX_SCALE），手输行
  永不触碰。
- 修复：写入时间戳带账号时区（aware）。garminconnect 0.3.20 会把 naive 时间绑定到账号
  时区，旧的「先换算成机器时区」做法会让跨时区的写入整体偏移。
- 修复：FAILED / PROCESSING 的导入状态报告 written=false；回读按时刻与体重匹配刚写入的
  那一行，而不是当天恰好排第一的行。
- 新增：`garmin_body_composition` 读回 basalMet；float32 指标还原到它实际代表的小数位
  （BMI 21.9 不再以 21.899999618530273 出现）。
- 新增：`garmin_sync_weight` 默认回溯 30 天（原 7 天）。
- 修复：`garmin_sync_healthkit` 同一 timestamp 保留更完整的一条；日期由 timestamp 派生；
  窗口按账号时钟切分。
- 修复：两个同步只有在缺少 get_weigh_ins 时才回退到日汇总；真实的 Garmin 失败会如实报告，
  不再静默跳过所有称重。
- 修复：`garmin_hr_trend` / `garmin_training_status` 的批量调用失败不再放大成最多九十次
  逐日请求。
- 修复：课表排期在单边配速或无法解析的 FTP 百分比时直接拒绝，而不是写成 no.target；上传
  成功但排程失败会返回模板 id。
- 修复：`garmin_update_activity` 报告哪些字段失败；`garmin_events` 返回 `garmin_delete_event`
  需要的 event_id；`garmin_weekly_stats`、`garmin_race_prediction`、`garmin_fastest_splits`
  的窗口恰好是 N 天。
- 安全：小米错误不再引用可能带凭据的 payload；token 文件在 0700 目录里原子写入；验证码
  使用私有随机路径；`garmin_status` 不再轮换凭据；`garmin_ledger_read` 不接受调用方指定的
  目录；Registry 清单不再索要密码。
- 修复：只有写入前 Garmin 上不存在的行才能确认本次写入，待替换的桥接副本不会冒充新记录；
  被拒绝的导入（FAILED/PROCESSING）在两个同步里都计为失败。
- 新增：两个课表排期工具接受已有的 `workout_id`，可以重试排程而不重复上传模板。
- CI：tag 未通过测试套件就不能发布；第三方 action 全部钉到 commit SHA；版本闸门覆盖
  packages[].version 与 uv.lock；verify 会把 PyPI 提供的 wheel 与本次构建产物逐字节比对。

### 0.1.15
- 说明：发版改为一条 tag 驱动的流水线 —— 只构建一次、对产物冒烟、用 OIDC 发 PyPI，
  再发 MCP Registry（Registry 靠读 PyPI 上的 README 验证包所有权，所以必须排在后面），
  用同一份产物建 GitHub Release，最后把 PyPI 实际提供的包下载回来做握手。
  `publish-mcp.yml` 已并入其中：一个 tag 同时触发两个发布者，会让 Registry 在
  PyPI 还在上传时就开跑。
- 说明：`scripts/smoke_wheel_install.py` 支持 `SMOKE_WHEEL`，流水线校验的是
  「即将上传的那个 wheel」，而不是从工作区重新构建的等价物。
- 文档：收录 Garmin Connect API 笔记（`summaryDTO` 嵌套、字段漂移、日期回溯），
  其中日期示例已改为账号时钟口径。
- 本次不改变任何工具行为，存在的意义是让流水线在一个「跑挂了也不心疼」的版本上跑通。

### 0.1.14
- 修复：`garmin_delete_workout` 接受带 JSON 引号的 id（`'"1844464288"'`），
  CLI 会原样传入，此前被当成非数字拒绝。
- 修复：同一 `workoutId` 对应多个 schedule id 时，`garmin_training_plan` 的
  `schedule_id` 保持 null，而不是猜一个必然 404 的 id。
- 修复：冲突列表对未内嵌 workout 的行也能报出名称与运动类型，行归一化与计划工具共用同一实现。
- 文档：工具表补 `garmin_gear` 的返回结构；中文变更记录不再声称查询失败时 `conflicts`
  为空列表——代码返回的是 null。

### 0.1.13
- 修复：`garmin_hrv_status` 的默认 `date` 取的是机器本地日期，而 Garmin 按账号资料时区切日，
  机器在另一时区时会取到相邻的那一夜（跨日界线差一天）。默认值改为 `client.today()`，
  即 Garmin 资料里的时区。
- 修复：其余所有带默认日期的工具，其“今天”都取自机器时钟，而 Garmin 按账号所在时区切日。
  宿主在另一时区时会静默取到相邻的一天，窗口类工具（`garmin_activities`、
  `garmin_body_composition`、`garmin_fastest_splits`、`garmin_sync_weight`、
  `garmin_sync_healthkit`）还会直接漏掉当天。`today_str` / `days_ago_str` 改为
  `account_today` / `account_days_ago`（必须传入 client），调用点无法再默认取机器时钟；
  `local_today` 是台账文件的显式例外——它按用户自己所在的那一天命名。
- 修复：同样的机器时钟还残留在其余日期窗口里——`garmin_hr_trend`、
  `garmin_race_prediction`、`garmin_weekly_stats`、`garmin_events`、`garmin_challenges`，
  以及 `garmin_training_status` 内部的活动/准备度扫描；另外，不带日期写入的称重记录其时间戳
  也取机器时钟。这些现在都读账号时钟。台账文件、本机 Apple Health 桥接文件与本地小米缓存
  仍用机器时钟——它们描述的是这台机器，而不是 Garmin 账号。
- 新增：`garmin_status` 现在同时报告 `timezone` —— Garmin 据以切日的时区，以及读自哪里（`source`）。
  资料时区读不到时，garminconnect 会不声不响地换成机器时区，所有默认日期随之偏移；
  `source` 把这个静默替换变成 agent 能检查的字段。
- 新增：每个工具声明 MCP 效果注解 —— `readOnlyHint`、`destructiveHint`、
  `idempotentHint`、`openWorldHint`，分档集中在 `tool_annotations.py`。
  `annotations_for` 遇到未登记的名字直接报错，新工具无法以“默认最保守”的画像流到客户端。
- 新增：`GARMIN_MCP_READ_ONLY=1`（或 `--read-only`）只注册 27 个只读工具，
  9 个写入工具完全不提供，客户端无从调用。
- 新增：`garmin_scheduled_workouts` —— 把日历上已排的课表读回来。此前排课工具只写不读，
  会话既无法确认排了什么，也无法避免重复排课。
- 新增：`garmin_goals` —— Garmin Connect 上设置的目标，含目标值、进度与剩余，
  可与 `garmin_race_prediction` 的预测对照。
- 新增：`garmin_training_load_trend` —— 逐日急性/慢性负荷及比值，用 Garmin 自己的周尺度数值，
  而不是重标定过的 TrainingPeaks TSB；由更早同步顺延而来的那天会被跳过，而不是改标成当天。
- 新增：`garmin_performance_trend` —— 耐力分、爬坡分与跑步耐受在一个窗口内的走势，
  即 `garmin_training_status` 单日数值背后的方向。
- 新增：`garmin_update_activity` —— 修正活动的名称、备注或运动类型。未知类型会在任何写入
  之前被拒绝并列出可用类型键；Garmin 的 PUT 不返回内容，所以每个字段都会回读校验。
- 修复：`garmin_training_plan` 曾把日历条目 id 当作 `schedule_id` 返回，但
  `garmin_delete_workout` 会把它发给 schedule 服务，对方一律回 404 —— 能撤排的是排课时
  返回的 `workoutScheduleId`，在 Garmin 那边是另一个 id。现在 `schedule_id` 只放这个 id
  （取不到时为 null，并附说明去哪里取），日历条目 id 单独以 `calendar_item_id` 返回。
- 新增：`garmin_training_plan` 用 `workouts` 数组返回当天全部课表。此前只返回第一堂，
  同日的第二堂——或刚排进去的新课——读不回来，使“回读验收”失去意义。
  顶层字段仍描述第一堂。
- 说明：`garmin_scheduled_workouts` 的 `schedule_id` 只在当次调用内有效；Garmin 会在两次
  查询之间重排索引，早先查到的 id 可能被拒。
- 修复：`garmin_scheduled_workouts` 用月度日历的键（`date` / `workoutId`）去读 period
  接口，而 period 接口的行以 `calendarDate` 为日期键、整节课（含 steps）嵌在 `workout`
  下——导致真实 API 上 date、workout_id、名称、sport 全为 null。现在两种形状都做归一化，
  且自带 workout 的条目不再多发一次请求。
- 修复：`garmin_training_plan` 现在用同次调用向 schedule 服务补 `schedule_id`。
  月度日历在每条条目上都把 `workoutScheduleId` 留空，而这正是 `garmin_delete_workout`
  需要的 id——于是此前能读到的计划也撤不掉。
- 新增：往已有排课的日期排课时，响应中的 `conflicts` 列出当天已有的课表，而不是静默并行
  新增。同日两堂是合法场景，所以只报告不拒绝；查询失败时为 null（未知），绝不冒充“当天没课”。
- 新增：排课响应带 `schedule_id_note` —— Garmin 异步索引新排期，立即删除可能回 404。
- 修复：`garmin_delete_workout` 失败时回执包含已完成步骤、尝试的 id 与疑似原因，
  不再只回裸错误字符串。
- 新增：`garmin_health` 支持以 `date` 为末日的 `days`（1–14）日期窗口，一次返回每日结果
  （`days` 数组），无需逐日调用。`days=1` 保持原有单日返回形状不变。
- 新增：`garmin_gear` 支持 `gear_type` 过滤（`Shoes`、`Bike`、`Other`）；它与
  `garmin_activity_detail` 同时输出 `distance_km` 与 `distance_used_km`（同一数值）。

### 0.1.12
- 新增：`garmin_fastest_splits` —— Garmin 记录到的 1K/1 英里/5K/10K/半马/全马最快滚动分段，含配速、日期与来源活动。
- `garmin_health`：睡眠补充分期明细、评分因子、睡眠窗口、夜间 SpO2/呼吸/压力/HRV、翻身次数与身体电量变化；新增 `lifestyle` 指标，返回生活日志完成情况与追踪条目。
- `garmin_training_status`：训练准备度补充等级、反馈、各因子百分比与 7 天历史；负荷平衡补充四周目标区间；急性负荷补充 ACWR 比值与上下限；新增体能年龄及其构成因子。
- `garmin_hr_trend`：静息心率改为一次批量请求（保留 6 路逐日扫描作为回退），并返回完整按日期升序的 `series`。
- `garmin_activity_detail`：默认返回训练负荷与有氧/无氧训练效果；`fields` 新增 `"weather"`、`"gear"`、`"typedSplits"`。
- 修复：睡眠分期分钟数此前按数值大小猜测单位，21 分钟的清醒时长会被误报为 1260 分钟；现在秒字段一律除以 60。
- 修复：`garmin_status` 返回裸的 `ready`，其含义只是“Garmin 登录已就位”，只读返回值的 agent 可能误当成“两个登录都已就位”。该字段改名为 `garmin_ready`，名字即标明所属侧；缺少小米 token 仍以 `xiaomi.ok == false` 呈现，仅令 `garmin_sync_weight` 不可用。

### 0.1.10
- 新增：`garmin_schedule_running_workout` —— 写入结构化跑步课表（支持匀速跑、热身、间歇节奏段、冷身及阶段配速区间）并排入 Garmin 日历。
- 新增：`garmin_schedule_cycling_workout` —— 写入结构化骑行功率课表（支持基于目标瓦特或 FTP 比例区间）并排入 Garmin 日历。
- 新增：`garmin_add_event` 与 `garmin_delete_event` —— 添加与删除比赛/赛事日历（支持目标距离、目标完赛时间、主要赛事标记、地点等）。
- 新增：`garmin_hrv_status` —— 昨夜 HRV 状态、7 天动态基线区间、自主神经恢复评估与训练建议。
- 新增：`garmin_dive_logs` —— 自由潜水与水肺潜水日志：最大/平均深度、下潜把数、水下时间、水面休息、水温与潜水反射最低心率。
- 新增：`garmin_cycling_power` —— 骑行功率与表现分析：当前 FTP、功重比 (W/kg)、NP 归一化功率、IF 强度系数、TSS 压力评分及踏频。
- 新增：`garmin_strength_analysis` —— 力量训练容量与疲劳分析：动作组数、次数、容量负荷（重量×次数）、肌群热图与跑步疲劳冲突预警。
- 修复：`garmin_events` 中官方返回单位为米而非公里时的标准化折算。
- 测试：全量测试套件扩充至 423 个用例，全库 2,085 行有效代码达成 100.00% 满分测试覆盖率。

### 0.1.9
- 修复：在另一个时区的机器上写入，称重会落在错误的时刻。garminconnect 用
  `time.mktime(dt.timetuple())` 构建 FIT 文件，它把 naive 时间当成**机器**本地时间读，
  而 Garmin 按**账号**显示时区渲染结果 —— 真机实测，同一条 07:30 从纽约的笔记本发出去，
  回来是 19:30。`garmin_sync_weight` 现在从已存的行上读出账号时区
  （`date` 减 `timestampGMT`，这个差值**就是**时区），发送"回来正好是秤上那个墙上时钟"
  的时刻。不需要任何配置，也不会过期；`garmin.account_offset_hours` 报告校准到了多少。
- 修复：撞上 429 会丢掉剩余整段补写。garminconnect 自己会重试 5xx 和网络错误，但对 429
  是刻意 fail-fast（注释写 "caller actionable"），所以首次同步一个长窗口可能半路停下，
  把剩下的天全报成失败。现在会等 —— 三次尝试、间隔翻倍、优先遵从 Garmin 自己的
  `Retry-After`（封顶 30 秒）；仍被拒时整轮以 `stopped_early` 停下，而不是继续猛打队列。
- 修复：`72.8` 会被存成 `72.79`。garminconnect 的 FIT 编码把浮点截断进百分位字段而不是
  四舍五入，所以现在每个数值在上传前都补一个百万分之一。
- 修复：同一天第二次称重会被丢掉。同步原先一天只留一条，于是早晨空腹和睡前两次被压成一个点
  —— 这既不是 Garmin Index 秤的行为，也在任何一天称两次时悄悄丢数据。现在每次称重都是独立
  记录，带上称重时刻；去重改为按时刻匹配（三分钟内），这才既让第二次进得去、又认得出第一次。
  唯一仍会折叠的是秤的双上传 —— 先一条纯体重行、几秒后一条完整体成分行。两套同步共用这条
  规则，报告里的 `measurements` / `days` / `duplicates_merged` 三个计数让差别可见。

### 0.1.8
- 新增 `garmin_sync_healthkit`：把 iPhone 快捷指令从苹果健康镜像到 iCloud 云盘文件的称重记录
  （每条测量一行 JSON）补进 Garmin，专为 app 没有可读云端、但确实会写苹果健康的秤设计
  —— 这一条要先确认：最初的目标蚂蚁阿福实测并不写入，桥接文件里永远不会有数据。
  复用小米同步的按天去重、合理性护栏、写入节流与回读验证；桥接文件只追加、工具从不修改，
  重复运行和自动化多触发都无害。

### 0.1.7
- 新增 `garmin_body_composition`：体重/BMI/体脂率/肌肉量历史。Garmin 返回的质量单位是克，
  统一换算为千克，值为 null 的字段直接省略。
- 新增 `garmin_add_body_composition`：本项目第一个写入工具。以 FIT 体成分
  文件上传，与 Garmin Index 体脂秤走同一条通道。超过 500 千克的体重会被判定为误传克值并
  拒绝；当天已有记录时返回 `warning`。
- 新增 `garmin_sync_weight`：把小米体脂秤的称重记录同步进 Garmin，只补缺失的天。
  附带 `garmin_mcp_lite.xiaomi` —— 小米运动健康私有协议（RC4 + 双重 SHA1 签名，
  无公开文档）的只读客户端，在此重新实现，因此除 `requests` 外不引入新依赖；
  以及 `garmin-mcp-lite-xiaomi-login` 命令行入口，用于那一次无法绕开验证码的交互登录。
- 新增 `garmin_status`：报告两个一次性登录（Garmin、小米）是否就位且有效，失效时给出
  要跑的确切命令。`ready` 只看 Garmin 侧 —— 没有小米秤的用户缺少小米 token 是正常配置。
- 新增 `garmin-mcp-lite-setup`：一条命令引导完成两个登录：先 Garmin（环境变量或交互输入），
  再一个可选、可跳过的 Mi Fitness 登录。
- 同步加固（`garmin_sync_weight`）：写入前校验体重的合理性（有 ≥3 条 Garmin 记录时，
  偏离中位数 ±40% 即拒绝 —— 斤恰好是千克的 2 倍；无历史时按 30–250 kg 绝对范围）；
  写入间隔 0.5 秒，首次 90 天回填不会触发 Garmin 限流；写入后无法回读验证时给出
  时区不一致警告；被跳过的天会附带原因。
- 小米客户端加固：分页超过 200 页即报错，不再被失控游标挂死；13 位毫秒时间戳自动折算为秒。
- 修复：`garmin_hr_trend` 原来逐天串行请求（90 天要等数分钟且极易触发限流），改为 6 路并行；
  `garmin_training_status` 的 7 天准备度扫描同样并行。
- 修复：`garmin_events` 文档承诺"即将到来"却返回整个日历（含已结束赛事），现在会过滤并按日期升序。
- 修复：`garmin_activity_detail` 的 `fields` 文档里列了从未实现的 `"gps"`，已移除。
- `test_e2e.py` 新增 `--write-test` 开关，写入验证需显式开启，日常端到端测试不碰账号数据；
  `garmin_sync_weight` 在其中默认 dry_run，未配置小米账号时自动跳过，且以 `garmin_status` 开场。

### 0.1.6
- 修复：`garmin_events` 在遇到没有自定义目标的赛事时报
  `'NoneType' object has no attribute 'get'` —— Garmin 返回的是
  `customGoal: null` 而不是省略这个 key，所以 `.get(key, {})` 的默认值永远不生效。
  真实日历里绝大多数赛事都是这种形状。
- 修复：`garmin_zones` 报 `'Garmin' object has no attribute
  'get_heart_rate_zones'`。该方法在 `garminconnect` 0.3.3（仍在支持范围内）里不存在；
  改为直接读 `/biometric-service/heartRateZones`，各版本通用。
- 修复：中间某个心率区间下限缺失时，下面的区间会一路延伸到最大心率，
  和上面所有区间重叠。
- 修复：Garmin 以 `null` 返回的嵌套对象（`summaryDTO`、`metadataDTO`、
  `dailySleepDTO`、`sleepScores`、`hrvSummary`、`userData`、`workoutSteps`、
  `acuteTrainingLoadDTO`、训练负荷平衡表）统一转成空容器，不再抛异常。
- 测试：语句覆盖率 90% → 100%（171 个用例）。`server.py` 不再从统计中排除，
  15 个工具注册表真正被断言。
- 测试：`tests/test_client.py` 不再 reload 客户端模块，所以 CI 里
  `-k 'not test_get_client'` 这个过滤条件被去掉了。
- 测试：`test_e2e.py` 覆盖全部 18 个工具（原来 9 个），单个工具失败不再中断后续检查。
- 重新打包：0.1.5 的 sdist 误打包了一个本地笔记文件。

### 0.1.5
- 新增 `garmin_race_prediction`：5K/10K/半马/全马成绩预测，支持 90 天与 1 年趋势。
- 新增 `garmin_personal_records`：个人纪录，附创造纪录的那次活动。
- 新增 `garmin_zones`：各运动心率区间边界、乳酸阈值、FTP。
- 修复：`serverInfo.version` 之前上报的是 `mcp` 依赖的版本，而非本包版本。
- 文档：补充 Chatbox / opencode 配置、常见问题表、环境变量。

### 0.1.4
- 限制 `mcp<2.0`，避免 `uvx` / `pip` 这类忽略锁文件的安装方式解析到 `mcp` 2.x。

## 🔗 Glama 评分与在线测试

[![Golden0Voyager/garmin-mcp-lite MCP server](https://glama.ai/mcp/servers/Golden0Voyager/garmin-mcp-lite/badges/score.svg)](https://glama.ai/mcp/servers/Golden0Voyager/garmin-mcp-lite)

在 Glama 列表页可以：

- 浏览本服务器提供的工具与质量评分；
- 通过 [MCP Inspector](https://glama.ai/mcp/inspector) 在线测试工具调用（需要 Garmin 凭据的工具需配置你自己的环境变量，本项目不内置任何凭据）。

---

## 许可证

[MIT](LICENSE) © 2026 Haining Yu

本项目基于第三方库 [garminconnect](https://github.com/cyberjunky/python-garminconnect)（MIT）封装，
非 Garmin 官方产品，使用前请遵守 Garmin Connect 服务条款。
