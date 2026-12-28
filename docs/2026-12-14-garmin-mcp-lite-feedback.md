# garmin_mcp_lite 问题反馈清单

> **来源**：跑步训练场景的实际调用（项目：`/Users/hainingyu/Code/docs/running`，2026-11-09 ~ 2026-12-14）
> **统计口径**：从会话归档拉取全部 bash 调用并分类。真实 MCP 调用约 206 次：`activity_detail` 36、`activities` 34、`garmin_health` 33、`training_plan` 19、`delete_workout` 14、`gear` 14、`training_status` 14、`hrv_status` 13、`schedule_running_workout` 7，其余 ≤5。
> **范围声明**：本文**只收录工具侧缺陷与接口设计问题**。手表未及时同步导致的晨间空值（sleep/HRV 为 null、Activities 计数 0、Readiness 滞后一天）属于使用时序问题，已按要求排除，不列入。
> **结论先行**：读数据通路（`activities` / `activity_detail` / `health` / `training_status`）基本可靠，硬错误率极低；问题集中在**写排课通路的 id 语义**与 `training_plan` 的单条截断。
>
> **修复状态（2026-12-14 复核 v0.1.14 / `eadc7ce`；2026-12-28 复核 v0.1.16 补充 F-08 / F-09）**：**F-01、F-02、F-04、F-05、F-08 已修复并实测通过**；**F-09 部分支持**（`garmin_health` 支持 `days=1..14` 窗口，任意起止日期范围仍未支持）；F-03、F-06、F-07、F-10 仍待处理。复核方式为 reconnect 服务后按下列验收标准逐项实调。原始记录保留在下方各条内，已修复条目追加"修复证据"，便于对照修复前后行为。

---

## F-01【P1】`training_plan` 返回的 `schedule_id` 不能用于删除 —— ✅ 已修复（v0.1.14）

> **修复证据（2026-12-14）**：`adcd62e fix(training): consume the shared normalizer; never guess an ambiguous id`。
> 实测 `garmin_scheduled_workouts --start 2026-12-13 --days 5` 返回的 `schedule_id` = 创建排期时的 POST 响应 id（`1871918716`，与 12.14 排课回执一致），日历 item id 单独以 `calendar_item_id` 字段返回（当前为 `null`），不再冒充 `schedule_id`。原"日历 item id 冒充 schedule_id"的猜测路径已移除。

- **模块**：`garmin_mcp_lite/tools/training.py::get_training_plan`
- **现象**：用 `training_plan` 读到的 `schedule_id` 调 `delete_workout(schedule_id=...)`，稳定 404：`API Error 404 - No workout found for workout schedule = <id>`。
- **复现**：
  1. `garmin_training_plan --date 2026-12-15` → 得到 `schedule_id=26197320699`（实为日历 item id）；
  2. `garmin_delete_workout --schedule-id 26197320699` → 404。
  2026-12-14 对 12.13 / 12.15 / 12.16 三堂旧课重复验证，全部 404。
- **根因定位**：`get_training_plan` 在 workout 详情缺少 `scheduleId` 时，用日历条目的 `item.get("id")` 回填（`detail["scheduleId"] = item.get("id")`），最终返回 `workout.get("scheduleId") or workout.get("id")`。而 `unschedule_workout` 需要的是创建排期时 POST 响应里的 `workoutScheduleId`，两者不是同一个 id。
- **修复建议**：返回真实的 `workoutScheduleId`（可用 `get_scheduled_workouts_by_period` 按 `calendarDate + workoutId` 映射），回填的 item id 应改名 `calendar_item_id` 单独返回，不要冒充 `schedule_id`。
- **验收**：`training_plan` 读到的 `schedule_id` 能成功传给 `delete_workout` 完成撤排。

## F-02【P1】`training_plan` 同日多堂只返回第一堂 —— ✅ 已修复（v0.1.14）

> **修复证据（2026-12-14）**：`get_training_plan` 现在返回顶层的首堂字段（向后兼容）+ `workouts` 数组（当天全量），docstring 已写明"a day can carry two sessions"；同时新增 `garmin_scheduled_workouts` 覆盖日期窗口，正是原验收标准里提到的 `list_scheduled_workouts` 能力。实测 `--start 2026-12-13 --days 5` → `count: 3`，逐日条目（12.14 / 12.15 / 12.16）均正确列出；单日调用返回 `workouts_count`。

