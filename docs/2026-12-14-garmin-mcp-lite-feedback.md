# garmin_mcp_lite 问题反馈清单

> **来源**：跑步训练场景的实际调用（项目：`/Users/hainingyu/Code/docs/running`，2026-11-09 ~ 2026-12-14）
> **统计口径**：从会话归档拉取全部 bash 调用并分类。真实 MCP 调用约 206 次：`activity_detail` 36、`activities` 34、`garmin_health` 33、`training_plan` 19、`delete_workout` 14、`gear` 14、`training_status` 14、`hrv_status` 13、`schedule_running_workout` 7，其余 ≤5。
> **范围声明**：本文**只收录工具侧缺陷与接口设计问题**。手表未及时同步导致的晨间空值（sleep/HRV 为 null、Activities 计数 0、Readiness 滞后一天）属于使用时序问题，已按要求排除，不列入。
> **结论先行**：读数据通路（`activities` / `activity_detail` / `health` / `training_status`）基本可靠，硬错误率极低；问题集中在**写排课通路的 id 语义**与 `training_plan` 的单条截断。
>
> **修复状态（2026-12-14 复核 v0.1.14；2026-12-28 复核 v0.1.16 补 F-08 / F-09；2027-01-01 复核 v0.1.18 / PR #60；2027-01-02 复核 0.1.20 补 F-09 / F-15 / F-18）**：**F-01 ~ F-09、F-10、F-11、F-15、F-18 已修复**（其中 F-03/F-11 于 0.1.18 闭环；F-06/F-07/F-10 经代码与测试核实自 v0.1.13 起已修复；F-09 的起止日期范围与晨间综合汇总、F-15 热/海拔适应、F-18 按活动负荷明细已于 0.1.20 接入）。F-03 的 `replace=true` 与 `garmin_update_workout` 已于 2027-01-01 在空闲日期 `2027-03-15` 完成**真机写验收并自清理无残留**（见 F-03 证据）。原始记录保留在下方各条内，已修复条目追加"修复证据"，便于对照修复前后行为。
>
> **能力缺口（2027-01-01 基于 v0.1.17 的 40 个工具追加 F-11 ~ F-24；最新状态见下方总览表）**：主表 Forerunner 955（deviceId `3466727136`）支持、但当时 40 个 MCP 工具未暴露的 Garmin Connect 数据/写能力，详见文末「能力缺口」章节。与 F-01 ~ F-10（既有工具缺陷）不同，它们是**新增功能候选**（F-11 已在 0.1.18 接入、F-19 部分支持）。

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

## F-03【P1】往已占用日期 `schedule` 只新增并行条目，无冲突提示 —— ✅ 已修复（v0.1.13 conflicts + v0.1.18 `replace=true`）

> **修复证据（2027-01-01，PR #60）**：v0.1.13 起响应已返回 `conflicts`（既有条目 `schedule_id` / `workout_id` / `name` / `sport`），因此旧标注「无提示」已不准确（原状态为部分支持）。v0.1.18 起 `garmin_schedule_running_workout` 新增 `replace=true`：先撤下当天全部已有排期（只撤日历、**不删课表模板**）再排新，撤旧明细在 `replaced` 返回；当天读取失败、任一条目缺 `schedule_id` 或撤旧中途失败都会**在上传新模板前中止**（已撤部分也会在 `replaced` 报告并附 `hint`）。单测覆盖调用顺序、部分撤旧、复用模板与失败回执；**2027-01-01 真机写验收**：在空闲日 `2027-03-15` 先排 A（5K，`schedule_id=1890589861`），再 `replace=true` 排 B（6K）→ `replaced` 精确包含 A，回读当天仅剩 B（`schedule_id=1890589886`，无并行重复）；随后对 B 执行 `garmin_update_workout` 改为 7K 配速 5:00–5:30 → `verified=true`、B 的 `schedule_id` 保持 `1890589886` 不变、步骤距离落库为 `7000.0`，仅改备注亦保留步骤；测试结束已撤排并删除两个测试模板，当天恢复 0 条、原有 100 个模板零丢失。附带观察：Garmin `get_workout_by_id` 返回的 `endCondition.conditionTypeKey` 会误标为 `lap.button`（`conditionTypeId=1` 才是真实类型 distance），既有老课亦如此，属接口标签错配。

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

## F-06【P2】`delete_workout` 参数类型陷阱：数字字符串被拒 —— ✅ 已修复（v0.1.13 起，2027-01-01 核实）

