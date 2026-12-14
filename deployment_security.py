"""Production-mode startup configuration guard, no external network probes.

Deployment mode is private/development by default. Production explicitly
rejects insecure cookies, short secrets, untrusted Host, and missing public URL.
This guards deployment configuration; does not certify the application secure.
"""
import re
from urllib.parse import urlsplit

HOST=re.compile(r"^[a-z0-9][a-z0-9.-]{0,252}$")

def trusted_hosts(env):
    raw=env.get("MAILNADO_TRUSTED_HOSTS","")
    entries=[h.strip().lower() for h in raw.split(",")]
    if not entries or len(entries)>10 or any(not HOST.fullmatch(h) or "*" in h or ".." in h for h in entries):
        raise ValueError("Production requires 1–10 exact MAILNADO_TRUSTED_HOSTS; no wildcards")
    return entries

def validate(env):
    mode=env.get("MAILNADO_DEPLOYMENT_MODE","private")
    if mode not in ("private","development","production"):
        raise ValueError("Unknown MAILNADO_DEPLOYMENT_MODE")
    if mode!="production":
        return []
    failures=[]
    if env.get("COOKIE_SECURE")!="1":
        failures.append("COOKIE_SECURE must be 1")
    if env.get("MAILNADO_REQUIRE_SUBSCRIPTION")!="1":
        failures.append("MAILNADO_REQUIRE_SUBSCRIPTION must be 1 in production")
    if len(env.get("SECRET_KEY",""))<32:
        failures.append("SECRET_KEY must be >=32 random characters")
    if not env.get("ADMIN_PASSWORD_HASH","").startswith(("scrypt:","pbkdf2:")):
        failures.append("ADMIN_PASSWORD_HASH must use a supported password hash")
    try: hosts=trusted_hosts(env)
    except ValueError as exc:
        hosts=[]
        failures.append(str(exc))
    try:
        p=urlsplit(env.get("PUBLIC_BASE_URL",""))
        if p.scheme!="https" or not p.hostname or p.username or p.password or p.fragment:
            failures.append("PUBLIC_BASE_URL must be valid public HTTPS")
        elif p.hostname.lower() not in hosts:
            failures.append("PUBLIC_BASE_URL hostname must be trusted")
    except ValueError:
        failures.append("PUBLIC_BASE_URL is invalid")
    if failures:
        raise ValueError("Unsafe MailNado production configuration: "+"; ".join(failures))
    return hosts

def configure(app,env):
    hosts=validate(env)
    if env.get("MAILNADO_DEPLOYMENT_MODE")=="production":
        app.config["TRUSTED_HOSTS"]=hosts
        app.config["SESSION_COOKIE_SECURE"]=True
        app.config["PREFERRED_URL_SCHEME"]="https"
        app.config["SESSION_COOKIE_SAMESITE"]="Strict"
        app.config["SESSION_COOKIE_HTTPONLY"]=True
