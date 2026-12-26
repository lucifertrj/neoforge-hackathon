"""Short-lived, process-local provider credentials. No provider key in persistent state."""

import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field

import httpx
from fastapi import HTTPException

from .config import Settings
from .groq import BASE

MODELS = {"groq": "groq/openai/gpt-oss-120b", "gemini": "gemini-3.5-flash-lite", "local": "local"}


@dataclass(frozen=True)
class Session:
    provider: str
    key: str = field(repr=False)
    expires: float
    owner: str = field(default_factory=lambda: secrets.token_hex(16))
    slots: threading.BoundedSemaphore = field(default_factory=lambda: threading.BoundedSemaphore(2), repr=False)
    revoked: threading.Event = field(default_factory=threading.Event, repr=False)

    @property
    def model(self) -> str:
        return MODELS[self.provider]


def verify(provider: str, key: str) -> None:
    if provider == "local":
        return
    if not 8 <= len(key) <= 512 or not key.isascii() or not key.isprintable() or " " in key:
        raise HTTPException(400, "Enter a valid provider key.")
    if (provider == "groq" and key.startswith(("AIza", "AQ."))) or (provider == "gemini" and key.startswith("gsk_")):
        raise HTTPException(400, "This key appears to belong to the other provider. Check your selection.")
    model = MODELS[provider]
    if provider == "groq":
        url = BASE + "/models"
        headers = {"Authorization": "Bearer " + key}
    else:
        url = "https://generativelanguage.googleapis.com/v1beta/models/" + model
        headers = {"x-goog-api-key": key}
    try:
        r = httpx.get(url, headers=headers, timeout=10, follow_redirects=False)
    except httpx.HTTPError:
        raise HTTPException(503, "Cannot reach the provider. Try again shortly.") from None
    if r.status_code in (400, 401, 403):
        raise HTTPException(403, "The provider rejected the key. Check the selected provider and key permissions.")
    if r.status_code == 429:
        raise HTTPException(429, "The provider is rate limiting requests. Try again later.")
    if r.status_code == 404:
        raise HTTPException(503, "This model is unavailable for your account. Try another provider.")
    if not r.is_success:
        raise HTTPException(503, "The provider could not verify access. Try again shortly.")

    if provider == "groq":
        try:
            available = any(m["id"] == model.removeprefix("groq/") for m in r.json()["data"])
        except (ValueError, KeyError, TypeError):
            raise HTTPException(503, "Groq could not verify model access.") from None
        if not available:
            raise HTTPException(503, "Groq accepted the key but GPT-OSS 120B is unavailable for this account.")


class Sessions:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.lock = threading.Lock()
        self.entries: dict[str, Session] = {}
        self.attempts: dict[str, deque[float]] = {}
        self.checks = threading.BoundedSemaphore(4)

    def prune(self) -> None:
        with self.lock:
            now = time.monotonic()
            for session in self.entries.values():
                if session.expires <= now:
                    session.revoked.set()
            self.entries = {k: v for k, v in self.entries.items() if v.expires > now}
            self.attempts = {k: v for k, v in self.attempts.items() if v and v[-1] > now - 60}

    def sweep(self, stop: threading.Event) -> None:
        while not stop.wait(30):
            self.prune()

    def login(self, provider: str, key: str, ip: str) -> tuple[str, Session]:
        if provider not in MODELS or (self.settings.local_only and provider != "local"):
            raise HTTPException(400, "This provider is disabled.")
        self.prune()
        with self.lock:
            now = time.monotonic()
            attempts = self.attempts.setdefault(ip, deque())
            while attempts and attempts[0] <= now - 60:
                attempts.popleft()
            if len(attempts) >= 12:
                raise HTTPException(429, "Too many connection attempts. Wait one minute.", {"Retry-After": "60"})
            attempts.append(now)
        if not self.checks.acquire(blocking=False):
            raise HTTPException(429, "Provider checks are busy. Retry shortly.")
        try:
            verify(provider, key)
        finally:
            self.checks.release()
        with self.lock:
            if len(self.entries) >= self.settings.max_sessions:
                raise HTTPException(503, "Session capacity reached. Try again later.")
            token = secrets.token_urlsafe(32)
            session = Session(
                provider, key if provider != "local" else "", time.monotonic() + 60 * self.settings.session_minutes
            )
            self.entries[token] = session
            return token, session

    def get(self, token: str) -> Session | None:
        if not token:
            return None
        with self.lock:
            session = self.entries.get(token)
            if not session or session.expires <= time.monotonic():
                if session:
                    session.revoked.set()
                self.entries.pop(token, None)
                raise HTTPException(410, "Session expired. Connect again.")
            return session

    def logout(self, token: str) -> None:
        with self.lock:
            if session := self.entries.pop(token, None):
                session.revoked.set()
