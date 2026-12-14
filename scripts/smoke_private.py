#!/usr/bin/env python3
"""Read-only private MailNado instance smoke test."""
import json
import sys
from urllib.error import URLError
from urllib.request import urlopen

def smoke(url):
    try:
        with urlopen(url.rstrip("/") + "/healthz", timeout=4) as r:
            if r.status != 200 or json.load(r) != {"status":"ok"}:
                return False
        with urlopen(url.rstrip("/") + "/login", timeout=4) as r:
            return r.status == 200 and b"Administrator sign in" in r.read()
    except (URLError, TimeoutError, ValueError, OSError):
        return False

if __name__=="__main__":
    ok=len(sys.argv)==2 and smoke(sys.argv[1])
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)
