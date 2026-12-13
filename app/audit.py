"""
app/audit.py  --  [Member A: Crypto, Storage & Audit]

Tamper-evident audit log.

Every row stores:
    prev_hash  = entry_hash of the row before it   ("0" * 64 for the first row)
    entry_hash = HMAC-SHA256(AUDIT_KEY, prev_hash + canonical_json(entry))

This forms a HASH CHAIN, so verify_chain() detects:
  * EDIT    - the row's recomputed HMAC no longer matches its entry_hash
  * DELETE  - the next row's prev_hash points at a row that is gone
  * REORDER / INSERT - prev_hash links no longer line up

Why HMAC and not a plain SHA-256 chain: with a plain hash, an attacker who
edits a row can simply recompute every later hash. With HMAC they also need
AUDIT_KEY, which is in .env and NOT in the database.

Known limitations (stated in the report):
  * An attacker who steals BOTH the database and AUDIT_KEY can rebuild a
    valid chain. Mitigation: export the chain head hash off-site regularly.
  * Deleting the NEWEST rows leaves a shorter but still valid chain. The
    exported chain head / row count detects this too.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta

from flask import current_app, has_request_context, request
from sqlalchemy import text

from .extensions import db
from .models import AuditLog, utcnow

GENESIS_HASH = "0" * 64

# Every action name the application is allowed to log.
ACTIONS = (
    "REGISTER", "LOGIN_OK", "LOGIN_FAIL", "LOCKOUT", "LOGOUT", "RECOVERY",
    "PASSWORD_CHANGE", "TOTP_CHANGE",
    "UPLOAD", "VIEW", "DOWNLOAD", "EDIT", "DELETE",
    "SHARE", "REVOKE", "LINK_CREATE", "LINK_USE",
    "PERMISSION_DENIED", "INTEGRITY_FAIL", "ADMIN_ACTION",
)

# Two requests must never read the same "last row" and both chain onto it.
# In-process lock for SQLite (tests); Postgres uses an advisory lock instead.
_chain_lock = threading.Lock()
_ADVISORY_LOCK_ID = 1_397_576_531  # 0x5344_4D53 ("SDMS")


@contextmanager
def _chain_write_lock():
    """Serialise audit-chain writes across processes.

    PostgreSQL: a transaction-level advisory lock that is released on COMMIT.
    Several Vercel function instances can safely append to the chain.
    SQLite (tests): falls back to the in-process threading lock.
    """
    if db.engine.dialect.name == "postgresql":
        db.session.execute(text(
            "SELECT pg_advisory_xact_lock(:id)").bindparams(id=_ADVISORY_LOCK_ID))
        yield
    else:
        with _chain_lock:
            yield


def _canonical_json(entry: dict) -> str:
    """Stable text form: sorted keys, no extra spaces. The same entry must
    always produce exactly the same bytes, or verification would fail."""
    return json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _entry_dict(row: AuditLog) -> dict:
    """The fields protected by the HMAC (everything except the two hashes)."""
    return {
        "timestamp": row.timestamp,
        "user_id": row.user_id,
        "action": row.action,
        "doc_id": row.doc_id,
        "result": row.result,
        "ip": row.ip,
        "details": row.details,
    }


def _compute_hash(prev_hash: str, entry: dict) -> str:
    key = current_app.config["AUDIT_KEY"].encode("utf-8")
    message = (prev_hash + _canonical_json(entry)).encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def log_event(user_id: int | None, action: str, doc_id: str | None = None,
              result: str = "OK", ip: str | None = None, details: str = "") -> AuditLog:
    """Append one event to the chain and COMMIT it.

    NEVER pass passwords, keys, tokens or file contents in `details`.
    Note: this commits the current database session, so call it after the
    work it describes has been added to the session.
    """
    if action not in ACTIONS:
        raise ValueError(f"unknown audit action: {action}")
    if ip is None and has_request_context():
        ip = request.remote_addr

    row = AuditLog(
        timestamp=utcnow().isoformat(timespec="microseconds"),
        user_id=user_id,
        action=action,
        doc_id=(doc_id or None) and str(doc_id)[:36],
        result=result,
        ip=ip,
        details=str(details)[:255],
    )
    with _chain_write_lock():
        last = db.session.query(AuditLog).order_by(AuditLog.id.desc()).first()
        row.prev_hash = last.entry_hash if last else GENESIS_HASH
        row.entry_hash = _compute_hash(row.prev_hash, _entry_dict(row))
        db.session.add(row)
        db.session.commit()
    return row


@dataclass
class ChainResult:
    ok: bool
    rows_checked: int
    broken_id: int | None = None     # id of the first row that fails
    reason: str = ""
    head_hash: str = GENESIS_HASH    # export this value off-site


def verify_chain() -> ChainResult:
    """Recompute the whole chain; return OK or the FIRST broken row id."""
    expected_prev = GENESIS_HASH
    checked = 0
    for row in db.session.query(AuditLog).order_by(AuditLog.id.asc()).yield_per(500):
        if row.prev_hash != expected_prev:
            return ChainResult(False, checked, row.id,
                               "link broken: a row before this one was deleted, "
                               "inserted or reordered", expected_prev)
        recomputed = _compute_hash(row.prev_hash, _entry_dict(row))
        if not hmac.compare_digest(recomputed, row.entry_hash):
            return ChainResult(False, checked, row.id,
                               "content changed: this row was edited after it was written",
                               expected_prev)
        expected_prev = row.entry_hash
        checked += 1
    return ChainResult(True, checked, head_hash=expected_prev)


def install_append_only_triggers() -> None:
    """Make the audit table append-only at the database level.

    SQLite: triggers that RAISE(ABORT) on UPDATE/DELETE.
    PostgreSQL: a PL/pgSQL function that raises an exception, attached as
    BEFORE UPDATE and BEFORE DELETE triggers.

    Either way, the hash chain provides the cryptographic guarantee even if
    an attacker manages to drop the triggers.
    """
    dialect = db.engine.dialect.name

    if dialect == "sqlite":
        for operation in ("UPDATE", "DELETE"):
            db.session.execute(text(
                f"CREATE TRIGGER IF NOT EXISTS audit_log_no_{operation.lower()} "
                f"BEFORE {operation} ON audit_log "
                f"BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"
            ))
    elif dialect == "postgresql":
        table_exists = db.session.execute(text(
            "SELECT EXISTS ("
            "  SELECT 1 FROM information_schema.tables "
            "  WHERE table_name = 'audit_log'"
            ")"
        )).scalar()
        if not table_exists:
            return
        db.session.execute(text(
            "CREATE OR REPLACE FUNCTION audit_log_deny_modify() "
            "RETURNS TRIGGER AS $$ "
            "BEGIN RAISE EXCEPTION 'audit_log is append-only'; END; "
            "$$ LANGUAGE plpgsql"
        ))
        for operation in ("UPDATE", "DELETE"):
            trigger = f"audit_log_no_{operation.lower()}"
            db.session.execute(text(f"DROP TRIGGER IF EXISTS {trigger} ON audit_log"))
            db.session.execute(text(
                f"CREATE TRIGGER {trigger} "
                f"BEFORE {operation} ON audit_log "
                f"FOR EACH ROW EXECUTE FUNCTION audit_log_deny_modify()"
            ))

    db.session.commit()


# --------------------------------------------------------------------------
# Suspicious activity (shown on the admin dashboard)
# --------------------------------------------------------------------------
SUSPICIOUS_RULES = {
    "LOGIN_FAIL": 5,           # >= 5 failed logins within the window
    "PERMISSION_DENIED": 3,    # >= 3 denied requests within the window
}
SUSPICIOUS_WINDOW = timedelta(minutes=10)


def find_suspicious_activity() -> list[dict]:
    """Bursts of failures by the same actor (user id, or IP when anonymous)."""
    findings: list[dict] = []
    for action, threshold in SUSPICIOUS_RULES.items():
        per_actor: dict[str, list[AuditLog]] = {}
        rows = (db.session.query(AuditLog).filter(AuditLog.action == action)
                .order_by(AuditLog.id.asc()).all())
        for row in rows:
            actor = f"user #{row.user_id}" if row.user_id is not None else f"IP {row.ip}"
            per_actor.setdefault(actor, []).append(row)

        for actor, events in per_actor.items():
            times = [datetime.fromisoformat(e.timestamp) for e in events]
            best, start = 0, 0
            best_range = (0, 0)
            for end in range(len(times)):             # sliding 10-minute window
                while times[end] - times[start] > SUSPICIOUS_WINDOW:
                    start += 1
                if end - start + 1 > best:
                    best, best_range = end - start + 1, (start, end)
            if best >= threshold:
                first, last = events[best_range[0]], events[best_range[1]]
                findings.append({
                    "actor": actor, "action": action, "count": best,
                    "first_id": first.id, "last_id": last.id,
                    "last_time": last.timestamp, "user_id": last.user_id,
                })
    findings.sort(key=lambda f: f["last_time"], reverse=True)
    return findings
