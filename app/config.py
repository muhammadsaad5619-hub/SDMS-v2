"""
app/config.py  --  [Member B: Auth, UI & Integration]

All settings in one place. Secrets are read from the .env file (which is
git-ignored) so that no real secret is ever committed to the repository.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Config:
    # --- secrets (from .env) -------------------------------------------------
    SECRET_KEY = os.environ.get("SECRET_KEY")   # signs cookies, CSRF tokens, share links
    AUDIT_KEY = os.environ.get("AUDIT_KEY")     # HMAC key of the audit hash chain

    # --- database -------------------------------------------------------------
    _db_url = os.environ.get("DATABASE_URL", "")
    if _db_url and "sslmode=" not in _db_url:
        _db_url += ("&" if "?" in _db_url else "?") + "sslmode=require"
    SQLALCHEMY_DATABASE_URI = _db_url            # validated in create_app()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 4 * 1024 * 1024        # 4 MB (Vercel serverless body limit)

    # --- Supabase Storage (encrypted document blobs) -------------------------
    SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
    SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "")
    SUPABASE_BUCKET = "documents"

    # --- session cookie hardening -------------------------------------------
    SESSION_COOKIE_HTTPONLY = True              # JavaScript cannot read it (XSS)
    SESSION_COOKIE_SAMESITE = "Strict"          # not sent on cross-site requests (CSRF)
    SESSION_COOKIE_SECURE = True               # HTTPS only (Vercel is always HTTPS)
    IDLE_TIMEOUT_SECONDS = 15 * 60              # keys are wiped after 15 idle minutes
    MAX_SESSION_SECONDS = 8 * 60 * 60           # absolute session lifetime: 8 hours
    PENDING_2FA_SECONDS = 5 * 60                # time allowed to enter the TOTP code

    # --- brute-force protection ---------------------------------------------
    LOCKOUT_THRESHOLD = 5                       # failed logins before lockout
    LOCKOUT_MINUTES = 15
    LOGIN_RATE_LIMIT = "10 per minute"          # per IP address (flask-limiter)
    RATELIMIT_STORAGE_URI = "memory://"
    RATELIMIT_ENABLED = True

    # --- sharing -------------------------------------------------------------
    SHARE_LINK_MAX_AGE = 15 * 60                # signed share links live 15 minutes

    # --- policy ---------------------------------------------------------------
    PASSWORD_MIN_LENGTH = 10
    WTF_CSRF_ENABLED = True


class TestConfig(Config):
    """Used by pytest and the demo scripts' temporary apps. Paths are
    overridden per test so real data is never touched."""
    TESTING = True
    SECRET_KEY = "test-secret-key-not-for-production"
    AUDIT_KEY = "test-audit-key-not-for-production"
    SESSION_COOKIE_SECURE = False  # tests run over HTTP; Secure would block cookies
    WTF_CSRF_ENABLED = False     # tests post forms directly; CSRF has its own test
    RATELIMIT_ENABLED = False    # lockout logic is tested without the IP limiter
