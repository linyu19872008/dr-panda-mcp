"""审计指标：错误码分布、超时率与耗时分位（ADR 0001 的观测出口）。

放开 MySQL 形状闸门后，``DANGEROUS_OPERATION`` 归零不再代表安全，真正要看的是
``UPSTREAM_TIMEOUT`` 比例与 ``mysql_query`` 的 P95/P99 耗时。本脚本直接读配置库的
``audit`` 表，不依赖网页，也不改任何数据。

用法：

    uv run python scripts/audit_metrics.py \
        --database-url "sqlite+aiosqlite:///./data/dr-panda.sqlite" \
        --hours 24

可选 ``--tool mysql_query`` 只看单个工具。退出码固定 0（纯观测脚本）。
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from dr_panda_mcp.store import url as store_url
from dr_panda_mcp.store.models import AuditRow

TOOL_CALL = "tool.call"


def _pct(values: list[int], pct: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, round((len(ordered) - 1) * pct))
    return ordered[index]


async def _collect(database_url: str, hours: int, tool: str | None) -> None:
    engine = store_url.create_engine(store_url.normalize_database_url(database_url))
    cutoff = datetime.now(UTC) - timedelta(hours=hours)
    statement = select(
        AuditRow.tool,
        AuditRow.error_code,
        AuditRow.elapsed_ms,
        AuditRow.target_name,
    ).where(AuditRow.action == TOOL_CALL, AuditRow.created_at >= cutoff)
    if tool:
        statement = statement.where(AuditRow.tool == tool)
    try:
        async with engine.connect() as connection:
            rows = (await connection.execute(statement)).all()
    finally:
        await engine.dispose()

    if not rows:
        print(f"没有找到最近 {hours} 小时的 tool.call 审计记录")
        return

    total = len(rows)
    codes = Counter((row.error_code or "ok") for row in rows)
    elapsed = [row.elapsed_ms or 0 for row in rows]
    per_tool: dict[str, list[int]] = defaultdict(list)
    tool_timeouts: Counter[str] = Counter()
    slow_targets: Counter[str] = Counter()
    for row in rows:
        per_tool[row.tool or "?"].append(row.elapsed_ms or 0)
        if row.error_code == "UPSTREAM_TIMEOUT":
            tool_timeouts[row.tool or "?"] += 1
        if (row.elapsed_ms or 0) >= 2000:
            slow_targets[row.target_name or "?"] += 1

    timeouts = codes.get("UPSTREAM_TIMEOUT", 0)
    print(f"窗口：最近 {hours} 小时    调用总数：{total}")
    print(f"超时率：{timeouts}/{total} = {timeouts / total:.2%}")
    print(f"耗时：P50={_pct(elapsed, 0.50)}ms  P95={_pct(elapsed, 0.95)}ms  "
          f"P99={_pct(elapsed, 0.99)}ms  max={max(elapsed)}ms")
    print("\n错误码分布：")
    for code, count in codes.most_common():
        print(f"  {code:24s} {count:6d}  {count / total:6.1%}")
    print("\n按工具：")
    print(f"  {'tool':24s} {'调用':>6s} {'P50':>7s} {'P95':>7s} {'P99':>7s} {'超时':>5s}")
    for name, values in sorted(per_tool.items(), key=lambda item: -len(item[1])):
        print(
            f"  {name:24s} {len(values):6d} {_pct(values, 0.50):7d} "
            f"{_pct(values, 0.95):7d} {_pct(values, 0.99):7d} {tool_timeouts[name]:5d}"
        )
    if slow_targets:
        print("\n慢调用（>=2000ms）Top target：")
        for name, count in slow_targets.most_common(5):
            print(f"  {name:24s} {count}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True, help="配置库 URL（只读查询）")
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--tool", default=None)
    args = parser.parse_args()
    try:
        asyncio.run(_collect(args.database_url, args.hours, args.tool))
    except Exception as exc:  # noqa: BLE001 - 观测脚本直接把原因打出来
        print(f"审计指标读取失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
