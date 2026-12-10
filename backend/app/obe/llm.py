"""
The language model behind OBE automation (Groq, the same service as Mitra), asked for JSON only. Every caller has a
rule-based fallback, so automation keeps running with no key, no network or no quota: ask_json then returns None.
"""
import json
import re
import time
from typing import Optional

import httpx

from backend.app.core.config import settings

URL = "https://api.groq.com/openai/v1/chat/completions"
_down_until: dict = {}


class RateLimited(Exception):
    """Every model is out of quota for now: try again later instead of falling back to rules."""


def _wait(r) -> float:
    if r.headers.get("retry-after"):
        try:
            return float(r.headers["retry-after"])
        except ValueError:
            pass
    m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", r.text)
    return (int(m.group(1) or 0) * 60 + float(m.group(2))) if m else 30.0


def available() -> bool:
    return bool(settings.GROQ_API_KEY)


def _parse(text: str) -> Optional[dict]:
    text = (text or "").strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        out = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return out if isinstance(out, dict) else None


def ask_json(system: str, user: str, timeout: float = 45, raise_on_limit: bool = False) -> Optional[dict]:
    """The model's JSON answer, or None (no key, unreachable, unusable answer). With raise_on_limit, a quota limit
    on every model raises RateLimited, so a background job can retry later rather than settle for rules."""
    if not available():
        return None
    limited = 0
    models = [settings.GROQ_MODEL] + [m.strip() for m in settings.GROQ_FALLBACK_MODELS.split(",") if m.strip()]
    for model in models:
        if _down_until.get(model, 0) > time.monotonic():
            limited += 1
            continue
        body = {"model": model, "temperature": 0.1, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system + " Reply with one JSON object only."},
                             {"role": "user", "content": user}]}
        for attempt in range(4):
            try:
                r = httpx.post(URL, headers={"Authorization": f"Bearer {settings.GROQ_API_KEY}"}, json=body, timeout=timeout)
            except httpx.HTTPError as e:
                print(f"[obe-ai] {model} unreachable: {e}")
                return None
            if r.status_code == 429:
                wait = _wait(r)
                if wait <= 20 and attempt < 3:              # a per-minute limit: wait it out
                    time.sleep(wait + 0.5)
                    continue
                _down_until[model] = time.monotonic() + wait
                limited += 1
                break
            if r.status_code == 400 and "response_format" in body:      # a model without JSON mode: ask plainly
                body.pop("response_format")
                continue
            if r.status_code != 200:
                print(f"[obe-ai] {model} error {r.status_code}: {r.text[:200]}")
                break
            out = _parse(r.json()["choices"][0]["message"].get("content", ""))
            if out is not None:
                return out
            break
    if raise_on_limit and limited == len(models):
        raise RateLimited()
    return None