> **核实证据（2027-01-01）**：`workouts.py::_parse_positive_id` 自 `v0.1.13` 起执行 `int(str(raw).strip().strip("\"'"))`，数字字符串与 JSON 引号字符串均可转 `int`；已有单测 `tests/test_workouts.py::test_json_quoted_ids_are_accepted`（断言 `'"12345"'` 与 `' 54321 '` 通过并转成对应整数），英文 changelog v0.1.13 亦有记录。文档此前漏回填状态。

- **模块**：`garmin_mcp_lite/tools/workouts.py::_parse_positive_id`
- **现象**：`--workout-id '[PHONE]'`（带引号字符串）报 `Invalid workout_id '[PHONE]': expected positive integer`（2026-12-09 同类失败 2 次）；CLI 定义为 `--workout-id <JSON>` 时用户极易传引号。底层 `garminconnect` 的 `_coerce_positive_id` 本身接受 `int | str`。
- **修复建议**：`_parse_positive_id` 接受纯数字字符串并转为 int，与底层库行为对齐。
- **验收**：数字与数字字符串两种入参均可正常删除。

## F-07【P2】`garmin_gear` 字段名无文档，按直觉命名提取为空 —— ✅ 已修复（v0.1.13 起，2027-01-01 核实）

> **核实证据（2027-01-01）**：`garmin_gear` docstring 与 README 工具表均已写明响应结构（`count` / `gear[]`，字段含 `id` / `name` / `type` / `distance_km` / `distance_used_km` / `max_distance_km` / `retired` / `default`），同时输出 `distance_km` 与直觉别名 `distance_used_km`；新增 `gear_type` 过滤参数。注意 Garmin 的 `gearTypeName` 本身不区分鞋类子类（跑鞋/羽毛球鞋都是 `Shoes`，docstring 已注明），按 `type` 过滤为子串匹配。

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

## F-09【P3】健康类工具粒度碎、无日期范围 —— ✅ 已修复（v0.1.20）

> **修复证据（2027-01-02，0.1.20）**：`garmin_health` 新增成对参数 `start_date` / `end_date`（闭区间，上限 31 天，固定返回 `{"start", "end", "count", "days": [...]}` 窗口），保留原 `date` + `days=1..14`；新增 `garmin_morning_status` 一次返回睡眠+HRV+训练准备度（含恢复时间）+静息心率+身体电量，各区块独立容错；真机 `2027-01-02` 只读实测返回睡眠 87 分、HRV BALANCED、准备度 77 与恢复 4.1h（约 1.3KB）。

> **进展（2026-12-28 复核 v0.1.16）**：`garmin_health` 已支持 `days` 参数（1–14 天窗口，结束日期为 `date` 或账号时区的今天），7 天晨间指标可一次取回；当时任意起止日期范围（start/end）与晨间综合工具尚未支持，已在 0.1.20 补齐。

- **模块**：`garmin_health` / `garmin_hrv_status` / `garmin_training_status`
- **现象**：晨间判读要拼 3~5 次串行调用（sleep、hrv、resthr 分开，`training_plan` 4 天约 10 秒）。无按日期范围的健康批量查询，只能逐日逐指标循环（实际用量：health 33 次、hrv_status 13 次、training_status 14 次）。
- **修复建议**：`garmin_health` 支持起止日期范围；或新增晨间综合工具（睡眠+HRV+Readiness+恢复时间一次返回）。注：单日返回不全/为空的时序问题已按要求排除，本条仅指接口粒度。
- **验收**：7 天晨间指标 1 次调用取回。

## F-10【P3】错误信息不可操作 —— ✅ 已修复（v0.1.13 起，v0.1.18 进一步增强）

> **核实证据（2027-01-01）**：`delete_workout` 异常回执自 v0.1.13 起包含 `completed`（已完成步骤）、`attempted`（尝试的 `workout_id`/`schedule_id`）与 `hint`（404 疑似原因及重读 `garmin_scheduled_workouts` 的建议），不再是裸 404；排课失败回执带 `uploaded` / `workout_id` / `conflicts`。v0.1.18 新增 `update_workout` 与 `replace` 的失败回执同样携带具体 id、已完成部分与 `hint`。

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
2. ~~再修 F-03 + F-04（排课冲突与删除时序），并把 F-05 的约束写进文档~~ → **F-04/F-05 已于 v0.1.14 完成；F-03 已于 0.1.18 以 `replace=true` 闭环（`conflicts` 提示早在 v0.1.13 已有）**；
3. ~~F-06、F-07、F-10 体验项~~ → **经核实均自 v0.1.13 已实现，本次回填状态**；F-11（跑步动态/功率）已于 0.1.18 完成；F-09 起止日期范围与晨间汇总、F-12 逐秒流/GPS、F-15 热适应与 F-18 按活动负荷明细已于 0.1.20（PR #66/#67 及本批）补齐。剩余能力缺口候选为 F-13 FIT/GPX 导出、F-14 健康快照、F-16 SpO2 整夜序列、F-24 日内步数等。

