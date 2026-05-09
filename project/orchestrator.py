"""
Orchestrator — wires the full question→answer pipeline.

  user question
       |
       v
  [LLM]  qwen2.5-coder writes DuckDB SQL
       |
       v
  [SQL guard]  rewrite WHERE company_id IN (allowed)
       |
       v
  [DuckDB]  run the query against the Parquet dataset
       |
       v
  [Chart builder]  pick a Plotly chart type from the result shape
       |
       v
  [LLM]  llama3 summarizes the result in plain English
       |
       v
  return {answer, chart, sql, rows}
"""
import math
import time
import traceback as tb
import pandas as pd

import db
import llm_client
import sql_guard
from query_engine import get_engine, DataNotReadyError

# In-memory caches (per Flask process)
_CACHE_TTL = 300  # 5 minutes
_RESULT_CACHE = {}            # key=(question, company) -> (timestamp, result_dict)
_LAST_DF = {}                 # email -> last DataFrame (for /export)


def _sanitize(obj):
    """Recursively replace NaN / +Inf / -Inf with None so the result is valid JSON."""
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj


# ---------- chart selection ----------

def _build_chart(df: pd.DataFrame, question: str) -> dict:
    """Rule-based chart picker. Returns Plotly figure dict (data + layout)."""
    if df.empty:
        return {
            "data": [],
            "layout": {"title": "No data", "annotations": [
                {"text": "Query returned 0 rows", "xref": "paper", "yref": "paper",
                 "x": 0.5, "y": 0.5, "showarrow": False, "font": {"size": 16}}
            ]}
        }

    cols = list(df.columns)
    num_cols = df.select_dtypes(include="number").columns.tolist()
    str_cols = [c for c in cols if c not in num_cols]
    date_cols = [c for c in cols if pd.api.types.is_datetime64_any_dtype(df[c]) or
                 (df[c].dtype == "object" and c.lower().endswith("date"))]

    title = question[:80]

    # Single numeric scalar -> KPI card (or "no data" if the value is NaN)
    if len(df) == 1 and len(num_cols) == 1 and len(str_cols) == 0:
        v = df[num_cols[0]].iloc[0]
        if pd.isna(v):
            return {
                "data": [],
                "layout": {"title": title, "annotations": [
                    {"text": "No data matched the filters",
                     "xref": "paper", "yref": "paper",
                     "x": 0.5, "y": 0.5, "showarrow": False, "font": {"size": 16}}
                ]}
            }
        return {
            "data": [{
                "type": "indicator", "mode": "number",
                "value": float(v),
                "title": {"text": num_cols[0]},
            }],
            "layout": {"title": title}
        }

    # Time series: a date column + at least one numeric
    if date_cols and num_cols:
        dc = date_cols[0]
        traces = [{
            "type": "scatter", "mode": "lines+markers",
            "x": df[dc].astype(str).tolist(),
            "y": df[nc].tolist(),
            "name": nc,
        } for nc in num_cols]
        return {"data": traces, "layout": {"title": title, "xaxis": {"title": dc}}}

    # Single categorical + single numeric -> bar
    if len(str_cols) >= 1 and len(num_cols) >= 1:
        cat = str_cols[0]
        traces = [{
            "type": "bar",
            "x": df[cat].astype(str).tolist(),
            "y": df[nc].tolist(),
            "name": nc,
        } for nc in num_cols[:3]]
        return {"data": traces, "layout": {"title": title, "xaxis": {"title": cat}, "barmode": "group"}}

    # Fallback -> table
    return {
        "data": [{
            "type": "table",
            "header": {"values": cols, "fill": {"color": "#eee"}, "align": "left"},
            "cells":  {"values": [df[c].astype(str).tolist() for c in cols], "align": "left"},
        }],
        "layout": {"title": title}
    }


# ---------- main entry point ----------

def get_last_df(email):
    return _LAST_DF.get(email)


def answer_stream(question, allowed_company_ids, email=None, recent_context=None):
    """Yields ('meta', dict) once with chart+sql+rows, then ('token', str) for each summary chunk, then ('done', None)."""
    base = answer(question, allowed_company_ids, email=email, recent_context=recent_context)
    yield ("meta", {
        "ok": base["ok"], "answer": base["answer"] if not base["ok"] or base["rows"] == 0 else "",
        "chart": base["chart"], "sql": base["sql"], "rows": base["rows"],
        "error": base["error"], "cached": base.get("cached", False),
    })
    if not base["ok"] or base["rows"] == 0 or base.get("cached"):
        yield ("done", None); return
    df = _LAST_DF.get(email)
    if df is None or df.empty:
        yield ("done", None); return
    preview = df.head(20).to_csv(index=False)
    for tok in llm_client.summarize_stream(question, preview):
        yield ("token", tok)
    yield ("done", None)


