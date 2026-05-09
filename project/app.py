"""Flask app — Phase 3 + sprint upgrades."""
import io
import os
import time
import traceback
from collections import deque
from functools import wraps

from dotenv import load_dotenv
from flask import (Flask, render_template, request, redirect, session,
                   url_for, jsonify, abort, Response, flash)
from werkzeug.security import check_password_hash

import db
import orchestrator

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-only-change-me")
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=8 * 3600,
)


def current_user():
    email = session.get("email")
    return db.get_user(email) if email else None


def login_required(fn):
    @wraps(fn)
    def w(*a, **kw):
        if not current_user():
            return redirect(url_for("login"))
        return fn(*a, **kw)
    return w


def admin_required(fn):
    @wraps(fn)
    def w(*a, **kw):
        u = current_user()
        if not u or u.get("role") != "admin":
            abort(403)
        return fn(*a, **kw)
    return w


# ---------- in-memory rate limit (per email, sliding window) ----------
_RL = {}
def rate_limit(max_req=30, window_s=60):
    def deco(fn):
        @wraps(fn)
        def w(*a, **kw):
            u = current_user()
            key = u["email"] if u else request.remote_addr
            now = time.time()
            q = _RL.setdefault(key, deque())
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= max_req:
                return jsonify({"error": "rate_limited",
                                "answer": "Too many requests, please slow down.",
                                "chart": {"data": [], "layout": {}}, "sql": "", "rows": 0}), 429
            q.append(now)
            return fn(*a, **kw)
        return w
    return deco


# ---------- routes ----------

@app.route("/")
def index():
    return redirect(url_for("dashboard") if current_user() else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        pw = request.form.get("password") or ""
        u = db.get_user(email)
        if u and check_password_hash(u["password_hash"], pw):
            session["email"] = email
            session.permanent = True
            return redirect(url_for("dashboard"))
        return render_template("login.html", error="Invalid email or password"), 401
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user()
    return render_template(
        "dashboard.html",
        user=u,
        companies=db.get_user_companies(u["email"]),
        history=db.get_history(u["email"], 30),
    )


@app.route("/ask", methods=["POST"])
@login_required
@rate_limit(max_req=30, window_s=60)
def ask():
    u = current_user()
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    company = (data.get("company") or "").strip()
    if not question:
        return jsonify({"error": "empty_question", "answer": "Question is empty.",
                        "chart": {"data": [], "layout": {}}, "sql": "", "rows": 0}), 400
    if not db.user_has_company(u["email"], company):
        return jsonify({"error": "forbidden", "answer": "You don't have access to that company.",
                        "chart": {"data": [], "layout": {}}, "sql": "", "rows": 0}), 403
    recent = data.get("recent_context") or []  # [{q, a}, ...] last few Q/A pairs
    try:
        result = orchestrator.answer(question, [company], email=u["email"], recent_context=recent)
    except Exception as e:
        db.log_error(u["email"], "ask_crash", str(e), traceback.format_exc())
        return jsonify({"error": "server_error", "answer": f"Server error: {e}",
                        "chart": {"data": [], "layout": {}}, "sql": "", "rows": 0}), 500
    db.log_query(u["email"], company, question, result.get("answer", ""))
    return jsonify(result)


@app.route("/ask/stream", methods=["POST"])
@login_required
@rate_limit(max_req=30, window_s=60)
def ask_stream():
    import json as _json
    u = current_user()
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    company = (data.get("company") or "").strip()
    if not question or not db.user_has_company(u["email"], company):
        return Response("event: error\ndata: {}\n\n", mimetype="text/event-stream", status=400)
    recent = data.get("recent_context") or []

    def gen():
        try:
            full_answer_parts = []
            for kind, payload in orchestrator.answer_stream(question, [company], email=u["email"], recent_context=recent):
                if kind == "token":
                    full_answer_parts.append(payload)
                yield f"event: {kind}\ndata: {_json.dumps(payload)}\n\n"
            db.log_query(u["email"], company, question, "".join(full_answer_parts))
        except Exception as e:
            db.log_error(u["email"], "ask_stream", str(e), traceback.format_exc())
            yield f"event: error\ndata: {_json.dumps({'message': str(e)})}\n\n"

    return Response(gen(), mimetype="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no",
    })


@app.route("/history")
@login_required
def history():
    return jsonify(db.get_history(current_user()["email"], 30))


@app.route("/history/<int:item_id>")
@login_required
def history_item(item_id):
    item = db.get_history_item(current_user()["email"], item_id)
    if not item:
        return jsonify({"error": "not_found"}), 404
    return jsonify(item)


@app.route("/export.csv")
@login_required
def export_csv():
    df = orchestrator.get_last_df(current_user()["email"])
    if df is None:
        return Response("no result to export — run a query first", mimetype="text/plain", status=400)
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=result.csv"},
    )


# ---------- admin ----------

@app.route("/admin", methods=["GET"])
@admin_required
def admin():
    users = db.list_users()
    companies = db.list_companies()
    # Build access map: email -> set of company_ids
    access = {}
    for u in users:
        access[u["email"]] = {c["company_id"] for c in db.get_user_companies(u["email"])}
    return render_template("admin.html", users=users, companies=companies, access=access)


@app.route("/admin/user/add", methods=["POST"])
@admin_required
def admin_add_user():
    f = request.form
    try:
        db.add_user(f["email"], f["password"], f["full_name"], f.get("role") or "business_user")
        flash(f"Added {f['email']}", "success")
    except Exception as e:
        flash(f"Add failed: {e}", "danger")
    return redirect(url_for("admin"))


@app.route("/admin/user/delete", methods=["POST"])
@admin_required
def admin_delete_user():
    email = request.form.get("email")
    if email and email != current_user()["email"]:
        db.delete_user(email)
        flash(f"Deleted {email}", "success")
    return redirect(url_for("admin"))


@app.route("/admin/access", methods=["POST"])
@admin_required
def admin_set_access():
    email = request.form["email"]
    cids = request.form.getlist("company_ids")
    db.set_user_companies(email, cids)
    flash(f"Updated access for {email}", "success")
    return redirect(url_for("admin"))


@app.errorhandler(500)
def err_500(e):
    u = current_user()
    db.log_error(u["email"] if u else None, "http_500", str(e), traceback.format_exc())
    return jsonify({"error": "server_error", "answer": "Something went wrong."}), 500


if __name__ == "__main__":
    app.run(debug=True)
