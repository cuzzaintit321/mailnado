"""Automatic simulation processing only; never sends email."""
import logging
import signal
import threading
from datetime import datetime, timezone

def tick(db, now=None):
    now=now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("""CREATE TABLE IF NOT EXISTS scheduled_simulations(
            campaign_id INTEGER PRIMARY KEY, scheduled TEXT NOT NULL)""")
        drafts=c.execute("""SELECT * FROM campaigns WHERE status='draft'
            AND scheduled != '' AND scheduled <= ?
            AND id NOT IN (SELECT campaign_id FROM scheduled_simulations)""",(now,)).fetchall()
        for draft in drafts:
            run=c.execute("INSERT INTO simulation_runs(campaign_id,subject,body) VALUES(?,?,?)",(draft["id"],draft["subject"],draft["body"])).lastrowid
            c.execute("""INSERT INTO simulation_jobs(run_id,email)
                SELECT ?,email FROM contacts WHERE consent='opted_in'
                AND email NOT IN (SELECT email FROM suppressions)""",(run,))
            c.execute("INSERT INTO scheduled_simulations VALUES(?,?)",(draft["id"],draft["scheduled"]))
        c.execute("""UPDATE simulation_jobs SET status=CASE WHEN
            EXISTS(SELECT 1 FROM contacts WHERE contacts.email=simulation_jobs.email AND consent='opted_in')
            AND NOT EXISTS(SELECT 1 FROM suppressions WHERE suppressions.email=simulation_jobs.email)
            THEN 'simulated' ELSE 'suppressed' END
            WHERE id IN (SELECT id FROM simulation_jobs WHERE status='queued' ORDER BY id LIMIT 500)""")

if __name__=="__main__":
    from app import db
    logging.basicConfig(level=logging.INFO)
    stop_event = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _signum, _frame: stop_event.set())
    while not stop_event.is_set():
        try:
            tick(db)
        except Exception:
            logging.exception("Simulation worker failed")
        stop_event.wait(30)
