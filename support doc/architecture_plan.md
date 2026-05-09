# Shop Analytics LLM Platform — Architecture Plan

A Flask-based, multi-tenant analytics platform where business users ask natural-language questions about shop-level KPIs (OSA, SOS, etc.) and a locally-hosted LLM (Qwen / DeepSeek) returns answers backed by data + auto-generated charts. Data lives in Delta tables; access is gated per-company by an admin.

---

## 1. High-Level Goals

1. Business users log in, see only the companies assigned to them, and ask questions like *"What was OSA for ABC Co. in Mumbai last month vs the company average?"*
2. A local LLM converts the question into an executable analytical query, runs it against Delta tables, and returns (a) a textual answer and (b) a relevant chart.
3. Admins manage users, companies, and which company each user can access.
4. Everything runs on-prem / self-hosted — no data leaves the network.

---

## 2. Tech Stack (Recommended)

| Layer | Choice | Why |
|---|---|---|
| Web framework | **Flask** + Flask-Login + Flask-WTF | Requested; simple and lightweight |
| Auth / RBAC | Flask-Login + Flask-Principal (or custom) | Role + company-scoped permissions |
| Metadata DB | **PostgreSQL** | Users, roles, company assignments, audit logs, query history |
| Analytics store | **Delta Lake** (delta-rs or PySpark) | Already chosen; ACID, time-travel |
| Query engine | **DuckDB + delta-rs** (small/medium data) **or PySpark** (large data) | DuckDB is much faster for interactive analytics on Delta and avoids JVM overhead |
| LLM runtime | **Ollama** (easy) or **vLLM** (production / GPU) | Hosts Qwen2.5-Coder, DeepSeek-Coder, Qwen2.5-7B-Instruct |
| LLM orchestration | **LangChain** or a thin custom layer | Prompt templates, tool calling, retries |
| Vector store (for RAG over schema/docs) | **ChromaDB** or **FAISS** | Lightweight, embeddable |
| Embeddings | **bge-small-en-v1.5** or **nomic-embed-text** | Open, runs locally |
| Charts | **Plotly** (server-rendered JSON → client) | Rich, interactive, easy from Python |
| Frontend | Jinja2 + Bootstrap 5 + HTMX + Plotly.js | Simple, no SPA overhead |
| Background jobs | **Celery + Redis** (optional) | For long-running queries / scheduled refreshes |
| Containerization | Docker + docker-compose | Reproducible local + prod deploys |

---

## 3. Data Model

### 3.1 Analytics layer (Delta tables)

**`shop_audits`** (the fact-ish table you described)

| Column | Type | Notes |
|---|---|---|
| audit_id | string (PK) | uuid |
| company_id | string | tenancy key |
| company_name | string | |
| shop_id | string | |
| shop_name | string | |
| category_id | string | |
| category_name | string | |
| user_id | string | auditor |
| audit_date | date | |
| manager_level_1 | string | hierarchy L1 |
| manager_level_2 | string | hierarchy L2 |
| manager_level_3 | string | hierarchy L3 |
| manager_level_4 | string | hierarchy L4 |
| region | string | |
| area | string | |
| city | string | |
| state | string | |
| osa | float | On-Shelf Availability % |
| sos | float | Share of Shelf % |
| shop_meta | struct/json | flexible metadata bag |

Partition by `company_id, audit_date` (year/month) for fast pruning.

**Supporting Delta tables (optional but recommended)**
- `companies` — company master
- `shops` — shop master
- `categories` — category master
- `users_dim` — auditors

### 3.2 App metadata layer (PostgreSQL)

- `users` (id, email, password_hash, full_name, role, is_active, created_at)
- `roles` (id, name) → `admin`, `business_user`
- `companies` (id, company_id_external, name) — mirrors Delta company list
- `user_company_access` (user_id, company_id) — many-to-many, **the security boundary**
- `query_history` (id, user_id, question, generated_sql, answer, chart_spec, latency_ms, created_at)
- `audit_log` (id, user_id, action, target, ip, ts)

---

## 4. System Architecture

