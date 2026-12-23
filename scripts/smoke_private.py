#!/usr/bin/env python3
"""Read-only private MailNado instance smoke test."""
import http.client
import json
import sys
from urllib.parse import urlsplit


def _get(base_url, suffix):
    parsed = urlsplit(base_url.rstrip("/") + suffix)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("HTTP or HTTPS URL required")
    cls = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
    conn = cls(parsed.hostname, parsed.port, timeout=4)
    try:
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def smoke(url):
    try:
        status, body = _get(url, "/healthz")
        if status != 200 or json.loads(body.decode("utf-8")) != {"status": "ok"}:
            return False
        status, body = _get(url, "/login")
        return status == 200 and b"Administrator sign in" in body
    except (http.client.HTTPException, TimeoutError, ValueError, OSError, UnicodeDecodeError):
        return False

if __name__=="__main__":
    ok=len(sys.argv)==2 and smoke(sys.argv[1])
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)
