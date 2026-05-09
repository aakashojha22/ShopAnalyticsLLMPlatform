"""
SQL guard — validates LLM-generated SQL and rewrites the WHERE clause
to enforce per-tenant isolation. The single most security-critical
file in the codebase.

Rules enforced:
  1. Only a single SELECT statement is allowed (no DDL, no DML, no multi-statements).
  2. Only allow-listed tables/views are referenced.
  3. The WHERE clause is rewritten to AND `company_id IN (<allowed list>)`.
     We do NOT trust the LLM to add this — we always inject it server-side.
  4. A LIMIT is added if missing.

If anything looks suspicious, raise UnsafeSQLError.
"""
from typing import Iterable
import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"shop_audits"}
DEFAULT_LIMIT = 10_000


class UnsafeSQLError(ValueError):
    pass


def _strip_fences(sql: str) -> str:
    """Strip markdown code fences that LLMs love adding."""
    s = sql.strip()
    for fence in ("```sql", "```SQL", "```duckdb", "```"):
        if s.startswith(fence):
            s = s[len(fence):].lstrip()
    if s.endswith("```"):
        s = s[:-3].rstrip()
    return s.strip()


def validate_and_rewrite(sql: str, allowed_company_ids: Iterable[str]) -> str:
    """
    Parse `sql`, ensure it's a safe SELECT, force-inject a company_id filter,
    and return the rewritten SQL string. Raises UnsafeSQLError on rejection.
    """
    allowed = list(allowed_company_ids)
    if not allowed:
        raise UnsafeSQLError("No company_ids allowed for this user")

    sql = _strip_fences(sql)

    try:
        parsed = sqlglot.parse(sql, read="duckdb")
    except Exception as e:
        raise UnsafeSQLError(f"SQL parse failed: {e}")

    if len(parsed) != 1 or parsed[0] is None:
        raise UnsafeSQLError("Expected exactly one SQL statement")
    tree = parsed[0]

    # --- Rule 1: SELECT-shaped only (Select, Union, With/CTE, Subquery wrapper) ---
    SELECT_LIKE = (exp.Select, exp.Union, exp.With, exp.Subquery)
    if not isinstance(tree, SELECT_LIKE):
        raise UnsafeSQLError(f"Only SELECT statements are allowed (got {type(tree).__name__})")

    # Reject any DML/DDL nodes anywhere in the tree
    forbidden_types = tuple(t for t in (
        getattr(exp, "Insert",        None),
        getattr(exp, "Update",        None),
        getattr(exp, "Delete",        None),
        getattr(exp, "Drop",          None),
        getattr(exp, "Alter",         None),
        getattr(exp, "Create",        None),
        getattr(exp, "TruncateTable", None),
        getattr(exp, "Truncate",      None),
        getattr(exp, "Command",       None),
    ) if t is not None)
    for n in tree.walk():
        n = n[0] if isinstance(n, tuple) else n
        if isinstance(n, forbidden_types):
            raise UnsafeSQLError(f"Forbidden statement type: {type(n).__name__}")

    # --- Rule 2: allow-listed tables only ---
    for table in tree.find_all(exp.Table):
        if table.name not in ALLOWED_TABLES:
            raise UnsafeSQLError(f"Table not allowed: {table.name}")

    # --- Rule 3: inject company_id filter on every SELECT (incl. subqueries) ---
    company_filter = exp.In(
        this=exp.column("company_id"),
        expressions=[exp.Literal.string(c) for c in allowed],
    )

    for select in tree.find_all(exp.Select):
        # only inject on selects that actually reference shop_audits
        if not any(t.name in ALLOWED_TABLES for t in select.find_all(exp.Table)):
            continue
        existing_where = select.args.get("where")
        if existing_where is None:
            select.set("where", exp.Where(this=company_filter.copy()))
        else:
            select.set("where", exp.Where(
                this=exp.and_(existing_where.this, company_filter.copy())
            ))

    # --- Rule 4: ensure top-level LIMIT (covers SELECT, UNION, WITH ... SELECT) ---
    top = tree
    if hasattr(top, "args") and "limit" in top.arg_types and top.args.get("limit") is None:
        top.set("limit", exp.Limit(expression=exp.Literal.number(DEFAULT_LIMIT)))

    return top.sql(dialect="duckdb")