```
                ┌────────────────────────────────────────────┐
                │              Browser (Bootstrap +          │
                │              Plotly.js + HTMX)             │
                └──────────────┬─────────────────────────────┘
                               │ HTTPS
                ┌──────────────▼─────────────────────────────┐
                │              Flask App (Gunicorn)          │
                │  ┌─────────┬──────────┬──────────────────┐ │
                │  │ Auth /  │ Admin    │ Dashboard / Chat │ │
                │  │ RBAC    │ Console  │ (NL → answer)    │ │
                │  └─────────┴──────────┴──────────────────┘ │
                │  ┌──────────────────────────────────────┐  │
                │  │     LLM Orchestration Service        │  │
                │  │  ┌─────────────┐ ┌────────────────┐  │  │
                │  │  │ Schema RAG  │ │ Text-to-SQL    │  │  │
                │  │  │ (Chroma)    │ │ Prompt Builder │  │  │
                │  │  └─────────────┘ └────────────────┘  │  │
                │  │  ┌─────────────┐ ┌────────────────┐  │  │
                │  │  │ SQL Guard / │ │ Chart Spec     │  │  │
                │  │  │ Validator   │ │ Generator      │  │  │
                │  │  └─────────────┘ └────────────────┘  │  │
                │  └──────────────────────────────────────┘  │
                │  ┌──────────────────────────────────────┐  │
                │  │  Data Access Layer (DuckDB+delta-rs) │  │
                │  │  Injects: WHERE company_id IN (...)  │  │
                │  └──────────────────────────────────────┘  │
                └─────┬───────────────────────┬──────────────┘
                      │                       │
        ┌─────────────▼──────────┐  ┌─────────▼────────────┐
        │  PostgreSQL            │  │  Local LLM Server     │
        │  (users, roles,        │  │  Ollama / vLLM        │
        │  user_company_access,  │  │  (Qwen2.5 / DeepSeek) │
        │  query_history)        │  │                       │
        └────────────────────────┘  └───────────────────────┘
                      │
        ┌─────────────▼──────────┐
        │ Delta Lake (S3 / local │
        │ filesystem / MinIO)    │
        │ shop_audits, dims      │
        └────────────────────────┘
```

---

## 5. The Question-Answering Flow

This is the heart of the system. Two viable approaches — I recommend **(A) Text-to-SQL** for structured KPI questions and reserve RAG for schema/documentation context.

### 5.1 Recommended approach: Constrained Text-to-SQL with guardrails

```
User question
   │
   ▼
[1] Resolve user → list of allowed company_ids (from PostgreSQL)
   │
   ▼
[2] Retrieve top-k relevant schema chunks from Chroma
    (table descriptions, column definitions, KPI formulas, few-shot examples)
   │
   ▼
[3] Build prompt:
    - System: "You write DuckDB SQL against shop_audits..."
    - Schema context (from step 2)
    - Few-shot examples
    - Hard rule: "You MUST include WHERE company_id IN (<allowed>)"
    - User question
   │
   ▼
[4] LLM (Qwen2.5-Coder-7B / DeepSeek-Coder-V2) → SQL
   │
   ▼
[5] SQL Guard:
    - Parse with sqlglot
    - Reject DDL/DML (only SELECT)
    - Reject queries against tables outside allowlist
    - Verify company_id filter is present and matches allowed set
    - Add LIMIT if missing
   │
   ▼
[6] Execute on DuckDB over Delta (read-only role)
   │
   ▼
[7] Result → Chart Spec generator:
    - LLM call #2 (or rule-based) decides chart type
      (bar, line, KPI card, table, map) from result shape
    - Returns Plotly JSON
   │
   ▼
[8] LLM call #3 (or template) → natural-language summary of the result
   │
   ▼
[9] Persist to query_history; return {answer, chart, sql, rows} to UI
```

**Why this beats pure RAG here**: KPIs like OSA/SOS need exact aggregations across millions of rows. RAG retrieves text; SQL computes numbers. RAG's role is feeding the LLM the right schema/business-logic context, not answering the question itself.

### 5.2 Security enforcement (critical)

The single most important rule: **the user's allowed `company_id` list is injected by the application, never by the LLM**. Two layers:

1. **Prompt-level**: Tell the LLM the filter must be present.
2. **Validator-level (the one that actually matters)**: After the LLM returns SQL, parse it with sqlglot. If the WHERE clause doesn't restrict `company_id` to a subset of the user's allowed list, **rewrite it** to add the filter, or reject. Never trust LLM output for authorization.

Optional belt-and-braces: run queries through a DuckDB view that already filters by a session-level `current_company_ids` setting.

---

## 6. Project Structure

