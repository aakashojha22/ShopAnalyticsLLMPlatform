# Shop Analytics LLM Platform

A Flask + local LLM platform that lets business users ask natural-language questions about shop-level KPIs (OSA, SOS) stored in Delta tables, with multi-tenant access control.

See [`architecture_plan.md`](./architecture_plan.md) for the full design.

## Folder layout

```
Shop Analytics LLM Platform/
├── venv/                       # Python virtual environment (one level up)
└── project/
    ├── architecture_plan.md    # The design doc
    ├── README.md               # You are here
    ├── requirements.txt
    ├── .env.example
    ├── .gitignore
    ├── app/                    # Flask application code (to be filled in)
    ├── data/
    │   └── sample_csv/         # Seed CSVs for development
    ├── scripts/                # CLI helpers (csv→delta, seed db, build index)
    └── tests/
```

## Getting started

From the `Shop Analytics LLM Platform/` folder (one level above `project/`):

```bash
# 1. Activate the venv
source venv/bin/activate

# 2. Install deps
cd project
pip install -r requirements.txt

# 3. Copy env file
cp .env.example .env

# 4. (Later) start Postgres + Ollama, then run the app
flask run
```

## Status

This scaffold contains only the architecture plan and seed data. The Flask
application code, LLM orchestrator, and SQL guard module described in the plan
are still to be implemented (Phase 1 onward).
