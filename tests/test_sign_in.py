"""Signing in: the website's token stays in a cookie scripts can't read, other sites can't act for a signed-in person,
and the optional second step (authenticator-app codes) can't be skipped, guessed or replayed.
In-process on a throwaway copy; SIM_PG_URL for PostgreSQL.

    python tests/test_sign_in.py
"""
import json
import time
import uuid

import scratch

scratch.start("sign-in")
from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

import backend.app.main as main  # noqa: E402
from backend.app.api.v1.endpoints import auth as A  # noqa: E402
from backend.app.core import totp  # noqa: E402
from backend.app.core.security import SESSION_COOKIE, create_purpose_token, get_password_hash  # noqa: E402
from backend.app.db.session import SessionLocal  # noqa: E402
from backend.app.models.campus import SignInEventModel, UserModel  # noqa: E402

check = scratch.Checks()
P, WEB = "/api/v1/auth", {"X-CampusSphere": "web"}
db, tag, PW = SessionLocal(), uuid.uuid4().hex[:6], "Right-pass-123"


def person(role):
    u = UserModel(id=f"u_{role}{tag}", name=f"Test {role}", email=f"{role}.{tag}@example.com", hashed_password=get_password_hash(PW),
                  role=role, department="IT", status="active")
    db.add(u)
    db.commit()
    return u.id, u.email


def browser(url="http://testserver"):
    return TestClient(main.app, base_url=url, raise_server_exceptions=False)


def fresh(uid):
    db.expire_all()
    db.rollback()
    return db.get(UserModel, uid)


def login(c, email, pw=PW, headers=WEB):
    return c.post(f"{P}/login", json={"email": email, "password": pw}, headers=headers)


sid, smail = person("student")
aid, amail = person("admin")

