"""Authenticated, consistent workspace data export."""
import json
from datetime import datetime, timezone
from flask import Response, render_template_string

TABLES=(
    "contacts","contact_fields","contact_tags","campaigns","templates","suppressions",
    "audiences","audience_members","segments","designs","email_blocks","email_block_themes",
    "subject_experiments","live_attempts","campaign_queues","campaign_jobs",
    "provider_events","simulation_runs","simulation_jobs","automation_journeys",
    "automation_steps","automation_enrollments","automation_simulations",
    "signup_pages","engagement_events","conversion_events","social_posts"
)

def snapshot(db):
    with db() as c:
        c.execute("BEGIN")
        return {"format":"mailnado-workspace","version":1,"exported_at":datetime.now(timezone.utc).isoformat(),"data":{table:[dict(row) for row in c.execute("SELECT * FROM "+table)] for table in TABLES}}

def register_portability(app,db):
    @app.get("/export")
    def export_page():
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><title>Workspace export</title><h1>Workspace data portability</h1><a href="/">Dashboard</a><p>Export subscribers, consent, campaigns, templates, audiences and delivery records as JSON. Contains personal information. Store securely. Credentials and unsubscribe tokens are excluded. This is a data export, not a restorable database backup.</p><a href="/export/workspace.json">Download workspace data</a></html>""")
    @app.get("/export/workspace.json")
    def export_workspace():
        return Response(json.dumps(snapshot(db),ensure_ascii=False),mimetype="application/json",headers={"Content-Disposition":"attachment; filename=mailnado-workspace.json","Cache-Control":"no-store"})