def _with_context(question, recent):
    if not recent:
        return question
    lines = ["Conversation so far:"]
    for turn in recent[-2:]:  # last 2 pairs
        q = (turn.get("q") or "").strip()
        a = (turn.get("a") or "").strip()
        if q: lines.append(f"  User: {q}")
        if a: lines.append(f"  Assistant: {a[:200]}")
    lines.append(f"\nNew question: {question}")
    return "\n".join(lines)


def answer(question: str, allowed_company_ids: list, email: str = None, recent_context=None) -> dict:
    """
    Returns dict with keys:
      ok       : bool
      answer   : str  (always set, even on errors)
      chart    : dict (Plotly figure dict, may be empty on errors)
      sql      : str  (the SQL we actually executed, or "")
      raw_sql  : str  (what the LLM produced before guard rewriting)
      rows     : int  (row count returned)
      error    : str | None
    """
    base = {"ok": False, "answer": "", "chart": {"data": [], "layout": {}},
            "sql": "", "raw_sql": "", "rows": 0, "error": None, "cached": False}

    # Cache lookup
    cache_key = (question.strip().lower(), tuple(sorted(allowed_company_ids)))
    cached = _RESULT_CACHE.get(cache_key)
    if cached and time.time() - cached[0] < _CACHE_TTL:
        out = dict(cached[1]); out["cached"] = True
        return out

    # 1) Get the data layer ready
    try:
        engine = get_engine()
    except DataNotReadyError as e:
        base["answer"] = f"Data not ready: {e}"
        base["error"]  = "data_not_ready"
        db.log_error(email, "data_not_ready", str(e))
        return base

    # 2) Ask the LLM for SQL (with optional multi-turn context)
    full_question = _with_context(question, recent_context)
    try:
        raw_sql = llm_client.generate_sql(full_question)
    except llm_client.LLMNotAvailableError as e:
        base["answer"] = (f"LLM not reachable. Make sure Ollama is running and "
                          f"`{llm_client.SQL_MODEL}` is pulled.\n\n{e}")
        base["error"]  = "llm_unreachable"
        return base
    base["raw_sql"] = raw_sql

    # 3) Guard / rewrite
    try:
        safe_sql = sql_guard.validate_and_rewrite(raw_sql, allowed_company_ids)
    except sql_guard.UnsafeSQLError as e:
        base["answer"] = f"Generated SQL was rejected by the safety guard: {e}"
        base["error"]  = "unsafe_sql"
        return base
    base["sql"] = safe_sql

    # 4) Execute (with one self-correcting retry)
    df = None
    try:
        df = engine.query(safe_sql)
    except Exception as e1:
        # Ask the LLM to fix it given the error
        try:
            retry_prompt = f"{question}\n\nThe previous SQL failed with: {e1}\nWrite a corrected SQL."
            raw_sql2 = llm_client.generate_sql(retry_prompt)
            safe_sql = sql_guard.validate_and_rewrite(raw_sql2, allowed_company_ids)
            df = engine.query(safe_sql)
            base["sql"] = safe_sql
            base["raw_sql"] = raw_sql2
        except Exception as e2:
            base["answer"] = f"Query failed (retry also failed): {e2}"
            base["error"]  = "query_failed"
            db.log_error(email, "query_failed", f"first: {e1} | retry: {e2}", tb.format_exc())
            return base
    base["rows"] = len(df)
    if email:
        _LAST_DF[email] = df

    # 5) Chart  (sanitize NaN/Inf so JSON serialization works)
    base["chart"] = _sanitize(_build_chart(df, question))

    # 6) Summary (best-effort; if the chat LLM fails we fall back to a stub)
    if df.empty:
        base["answer"] = "The query returned no rows for the selected filters."
    else:
        preview = df.head(20).to_csv(index=False)
        try:
            base["answer"] = llm_client.summarize(question, preview)
        except llm_client.LLMNotAvailableError:
            base["answer"] = f"Returned {len(df)} row(s). (Summary LLM unavailable.)"

    base["ok"] = True
    _RESULT_CACHE[cache_key] = (time.time(), dict(base))
    return base
