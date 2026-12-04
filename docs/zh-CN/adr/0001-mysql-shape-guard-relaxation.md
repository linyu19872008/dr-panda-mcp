# ADR 0001：MySQL 形状闸门放开与执行时限兜底

- 状态：已接受（迁移期，计划 30 天后收敛）
- 日期：2026-12-04
- 影响范围：`guards/mysql.py`、`settings.py`、`tools/data.py`、`connectors/classify.py`

## 背景

`MySQL` 只读闸门里有一组**形状规则**：只要最外层 SELECT「没有 WHERE」且带
`ORDER BY` / `GROUP BY` / `DISTINCT`，或带聚合函数，就直接返回
`DANGEROUS_OPERATION`（`mysql.full_scan_sort` / `mysql.full_scan_aggregate`）。

实际使用中这三类误杀最刺眼：

1. 配置表/字典表全量导出（例如 `buss_pay_channel` 按主键排序）；
2. `EXPLAIN` 也走同一判定，导致「想看计划证明查询很便宜」都做不到；
3. 外层排序、子查询已经用 WHERE 收口，仍被拦。

同时这条规则的**安全收益接近零**：`WHERE 1=1 ORDER BY ...` 可以直接绕过。
它只是一个「引导默认路径」的启发式，不是可靠的边界。

## 决策

把边界从「SQL 长什么样」搬到「能跑多久」：

1. 删除 `mysql.full_scan_sort` / `mysql.full_scan_aggregate` 的**硬拒绝**，改为受系统配置
   `mysql_relax_unbounded_shape` 控制的迁移期开关：
   - `0`（默认）= 保持现行为，拒绝；
   - `1` = 放行，由会话级 `max_execution_time`、`sql_select_limit`、每 target 并发上限
     与工具层 `asyncio.timeout` 兜底。
2. `EXPLAIN`（非 `ANALYZE`）内层 SELECT 一律跳过形状判定——它只生成计划、不执行。
3. 新增窄规则：`RAND()` 一律拒绝（`ORDER BY RAND()` 必然全表 + 全量排序，且没有合法排查场景）。
4. 放开后 `mysql_query` 在返回包的 `stats.relaxed_unbounded_shape` 与 `notes` 里标记本次
   放行，便于调用方与事后复盘识别。
5. 服务端 `max_execution_time` 触发的 `3024` 归类为 `UPSTREAM_TIMEOUT`（此前落入
   `UPSTREAM_UNAVAILABLE`，会把「打满超时」误读成「上游不可达」）。

不采用 per-target 表级白名单：配置漂移、覆盖不到 JOIN/子查询/新表，而且同样能被
`WHERE 1=1` 绕过，安全收益为零、维护成本为正。

## 前置条件（P0）

放开前必须用真实 MySQL 证明会话级 `max_execution_time` 真的会中断语句：

```bash
export DRPANDA_MYSQL_DSN='mysql://root:***@127.0.0.1:13306/drpanda'
uv run python scripts/integration/check_max_execution_time.py
```

脚本断言服务端返回 `3024` 且耗时落在 `[timeout, timeout+5]` 秒内。现有单测只断言
「SET 语句发出去了」（`tests/test_connectors_data.py` 的桩连接），不能替代这一步。

## 后果

- 放开后最坏情况：单 target 上「一次最多 `timeout_s` 秒的只读扫描 × 并发上限」。
  默认 `timeout_s=15`、`target_max_concurrency=10`。
- 残留风险：`GROUP BY` / 大排序可能写磁盘临时表；`max_execution_time` 不覆盖锁等待
  （由外层 15s 超时兜底）；LLM 客户端会更容易生成重查询——靠审计与指标发现，不靠形状规则预防。
- 观测渠道：`scripts/audit_metrics.py` 输出错误码分布、超时率与 P50/P95/P99。
  `DANGEROUS_OPERATION` 归零不再代表安全，必须看 `UPSTREAM_TIMEOUT` 与 P95。
- 回滚：把 `mysql_relax_unbounded_shape` 置回 `0`，下一次调用即恢复拒绝，无需发版。

## 验收门槛

灰度 2 周，逐条满足：

| 指标 | 门槛 | 不达标动作 |
| --- | --- | --- |
| `UPSTREAM_TIMEOUT` 率 | < 0.5% 且绝对增量 < 5 次/天 | 开关置 0 |
| `mysql_query` P95 | < 1.5× 基线 | 开关置 0 |
| 服务端语句超时告警 | 无持续增长 | 开关置 0 |

## 收敛计划

30 天后（不晚于 2027-01-03）删除 `mysql_relax_unbounded_shape` 开关与两条形状规则本身，
同时删除本 ADR 的迁移说明。若灰度期指标不达标，则保留形状规则并关闭开关，另行评估
「EXPLAIN 预算」方案。