```
shop-analytics-llm/
├── app/
│   ├── __init__.py                 # Flask factory
│   ├── config.py                   # Env-driven config
│   ├── extensions.py               # db, login_manager, etc.
│   │
│   ├── auth/
│   │   ├── routes.py               # /login, /logout
│   │   ├── forms.py
│   │   └── decorators.py           # @company_scoped, @admin_required
│   │
│   ├── admin/
│   │   ├── routes.py               # /admin/users, /admin/assignments
│   │   └── templates/
│   │
│   ├── dashboard/
│   │   ├── routes.py               # /chat, /history
│   │   └── templates/
│   │
│   ├── llm/
│   │   ├── client.py               # Ollama/vLLM HTTP client
│   │   ├── prompts/
│   │   │   ├── text_to_sql.j2
│   │   │   ├── chart_picker.j2
│   │   │   └── summarizer.j2
│   │   ├── rag.py                  # Chroma retrieval over schema docs
│   │   ├── sql_guard.py            # sqlglot validation + filter injection
│   │   └── orchestrator.py         # The 9-step flow above
│   │
│   ├── data/
│   │   ├── delta_client.py         # DuckDB + delta-rs wrapper
│   │   ├── schema_registry.py      # Programmatic schema → embeddings
│   │   └── kpi_definitions.py      # OSA, SOS formulas as Python + docs
│   │
│   ├── viz/
│   │   └── plotly_builder.py       # df + chart_spec → Plotly JSON
│   │
│   ├── models/
│   │   ├── user.py
│   │   ├── company.py
│   │   ├── access.py
│   │   └── history.py
│   │
│   ├── templates/                  # Jinja2 base, layout, errors
│   └── static/                     # CSS, Plotly.js, HTMX
│
├── data/
│   ├── sample_csv/                 # seed CSVs for dev
│   └── delta/                      # local Delta tables (dev)
│
├── scripts/
│   ├── seed_metadata_db.py         # Creates admin user, demo companies
│   ├── csv_to_delta.py             # Loads sample_csv/ → Delta
│   └── build_schema_index.py       # Builds Chroma index from schema docs
│
├── migrations/                     # Alembic
├── tests/
│   ├── test_sql_guard.py           # Critical: tenant isolation tests
│   ├── test_orchestrator.py
│   └── test_routes.py
│
├── docker/
│   ├── Dockerfile
│   └── docker-compose.yml          # flask + postgres + ollama + minio
│
├── .env.example
├── requirements.txt
└── README.md
```

---

## 7. Key Modules — What They Do

### 7.1 `llm/sql_guard.py` (most important file in the codebase)

```python
import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"shop_audits", "companies", "shops", "categories"}

def validate_and_rewrite(sql: str, allowed_company_ids: list[str]) -> str:
    tree = sqlglot.parse_one(sql, read="duckdb")

    # 1. SELECT only
    if not isinstance(tree, exp.Select):
        raise ValueError("Only SELECT statements allowed")

    # 2. Allowlist tables
    for table in tree.find_all(exp.Table):
        if table.name not in ALLOWED_TABLES:
            raise ValueError(f"Table not allowed: {table.name}")

    # 3. Force company_id filter (rewrite, don't trust)
    company_filter = exp.In(
        this=exp.column("company_id"),
        expressions=[exp.Literal.string(c) for c in allowed_company_ids],
    )
    where = tree.args.get("where")
    if where:
        tree.set("where", exp.Where(this=exp.and_(where.this, company_filter)))
    else:
        tree.set("where", exp.Where(this=company_filter))

    # 4. Default LIMIT
    if not tree.args.get("limit"):
        tree.set("limit", exp.Limit(expression=exp.Literal.number(10000)))

    return tree.sql(dialect="duckdb")
```

### 7.2 `data/delta_client.py`

```python
import duckdb
from deltalake import DeltaTable

class DeltaClient:
    def __init__(self, delta_root: str):
        self.con = duckdb.connect(database=":memory:")
        # register each delta table as a duckdb view
        for name in ["shop_audits", "companies", "shops", "categories"]:
            dt = DeltaTable(f"{delta_root}/{name}")
            self.con.register(name, dt.to_pyarrow_dataset())

    def query(self, sql: str):
        return self.con.execute(sql).fetch_df()
```

### 7.3 `llm/orchestrator.py` — public entry point

```python
def answer_question(question: str, user) -> dict:
    allowed = user.allowed_company_ids()           # from PostgreSQL
    schema_ctx = rag.retrieve(question, k=6)
    sql = llm.text_to_sql(question, schema_ctx, allowed)
    safe_sql = sql_guard.validate_and_rewrite(sql, allowed)
    df = delta.query(safe_sql)
    chart = viz.build(df, question)
    summary = llm.summarize(question, df)
    history.save(user, question, safe_sql, summary, chart)
    return {"answer": summary, "chart": chart, "sql": safe_sql, "rows": df.to_dict("records")}
```

---

## 8. LLM Choice & Hosting

