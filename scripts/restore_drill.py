"""Offline SQLite backup/restore drill.

Runs a consistent backup into a fresh temporary directory, restores a second
copy and verifies table counts and SQLite integrity. Does not modify source.
No network access or live workspace changes.
"""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backup import backup

TABLE_COUNT_QUERIES = {
    "ai_request_limits": 'SELECT COUNT(*) FROM "ai_request_limits"',
    "api_keys": 'SELECT COUNT(*) FROM "api_keys"',
    "api_usage": 'SELECT COUNT(*) FROM "api_usage"',
    "audience_members": 'SELECT COUNT(*) FROM "audience_members"',
    "audiences": 'SELECT COUNT(*) FROM "audiences"',
    "audit_events": 'SELECT COUNT(*) FROM "audit_events"',
    "automation_enrollments": 'SELECT COUNT(*) FROM "automation_enrollments"',
    "automation_journeys": 'SELECT COUNT(*) FROM "automation_journeys"',
    "automation_simulations": 'SELECT COUNT(*) FROM "automation_simulations"',
    "automation_steps": 'SELECT COUNT(*) FROM "automation_steps"',
    "billing_workspace": 'SELECT COUNT(*) FROM "billing_workspace"',
    "campaign_jobs": 'SELECT COUNT(*) FROM "campaign_jobs"',
    "campaign_queues": 'SELECT COUNT(*) FROM "campaign_queues"',
    "campaigns": 'SELECT COUNT(*) FROM "campaigns"',
    "contact_fields": 'SELECT COUNT(*) FROM "contact_fields"',
    "contact_tags": 'SELECT COUNT(*) FROM "contact_tags"',
    "contacts": 'SELECT COUNT(*) FROM "contacts"',
    "conversion_events": 'SELECT COUNT(*) FROM "conversion_events"',
    "designs": 'SELECT COUNT(*) FROM "designs"',
    "email_block_themes": 'SELECT COUNT(*) FROM "email_block_themes"',
    "email_blocks": 'SELECT COUNT(*) FROM "email_blocks"',
    "engagement_events": 'SELECT COUNT(*) FROM "engagement_events"',
    "live_attempts": 'SELECT COUNT(*) FROM "live_attempts"',
    "login_limits": 'SELECT COUNT(*) FROM "login_limits"',
    "owner_activation": 'SELECT COUNT(*) FROM "owner_activation"',
    "owner_recovery_limits": 'SELECT COUNT(*) FROM "owner_recovery_limits"',
    "owner_recovery_tokens": 'SELECT COUNT(*) FROM "owner_recovery_tokens"',
    "provider_events": 'SELECT COUNT(*) FROM "provider_events"',
    "revoked_logins": 'SELECT COUNT(*) FROM "revoked_logins"',
    "scheduled_simulations": 'SELECT COUNT(*) FROM "scheduled_simulations"',
    "segments": 'SELECT COUNT(*) FROM "segments"',
    "signup_pages": 'SELECT COUNT(*) FROM "signup_pages"',
    "signup_pending": 'SELECT COUNT(*) FROM "signup_pending"',
    "signup_rate": 'SELECT COUNT(*) FROM "signup_rate"',
    "simulation_jobs": 'SELECT COUNT(*) FROM "simulation_jobs"',
    "simulation_runs": 'SELECT COUNT(*) FROM "simulation_runs"',
    "social_posts": 'SELECT COUNT(*) FROM "social_posts"',
    "stripe_webhook_events": 'SELECT COUNT(*) FROM "stripe_webhook_events"',
    "subject_experiments": 'SELECT COUNT(*) FROM "subject_experiments"',
    "suppressions": 'SELECT COUNT(*) FROM "suppressions"',
    "templates": 'SELECT COUNT(*) FROM "templates"',
    "unsubscribe_tokens": 'SELECT COUNT(*) FROM "unsubscribe_tokens"',
    "workspace_owner": 'SELECT COUNT(*) FROM "workspace_owner"',
    "workspace_preferences": 'SELECT COUNT(*) FROM "workspace_preferences"',
    "workspace_request_limits": 'SELECT COUNT(*) FROM "workspace_request_limits"',
    "workspace_request_tokens": 'SELECT COUNT(*) FROM "workspace_request_tokens"',
    "workspace_requests": 'SELECT COUNT(*) FROM "workspace_requests"',
    "workspace_viewers": 'SELECT COUNT(*) FROM "workspace_viewers"',
}


def inspect(path):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as c:
        if c.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
            raise RuntimeError("SQLite integrity check failed")
        names=[r[0] for r in c.execute("""SELECT name FROM sqlite_master
            WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name""")]
        if not names:raise ValueError("No application tables found")
        counts={}
        unknown=[]
        for name in names:
            query=TABLE_COUNT_QUERIES.get(name)
            if query is not None:
                counts[name]=c.execute(query).fetchone()[0]
            else:
                unknown.append(name)
        if unknown:
            prefixes={name:'INSERT INTO "'+name.replace('"','""')+'" ' for name in unknown}
            for name in unknown:
                counts[name]=0
            for statement in c.iterdump():
                for name,prefix in prefixes.items():
                    if statement.startswith(prefix):
                        counts[name]+=1
                        break
        return counts

def drill(source):
    source=Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Database source must be a file")
    with tempfile.TemporaryDirectory(prefix="mailnado-restore-") as dir_:
        dest=Path(dir_)
        first=dest/"backup.sqlite3"
        restored=dest/"restored.sqlite3"
        backup(source,first)
        backup(first,restored)
        first_counts=inspect(first)
        restored_counts=inspect(restored)
        if first_counts!=restored_counts:
            raise RuntimeError("Restored table counts differ")
        return {"tables":len(first_counts),
                "rows":sum(first_counts.values()),
                "integrity":"ok",
                "restored_counts_match":True,
                "external_backup_verified":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db_path",help="Existing MailNado SQLite database")
    args=parser.parse_args()
    result=drill(args.db_path)
    print("Local backup/restore drill passed. Tables:",result["tables"],
          "Rows:",result["rows"])
    print("An off-host encrypted backup and disaster recovery test are still required.")

if __name__=="__main__":main()
