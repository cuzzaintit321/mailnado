FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DB_PATH=/data/mailnado.db
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py audience.py delivery.py ses_test.py designer.py scheduler.py live.py signup.py provider_events.py analytics.py portability.py segments.py event_worker.py sns_verification.py sqs_preflight.py billing.py branding.py settings.py live_queue.py live_queue_worker.py contact_profiles.py experiments.py personalization.py landing_pages.py preflight.py automation.py block_editor.py engagement.py conversions.py automation_worker.py api_integrations.py audit_log.py ai_writer.py social_planner.py admin_mfa.py deployment_security.py release_gate.py plan_entitlements.py team_access.py billing_reconcile.py owner_accounts.py owner_recovery.py billing_reconcile_worker.py .
COPY backup.py ./backup.py
COPY scripts/s3_backup_drill.py ./scripts/s3_backup_drill.py
COPY scripts/invite_owner.py ./scripts/invite_owner.py
COPY static/ ./static/
RUN useradd --create-home mailnado && mkdir /data && chown mailnado:mailnado /data
USER mailnado
HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD ["python", "-c", "import os,urllib.parse,urllib.request; host=urllib.parse.urlsplit(os.environ.get('PUBLIC_BASE_URL','')).hostname or (os.environ.get('MAILNADO_TRUSTED_HOSTS','').split(',')[0].strip() or '127.0.0.1'); req=urllib.request.Request('http://127.0.0.1:8000/healthz',headers={'Host':host}); urllib.request.urlopen(req,timeout=4).read()"]
CMD ["gunicorn", "-b", "0.0.0.0:8000", "--workers", "1", "--graceful-timeout", "30", "app:app"]
