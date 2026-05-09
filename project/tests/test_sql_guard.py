"""Lock-in tests for the sql_guard tenant-isolation contract."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))

import pytest
import sql_guard

ALLOWED = ["C001"]

ACCEPT = [
    "SELECT region, AVG(osa) FROM shop_audits GROUP BY region",
    "SELECT * FROM shop_audits WHERE company_id = 'C002'",
    "```sql\nSELECT * FROM shop_audits LIMIT 10\n```",
    "SELECT region FROM shop_audits WHERE shop_id IN (SELECT shop_id FROM shop_audits WHERE company_id = 'C002')",
    "SELECT * FROM shop_audits WHERE company_id='C002' UNION SELECT * FROM shop_audits WHERE company_id='C003'",
]
REJECT = [
    "INSERT INTO shop_audits VALUES (1)",
    "DELETE FROM shop_audits",
    "DROP TABLE shop_audits",
    "SELECT * FROM shop_audits; DROP TABLE users;",
    "SELECT * FROM users",
    "CREATE TABLE pwn AS SELECT * FROM shop_audits",
]


@pytest.mark.parametrize("sql", ACCEPT)
def test_accept_and_inject(sql):
    out = sql_guard.validate_and_rewrite(sql, ALLOWED)
    assert "company_id" in out
    assert "'C001'" in out


@pytest.mark.parametrize("sql", REJECT)
def test_reject(sql):
    with pytest.raises(sql_guard.UnsafeSQLError):
        sql_guard.validate_and_rewrite(sql, ALLOWED)


def test_limit_added():
    out = sql_guard.validate_and_rewrite("SELECT * FROM shop_audits", ALLOWED)
    assert "LIMIT" in out.upper()


def test_no_allowed_companies():
    with pytest.raises(sql_guard.UnsafeSQLError):
        sql_guard.validate_and_rewrite("SELECT * FROM shop_audits", [])