- **模块**：`garmin_mcp_lite/tools/training.py::get_training_plan`（`workout = day_workouts[0]`）
- **现象**：同一天排了两堂时，`training_plan` 永远只显示旧的第一堂，新排的读不到。
- **复现**：2026-12-14 在 12.15 / 12.16 各新建一堂（恢复20min、MP primer）后回读，两天都仍显示旧课（E有氧7K、MP专项触点7K）；用底层 `get_scheduled_workouts_by_period` 才看到两天各有两条。
- **影响**：改课后回读验证会误判"没改成功"，排课类操作失去可靠的验收手段。
- **修复建议**：响应增加 `workouts` 数组返回当天全部条目（保留首条字段兼容）；或将 `feat-tools-schedule-goals` worktree 中已有的 `list_scheduled_workouts` 提升为主分支工具。
- **验收**：同日两堂时两个工具都能列出全部条目含各自的 `workoutScheduleId`。

## F-03【P1】往已占用日期 `schedule` 只新增并行条目，无冲突提示

- **模块**：`garmin_mcp_lite/tools/workouts.py::schedule_running_workout`
- **现象**：目标日期已有排课时，新建不替换、不报错、不提示，静默产生第二条并行条目（2026-12-14 的 12.15、12.16 各多一条）。
- **修复建议**：排课前查当天占用，有占用时返回冲突信息（列出现有条目 id/名称），或提供 `replace=true` 选项先撤旧再排新。
- **验收**：对已占用日期排课返回明确的冲突结果而非静默成功。

## F-04【P1】新建条目立即删除 404——最终一致性无提示、id 来源三套不一致 —— ✅ 已修复（v0.1.14）

> **修复证据（2026-12-14 实测）**：v0.1.14 起 `schedule_running_workout` 返回的 `schedule_id` 即创建响应的 `workoutScheduleId`（`adcd62e` 的 shared normalizer，不再猜 id）。在同一秒内 create → delete 全部成功：
> - create `verify-C` → `schedule_id=1872756109` → `delete_workout --schedule-id 1872756109` → `{"ok": true, "unscheduled": true}`（**无等待**）；
> - `verify-A`/`verify-B`/`verify-D` 同法删除全部成功，12.13 回读 `has_workout: false`。
> 原"新建条目短期不可删"的结论因此**归因更正**：当年 404 是 0.1.13 解析出的 id 不对，不是最终一致性窗口。最终一致性假设**未被证实**。

- **模块**：`schedule_running_workout` / `delete_workout`（`garminconnect` 的 `schedule_workout` / `unschedule_workout`）
- **现象**：刚创建一条测试课（2026-12-19 `tmp-delete-test`），立即用三种 id 删除全部 404：
  - 创建响应里的 `workoutScheduleId`（26197320789）→ 404；
  - `get_scheduled_workouts_by_period` 返回的 `workoutScheduleId`（26197320801）→ 404；
  - 日历条目 `id`（26197320796）→ 404；
  - 等待 20s 后重试前两者仍 404。单条 GET（`get_scheduled_workout_by_id`）对三种 id 同样 404。
  **同一条目存在三个不同的 id**，且都无法用于删除/单查。
- **对照**：2026-12-09、12-11 的同步脚本用**保存多日的创建响应 id** 删除成功（`unscheduled: true, deleted: true`），说明删除通路本身可用，但新建后短时间内不可删（最终一致性窗口未知），且工具层对此无任何提示。
- **修复建议**：在 `schedule_running_workout` 返回里注明「该 id 需等待索引生效后才能用于撤排」并给出建议等待/重试方式；排查创建响应 id、byPeriod id、item id 三者关系，统一以创建响应 id 为准并在文档中声明。
- **验收**：create → （等待约定时间后）delete 全链路可重复成功；等待期内删除返回可操作的提示而非裸 404。

## F-05【P2】`get_scheduled_workouts_by_period` 的 `workoutScheduleId` 跨查询漂移 —— ✅ 已修复（v0.1.14）

