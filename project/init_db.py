"""
Seed the SQLite metadata DB. No CSVs needed — data is inlined.

Run:  python init_db.py
"""
from werkzeug.security import generate_password_hash

import db

USERS = [
    # email, password, full_name, role
    ("admin@example.com", "admin",    "Admin User",   "admin"),
    ("alice@acme.com",    "password", "Alice Sharma", "business_user"),
    ("bob@globex.com",    "password", "Bob Iyer",     "business_user"),
    ("carol@multi.com",   "password", "Carol Mehta",  "business_user"),
]

COMPANIES = [
    ("C001", "ACME Beverages"),
    ("C002", "Globex Foods"),
    ("C003", "Initech Personal Care"),
]

# Per-user company access. Admin gets everything via CROSS JOIN below.
ACCESS = [
    ("alice@acme.com",   "C001"),
    ("bob@globex.com",   "C002"),
    ("carol@multi.com",  "C001"),
    ("carol@multi.com",  "C003"),
]


def main():
    print(f"Initializing DB at {db.DB_PATH}")
    db.init_schema()

    with db.get_conn() as conn:
        # Wipe and reseed
        conn.executescript("""
            DELETE FROM user_company_access;
            DELETE FROM query_history;
            DELETE FROM errors;
            DELETE FROM users;
            DELETE FROM companies;
        """)

        for cid, cname in COMPANIES:
            conn.execute(
                "INSERT INTO companies (company_id, company_name) VALUES (?, ?)",
                (cid, cname),
            )

        for email, pw, name, role in USERS:
            conn.execute(
                "INSERT INTO users (email, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
                (email, generate_password_hash(pw, method="pbkdf2:sha256"), name, role),
            )

        for email, cid in ACCESS:
            conn.execute(
                "INSERT OR IGNORE INTO user_company_access (email, company_id) VALUES (?, ?)",
                (email, cid),
            )

        # Admin gets all companies
        conn.execute("""
            INSERT OR IGNORE INTO user_company_access (email, company_id)
            SELECT u.email, c.company_id
            FROM users u CROSS JOIN companies c
            WHERE u.role = 'admin'
        """)

    print(f"Seeded: {len(USERS)} users, {len(COMPANIES)} companies, {len(ACCESS) + len(COMPANIES)} access rows")
    print("Login with one of:")
    for email, pw, *_ in USERS:
        print(f"  {email:<25} {pw}")


if __name__ == "__main__":
    main()
