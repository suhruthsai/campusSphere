"""The second login step: 6-digit codes from an authenticator app (Google Authenticator, Microsoft Authenticator...).

How it works (TOTP, RFC 6238): the server and the phone share one secret, scanned once as a QR code. Every 30
seconds both work out the same 6 digits from that secret and the clock, so nothing is sent by email or SMS.
Whoever steals a password still can't sign in without the phone.

    secret          stored encrypted with a key made from SECRET_KEY, never in plain text
    a code          works once, for its own 30 seconds and one step either side (phone clocks drift)
    recovery codes  eight single-use codes for a lost phone; only their hashes are stored
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from typing import Optional
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from backend.app.core.config import settings

STEP = 30             # seconds a code lasts
DRIFT = 1             # steps accepted before and after now
ISSUER = "CampusSphere"
RECOVERY_CODES = 8


def _box() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"totp:" + settings.SECRET_KEY.encode()).digest()))


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def seal(secret: str) -> str:
    return _box().encrypt(secret.encode()).decode()


def unseal(sealed: str) -> Optional[str]:
    """The secret, or None when SECRET_KEY has changed since it was stored (an admin then turns it off)."""
    try:
        return _box().decrypt(sealed.encode()).decode()
    except (InvalidToken, AttributeError):
        return None


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    at = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[at:at + 4])[0] & 0x7FFFFFFF) % 10 ** 6:06d}"


def matching_step(secret: str, code: str, now: Optional[float] = None) -> Optional[int]:
    """The 30-second step this code belongs to, or None if it is wrong or too old."""
    here = int((time.time() if now is None else now) // STEP)
    found = None
    for step in range(here - DRIFT, here + DRIFT + 1):
        if hmac.compare_digest(code_at(secret, step).encode(), code.encode()):
            found = step
    return found


def uri(secret: str, account: str) -> str:
    """What the QR code says; the authenticator app reads it."""
    return f"otpauth://totp/{quote(f'{ISSUER}:{account}')}?secret={secret}&issuer={ISSUER}&digits=6&period={STEP}"


def qr_svg(content: str) -> str:
    """The QR code as an SVG picture, drawn here so the secret never goes to an outside QR service."""
    from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel
    qr = QRCode(None, QRErrorCorrectLevel.M)
    qr.addData(content)
    qr.make()
    n = qr.getModuleCount()
    dots = "".join(f"M{x + 4} {y + 4}h1v1h-1z" for y in range(n) for x in range(n) if qr.isDark(y, x))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n + 8} {n + 8}" shape-rendering="crispEdges">'
            f'<rect width="100%" height="100%" fill="#fff"/><path d="{dots}" fill="#000"/></svg>')


def new_recovery_codes() -> list[str]:
    raw = [secrets.token_hex(5) for _ in range(RECOVERY_CODES)]        # 40 random bits each, and guesses are limited
    return [f"{r[:5]}-{r[5:]}" for r in raw]


def recovery_hash(code: str) -> str:
    clean = "".join(ch for ch in code.lower() if ch.isalnum())
    return hmac.new(settings.SECRET_KEY.encode(), b"recovery:" + clean.encode(), hashlib.sha256).hexdigest()
