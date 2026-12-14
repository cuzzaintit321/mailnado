"""Minimal local action audit trail, excluding secrets and request content.

Metadata-only: route template, method, HTTP status, auth channel and UTC timestamp.
Never logs request bodies, email addresses, tokens, passwords or headers.
"""
from flask import g, request, render_template_string

def initialize(db):
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS audit_events(
           id INTEGER PRIMARY KEY,
           occurred_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
           actor TEXT NOT NULL,
           method TEXT NOT NULL,
           route TEXT NOT NULL,
           status_code INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_audit_events_created ON audit_events(id);
        """)

def register_audit(app,db):
    initialize(db)
    @app.after_request
    def audit_response(response):
        # Only record authenticated state-changing actions, except health/static.
        # Do not include paths with user-supplied tokens or identifying route values.
        if request.method not in ("POST","PUT","PATCH","DELETE"):
            return response
        endpoint=request.endpoint
        if endpoint in ("login","unsubscribe","signup","landing_page","confirm_subscription","stripe_webhook"):
            return response
        if endpoint is None or not request.url_rule:
            return response
        from flask import session
        if not (session.get("auth") or getattr(g,"mailnado_api_key",None)):
            return response
        actor="api" if getattr(g,"mailnado_api_key",None) else "admin"
        try:
            with db() as c:
                c.execute("""INSERT INTO audit_events(actor,method,route,status_code)
                       VALUES(?,?,?,?)""",
                       (actor,request.method,request.url_rule.rule,response.status_code))
                c.execute("""DELETE FROM audit_events
                  WHERE id IN (SELECT id FROM audit_events ORDER BY id DESC LIMIT -1 OFFSET 10000)""")
        except Exception:
            # Auditing must not corrupt application success response.
            app.logger.exception("Failed to save local audit metadata")
        return response

    @app.get("/audit")
    def view_audit():
        with db() as c:
            rows=c.execute("""SELECT occurred_at,actor,method,route,status_code
               FROM audit_events ORDER BY id DESC LIMIT 200""").fetchall()
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8">
        <meta name="viewport" content="width=device-width"><title>Audit log · MailNado</title>
        <style>body{font:15px/1.6 system-ui;background:#0a1424;color:#edf6ff;max-width:1050px;margin:32px auto;padding:20px}
        section{background:#15243b;border:1px solid #2e425c;border-radius:16px;padding:22px}
        table{border-collapse:collapse;width:100%}td,th{padding:11px;text-align:left;border-bottom:1px solid #34465d}
        a{color:#9bcbff}</style>
        <a href="/">← Dashboard</a><h1>Workspace audit log</h1><p>Last 200 administrative and API write attempts.
        Only timestamp, actor type, HTTP method, route template and status are recorded.
        This is local operational metadata, not a tamper-proof security log.</p>
        <section><div style="overflow-x:auto"><table><thead><tr>
        <th>UTC timestamp</th><th>Actor</th><th>Method</th><th>Route</th><th>Status</th></tr></thead>
        <tbody>{% for e in rows %}<tr><td>{{e.occurred_at}}</td><td>{{e.actor}}</td>
        <td>{{e.method}}</td><td>{{e.route}}</td><td>{{e.status_code}}</td></tr>{% else %}
        <tr><td colspan="5">No audit events yet.</td></tr>{% endfor %}
        </tbody></table></div></section></html>""",rows=rows)