> **修复证据（2026-12-14 实测）**：`garmin_scheduled_workouts --start 2026-12-14 --days 3` 连查两次（间隔 2s），三条条目的 `schedule_id` 完全一致且等于创建响应 id：
> `12.14 → 1871918716`、`12.15 → 1871920712`、`12.16 → 1871921071`。12.14 期间观察到的"每次查询 +3 漂移"（26197320699 → 26197320702 → …）在 0.1.14 下不再复现。

- **模块**：底层 `garminconnect.api.workouts.get_scheduled_workouts_by_period`（Garmin 索引）
- **现象**：同一条目两次查询的 `workoutScheduleId` 不同。例如 12.15 旧 E7：第一次查 26197320702，稍后查为 26197320705（12.13、12.16 旧课同步 +3）。用第一次查到的 id 去 PUT/DELETE 全部失败（NOTFOUND）。
- **影响**：任何"先查 id、后删/改"的两步操作都会失败；只有"同一次查询取行、立即操作"才可靠（见文末绕行法，PUT 移动 204 成功）。
- **修复建议**：在工具层文档中明确标注 byPeriod id 不可跨调用复用；删除/移动应基于同一次查询结果。是否 Garmin 接口本身如此需向上游核实。
- **验收**：文档声明约束；或工具内部封装"查-改"同源操作，避免用户跨调用拼 id。

## F-06【P2】`delete_workout` 参数类型陷阱：数字字符串被拒

- **模块**：`garmin_mcp_lite/tools/workouts.py::_parse_positive_id`
- **现象**：`--workout-id '[PHONE]'`（带引号字符串）报 `Invalid workout_id '[PHONE]': expected positive integer`（2026-12-09 同类失败 2 次）；CLI 定义为 `--workout-id <JSON>` 时用户极易传引号。底层 `garminconnect` 的 `_coerce_positive_id` 本身接受 `int | str`。
- **修复建议**：`_parse_positive_id` 接受纯数字字符串并转为 int，与底层库行为对齐。
- **验收**：数字与数字字符串两种入参均可正常删除。

## F-07【P2】`garmin_gear` 字段名无文档，按直觉命名提取为空

- **模块**：`garmin_mcp_lite/tools/gear.py`（工具描述）
- **现象**：实际字段是 `distance_km` / `max_distance_km`；按 `distance_used_km` 提取全表为空（2026-12-07 实际踩到，输出整列 `? km`）。工具描述未列字段名。
- **修复建议**：在工具 docstring/README 写明响应结构（含 `count` / `gear[]` 顶层键与关键字段）；可选输出别名 `distance_used_km` 兼容直觉命名。另：gear 列表混入全部鞋类（羽毛球鞋等），建议支持按 `type` 过滤。
- **验收**：照文档示例一次提取成功。

## F-08【P3】`activity_detail` 不透传鞋/装备字段，里程归属只能靠差值推断 —— ✅ 已修复（v0.1.13 起，v0.1.16 实测）

> **修复证据（2026-12-27 实测 v0.1.16）**：`get_activity_detail` 支持 `fields=["gear"]`，内部调用 `client.get_activity_gear_v2(...)` 解析并返回鞋名/型号/累计里程/关联活动数。实测活动 `25522272960` 传入 `fields=["gear"]` 返回：鞋名与型号、累计里程 `565.49` km、关联活动数 `62`。单次调用即可回答"这堂课穿的哪双鞋"。

- **模块**：`garmin_mcp_lite/tools/activities.py::get_activity_detail`
- **现象**：活动详情无 gear/shoe 字段。每次对鞋里程（如 PB 4.0：206.6 → 236.8 km）都要在跑前/跑后各拉一次 `garmin_gear` 做差值，漏掉窗口就无法确证是哪双鞋。
- **修复建议**：透传 Garmin 活动对象已有的 gear id 字段，并在工具内用 gear 列表解析出鞋名一起返回。
- **验收**：单次活动详情即可回答"这堂课穿的哪双鞋、跑了多少"。

## F-09【P3】健康类工具粒度碎、无日期范围 —— 🟡 部分支持（v0.1.16）

> **进展（2026-12-28 复核 v0.1.16）**：`garmin_health` 已支持 `days` 参数（1–14 天窗口，结束日期为 `date` 或账号时区的今天），7 天晨间指标可一次取回；**任意起止日期范围（start/end）仍未支持**，也未提供把睡眠+HRV+Readiness+恢复时间合并返回的晨间综合工具。

