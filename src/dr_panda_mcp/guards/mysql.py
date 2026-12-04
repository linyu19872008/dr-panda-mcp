"""MySQL 只读闸门（planning 6.3 / 6.6，ADR 0001）。

用 sqlglot 以 ``mysql`` 方言解析语法树；只认 AST，不做字符串前缀匹配。
允许单条 SELECT / SHOW / DESCRIBE / EXPLAIN（内层同样受限）；
危险与高开销操作返回 ``DANGEROUS_OPERATION``。

两条与「形状」相关的拒绝（无 WHERE 的排序/去重、无 WHERE 的聚合）受系统配置
``mysql_relax_unbounded_shape`` 控制：默认保持拒绝，放开后由会话级
``max_execution_time`` / ``sql_select_limit`` 与并发上限兜底。``EXPLAIN`` 不执行
语句，内层 SELECT 一律跳过形状判定。
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from dr_panda_mcp.guards import forbidden
from dr_panda_mcp.guards.protocol import (
    Decision,
    allow,
    dangerous,
    guard_rejected,
)

DIALECT = "mysql"


def check_sql(sql: str, *, relax_unbounded_shape: bool = False) -> Decision:
    """检查一条只读 SQL；返回放行（含规范化信息）或拒绝。

    ``relax_unbounded_shape`` 来自系统配置 ``mysql_relax_unbounded_shape``：为真时
    不再拒绝「无 WHERE 的排序 / 去重 / 聚合」，改由会话级 ``max_execution_time``、
    ``sql_select_limit`` 与每 target 并发上限兜底（ADR 0001）。默认 False，维持
    既有拒绝行为。
    """
    if not isinstance(sql, str) or not sql.strip():
        return guard_rejected("mysql.empty_sql", "SQL must not be empty")
    # MySQL 会执行 /*! ... */ 版本注释中的 SQL；sqlglot 会把它当普通注释丢掉，
    # 因此必须在解析前显式拒绝，否则可绕过系统库与危险函数检查。
    if "/*!" in sql:
        return dangerous(
            "mysql.executable_comment",
            "MySQL executable version comments (/*! ... */) are not allowed",
        )

    try:
        statements = [stmt for stmt in sqlglot.parse(sql, dialect=DIALECT) if stmt is not None]
    except ParseError as exc:
        return guard_rejected("mysql.parse_error", f"SQL cannot be parsed: {exc}")

    if not statements:
        return guard_rejected("mysql.empty_sql", "SQL must not be empty")
    if len(statements) != 1:
        return guard_rejected(
            "mysql.multi_statement",
            "only a single statement is allowed; multiple or semicolon-separated "
            "statements were detected",
        )

    statement = statements[0]
    if isinstance(statement, exp.Select):
        return _check_select(
            statement, sql, relax_unbounded_shape=relax_unbounded_shape
        )
    if isinstance(statement, exp.Show):
        return _check_show(statement)
    if isinstance(statement, exp.Describe):
        return _check_describe(statement, sql)
    return guard_rejected(
        "mysql.statement_not_allowed",
        f"only SELECT / SHOW / DESCRIBE / EXPLAIN are allowed, got "
        f"{type(statement).__name__}",
    )


def _check_select(
    statement: exp.Expression, sql: str, *, relax_unbounded_shape: bool = False
) -> Decision:
    if list(statement.find_all(exp.Lock)):
        return dangerous(
            "mysql.locking_read",
            "locking reads such as FOR UPDATE / LOCK IN SHARE MODE are not allowed",
        )
    if list(statement.find_all(exp.Into)):
        return dangerous("mysql.into_clause", "SELECT ... INTO variables or files is not allowed")
    for table in statement.find_all(exp.Table):
        if (table.db or "").lower() in forbidden.MYSQL_SYSTEM_SCHEMAS:
            return dangerous(
                "mysql.system_schema", f"reading system schema {table.db} is not allowed"
            )
    for function in statement.find_all(exp.Anonymous):
        if function.name.upper() in forbidden.MYSQL_DANGEROUS_FUNCTIONS:
            return dangerous(
                "mysql.expensive_function", f"calling {function.name.upper()} is not allowed"
            )
    # sqlglot 把 RAND() 解析成 exp.Rand（不是 exp.Anonymous），单独判定：
    # ORDER BY RAND() 必然是「全表 + 全量排序」，且没有合法的生产排查场景。
    if list(statement.find_all(exp.Rand)):
        return dangerous(
            "mysql.expensive_function",
            "calling RAND() is not allowed: ORDER BY RAND() forces a full scan and sort",
        )

    has_where = statement.args.get("where") is not None
    sorted_or_grouped = bool(
        statement.args.get("order")
        or statement.args.get("group")
        or statement.args.get("distinct")
    )
    aggregated = bool(list(statement.find_all(exp.AggFunc)))
    # strict 模式下会被拒绝的形状：无 WHERE 且有排序/去重/聚合。
    # 标记必须基于这个判据，不能用「没有 WHERE」代替——`SELECT 1` 在 strict 下
    # 本来就能跑，把它标成「因开关放行」会让复盘数据说谎。
    would_deny_shape = not has_where and (sorted_or_grouped or aggregated)

    if not has_where and not relax_unbounded_shape:
        if sorted_or_grouped:
            return dangerous(
                "mysql.full_scan_sort",
                "sort/group/dedup without WHERE scans the whole table",
            )
        if aggregated:
            return dangerous(
                "mysql.full_scan_aggregate", "aggregation without WHERE scans the whole table"
            )

    return allow(
        {
            "kind": "select",
            "sql": sql,
            "relaxed_unbounded_shape": bool(relax_unbounded_shape and would_deny_shape),
        }
    )


def _check_show(statement: exp.Show) -> Decision:
    command = str(statement.this or "").upper()
    if command not in forbidden.MYSQL_SHOW_COMMANDS:
        return guard_rejected(
            "mysql.show_not_allowed", f"SHOW command not allowed: {command or '(empty)'}"
        )
    return allow({"kind": "show", "command": command})


def _check_describe(statement: exp.Describe, sql: str) -> Decision:
    style = str(statement.args.get("style") or "").upper()
    if style == "ANALYZE":
        return dangerous(
            "mysql.explain_analyze",
            "EXPLAIN ANALYZE actually executes the statement and has "
            "unbounded cost",
        )
    inner = statement.this
    if isinstance(inner, exp.Select):
        # EXPLAIN 只生成执行计划、不执行语句，形状规则（全表排序/聚合）不成立；
        # 系统库、加锁、INTO、危险函数等硬边界仍按原样检查。
        return _check_select(inner, sql, relax_unbounded_shape=True)
    if isinstance(inner, exp.Table):
        if (inner.db or "").lower() in forbidden.MYSQL_SYSTEM_SCHEMAS:
            return dangerous("mysql.system_schema", f"reading system schema {inner.db} is not allowed")
        return allow({"kind": "describe", "table": inner.name, "db": inner.db})
    return guard_rejected(
        "mysql.explain_target",
        "EXPLAIN / DESCRIBE target must be a SELECT or a table",
    )
