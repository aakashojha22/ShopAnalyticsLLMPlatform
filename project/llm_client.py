"""
Minimal Ollama HTTP client.

Default endpoint: http://localhost:11434
Models we use:
  - qwen2.5-coder:7b   for text-to-SQL
  - llama3:latest       for natural-language summarization (you have it already)

If a different endpoint is needed, set env vars OLLAMA_URL / OLLAMA_SQL_MODEL / OLLAMA_CHAT_MODEL.
"""
import os
import json
import requests

OLLAMA_URL  = os.getenv("OLLAMA_URL", "http://localhost:11434")
SQL_MODEL   = os.getenv("OLLAMA_SQL_MODEL",  "qwen2.5-coder:7b")
CHAT_MODEL  = os.getenv("OLLAMA_CHAT_MODEL", "llama3:latest")


class LLMNotAvailableError(RuntimeError):
    pass


def _post(model: str, prompt: str, system: str = "", temperature: float = 0.0,
          timeout: int = 90) -> str:
    """Call Ollama's /api/generate and return the text response."""
    body = {
        "model": model,
        "prompt": prompt,
        "system": system,
        "stream": False,
        "options": {"temperature": temperature, "num_predict": 800},
    }
    try:
        r = requests.post(f"{OLLAMA_URL}/api/generate", json=body, timeout=timeout)
    except requests.RequestException as e:
        raise LLMNotAvailableError(f"Cannot reach Ollama at {OLLAMA_URL}: {e}")
    if r.status_code != 200:
        raise LLMNotAvailableError(f"Ollama returned {r.status_code}: {r.text[:300]}")
    data = r.json()
    return (data.get("response") or "").strip()


# ---------- prompts ----------

SQL_SYSTEM = """You are a careful SQL analyst. You write a single DuckDB SELECT statement against a single table called shop_audits.

DATABASE SCHEMA (table: shop_audits)
  audit_id        STRING        unique audit row id
  company_id      STRING        e.g. 'C001', 'C002', 'C003'
  company_name    STRING
  shop_id         STRING
  shop_name       STRING
  category_id     STRING
  category_name   STRING        Beverages | Snacks | Personal Care | Home Care
  user_id         STRING        auditor id
  audit_date      DATE
  manager_level_1..manager_level_4  STRING   manager hierarchy
  region          STRING        one of: North, South, East, West
  area            STRING        sub-region label, e.g. 'Mumbai-W', 'Pune-Hub', 'NCR-A'
  city            STRING        city name, e.g. 'Mumbai', 'Pune', 'Bengaluru', 'Delhi'
  state           STRING        state name, e.g. 'Maharashtra', 'Karnataka', 'Delhi'
  shop_meta       STRING        small JSON blob, usually ignored
  osa             FLOAT         On-Shelf Availability % (higher = better)
  sos             FLOAT         Share of Shelf %        (higher = better)

LOCATION COLUMN MAPPING (IMPORTANT)
  - If the user says a city name like "Mumbai", "Bengaluru", "Chennai" -> filter by `city`
  - If the user says a state name like "Maharashtra", "Karnataka"      -> filter by `state`
  - If the user says a region like "North", "West"                     -> filter by `region`
  - The `area` column is sub-region, only use it if the user explicitly mentions an area code.

KPI RULES
  - "OSA" means AVG(osa).
  - "SOS" means AVG(sos).
  - Always round numeric averages to 2 decimals.

DATE FILTERS (DuckDB syntax)
  - "last month":       audit_date >= DATE_TRUNC('month', CURRENT_DATE - INTERVAL 1 MONTH)
                    AND audit_date <  DATE_TRUNC('month', CURRENT_DATE)
  - "last N months":    audit_date >= CURRENT_DATE - INTERVAL N MONTH
  - "last N days":      audit_date >= CURRENT_DATE - INTERVAL N DAY
  - "this year":        audit_date >= DATE_TRUNC('year', CURRENT_DATE)
  - For specific months/quarters, use audit_date BETWEEN ... AND ...

TREND / TIME-SERIES QUERIES
  When the user says "trend", "over time", "by month", "by week", or asks how a metric
  changed: GROUP BY a truncated date and ORDER BY it. Examples:
     SELECT DATE_TRUNC('month', audit_date) AS month, ROUND(AVG(osa), 2) AS avg_osa
     SELECT DATE_TRUNC('week',  audit_date) AS week,  ROUND(AVG(sos), 2) AS avg_sos
  Use 'month' for ranges of 3+ months, 'week' for 1-3 months, 'day' for under a month.

EXAMPLES
  Q: "What is the average OSA in Mumbai?"
  A: SELECT ROUND(AVG(osa), 2) AS avg_osa FROM shop_audits WHERE city = 'Mumbai'

  Q: "OSA trend in Mumbai over the last 3 months"
  A: SELECT DATE_TRUNC('month', audit_date) AS month, ROUND(AVG(osa), 2) AS avg_osa
     FROM shop_audits
     WHERE city = 'Mumbai' AND audit_date >= CURRENT_DATE - INTERVAL 3 MONTH
     GROUP BY month
     ORDER BY month

  Q: "Top 5 cities by SOS this year"
  A: SELECT city, ROUND(AVG(sos), 2) AS avg_sos
     FROM shop_audits
     WHERE audit_date >= DATE_TRUNC('year', CURRENT_DATE)
     GROUP BY city
     ORDER BY avg_sos DESC
     LIMIT 5

OUTPUT RULES (HARD)
  1. Output ONLY the SQL. No prose. No markdown. No explanation.
  2. The query MUST be a single SELECT. No DDL, no DML, no semicolons after the statement.
  3. Always include a LIMIT (default 1000) unless the question is a single aggregate.
  4. Do NOT add a company_id filter — the application will inject it. Just answer the question.
"""