- **模块**：`garmin_health` / `garmin_hrv_status` / `garmin_training_status`
- **现象**：晨间判读要拼 3~5 次串行调用（sleep、hrv、resthr 分开，`training_plan` 4 天约 10 秒）。无按日期范围的健康批量查询，只能逐日逐指标循环（实际用量：health 33 次、hrv_status 13 次、training_status 14 次）。
- **修复建议**：`garmin_health` 支持起止日期范围；或新增晨间综合工具（睡眠+HRV+Readiness+恢复时间一次返回）。注：单日返回不全/为空的时序问题已按要求排除，本条仅指接口粒度。
- **验收**：7 天晨间指标 1 次调用取回。

## F-10【P3】错误信息不可操作

- **模块**：`delete_workout` 等写工具的异常包装
- **现象**：模板删除失败只回裸 `API Error 404`（不带 id）；撤排 404 不提示期望的 id 来源与最终一致性重试建议。排查时只能去读服务端源码定位。
- **修复建议**：错误回执带上失败的 id 与参数、疑似原因（id 来源不对/索引未生效）、下一步动作（换 F-01 的 id、稍后重试）。
- **验收**：上述 404 场景返回的信息可直接指导下一步，不需翻源码。

---

## 已验证的绕行法（修复前的临时方案）

1. **移动条目（PUT）代替删除**：同一次 `get_scheduled_workouts_by_period` 查询拿到行对象后，立即 `PUT /workout-service/schedule/{workoutScheduleId}`，payload 为原行 + 新 `calendarDate` + `workout: {workoutId}`，返回 204。2026-12-14 已用此法把 12.13/12.15/12.16 旧课移至过去日期，未来日历验证干净。
2. **删除要用创建时保存的响应 id**，且排课后等待一段时间（12.09、12.11 同步脚本路径已验证）；不要用 `training_plan` 返回的 `schedule_id` 或跨查询的 byPeriod id。
3. **同日排课后用 byPeriod 全量回读**验收，不要依赖 `training_plan` 的单条返回。
4. **gear 字段以原始 JSON 为准**，首次使用先 dump keys。

## 已确认无问题的部分（供修复时回归）

- `activities` / `activity_detail` 读取：34 / 36 次调用无硬错误，splits、区间、步幅步频完整。
- `schedule_running_workout` 创建：7/7 成功，结构化步骤（热身/间歇/冷身、心率与配速目标）均生效。
- `training_status` / `hrv_status` / `gear` 数据本身：同步到位时字段完整（问题仅在上文列的字段命名与粒度）。

## 优先级建议

1. ~~先修 F-01 + F-02（读侧 id 与全量返回）——它们是所有排课改动验收的前提~~ → **已于 v0.1.14 完成**；
2. ~~再修 F-03 + F-04（排课冲突与删除时序），并把 F-05 的约束写进文档~~ → **F-04/F-05 已于 v0.1.14 完成；F-03（占日静默并行）仍待处理**；
3. F-06、F-07、F-10 为体验项，可随迭代收敛（F-08 已修复、F-09 已部分支持）。

## 状态总览（2026-12-28 更新）

| 编号 | 问题 | 状态 |
|---|---|---|
| F-01 | `schedule_id` 不能用于删除 | ✅ 已修复 (v0.1.14) |
| F-02 | 同日多堂只返回第一堂 | ✅ 已修复 (v0.1.14) |
| F-03 | 占日排课静默并行 | ⬜ 待处理 |
| F-04 | 新建条目立即删除 404 / 三套 id | ✅ 已修复 (v0.1.14) |
| F-05 | byPeriod id 跨查询漂移 | ✅ 已修复 (v0.1.14) |
| F-06 | 数字字符串 id 被拒 | ⬜ 待处理 |
| F-07 | gear 字段名无文档 | ⬜ 待处理 |
| F-08 | activity_detail 不透传鞋字段 | ✅ 已修复 (v0.1.13 起，v0.1.16 实测) |
| F-09 | 健康类工具粒度碎 | 🟡 部分支持 (v0.1.16，`garmin_health` 支持 `days=1..14`) |
| F-10 | 错误信息不可操作 | ⬜ 待处理 |
