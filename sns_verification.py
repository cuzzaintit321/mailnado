"""Verify AWS SNS Notification signatures before ingesting SES events.

Only AWS SNS SignatureVersion 2 (RSA SHA-256) is accepted. The signing
certificate URL must be an AWS SNS HTTPS endpoint in the topic's own region;
the certificate is validated before verifying the canonical SNS message.
No unverified or raw SQS payload is allowed in the production consumer.
"""
import base64
import binascii
from datetime import datetime, timezone
from functools import lru_cache
import re
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

_TOPIC = re.compile(r"^arn:aws(-us-gov|-cn)?:sns:([a-z0-9-]+):[0-9]{12}:[a-zA-Z0-9_-]{1,256}$")
_PEM_PATH = re.compile(r"^/SimpleNotificationService-[a-zA-Z0-9]+\\.pem$")

def _canonical(notification):
    if notification.get("Type") != "Notification":
        raise ValueError("SNS notification type required")
    names = ("Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type")
    for key in names:
        if key == "Subject":
            continue
        if not isinstance(notification.get(key), str) or not notification[key]:
            raise ValueError("Missing SNS notification field")
    if "Subject" in notification and not isinstance(notification["Subject"], str):
        raise ValueError("Invalid SNS subject")
    chunks = []
    for key in names:
        if key == "Subject" and key not in notification:
            continue
        chunks.extend((key, notification[key]))
    return "\\n".join(chunks) + "\\n"

def _certificate_url(value, region, partition):
    try:
        parsed = urlsplit(value)
        domain = {"aws": "amazonaws.com", "aws-us-gov": "amazonaws.com",
                  "aws-cn": "amazonaws.com.cn"}[partition]
        return (parsed.scheme == "https"
                and parsed.hostname == "sns." + region + "." + domain
                and parsed.port in (None, 443)
                and not parsed.username and not parsed.password
                and not parsed.query and not parsed.fragment
                and bool(_PEM_PATH.fullmatch(parsed.path)))
    except (TypeError, ValueError, KeyError):
        return False

class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        raise ValueError("SNS signing certificate redirects are forbidden")

@lru_cache(maxsize=16)
def _load_certificate(url):
    # Strict TLS hostname verification plus disabled redirects prevents a
    # seemingly trusted SNS URL from fetching a certificate elsewhere.
    opener=build_opener(_NoRedirects())
    with opener.open(url, timeout=5) as response:
        pem = response.read(16000)
        if len(pem) >= 16000:
            raise ValueError("SNS certificate too large")
    return x509.load_pem_x509_certificate(pem)

def verify(notification, expected_topic, cert_loader=None):
    if not isinstance(notification, dict) or not isinstance(expected_topic, str):
        raise ValueError("SNS notification and exact expected topic required")
    match = _TOPIC.fullmatch(expected_topic)
    if not match or notification.get("TopicArn") != expected_topic:
        raise ValueError("Untrusted SNS topic")
    partition = "aws" + (match.group(1) or "")
    region = match.group(2)
    if notification.get("SignatureVersion") != "2":
        raise ValueError("SNS SHA-256 signature required")
    cert_url = notification.get("SigningCertURL")
    if not isinstance(cert_url, str) or not _certificate_url(cert_url, region, partition):
        raise ValueError("Untrusted SNS signing certificate URL")
    signature = notification.get("Signature")
    if not isinstance(signature, str) or len(signature) > 2048:
        raise ValueError("SNS signature missing")
    try:
        raw = base64.b64decode(signature, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Invalid SNS signature encoding") from exc
    loader = _load_certificate if cert_loader is None else cert_loader
    certificate = loader(cert_url)
    current = datetime.now(timezone.utc)
    if not (certificate.not_valid_before_utc <= current <= certificate.not_valid_after_utc):
        raise ValueError("SNS signing certificate is expired or not yet valid")
    public_key = certificate.public_key()
    if not isinstance(public_key, rsa.RSAPublicKey):
        raise ValueError("SNS certificate must contain RSA key")
    # verify() throws InvalidSignature for tampered or untrusted notifications.
    public_key.verify(raw, _canonical(notification).encode("utf-8"),
                      padding.PKCS1v15(), hashes.SHA256())
    return True