SUMMARY_SYSTEM = """You are a retail analyst. Given a question and a small result table (CSV-like),
write a 1-2 sentence answer in plain English. Quote specific numbers from the data.

KPI GLOSSARY — use these exact definitions, never invent your own:
  - OSA = On-Shelf Availability (the % of audits where products were present on the shelf).
  - SOS = Share of Shelf (the % of shelf space occupied by the company's products).

Rules:
  - When you spell out an acronym, use ONLY the definitions above.
  - Do NOT add caveats, assumptions, or extra commentary.
  - Do NOT mention "the data shows" or "based on the result". Just state the numbers."""


def generate_sql(question: str) -> str:
    prompt = f"User question: {question}\n\nSQL:"
    return _post(SQL_MODEL, prompt, system=SQL_SYSTEM, temperature=0.0)


def summarize_stream(question: str, df_preview: str):
    """Yield summary tokens as they're produced by Ollama."""
    prompt = (f"QUESTION: {question}\n\nRESULT (first rows):\n{df_preview}\n\nANSWER:")
    body = {
        "model": CHAT_MODEL, "prompt": prompt, "system": SUMMARY_SYSTEM,
        "stream": True, "options": {"temperature": 0.2, "num_predict": 400},
    }
    try:
        r = requests.post(f"{OLLAMA_URL}/api/generate", json=body, stream=True, timeout=90)
        r.raise_for_status()
        for line in r.iter_lines(decode_unicode=True):
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            tok = obj.get("response", "")
            if tok:
                yield tok
            if obj.get("done"):
                return
    except requests.RequestException:
        # Fall back to non-streaming, single token using SQL model
        try:
            yield summarize(question, df_preview)
        except Exception:
            yield "(Summary unavailable.)"


def summarize(question: str, df_preview: str) -> str:
    """
    Try CHAT_MODEL first; if that's not pulled in Ollama, fall back to SQL_MODEL.
    qwen2.5-coder produces serviceable summaries when llama isn't available.
    """
    prompt = (
        f"QUESTION: {question}\n\n"
        f"RESULT (first rows):\n{df_preview}\n\n"
        f"ANSWER:"
    )
    last_err = None
    for model in (CHAT_MODEL, SQL_MODEL):
        try:
            return _post(model, prompt, system=SUMMARY_SYSTEM, temperature=0.2)
        except LLMNotAvailableError as e:
            last_err = e
            continue
    raise last_err


def health() -> dict:
    """Quick check used at app startup. Returns {ok, models, error}."""
    try:
        r = requests.get(f"{OLLAMA_URL}/api/tags", timeout=5)
        r.raise_for_status()
        models = [m["name"] for m in r.json().get("models", [])]
        return {"ok": True, "models": models, "error": None}
    except Exception as e:
        return {"ok": False, "models": [], "error": str(e)}
