"""Authenticated, consistent workspace data export."""
import json
from datetime import datetime, timezone
from flask import Response, render_template_string

TABLE_QUERIES = {
    "contacts": "SELECT * FROM contacts",
    "contact_fields": "SELECT * FROM contact_fields",
    "contact_tags": "SELECT * FROM contact_tags",
    "campaigns": "SELECT * FROM campaigns",
    "templates": "SELECT * FROM templates",
    "suppressions": "SELECT * FROM suppressions",
    "audiences": "SELECT * FROM audiences",
    "audience_members": "SELECT * FROM audience_members",
    "segments": "SELECT * FROM segments",
    "designs": "SELECT * FROM designs",
    "email_blocks": "SELECT * FROM email_blocks",
    "email_block_themes": "SELECT * FROM email_block_themes",
    "subject_experiments": "SELECT * FROM subject_experiments",
    "live_attempts": "SELECT * FROM live_attempts",
    "campaign_queues": "SELECT * FROM campaign_queues",
    "campaign_jobs": "SELECT * FROM campaign_jobs",
    "provider_events": "SELECT * FROM provider_events",
    "simulation_runs": "SELECT * FROM simulation_runs",
    "simulation_jobs": "SELECT * FROM simulation_jobs",
    "automation_journeys": "SELECT * FROM automation_journeys",
    "automation_steps": "SELECT * FROM automation_steps",
    "automation_enrollments": "SELECT * FROM automation_enrollments",
    "automation_simulations": "SELECT * FROM automation_simulations",
    "signup_pages": "SELECT * FROM signup_pages",
    "engagement_events": "SELECT * FROM engagement_events",
    "conversion_events": "SELECT * FROM conversion_events",
    "social_posts": "SELECT * FROM social_posts",
}
TABLES = tuple(TABLE_QUERIES)

def snapshot(db):
    with db() as c:
        c.execute("BEGIN")
        return {
            "format": "mailnado-workspace",
            "version": 1,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "data": {
                table: [dict(row) for row in c.execute(query)]
                for table, query in TABLE_QUERIES.items()
            },
        }

def register_portability(app,db):
    @app.get("/export")
    def export_page():
        return render_template_string("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Workspace export</title><h1>Workspace data portability</h1><a href="/">Dashboard</a><p>Export subscribers, consent, campaigns, templates, audiences and delivery records as JSON. Contains personal information. Store securely. Credentials and unsubscribe tokens are excluded. This is a data export, not a restorable database backup.</p><a href="/export/workspace.json">Download workspace data</a></html>""")
    @app.get("/export/workspace.json")
    def export_workspace():
        return Response(json.dumps(snapshot(db),ensure_ascii=False),mimetype="application/json",headers={"Content-Disposition":"attachment; filename=mailnado-workspace.json","Cache-Control":"no-store"})
