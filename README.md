# Shop Analytics LLM Platform

A self-hosted, multi-tenant analytics chat where business users ask natural-language questions about retail KPIs and get back answers, charts, and SQL — powered entirely by a local LLM (no data leaves your machine).

```
"What was the OSA trend in Mumbai over the last 6 months?"
        │
        ▼
   qwen2.5-coder writes SQL → SQL guard injects company filter →
   DuckDB runs over Parquet → Plotly chart → llama3 summarizes
        │
        ▼
   Streamed answer + interactive chart + auditable SQL
```

## Features

- **Local LLM, no data leaves the machine** — Ollama serving qwen2.5-coder for text-to-SQL and llama3 for summaries.
- **Multi-tenant safety** — sqlglot parses every LLM-generated query and *rewrites* the WHERE clause to enforce `company_id IN (...)`. The LLM is never trusted with authorization.
- **Chat-style UI** with iOS-inspired glassmorphism, light + moonlit dark themes.
- **Streaming responses** over SSE — the chart appears as soon as DuckDB returns; the summary streams token-by-token.
- **Multi-turn context** — follow-up questions remember prior turns.
- **Side-by-side compare** with optional cross-filter (clicking a bar in chart A re-filters chart B).
- **Inline chart-type switcher** — Auto / Bar / Line / Table / Map / Forecast (linear regression, client-side).
- **Auto-refreshing history sidebar** with click-to-reload.
- **Drill-down** by clicking any bar / point.
- **Admin panel** — CRUD users and a checkbox matrix for company access.
- **Self-correcting SQL retry** — if DuckDB errors, the orchestrator feeds the error back to qwen for a fix.
- **In-memory caching** of identical questions for 5 minutes.
- **Error tracking** — exceptions write to an `errors` SQLite table.
- **Auditable** — every query stores question + generated SQL + answer in `query_history`.

## Architecture

```
              ┌─────────────────────────────────────────────┐
              │   Browser (Bootstrap + Plotly + SSE)        │
              └──────────────────┬──────────────────────────┘
                                 │ HTTPS / fetch
              ┌──────────────────▼──────────────────────────┐
              │   Flask app (app.py)                        │
              │   ├─ auth (SQLite, hashed passwords)        │
              │   ├─ /ask, /ask/stream, /admin/*, /export   │
              │   ├─ rate limit + session hardening         │
              │   └─ orchestrator.answer / answer_stream    │
              │       ├─ query_engine (DuckDB on Parquet)   │
              │       ├─ llm_client (Ollama HTTP)           │
              │       │   ├─ qwen2.5-coder ⇒ SQL            │
              │       │   └─ llama3 ⇒ summary               │
              │       ├─ sql_guard (sqlglot AST rewrite)    │
              │       └─ chart builder (Plotly JSON)        │
              └─────┬───────────────────┬───────────────────┘
                    │                   │
       ┌────────────▼─────────┐  ┌──────▼──────────┐
       │  SQLite              │  │  Ollama @11434  │
       │  users, companies,   │  │  (local LLM)    │
       │  access, history,    │  └─────────────────┘
       │  errors              │
       └──────────────────────┘
                    │
       ┌────────────▼──────────────┐
       │  Parquet (Hive-partitioned│
       │  by company_id) — ~1.5 GB │
       └───────────────────────────┘
```

## Tech stack

| Layer | Choice |
|---|---|
| Web | Flask 3, Jinja2, Bootstrap 5.3, Plotly 2.35, vanilla JS |
| Auth metadata | SQLite + Werkzeug (PBKDF2) |
| Analytics store | Parquet (Hive partitioned) |
| Query engine | DuckDB (in-memory) |
| SQL safety | sqlglot |
| LLM runtime | Ollama (qwen2.5-coder:7b, llama3) |

## Prerequisites

- **Python 3.9+** (3.10 or 3.11 recommended)
- **Ollama** running locally — https://ollama.com
- **8 GB RAM minimum** (16 GB recommended for the 7B models)
- **Disk**: ~10 GB free (Ollama models ~5 GB + Parquet dataset ~1.5 GB)

## Setup

### macOS

```bash
# 1. Install Ollama (or download the .dmg from ollama.com)
brew install ollama

# 2. Pull the models
ollama pull qwen2.5-coder:7b
ollama pull llama3

# 3. Clone the repo
git clone https://github.com/aakashojha22/ShopAnalyticsLLMPlatform.git
cd ShopAnalyticsLLMPlatform

# 4. Create a virtual env and install Python deps
python3 -m venv venv
source venv/bin/activate
cd project
pip install --upgrade pip
pip install -r requirements.txt

# 5. Seed metadata DB and generate the Parquet dataset
python init_db.py
python scripts/generate_large_parquet.py     # ~1-2 min, ~1.5 GB

# 6. (Optional) configure secrets
cp .env.example .env

# 7. Run
python app.py
# Open http://127.0.0.1:5000
```

