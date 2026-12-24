import os
import secrets
from pathlib import Path
from pydantic_settings import BaseSettings
from typing import List, Optional

# Root directory of the repository
ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_DB_PATH = ROOT_DIR / "campussphere.db"

class Settings(BaseSettings):
    PROJECT_NAME: str = "CampusSphere API"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"

    # "development" or "production". Production refuses to start without a real SECRET_KEY.
    ENVIRONMENT: str = "development"

    # Must be set via environment / .env. Empty means "generate an ephemeral key" in development.
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 # 24 hours

    # Always resolve to the same absolute SQLite database file
    DATABASE_URL: str = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}")

    # Comma-separated list of allowed frontend origins
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Public address of the website; certificate QR codes link to {FRONTEND_URL}/verify/<code>
    FRONTEND_URL: str = "http://localhost:5173"

    # Joining-fee payments. "test" simulates the gateway (no real money). A live gateway
    # (e.g. Razorpay) needs the college's merchant account and is not wired up yet.
    PAYMENT_MODE: str = "test"

    # Number of reverse proxies in front of the app that append to X-Forwarded-For.
    # 0 = clients connect directly (local dev, bare Docker). Render = 1.
    TRUSTED_PROXY_HOPS: int = 0

    # Bootstrap admin account (created only if it doesn't exist yet)
    ADMIN_EMAIL: str = "admin@suhruth.edu"
    ADMIN_PASSWORD: Optional[str] = None

    # Server-side only — never expose this to the frontend bundle
    GROQ_API_KEY: Optional[str] = None
    GROQ_MODEL: str = "openai/gpt-oss-120b"   # llama-3.3-70b-versatile was retired by Groq
    # Used when GROQ_MODEL's free quota runs out (Groq's limits are per model): comma-separated, in order
    GROQ_FALLBACK_MODELS: str = "openai/gpt-oss-20b"

    # Mitra's voice (Sarvam AI: Telugu / Hindi / English speech). Without a key, or when Sarvam fails,
    # she falls back to Microsoft neural voices (edge-tts) and Groq Whisper, then the browser's voices.
    SARVAM_API_KEY: Optional[str] = None
    SARVAM_TTS_MODEL: str = "bulbul:v3"
    SARVAM_SPEAKER: str = "priya"             # a bulbul:v3 voice; it speaks all three languages
    SARVAM_STT_MODEL: str = "saaras:v4"

    # Email for password-reset codes. "brevo" or "resend" send through that service (EMAIL_API_KEY);
    # "console" prints the code in the server log (development only); "off" sends nothing, and people
    # are told to ask the Admin Office instead.
    EMAIL_PROVIDER: str = "console"
    EMAIL_API_KEY: Optional[str] = None
    EMAIL_FROM: str = ""                       # an address the service has verified, e.g. no-reply@yourdomain.in
    EMAIL_FROM_NAME: str = "CampusSphere · MVSR"

    # Small servers (Render free: 512 MB). WARM_UTILIZATION_MODEL loads pandas + scikit-learn and the
    # classroom-utilization model at startup (~110 MB) instead of on the first analytics request.
    # BACKGROUND_CRAWLS reads the college website on first boot and weekly (Mitra's knowledge base and
    # the college documents); the crawl is the memory peak. Off = an admin starts it from the app.
    WARM_UTILIZATION_MODEL: bool = True
    BACKGROUND_CRAWLS: bool = True

    # Where files live (see backend/app/core/storage.py). "local" = the server's disk; "s3" = an S3-compatible
    # bucket such as Cloudflare R2, needed on hosts whose disk is wiped on restart (Render free).
    STORAGE_BACKEND: str = "local"
    S3_ENDPOINT_URL: str = ""                  # R2: https://<account id>.r2.cloudflarestorage.com
    S3_BUCKET: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_REGION: str = "auto"                    # R2 uses "auto"

    # Daily encrypted database backups in the file storage (backend/app/db/backup.py). Unset = on in production only.
    # BACKUP_KEY encrypts them; without it SECRET_KEY does. Keep a copy of that key away from the server.
    BACKUP_DAILY: Optional[bool] = None
    BACKUP_KEY: Optional[str] = None

    @property
    def backups_on(self) -> bool:
        return self.ENVIRONMENT == "production" if self.BACKUP_DAILY is None else self.BACKUP_DAILY

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    class Config:
        case_sensitive = True
        env_file = ".env"
        extra = "ignore"

settings = Settings()

# Test mode lets students mark their own fees as paid, so it must never reach real students.
if settings.ENVIRONMENT == "production" and settings.PAYMENT_MODE == "test":
    raise RuntimeError("PAYMENT_MODE=test is not allowed in production. Set PAYMENT_MODE=off until a live gateway is wired up.")

# Reset codes in the server log would let anyone who reads the logs take over an account.
if settings.ENVIRONMENT == "production" and settings.EMAIL_PROVIDER == "console":
    print("⚠️  EMAIL_PROVIDER=console is development only; password-reset email is off. Set EMAIL_PROVIDER=brevo or resend.")
    settings.EMAIL_PROVIDER = "off"

if not settings.SECRET_KEY:
    if settings.ENVIRONMENT == "production":
        raise RuntimeError("SECRET_KEY must be set in production.")
    # Ephemeral key: tokens stop working when the server restarts. Set SECRET_KEY in .env to persist sessions.
    settings.SECRET_KEY = secrets.token_urlsafe(48)
    print("⚠️  SECRET_KEY not set — using a random per-process key (logins reset on restart).")