## 状态总览（2027-01-01 更新）

| 编号 | 问题 | 状态 |
|---|---|---|
| F-01 | `schedule_id` 不能用于删除 | ✅ 已修复 (v0.1.14) |
| F-02 | 同日多堂只返回第一堂 | ✅ 已修复 (v0.1.14) |
| F-03 | 占日排课静默并行 | ✅ 已修复（v0.1.13 `conflicts` 提示 + v0.1.18 `replace=true`，真机写验收通过且已自清理） |
| F-04 | 新建条目立即删除 404 / 三套 id | ✅ 已修复 (v0.1.14) |
| F-05 | byPeriod id 跨查询漂移 | ✅ 已修复 (v0.1.14) |
| F-06 | 数字字符串 id 被拒 | ✅ 已修复（v0.1.13 起，2027-01-01 核实） |
| F-07 | gear 字段名无文档 | ✅ 已修复（v0.1.13 起，2027-01-01 核实） |
| F-08 | activity_detail 不透传鞋字段 | ✅ 已修复 (v0.1.13 起，v0.1.16 实测) |
| F-09 | 健康类工具粒度碎 | ✅ 已修复（v0.1.20，`start_date`/`end_date` 任意范围 + `garmin_morning_status` 晨间汇总） |
| F-10 | 错误信息不可操作 | ✅ 已修复（v0.1.13 起，v0.1.18 增强） |
| F-11 | 活动摘要丢跑步动态与跑步功率 | ✅ 已接入 (0.1.18，PR #60，真机只读实测通过) |
| F-12 | 无活动逐秒流 / GPS 轨迹 | ⬜ 未接入 (v0.1.17) |
| F-13 | 无 FIT / GPX 原文件导出 | ⬜ 未接入 (v0.1.17) |
| F-14 | 无健康快照（Health Snapshot） | ⬜ 未接入 (v0.1.17) |
| F-15 | 无热 / 高海拔适应指标 | ✅ 已接入（0.1.20，`garmin_acclimation`，真机只读实测通过） |
| F-16 | 无 SpO₂ 整夜序列 / 高原适应数据 | ⬜ 未接入 (v0.1.17) |
| F-17 | 无设备闹钟与设置读取 | ⬜ 未接入 (v0.1.17) |
| F-18 | 无按活动拆分的训练负荷明细 | ✅ 已接入（0.1.20，`garmin_training_load_activities`，真机只读实测通过） |
| F-19 | 排课仅覆盖跑步/骑行，无课表编辑/复制/直推手表 | 🟡 部分支持 (0.1.18 已支持跑步课原地编辑 `garmin_update_workout`；其他课型/复制/直推未接入) |
| F-20 | 无课程（Course）读取/创建/导入 | ⬜ 未接入 (v0.1.17) |
| F-21 | 无骑行功率曲线 | ⬜ 未接入 (v0.1.17) |
| F-22 | Garmin Coach 计划只读，不能排期/删除/读任务 | ⬜ 未接入 (v0.1.17) |
| F-23 | 目标/步数目标/心率功率区间只读，无写入 | ⬜ 未接入 (v0.1.17) |
| F-24 | 步数只有当日总数，无小时/日内序列 | ⬜ 未接入 (v0.1.17) |

---

## 能力缺口：Forerunner 955 支持、但 MCP 未暴露（2027-01-01 实测，v0.1.17 / `410d173`）

> **口径说明**：与 F-01 ~ F-10（工具侧缺陷）不同，本节是**功能覆盖缺口**。证据来源为三件套交叉核对：当前 40 个 MCP 工具清单、`garminconnect==0.3.20` 已暴露的 350 个公共方法、以及用户账号（主表 **Forerunner 955**、deviceId `3466727136`）只读实测返回的真实数据。已验证「已有工具覆盖」与「955 本身无数据/不支持」的项单列在最后，避免误报。

| 编号 | 能力（955 支持） | 优先级建议 | 账号实测证据 | 底层 `garminconnect` 现成接口 | 现状 / 差距 |
|---|---|---|---|---|---|
| **F-11** | **活动摘要中的跑步动态与跑步功率** | **✅ 已接入（0.1.18）** | 活动 `25522272960` 原始 `summaryDTO` 有：`averagePower=317`、`normalizedPower=321`、`groundContactTime=251`、`strideLength=107.7`、`verticalOscillation=8.44`、`verticalRatio=7.84`（另有 `maxPower` / `maxRunCadence` 等 43 个字段） | `get_activity(id)` 的 `summaryDTO` | `garmin_activity_detail` 摘要只输出 16 个字段，**丢弃全部动态/功率字段**（该次 `cadence`、`vo2max`、`elevation_gain_m` 甚至为 `None`）；只有传 `fields:["splits"]` 或 `["laps"]` 才能从逐圈 `lapDTOs` 拿到功率/触地/步幅/垂直振幅 |
| **F-12** | 活动逐秒流与 GPS 轨迹 | P2 | 955 记录完整逐秒流 | `get_activity_details()`、`get_activity_polyline()`、`get_activity_subsecond_details()` | 未接入；做步态/配速漂移/心率漂移复盘时只能借用 RQrun 数据 |
| **F-13** | FIT / GPX 原文件导出 | P2 | 955 保存完整 FIT（含 GPS/功率/动态） | `download_activity(id, ActivityDownloadFormat.FIT / GPX)` | 未接入，无法导出原始文件供第三方工具分析 |
| **F-14** | 健康快照（Health Snapshot） | P2 | 账号有实测记录：`2026-12-21`「健康快照 – 下午」（`activityUuid: 2719a8b8-…`） | `get_health_snapshots_range()`、`get_health_snapshot(date, snapshot_uuid)` | 未接入 |
| **F-15** | 热适应 / 高海拔适应 | **✅ 已接入（0.1.20）** | 实测 2027-01-01 返回真实值：`heatAcclimationDate="2026-12-31"`、`heatAcclimation`、`altitudeAcclimation=0`；2027-01-02 复核 `garmin_acclimation` 返回 750B（含 SpO2 7 日均值 93.0 与逐日均值） | `get_heat_altitude_acclimation(date)`、`get_acclimation_stats(start, end)` | `garmin_acclimation` 返回热/海拔适应最新快照（含趋势、起算日期、当前海拔）与精简 SpO2 区间汇总；默认 7 天、上限 30 天 |
| **F-16** | SpO₂ 整夜序列 / 高原适应明细 | P3 | `get_spo2_acclimation_data("2027-01-01")` 返回 28 字段（含起止时间戳与整夜序列） | `get_spo2_acclimation_data(date)` | 未接入；`garmin_health` 的 `spo2` 仅有 `avg` / `min` / `latest` / `avg_7d` 四个汇总值 |
| **F-17** | 手表闹钟与设备设置读取 | P3 | 实测 `get_device_alarms()` 返回 5 个闹钟（`alarmTime` 分钟数、`alarmMode`、`alarmSound` 等）；`get_device_settings(3466727136)` 返回 `allUnits="metric"`、`alarms` 等 | `get_device_alarms()`、`get_device_settings(device_id)` | `garmin_device` 只返回设备列表与固件信息 |
| **F-18** | 按活动拆分的训练负荷明细 | **✅ 已接入（0.1.20）** | `get_training_load_activities("2026-11-15", "2027-01-01")` 返回逐条 `activityId` / `trainingEffectLabel` / `activityTrainingLoad` / `startLocal`；2027-01-02 实测 7 天返回 9 项、总负荷 475.5 | `get_training_load_activities(start, end)` | `garmin_training_load_activities` 单次请求返回逐活动 `activity_id` / `start_local` / `training_load` / `training_effect_label`（优先服务端标签），按时间升序并附 `count` / `total_load`；支持 `days`（上限 90）与 `activity_type` 过滤 |
| **F-19** | 其他课型的排课 + 课表编辑 / 复制 / 直接推表 | P2 | 955 支持游泳、力量、步行、徒步课型 | `upload_swimming_workout()`、`upload_strength_workout()`、`upload_hiking_workout()`、`upload_walking_workout()`、`update_workout()`、`copy_workout()`、`push_workout_to_device()` | MCP 仅有 `garmin_schedule_running_workout` 与 `garmin_schedule_cycling_workout`；**无课表编辑工具**（改一节已排课的距离只能删除后重建，例如 1-05 校准课）；不能复制已有课表或绕过日历直接推送到手表 |
| **F-20** | 课程（Course）读取 / 创建 / 导入 | P3 | 955 支持路线导航与 ClimbPro（用户账号当前 `get_courses()` 为 `[]`） | `get_courses()`、`create_course()`、`import_course()`、`download_course()`、`delete_course()` | 工具集中没有任何 `course` 工具 |
| **F-21** | 骑行功率曲线 | P3 | 955 支持骑行功率（`get_power_curve` 限定 `sport` 为 `cycling` / `rowing`，传 `running` 返回 HTTP 400 `Invalid activity type`） | `get_power_curve(start, end, sport="cycling")` | 未接入；`garmin_cycling_power` 只返回 FTP |
| **F-22** | Garmin Coach 训练计划的排期 / 删除 / 任务明细 | P3 | 955 支持 Garmin Coach | `schedule_training_plan()`、`delete_training_plan()`、`get_training_plan_tasks()`、`search_training_plans()` | `garmin_coach` 只读计划列表（`get_training_plans` / `get_training_plan_by_id`） |
| **F-23** | 目标 / 步数目标 / 心率与功率区间写入 | P3 | 955 支持上述设置 | `set_daily_goal()`、`set_steps_goal()`、`update_heart_rate_zones()`、`update_power_zones()`、`get_power_zones_for_sport()` | `garmin_goals` 与 `garmin_zones` 均只读（且 `garmin_zones` 仅心率区间，无功率区间读取） |
| **F-24** | 步数的逐小时 / 日内序列 | P3 | 955 记录日内步数分布 | `get_steps_data(date)`、`get_daily_steps(date)` | `garmin_health` 的 `steps` 只有当日总步数与目标步数 |

### 缺口落地注意事项（给开发 agent）

1. **F-11 最小改法**：在 `garmin_mcp_lite/tools/activities.py` 的 `get_activity_detail` 摘要构造处，把 `summaryDTO` 的 `averagePower` / `normalizedPower` / `maxPower` / `groundContactTime` / `strideLength`（厘米）/ `verticalOscillation`（厘米）/ `verticalRatio` / `averageRunCadence` / `maxRunCadence` 一并映射输出。`client.get_activity()` 已经在拉这份数据，**只是没透传，不需要多打一次接口**。注意单位：`strideLength` 为厘米、`verticalOscillation` 为厘米（不同于 RQrun 的毫米）、GCT 为毫秒。
2. **F-19 修改课表的直接痛点（跑步侧已解决，0.1.18，真机验收通过）**：`garmin_update_workout(workout_id, ...)` 用原地 PUT 更新模板，保留 `workout_id` 与日历 `schedule_id`；只传 `name`/`description` 保留原步骤，传跑步步骤参数则重建。同日整换可用 `schedule_running_workout(..., replace=true)`。两者均已在 `2027-03-15` 真机验收通过并清理。其他课型排课、复制与直推手表仍待接入。
3. **与 F-03 的衔接（已闭环，0.1.18）**：`conflicts` 提示自 v0.1.13 已有（默认仍并行排入，因一天两练合理）；0.1.18 增加 `replace=true` 选项满足「先撤旧再排新」诉求，F-03 标记为已修复。

### 已核实「不是缺口」的项（防止开发侧重复造轮子）

- **已在现有工具中覆盖**（此前初稿差点误报，特此核准）：
  - 耐久得分 / 坡度得分 / 跑步耐受度 → 已在 **`garmin_performance_trend`** 返回（实测 `endurance.latest.score=7726`、`hill.avg=39`、`running_tolerance` 字段均在）。
  - SpO₂（日均/最低/最新/7 日均）、呼吸、压力、身体电量、步数、爬楼、强度分钟、生活方式日志 → 已在 **`garmin_health`** 覆盖。
  - 4 周负荷平衡、体能年龄 → 已在 **`garmin_training_status`** 覆盖。
  - 力量训练动作组明细 → 已由 **`garmin_strength_analysis`** 覆盖。
  - 时差顾问读写 → v0.1.17 已合入 4 个 `jetlag` 工具。
- **955 上无有效数据或接口本身不支持，不必做进 MCP**：
  - 跑步经济性 `get_running_economy` → 账号实测返回 `{}`（空）。
  - 最大单次力量 `get_one_rep_max` → 返回 `[]`。
  - 耐力曲线 `get_stamina_curve` → 接口持续 HTTP 500（955 侧不可用）。
  - 午睡 `get_naps` → 返回 `[]`（无记录）。
  - 跑步功率曲线 → `get_power_curve` 服务端明确只接受 `cycling` 与 `rowing`（不支持跑步）。
