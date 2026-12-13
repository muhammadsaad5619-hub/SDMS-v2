"""
app/keystore.py  --  [Member B: Auth & Access Control]

Database-backed session key store for serverless deployment.

After a successful login the user's private keys are:

  1. Encrypted with a random per-session AES-256-GCM key (fresh nonce).
  2. Stored in the `session_keys` table (encrypted_data column).
  3. The per-session AES key is placed in the signed, Secure, HttpOnly cookie.

An attacker needs BOTH the database AND a valid session cookie to recover
the private keys. Neither alone is sufficient.

Sessions are expired after inactivity AND after a fixed maximum lifetime,
enforced server-side. Keys are deleted on logout, password change, account
disable and expiry.
"""
from __future__ import annotations

import os
import secrets
from base64 import urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass
from datetime import datetime

from .extensions import db
from .models import SessionKey, utcnow

AAD_SESSION = b"sdms/v1/session-keys"
KEY_LEN = 32
NONCE_LEN = 12
TOUCH_INTERVAL = 60  # seconds between last_seen UPDATEs (saves a round-trip)

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def _encrypt(key: bytes, plaintext: bytes) -> bytes:
    nonce = os.urandom(NONCE_LEN)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, AAD_SESSION)


def _decrypt(key: bytes, blob: bytes) -> bytes:
    nonce, ciphertext = blob[:NONCE_LEN], blob[NONCE_LEN:]
    return AESGCM(key).decrypt(nonce, ciphertext, AAD_SESSION)


@dataclass
class SessionKeys:
    user_id: int
    x25519_private: bytearray
    ed25519_private: bytearray
    pending_2fa: bool = False

    def wipe(self) -> None:
        for buffer in (self.x25519_private, self.ed25519_private):
            for i in range(len(buffer)):
                buffer[i] = 0


def create(user_id: int, x25519_private: bytes, ed25519_private: bytes,
           pending_2fa: bool = False) -> tuple[str, str]:
    """Store encrypted keys and return (sid, session_aes_key_b64).

    The session AES key MUST be stored in the signed cookie. It is never
    logged or written to the database.
    """
    sid = secrets.token_urlsafe(32)
    session_key = os.urandom(KEY_LEN)
    plaintext = bytes(x25519_private) + bytes(ed25519_private)
    encrypted = _encrypt(session_key, plaintext)

    db.session.add(SessionKey(
        sid=sid, user_id=user_id, encrypted_data=encrypted,
        pending_2fa=pending_2fa,
    ))
    db.session.commit()

    return sid, urlsafe_b64encode(session_key).decode("ascii")


def _cached_row(sid: str):
    """Return the SessionKey row cached in flask.g, if it matches."""
    try:
        from flask import g
        row = getattr(g, "_ks_row", None)
        if row is not None and row.sid == sid:
            return row
    except RuntimeError:
        pass
    return None


def _cache_row(row):
    """Stash a validated SessionKey row in flask.g for later reuse."""
    try:
        from flask import g
        g._ks_row = row
    except RuntimeError:
        pass


def get(sid: str | None, max_idle_seconds: float,
        max_session_seconds: float | None = None,
        session_key_b64: str | None = None,
        touch: bool = True) -> SessionKeys | None:
    """Look up a session. Returns None if unknown, idle-expired, or max-age-expired.

    If session_key_b64 is provided, decrypts the private keys and returns
    a SessionKeys object. Otherwise returns a SessionKeys with empty key bytes
    (useful for checking existence/status without decryption).

    The row is cached in flask.g after the first successful lookup so that
    the second call in the same request (current_keys) skips the DB query.
    ``last_seen`` is only written when it is older than TOUCH_INTERVAL seconds,
    which removes one round-trip from most requests while keeping the idle
    timeout enforced within acceptable tolerance.
    """
    if not sid:
        return None

    row = _cached_row(sid)
    if row is None:
        row = db.session.get(SessionKey, sid)
        if row is None:
            return None

    now = utcnow()
    idle_delta = (now - row.last_seen).total_seconds()
    if idle_delta > max_idle_seconds:
        db.session.delete(row)
        db.session.commit()
        return None

    if max_session_seconds is not None:
        age = (now - row.created_at).total_seconds()
        if age > max_session_seconds:
            db.session.delete(row)
            db.session.commit()
            return None

    _cache_row(row)

    if touch and idle_delta > TOUCH_INTERVAL:
        row.last_seen = now
        db.session.commit()

    if session_key_b64:
        try:
            session_key = urlsafe_b64decode(session_key_b64)
            plaintext = _decrypt(session_key, bytes(row.encrypted_data))
            x_priv = bytearray(plaintext[:32])
            ed_priv = bytearray(plaintext[32:64])
        except Exception:
            return None
        return SessionKeys(row.user_id, x_priv, ed_priv, row.pending_2fa)

    return SessionKeys(row.user_id, bytearray(32), bytearray(32), row.pending_2fa)


def promote(sid: str) -> None:
    """Second factor verified: the session becomes fully logged in."""
    row = db.session.get(SessionKey, sid)
    if row is not None:
        row.pending_2fa = False
        row.last_seen = utcnow()
        db.session.commit()


def destroy(sid: str | None) -> None:
    """Delete one session (logout / timeout)."""
    if not sid:
        return
    row = db.session.get(SessionKey, sid)
    if row is not None:
        db.session.delete(row)
        db.session.commit()


def destroy_user(user_id: int, keep_sid: str | None = None) -> int:
    """Delete every session of one user (admin lock, password change)."""
    query = db.session.query(SessionKey).filter(SessionKey.user_id == user_id)
    if keep_sid:
        query = query.filter(SessionKey.sid != keep_sid)
    count = query.delete()
    db.session.commit()
    return count


def active_count() -> int:
    return db.session.query(SessionKey).count()