### Linux

```bash
# 1. Install Ollama
curl -fsSL https://ollama.com/install.sh | sh

# 2. Pull models (in another terminal, leave 'ollama serve' running)
ollama pull qwen2.5-coder:7b
ollama pull llama3

# 3-7. Same as macOS
git clone https://github.com/aakashojha22/ShopAnalyticsLLMPlatform.git
cd ShopAnalyticsLLMPlatform
python3 -m venv venv
source venv/bin/activate
cd project
pip install -r requirements.txt
python init_db.py
python scripts/generate_large_parquet.py
python app.py
```

### Windows (PowerShell)

```powershell
# 1. Install Ollama for Windows from https://ollama.com/download/windows
# Ollama starts automatically after install.

# 2. Pull models
ollama pull qwen2.5-coder:7b
ollama pull llama3

# 3. Clone and set up
git clone https://github.com/aakashojha22/ShopAnalyticsLLMPlatform.git
cd ShopAnalyticsLLMPlatform
python -m venv venv
.\venv\Scripts\Activate.ps1
cd project
pip install --upgrade pip
pip install -r requirements.txt

# 4. Seed and generate data
python init_db.py
python scripts\generate_large_parquet.py

# 5. Run
python app.py
# Open http://127.0.0.1:5000
```

## Configuration

Optional `project/.env` (overrides defaults):

```ini
SECRET_KEY=replace-with-a-long-random-string
COOKIE_SECURE=0                     # set to 1 when serving over HTTPS
OLLAMA_URL=http://localhost:11434
OLLAMA_SQL_MODEL=qwen2.5-coder:7b
OLLAMA_CHAT_MODEL=llama3:latest
```

## Demo accounts

After running `python init_db.py`, log in with:

| Email | Password | Role | Sees |
|---|---|---|---|
| `admin@example.com` | `admin` | admin | All companies |
| `alice@acme.com` | `password` | business_user | ACME Beverages |
| `bob@globex.com` | `password` | business_user | Globex Foods |
| `carol@multi.com` | `password` | business_user | ACME + Initech |

## Sample prompts

- *"Compare average OSA across all four regions"*
- *"Top 5 cities by SOS"*
- *"OSA trend by month over the last 6 months"*
- *"Top 10 shops by OSA in West region"*
- *"Show OSA anomalies — shops more than 10 points below the company average"*

See `project/DEMO_SCRIPT.md` for a full 12-prompt demo flow.

## Project structure

```
ShopAnalyticsLLMPlatform/
├── README.md                       ← you are here
├── venv/                           ← (gitignored)
└── project/
    ├── architecture_plan.md        ← detailed design doc
    ├── DEMO_SCRIPT.md              ← 12-prompt demo walkthrough
    ├── IMPROVEMENTS_ROADMAP.md     ← prioritized feature backlog
    ├── PROJECT_STATUS.md           ← phase tracker
    ├── app.py                      ← Flask app, routes, security
    ├── db.py                       ← SQLite helpers
    ├── init_db.py                  ← seed script
    ├── orchestrator.py             ← question → answer pipeline
    ├── llm_client.py               ← Ollama HTTP client + prompts
    ├── sql_guard.py                ← sqlglot tenant-isolation guard
    ├── query_engine.py             ← DuckDB over Parquet
    ├── requirements.txt
    ├── .env.example
    ├── templates/
    │   ├── login.html
    │   ├── dashboard.html          ← chat UI with all features
    │   └── admin.html
    ├── data/
    │   └── parquet/                ← (gitignored — generated locally)
    ├── scripts/
    │   ├── generate_large_parquet.py
    │   └── generate_sample_data.py
    └── tests/
        └── test_sql_guard.py       ← red-team isolation tests
```

## Development

```bash
# Run tests
cd project
pytest tests/

# Re-seed (if you add a user or change schema)
rm shop_analytics.db
python init_db.py

# Regenerate analytics data with a different size
python scripts/generate_large_parquet.py --rows 30000000   # ~1.1 GB
```

## Security notes

- The SQL guard is the single most security-critical file. It allow-lists tables, rejects DDL/DML, and rewrites every SELECT (including nested subqueries and UNION branches) to AND-inject the user's allowed `company_id` list. 11 red-team tests in `tests/test_sql_guard.py` lock in the contract.
- Passwords are PBKDF2-hashed (Werkzeug). Sessions are HttpOnly + SameSite=Lax. CSRF is partially mitigated by SameSite + same-origin policy.
- A simple in-memory rate limiter caps each user at 30 requests/minute on `/ask`.
- See `project/architecture_plan.md` §11 for the full security checklist.

## Roadmap

See `project/IMPROVEMENTS_ROADMAP.md` for ~70 prioritized improvements grouped by category (UX, data, LLM quality, admin, reliability, performance, security, integration, dev experience).

## License

Internal / proprietary by default. Pick whatever license fits your use case.
