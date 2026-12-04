"""P0 门槛：验证 MySQL 会话级 ``max_execution_time`` 真的会中断语句。

这是 ADR 0001 里放开「无 WHERE 排序/聚合」形状规则的前置条件：放开后，唯一能
兜住大表扫描的就是会话级 ``max_execution_time``。本脚本用真实 MySQL 证明
「语句在到点后被服务端杀掉」，而不是只断言「SET 语句发出去了」。

刻意不走连接器的 asyncio 超时：客户端等待比服务端上限长得多，这样观察到的
中断只能来自服务端，而不是客户端自己先超时。

用法（本机 docker compose 联调栈）：

    export DRPANDA_MYSQL_DSN='mysql://root:drpanda_root_pw@127.0.0.1:13306/drpanda'
    uv run python scripts/integration/check_max_execution_time.py

可选参数：``--rows``（探针表行数，默认 20000）、``--timeout-s``（默认 2）。

退出码：0 = 通过；1 = 未通过；2 = 跳过（未设置 DSN 或缺驱动）。
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from sqlalchemy.engine import make_url

from dr_panda_mcp.connectors import mysql as mysql_connector
from dr_panda_mcp.store.protocol import Target

TABLE = "drpanda_timeout_probe"
PASS, FAIL, SKIP = 0, 1, 2


def _target(url, timeout_s: float) -> Target:
    now = datetime.now(UTC)
    return Target(
        id=0,
        type="mysql",
        name="timeout-probe",
        enabled=True,
        options={
            "host": url.host or "127.0.0.1",
            "port": int(url.port or 3306),
            "user": url.username or "root",
            "default_db": url.database or "drpanda",
            "timeout_s": timeout_s,
            "max_rows": 100,
        },
        secret={"password": url.password or ""},
        secret_fields=frozenset({"password"}),
        secret_ok=True,
        created_at=now,
        updated_at=now,
        last_test_at=None,
        last_test_ok=None,
        last_test_error=None,
    )


async def _connect(url):
    import asyncmy

    return await asyncmy.connect(
        host=url.host or "127.0.0.1",
        port=int(url.port or 3306),
        user=url.username or "root",
        password=url.password or "",
        db=url.database or "drpanda",
        autocommit=True,
    )


async def _seed(url, rows: int) -> None:
    connection = await _connect(url)
    try:
        async with connection.cursor() as cursor:
            await cursor.execute(f"DROP TABLE IF EXISTS {TABLE}")
            await cursor.execute(
                f"CREATE TABLE {TABLE} (id INT AUTO_INCREMENT PRIMARY KEY, payload INT NOT NULL)"
            )
            await cursor.execute(f"SET SESSION cte_max_recursion_depth = {rows + 10}")
            await cursor.execute(
                f"INSERT INTO {TABLE} (payload) "
                f"WITH RECURSIVE seq(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM seq WHERE n < {rows}) "
                f"SELECT n FROM seq"
            )
            await cursor.execute(f"SELECT COUNT(*) FROM {TABLE}")
            (count,) = await cursor.fetchone()
    finally:
        await connection.ensure_closed()
    print(f"seed: {TABLE} rows={count}")


async def _drop(url) -> None:
    connection = await _connect(url)
    try:
        async with connection.cursor() as cursor:
            await cursor.execute(f"DROP TABLE IF EXISTS {TABLE}")
    finally:
        await connection.ensure_closed()


async def _run(dsn: str, rows: int, timeout_s: float) -> int:
    try:
        import asyncmy  # noqa: F401
    except ImportError:
        print("SKIP: asyncmy 未安装（uv sync --extra mysql）")
        return SKIP

    url = make_url(dsn)
    target = _target(url, timeout_s)
    # 交叉连接产生确定性的大量行；相比「刚好慢一点」的查询，更容易稳定触发上限。
    heavy_sql = (
        f"SELECT COUNT(*) FROM {TABLE} a CROSS JOIN {TABLE} b "
        f"WHERE a.payload < b.payload"
    )

    await _seed(url, rows)
    try:
        connection = await _connect(url)
        try:
            async with connection.cursor() as cursor:
                for statement in mysql_connector.session_setup_statements(target):
                    await cursor.execute(statement)
                started = time.monotonic()
                try:
                    await asyncio.wait_for(cursor.execute(heavy_sql), timeout_s + 20)
                except TimeoutError:
                    print(
                        "FAIL: 客户端等待超时；服务端没有在预期时间内中断语句"
                    )
                    return FAIL
                except Exception as exc:  # noqa: BLE001 - 中断是预期路径
                    elapsed = time.monotonic() - started
                    code = getattr(exc, "code", None) or getattr(exc, "errno", None)
                    text = str(exc)
                    args = getattr(exc, "args", ())
                    errno = args[0] if args and isinstance(args[0], int) else code
                    killed_by_server = (
                        errno == 3024
                        or "3024" in text
                        or "max_execution_time" in text.lower()
                    )
                    within_budget = timeout_s <= elapsed <= timeout_s + 5
                    print(
                        f"elapsed={elapsed:.2f}s error={type(exc).__name__} "
                        f"errno={errno}"
                    )
                    print(f"detail: {text[:300]}")
                    if killed_by_server and within_budget:
                        print("PASS: 语句被服务端 max_execution_time 中断")
                        return PASS
                    if not killed_by_server:
                        print(
                            "FAIL: 被中断，但不是服务端 max_execution_time 的错误"
                        )
                        return FAIL
                    print(
                        f"FAIL: 耗时 {elapsed:.2f}s 超出 "
                        f"[{timeout_s}, {timeout_s + 5}] 区间"
                    )
                    return FAIL
                else:
                    elapsed = time.monotonic() - started
                    print(
                        f"FAIL: 语句在 {elapsed:.2f}s 内跑完，"
                        f"max_execution_time={timeout_s}s 未生效"
                    )
                    return FAIL
        finally:
            await connection.ensure_closed()
    finally:
        await _drop(url)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=20_000)
    parser.add_argument("--timeout-s", type=float, default=2.0)
    args = parser.parse_args()

    dsn = os.environ.get("DRPANDA_MYSQL_DSN", "").strip()
    if not dsn:
        print("SKIP: 未设置 DRPANDA_MYSQL_DSN（参考 scripts/integration/README.md）")
        return SKIP
    if args.rows < 100 or args.timeout_s < 1:
        print("FAIL: --rows 至少 100，--timeout-s 至少 1")
        return FAIL
    return asyncio.run(_run(dsn, args.rows, args.timeout_s))


if __name__ == "__main__":
    raise SystemExit(main())
