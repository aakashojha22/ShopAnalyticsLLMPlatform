# Project Status — Shop Analytics LLM Platform

Last updated: 2026-05-09

## Current directory layout

```
ShopAnalyticsLLMPlatform/
├── venv/                                 # Python virtual environment (Mac-local)
└── project/
    ├── architecture_plan.md              # Full design doc (read this first)
    ├── PROJECT_STATUS.md                 # ← you are here
    ├── README.md                         # Quick-start
    ├── requirements.txt                  # Full dependency list (Phases 1–6)
    ├── .env.example                      # Env template
    ├── .gitignore
    │
    ├── app.py                            # Flask app — login + dashboard + /ask (mock)
    ├── db.py                             # SQLite helper (users, companies, access, history)
    ├── init_db.py                        # One-time seed script
    ├── shop_analytics.db                 # SQLite file (created by init_db.py)
    │
    ├── templates/
    │   ├── login.html                    # Login form
    │   └── dashboard.html                # Chat UI + Plotly chart panel
    │
    ├── data/
    │   ├── sample_csv/                   # Seed CSVs (users, companies, audits)
    │   └── parquet/                      # Generated Parquet (after Phase 2 script runs)
    │
    ├── scripts/
    │   ├── generate_sample_data.py       # Regenerates the small sample CSVs
    │   └── generate_large_parquet.py     # Generates 1.5 GB partitioned Parquet
    │
    ├── app/                              # (placeholder for future modular split)
    └── tests/                            # (placeholder)
```

## What's done — phase by phase

### Phase 1 — UI scaffold ✅ DONE
- Flask app with login, logout, dashboard
- Bootstrap-styled login + dashboard pages
- Plotly chart panel + chat-style ask box
- Frontend talks to backend via JSON POST to `/ask`
- Returns mock answers + mock bar chart

**Files**: `app.py`, `templates/login.html`, `templates/dashboard.html`

### Phase 1.5 — SQLite-backed authentication ✅ DONE
- SQLite database with 4 tables: `users`, `companies`, `user_company_access`, `query_history`
- Werkzeug pbkdf2 password hashing (scrypt fallback handled for macOS)
- Login authenticates against the database
- Per-company access enforced server-side on `/ask` endpoint
- Every question gets logged to `query_history` with timestamp

**Files**: `db.py`, `init_db.py`, `shop_analytics.db`

**Seeded users**:

| Email | Password | Role | Sees companies |
|---|---|---|---|
| admin@example.com | admin | admin | ALL (C001, C002, C003) |
| alice@acme.com | password | business_user | ACME (C001) |
| bob@globex.com | password | business_user | Globex (C002) |
| carol@multi.com | password | business_user | ACME + Initech |

### Phase 2 (data prep) — Parquet generation script ✅ DONE
- Vectorized pyarrow generator
- Hive-style partitioning by `company_id`
- Snappy compression, dictionary encoding
- 40M rows ≈ 1.5 GB (configurable via `--rows`)
- Verified at 2M-row scale: 380k rows/sec, partition pruning works

**Files**: `scripts/generate_large_parquet.py`

> **NOTE**: The script exists but the dataset hasn't been generated yet. Run it whenever you're ready (takes ~1-2 min on a Mac).

## What's pending

### Phase 2 (continued) — Wire DuckDB into `/ask` ⬜ PENDING
- New module `data/duckdb_client.py` — opens DuckDB, points at the Parquet partition root
- Refactor `/ask` in `app.py` to:
  - Run a real (still hardcoded / pattern-matched) SQL query
  - Return real numbers + a Plotly chart driven by the result
- A few example queries: average OSA by region, OSA over time, top 5 cities by SOS

### Phase 3 — LLM integration (qwen2.5-coder via Ollama) ⬜ PENDING
- `llm/client.py` — HTTP client for `http://localhost:11434`
- `llm/prompts/text_to_sql.j2` — schema-aware prompt template
- `llm/sql_guard.py` — sqlglot-based validator that rewrites WHERE clause
- Replace pattern-matched queries with LLM-generated SQL
- LLM-generated 2-line summary of the result
- Optional: ChromaDB index over schema descriptions for RAG context

### Phase 4 — Hardening + tests ⬜ PENDING
- Unit tests for `sql_guard` (red-team prompts that try to bypass tenant filter)
- Rate limiting on `/ask`
- Better error messages
- CSRF tokens on forms

### Phase 5 — Admin panel ⬜ PENDING
- `/admin/users` — CRUD for users + reset password
- `/admin/assignments` — checkbox matrix mapping users to companies
- `/admin/audit` — view of `query_history`
- Role-gated routes (`@admin_required` decorator)

### Phase 6 — Polish ⬜ FUTURE
- LLM-driven chart-type selection (currently rule-based)
- Query history page for end users
- "Explain this answer" button
- Eval harness (golden Q→SQL pairs)
- Move to Delta tables (replace Parquet, code stays the same)

## How to run today

```bash
# From a fresh terminal
cd ~/PycharmProjects/ShopAnalyticsLLMPlatform
source venv/bin/activate
cd project

# One-time setup
python init_db.py

# Start the dev server
python app.py                              # or: python -m flask --app app run --debug

# Open http://127.0.0.1:5000 in your browser
```

## About the "admin sees nothing" question

Admin currently uses **the same dashboard as regular users**. There is no separate admin UI yet — that's Phase 5. The only difference for admin today is that the company dropdown shows all 3 companies (C001, C002, C003) instead of being filtered.

If you logged in as admin and the dropdown is **empty**, the access rows didn't get seeded for the admin user. Quick check from the project folder:

```bash
sqlite3 shop_analytics.db "SELECT email, company_id FROM user_company_access ORDER BY email;"
```

You should see 7 rows total, including 3 for admin@example.com:
```
admin@example.com|C001
admin@example.com|C002
admin@example.com|C003
alice@acme.com|C001
bob@globex.com|C002
carol@multi.com|C001
carol@multi.com|C003
```

If admin's rows are missing, just re-run the seed:
```bash
rm shop_analytics.db
python init_db.py
```

## What you'll see when admin works correctly

After login as `admin@example.com / admin`:
- Top-left: greeting "Admin (admin)" with logout button
- Company dropdown shows: ACME Beverages, Globex Foods, Initech Personal Care
- Ask box accepts any question
- Clicking Ask returns the **mock** OSA-by-region chart (real data comes in Phase 2 continuation)

There's no admin-specific page, user management, or "projects" list — those are all Phase 5.