# ── The cookie ──
c = browser()
r = login(c, smail)
cookie = r.headers.get("set-cookie", "")
check("website login works", r.status_code == 200, r.text)
check("the page never sees the token", "eyJ" not in r.text and r.json()["access_token"] is None, r.text)
check("the cookie is HttpOnly, SameSite=Strict and only for the API", all(x in cookie.lower() for x in ("httponly", "samesite=strict", "path=/api/v1")), cookie)
check("plain-http development: not Secure (the browser would refuse it)", "secure" not in cookie.lower(), cookie)
check("over https: Secure", "; secure" in login(browser("https://testserver"), smail).headers["set-cookie"].lower())
check("signed in by the cookie alone", c.get(f"{P}/me").json().get("id") == sid)
check("a change from our own pages is allowed", c.post(f"{P}/live-ticket", headers=WEB).status_code == 200)
check("a change without our header (another website) is refused", c.post(f"{P}/live-ticket").status_code == 401)
pre = browser().options(f"{P}/live-ticket", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-campussphere"})
check("another website may not add our header", pre.status_code == 400 and "access-control-allow-origin" not in pre.headers, pre.headers)
r = login(browser(), smail, headers={})
check("programs still get a bearer token", r.json()["access_token"].startswith("eyJ") and "set-cookie" not in r.headers)
bearer = {"Authorization": f"Bearer {r.json()['access_token']}"}
check("... and can use it without the header", browser().post(f"{P}/live-ticket", headers=bearer).status_code == 200)
r = c.post(f"{P}/change-password", json={"current_password": PW, "new_password": PW + "x"}, headers=WEB)
check("changing the password keeps this browser signed in", r.status_code == 200 and "eyJ" not in r.text and c.get(f"{P}/me").status_code == 200, r.text)
check("... and signs out the others", browser().get(f"{P}/me", headers=bearer).status_code == 401)
c.post(f"{P}/change-password", json={"current_password": PW + "x", "new_password": PW}, headers=WEB)
c.post(f"{P}/logout", headers=WEB)
check("signing out removes the cookie", SESSION_COOKIE not in c.cookies and c.get(f"{P}/me").status_code == 401)

# ── Live updates ──
c = browser()
login(c, smail)
ticket = c.post(f"{P}/live-ticket", headers=WEB).json()["ticket"]


def socket(frame):
    """True when the server keeps the connection open."""
    try:
        with browser().websocket_connect("/ws/timetable") as ws:
            ws.send_text(json.dumps(frame))
            ws.send_text("ping")
            time.sleep(0.2)
            opened = len(main.timetable_manager.active_connections) > 0 if hasattr(main.timetable_manager, "active_connections") else None
            if opened is None:
                raise RuntimeError("look up the manager's list name")
            return opened
    except WebSocketDisconnect:
        return False


check("a live ticket opens the timetable connection", socket({"ticket": ticket}))
check("a made-up ticket doesn't", not socket({"ticket": "x.y.z"}))
check("an old ticket doesn't", not socket({"ticket": create_purpose_token("ws", sid, fresh(sid).token_version, -5)}))
check("a live ticket is not a sign-in token", browser().get(f"{P}/me", headers={"Authorization": f"Bearer {ticket}"}).status_code == 401)

# ── Second step: setting it up ──
check("setup needs the password", c.post(f"{P}/second-step/setup", json={"password": "wrong"}, headers=WEB).status_code == 400)
s1 = c.post(f"{P}/second-step/setup", json={"password": PW}, headers=WEB).json()
secret = s1["secret"]
check("the secret is stored encrypted", secret not in fresh(sid).totp_secret and totp.unseal(fresh(sid).totp_secret) == secret)
check("half-finished setup changes nothing at login", login(browser(), smail).json()["second_step"] is False)
now = lambda: int(time.time() // totp.STEP)  # noqa: E731
wrong = next(x for x in ("000000", "111111", "222222", "333333", "444444") if totp.matching_step(secret, x) is None)
check("a wrong first code doesn't turn it on", c.post(f"{P}/second-step/enable", json={"code": wrong}, headers=WEB).status_code == 400 and not fresh(sid).totp_enabled)
first = totp.code_at(secret, now() - 1)
r = c.post(f"{P}/second-step/enable", json={"code": first}, headers=WEB)
codes = r.json().get("recovery_codes", [])
check("the right code turns it on and gives 8 recovery codes", r.status_code == 200 and len(set(codes)) == 8, r.text)
check("recovery codes are stored as hashes only", not any(x in fresh(sid).totp_recovery for x in codes))
check("/me says it is on, and never shows the secret", c.get(f"{P}/me").json()["totp_enabled"] is True and secret not in c.get(f"{P}/me").text)

# ── Second step: signing in ──
signins = lambda: db.query(SignInEventModel).filter_by(user_id=sid).count()  # noqa: E731
before = signins()
c2 = browser()
r = login(c2, smail)
t = r.json()["login_ticket"]
check("the password alone isn't enough", r.json()["second_step"] and "set-cookie" not in r.headers and c2.get(f"{P}/me").status_code == 401, r.text)
check("... for programs either", login(browser(), smail, headers={}).json()["access_token"] is None)
check("the ticket is not a sign-in token", browser().get(f"{P}/me", headers={"Authorization": f"Bearer {t}"}).status_code == 401)
db.rollback()
check("a half login isn't counted as a sign-in", signins() == before)
step2 = lambda b, tk, code: b.post(f"{P}/login/code", json={"login_ticket": tk, "code": code}, headers=WEB)  # noqa: E731
check("a wrong password says nothing about the second step", login(browser(), smail, "nope").status_code == 401)
check("the code used at setup can't be used again", step2(c2, t, first).status_code == 400)
good = totp.code_at(secret, now())
r = step2(c2, t, good)
check("the current code signs in", r.status_code == 200 and c2.get(f"{P}/me").json().get("id") == sid, r.text)
check("the same code can't be used twice", step2(browser(), t, good).status_code == 400)
check("an expired ticket sends you back to the password", step2(browser(), create_purpose_token("login2", sid, fresh(sid).token_version, -5), good).status_code == 401)
check("a live ticket can't stand in for the password", step2(browser(), ticket, good).status_code == 401)
r = step2(browser(), t, codes[0].upper().replace("-", " "))
check("a recovery code signs in once", r.status_code == 200, r.text)
check("... and only once", step2(browser(), t, codes[0]).status_code == 400)
check("... the other seven still count", len(fresh(sid).totp_recovery.split(",")) == 7)
A.second_step_fail.reset(sid)
tries = [step2(browser(), t, wrong).status_code for _ in range(6)]
check("five wrong codes, then a pause", tries == [400] * 5 + [429], tries)
check("... even for a right code", step2(browser(), t, codes[1]).status_code == 429)
A.second_step_fail.reset(sid)

# ── Turning it off ──
check("turning it off needs a code too", c2.post(f"{P}/second-step/disable", json={"password": PW, "code": wrong}, headers=WEB).status_code == 400)
r = c2.post(f"{P}/second-step/disable", json={"password": PW, "code": codes[2]}, headers=WEB)
check("password and code turn it off", r.status_code == 200 and not fresh(sid).totp_enabled and fresh(sid).totp_secret is None, r.text)
check("login is one step again", login(browser(), smail).json()["second_step"] is False)

# ── A lost phone ──
s2 = c2.post(f"{P}/second-step/setup", json={"password": PW}, headers=WEB).json()["secret"]
c2.post(f"{P}/second-step/enable", json={"code": totp.code_at(s2, now())}, headers=WEB)
check("(on again)", fresh(sid).totp_enabled)
ad = browser()
login(ad, amail)
check("a student can't turn it off for others", c2.post(f"{P}/users/{aid}/second-step/off", headers=WEB).status_code == 403)
check("an admin can't skip their own code this way", ad.post(f"{P}/users/{aid}/second-step/off", headers=WEB).status_code == 400)
check("an admin turns it off for a lost phone", ad.post(f"{P}/users/{sid}/second-step/off", headers=WEB).status_code == 200 and not fresh(sid).totp_enabled)
check("... and that account is signed out everywhere", c2.get(f"{P}/me").status_code == 401)
check("... then the password works alone", login(browser(), smail).json()["token_type"] == "cookie")

# ── Codes match the standard (RFC 6238, appendix B) ──
rfc = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
check("codes match the RFC 6238 examples", [totp.code_at(rfc, n // 30) for n in (59, 1111111109, 1234567890, 20000000000)] == ["287082", "081804", "005924", "353130"])
db.close()
check.finish()
