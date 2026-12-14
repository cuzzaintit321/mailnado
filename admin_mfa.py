"""Optional standards-based TOTP second factor for the workspace administrator.

Provision ADMIN_TOTP_SECRET via secret environment variable (base32 seed).
No secret is displayed, stored in SQLite, or exposed through a QR endpoint.
"""
import base64
import hashlib
import hmac
import os
import re
import struct
import time

CODE = re.compile(r"^[0-9]{6}$")

def generate(secret,at=None):
    raw=secret.replace(" ","").upper()
    if len(raw)<16 or not re.fullmatch(r"[A-Z2-7]+=*",raw):
        raise ValueError("Invalid base32 TOTP secret")
    key=base64.b32decode(raw + "="*((-len(raw))%8),casefold=True)
    counter=int(time.time() if at is None else at)//30
    message=struct.pack(">Q",counter)
    digest=hmac.new(key,message,hashlib.sha1).digest()
    off=digest[-1]&15
    value=struct.unpack(">I",digest[off:off+4])[0]&0x7fffffff
    return str(value%1000000).zfill(6)

def verify(code,now=None):
    secret=os.getenv("ADMIN_TOTP_SECRET","").strip()
    if not secret:return True  # optional until explicitly provisioned
    if not isinstance(code,str) or not CODE.fullmatch(code):return False
    instant=time.time() if now is None else now
    try:
        for delta in (-30,0,30):
            if hmac.compare_digest(code,generate(secret,instant+delta)):
                return True
    except (ValueError,base64.binascii.Error):
        return False
    return False
