# Improvements Roadmap — Shop Analytics LLM Platform

A prioritized list of improvements to make the system more useful. Grouped by category, tagged by tier (T1 = next 1-2 weeks, T2 = 1-3 months, T3 = long-term).

---

## A. User Experience (UX)

| # | Improvement | Tier | Effort |
|---|---|---|---|
| A1 | **Chat history sidebar** — left-side panel listing past questions, click to re-run | T1 | S |
| A2 | **Dark / light mode toggle** — Bootstrap theme switch with localStorage persistence | T1 | S |
| A3 | **Spinner inside Ask button** + better loading skeleton while LLM is thinking | T1 | XS |
| A4 | **Export result** as CSV / Excel / PNG chart | T1 | S |
| A5 | **Suggested questions** library — clickable starter prompts on the dashboard | T1 | S |
| A6 | **Question autocomplete** from your own history (typeahead) | T2 | M |
| A7 | **Save / star favorite queries** for quick recall | T2 | S |
| A8 | **Multi-turn conversation** — follow-up questions remember prior context | T2 | M |
| A9 | **Drill-down on charts** — click a bar / point to filter the next query | T2 | M |
| A10 | **Mobile-responsive layout** — make dashboard usable on phones | T2 | M |
| A11 | **Side-by-side compare** — two charts in one view (e.g., this month vs last month) | T2 | M |
| A12 | **Custom dashboard builder** — pin charts you want to see every morning | T3 | L |

## B. Data & Analytics

| # | Improvement | Tier | Effort |
|---|---|---|---|
| B1 | **Multiple chart types** — let user switch bar / line / table after a query runs | T1 | S |
| B2 | **Data freshness indicator** — "Data as of …" timestamp in the header | T1 | XS |
| B3 | **Custom KPI definitions** — admin-defined formulas (OSA = ..., adherence = ...) | T2 | M |
| B4 | **Pre-aggregated rollups** — nightly daily/weekly/monthly summaries for instant queries | T2 | M |
| B5 | **Anomaly detection** — flag shops/cities where OSA dropped > X% week-over-week | T2 | M |
| B6 | **Forecasting** — simple time-series forecasting on KPIs (Prophet / ARIMA) | T3 | L |
| B7 | **Cross-filter** — selecting a region in chart A filters chart B automatically | T3 | L |
| B8 | **Geo / map visualization** — plot KPIs on India map by city/state | T3 | M |

## C. LLM Quality

| # | Improvement | Tier | Effort |
|---|---|---|---|
| C1 | **Self-correcting SQL retry** — on DuckDB error, send error back to LLM and retry once | T1 | S |
| C2 | **LLM result caching** — cache identical questions for N minutes | T1 | S |
| C3 | **Few-shot example bank** that grows from successful queries (good answers become examples) | T2 | M |
| C4 | **Proper RAG over schema docs** — index column descriptions, KPI definitions, business glossary | T2 | M |
| C5 | **Streaming responses** — show partial answer as the LLM generates | T2 | M |
| C6 | **Confidence score** — flag low-confidence answers ("LLM unsure, please verify") | T2 | M |
| C7 | **Multi-model voting** — run two models, only return if they agree (for critical queries) | T3 | L |
| C8 | **Eval harness** — golden Q→SQL test suite that runs on every prompt change | T2 | M |
| C9 | **Hybrid rule-based + LLM** — known questions (top 20) bypass LLM for instant answers | T2 | M |
| C10 | **Prompt versioning** — track which prompt version produced which historical answers | T3 | M |

## D. Admin & Multi-tenancy

| # | Improvement | Tier | Effort |
|---|---|---|---|
| D1 | **Admin panel UI** — CRUD users, assign companies, view audit log (Phase 5) | T1 | M |
| D2 | **Per-user query quotas** — N questions per day to prevent LLM cost runaway | T2 | S |
| D3 | **Per-company KPI customization** — each company sees its own metric set | T2 | M |
| D4 | **API keys** for programmatic access to /ask | T2 | M |
| D5 | **Read-only viewer role** — third role between admin and business_user | T2 | XS |
| D6 | **Bulk user import** — admin uploads CSV of users + access mapping | T2 | S |
| D7 | **SSO / OAuth** (Google, Microsoft) for enterprise login | T3 | L |
| D8 | **2FA / MFA** for admin accounts | T3 | M |

## E. Reliability & Operations

| # | Improvement | Tier | Effort |
|---|---|---|---|
| E1 | **Error tracking & logging** — exceptions to errors table + rolling JSON log file | T1 | S |
| E2 | **Health endpoint** — /health returns DB / Ollama / Parquet status | T1 | XS |
| E3 | **Metrics dashboard** — request count, latency, LLM tokens, error rate | T2 | M |
| E4 | **Backup strategy** for SQLite (nightly snapshot, S3 upload) | T2 | S |
| E5 | **Migration scripts** (Alembic) so schema changes don't break the prod DB | T2 | S |
| E6 | **Structured logging** (JSON logs) for production-friendly observability | T2 | S |
| E7 | **CI / CD pipeline** — GitHub Actions: lint, tests, build Docker image | T2 | M |
| E8 | **Distributed tracing** (OpenTelemetry) — see full request span across LLM + DB | T3 | M |
| E9 | **Move SQLite → Postgres** when concurrency or data size grows past SQLite's sweet spot | T2 | M |
| E10 | **Move Parquet → Delta** for ACID + time-travel + schema evolution | T2 | M |

