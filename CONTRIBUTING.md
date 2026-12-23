# Contributing to MailNado

Thank you for contributing to MailNado. Please review [RELEASE.md](RELEASE.md) and [SECURITY.md](SECURITY.md) before modifying authentication, billing, live delivery, or onboarding code.

## Development Setup

MailNado targets Python 3.12+ (tested with Python 3.12 in CI) and uses standard `unittest` plus `ruff`, `bandit`, and `pip-audit`.

```bash
git clone https://github.com/cuzzaintit321/mailnado.git
cd mailnado
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
pip install -e ".[dev]"
```

## Safety Invariants

All contributions must preserve MailNado's fail-closed defaults:

1. **No live sends or public forms by default:** `LIVE_QUEUE_ENABLED`, `LIVE_PILOT_ENABLED`, `SES_TEST_ENABLED`, `PUBLIC_FORMS_ENABLED`, `SIGNUP_REQUESTS_ENABLED`, `OWNER_ACTIVATION_ENABLED`, `OWNER_RECOVERY_ENABLED`, `AI_WRITING_ENABLED`, and `AUTOMATION_SIMULATION_WORKER` must remain disabled (`0`) in default configs and examples.
2. **No silent retries on uncertain sends:** Any SES timeout or ambiguous result must record `unknown` and never auto-retry.
3. **Never weaken consent or suppression rules:** Suppressed or unsubscribed addresses must remain excluded from segments, queues, pilots, and automations.
4. **No `#nosec` or disabled tests:** Fix static analysis findings cleanly instead of suppressing warnings.
5. **No secrets or real customer data in Git:** Keep `.env*` (other than `*.example`), `*.db`, and `private-workspaces/` untracked.

## Verification Checklist

Run the full check suite locally before opening a pull request:

```bash
# Unit & security regression tests (fail on ResourceWarning)
python -W error::ResourceWarning -m unittest discover -s tests -v

# Linter & static security analysis
ruff check .
bandit -c pyproject.toml -r . -ll

# Dependency vulnerability audit
pip-audit --strict --progress-spinner off

# Shell and bytecode syntax checks
bash -n setup.sh
python -m py_compile app.py release_gate.py scripts/*.py

# Compose configuration validation (without deploying)
cp .env.production.example .env.production
cp .env.example .env
cp .env.example .env.private
trap 'rm -f .env.production .env .env.private' EXIT
docker compose --env-file .env.production.example -f compose.production.yaml config --quiet
docker compose --env-file .env.example -f compose.yaml config --quiet
docker compose --env-file .env.example -f compose.private.yaml config --quiet
```

## Pull Request Process

- Keep changes focused and include automated tests under `tests/` for new behavior and security regressions.
- Update `README.md`, `docs/ARCHITECTURE.md`, or `CHANGELOG.md` if routes, environment variables, or deployment behavior change.
- Ensure all GitHub Actions checks in [`.github/workflows/ci.yml`](.github/workflows/ci.yml) pass.
- Preserve the existing proprietary [LICENSE](LICENSE).