| Model | Size | Strength | Notes |
|---|---|---|---|
| **Qwen2.5-Coder-7B-Instruct** | 7B | Excellent text-to-SQL, small | Recommended starting point |
| **Qwen2.5-14B-Instruct** | 14B | Better reasoning + summarization | Use for the summarizer step |
| **DeepSeek-Coder-V2-Lite** | 16B-MoE | Strong coder, MoE = fast | Good alternative |
| **DeepSeek-V2-Chat** | larger | General chat | Heavier infra |

**Hosting**

- Dev / single-user: **Ollama** (`ollama pull qwen2.5-coder:7b`). HTTP API at `http://localhost:11434`.
- Production / concurrent users: **vLLM** with tensor-parallel on a GPU box (1× A10/A100 fine for 7B–14B).

Use a **two-model setup** for quality: a coder model for SQL, a chat model for summarization. Or one model with different prompts — start simple.

---

## 9. RAG: What to Index

You don't index the data — you index the *meaning* of the data so the LLM writes correct SQL.

Index these in Chroma:
1. **Table cards** — one document per table: name, description, partitions, row volume.
2. **Column cards** — one per column: name, type, description, example values, business meaning.
3. **KPI definitions** — *"OSA = count(audits where product_present=true) / count(audits)"* with the SQL fragment.
4. **Few-shot examples** — Q→SQL pairs covering common patterns (filters by region, time-series, top-N, comparisons).
5. **Glossary** — synonyms (e.g., "availability" → OSA, "shelf share" → SOS).

Top-k retrieval (k=4–8) on user question, dropped into the prompt.

---

## 10. UI Flow

- **`/login`** — email + password.
- **`/dashboard`** — chat-style UI. Left: company selector (only assigned). Center: question input + answer + Plotly chart. Right: query history.
- **`/admin/users`** — CRUD users, set role.
- **`/admin/assignments`** — checkbox matrix: users × companies.
- **`/admin/audit`** — query log with the generated SQL (read-only).

HTMX keeps it server-rendered without an SPA; charts come back as Plotly JSON and are mounted client-side.

---

## 11. Security Checklist

1. Passwords hashed with Argon2 (passlib).
2. CSRF on all forms (Flask-WTF).
3. Per-request `g.allowed_company_ids` derived from session, **never from form input**.
4. `sql_guard` rewrites every LLM SQL to enforce the company filter.
5. DuckDB connection uses a read-only role; no DML/DDL ever reaches Delta.
6. Rate limit chat endpoint per user.
7. Log every NL question + generated SQL + executor result row count to `query_history`.
8. Deny-list for SQL keywords (`DROP`, `DELETE`, `INSERT`, `UPDATE`, `ATTACH`, `COPY`).
9. Prompt-injection defense: strip backticks/SQL fences from user input that gets fed back into prompts.

---

## 12. Phased Build Plan

**Phase 1 — Foundation (week 1–2)**
- Flask scaffold, Postgres metadata, login, admin pages.
- Seed users + companies + assignments.
- CSV → Delta loader; DuckDB query layer.

**Phase 2 — LLM in the loop (week 3–4)**
- Ollama running Qwen2.5-Coder-7B.
- Text-to-SQL prompt + schema RAG via Chroma.
- `sql_guard` with full unit tests on tenant isolation.
- Plotly chart builder (rule-based first).

**Phase 3 — Polish (week 5)**
- LLM-driven chart-type selection.
- LLM summarization step.
- Query history UI + admin audit log.
- Dockerize.

**Phase 4 — Hardening (week 6+)**
- Caching of frequent queries.
- vLLM migration if multi-user load grows.
- Eval harness: golden Q→SQL pairs measured on each model change.

---

## 13. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| LLM hallucinates a column → SQL fails | Catch executor error, retry with the error message in the prompt (self-correction loop) |
| LLM bypasses tenant filter | `sql_guard` rewrites server-side; tested with red-team prompts |
| Wrong KPI math | KPI formulas live in the RAG index *and* as parameterized SQL templates the LLM can call by name |
| Large queries hang UI | Async job + spinner; default LIMIT 10k; query timeout |
| Schema drift breaks prompts | `build_schema_index.py` runs on Delta schema change (CI step) |

---

## 14. Sample Eval Set (build day 1)

Maintain ~30 golden Q→expected-SQL or Q→expected-result pairs:

- *"OSA last month for company ACME"*
- *"Top 5 cities by SOS in Q1 for category Beverages"*
- *"Audit count by manager_level_2 in West region"*
- *"Compare OSA between user A and user B for shop X"*

Run on every prompt/model change — this is what keeps quality from regressing silently.

---

## 15. Sample Data

A starter CSV with 200 rows across 3 companies, 4 categories, 5 states is provided alongside this plan (`sample_shop_audits.csv`). Load it with `scripts/csv_to_delta.py` to bootstrap the Delta table.