## F. Performance

| # | Improvement | Tier | Effort |
|---|---|---|---|
| F1 | **Query result caching** — DuckDB results cached by SQL hash for N minutes | T1 | S |
| F2 | **Connection pool for DuckDB** — fix thread-safety + reuse hot connections | T1 | S |
| F3 | **Pre-aggregated rollup tables** — daily/weekly summaries pre-computed | T2 | M |
| F4 | **Async LLM calls** — Celery/RQ for queries expected to take > 10s | T2 | M |
| F5 | **Pagination** for large result tables | T2 | S |
| F6 | **Lazy chart rendering** — only load Plotly when a result is shown | T2 | XS |

## G. Security

| # | Improvement | Tier | Effort |
|---|---|---|---|
| G1 | **Hardened session cookies** — HttpOnly, SameSite, Secure flags | T1 | XS |
| G2 | **Secret key from env** — no hardcoded dev secret in `app.py` | T1 | XS |
| G3 | **CSRF tokens** on login form + /ask endpoint | T1 | S |
| G4 | **Rate limiting** on /ask via Flask-Limiter | T1 | S |
| G5 | **Account lockout** after N failed login attempts | T2 | S |
| G6 | **Password reset flow** (email magic link) | T2 | M |
| G7 | **Audit log of auth events** — login successes, failures, logouts, role changes | T2 | S |
| G8 | **PII detection / masking** — flag and mask sensitive columns automatically | T3 | M |
| G9 | **Data classification labels** — mark some columns as "confidential" and require extra approval | T3 | L |

## H. Integration

| # | Improvement | Tier | Effort |
|---|---|---|---|
| H1 | **Email scheduled reports** — daily / weekly digest of key KPIs | T2 | M |
| H2 | **Slack / Teams integration** — ask Claude in a DM, get answer back | T2 | M |
| H3 | **Webhook alerts** — fire on threshold breach (e.g., OSA < 70% in any city) | T2 | S |
| H4 | **Embed charts via iframe** — share a single chart with someone outside the app | T2 | S |
| H5 | **REST API** — `/api/v1/query` for programmatic access (with API keys) | T2 | M |
| H6 | **Excel / Google Sheets export** of any result | T2 | S |
| H7 | **BI tool connector** (Tableau, Power BI) — expose Parquet/Delta for live querying | T3 | M |

## I. Developer Experience

| # | Improvement | Tier | Effort |
|---|---|---|---|
| I1 | **Trim requirements.txt** to actually-used deps (currently bloated) | T1 | XS |
| I2 | **`load_dotenv()` in app.py** so `.env` is honored | T1 | XS |
| I3 | **pytest test suite** — pull sql_guard red-team into a permanent test | T1 | S |
| I4 | **Type hints + mypy** — catch type bugs at lint time | T2 | M |
| I5 | **Pre-commit hooks** — black, isort, flake8 on every commit | T2 | XS |
| I6 | **OpenAPI spec** for the REST API (when H5 ships) | T2 | S |
| I7 | **Docker / docker-compose** — one-command local stack (Flask + Ollama + Postgres) | T2 | M |
| I8 | **Seed data variations** — small / medium / large datasets for different test scenarios | T2 | S |

---

## Top 10 "biggest bang per buck" picks

If we had to pick a focused next sprint, these are the highest-value, lowest-risk items:

1. **A1** — Chat history sidebar
2. **A2** — Dark / light mode toggle
3. **E1** — Error tracking + logging
4. **G1+G2+G3+G4** — Session hardening + CSRF + rate limit (security baseline)
5. **C1** — Self-correcting SQL retry (huge LLM quality boost for ~1 day of work)
6. **D1** — Admin panel (closes the multi-tenancy story)
7. **A4** — Export to CSV/Excel
8. **C2 / F1** — LLM and query caching (faster, cheaper)
9. **A5** — Suggested questions library (helps users discover what to ask)
10. **I1+I2+I3** — Clean requirements, dotenv, basic tests (foundation polish)

---

## Strategic decisions to revisit later

These aren't features so much as architectural choices that will need re-evaluation as the product grows:

- **SQLite vs Postgres** — single-writer SQLite is fine until concurrent writes (admin actions while users query) become contended. Watch for `database is locked` errors as the access patterns evolve.
- **Parquet vs Delta** — already planned. Move when you need ACID writes, schema evolution, or time-travel.
- **Single-LLM vs ensemble** — qwen2.5-coder is solid; before investing in multi-model voting, build the eval harness (C8) to measure whether single-model quality is actually a problem.
- **Local Ollama vs hosted inference** — for one user on a Mac it's perfect. For 10+ concurrent users, vLLM on a GPU box becomes worth the operational complexity.
- **Flask vs FastAPI** — Flask is fine; only revisit if you go async-heavy (streaming LLM responses, long-poll, websockets).
