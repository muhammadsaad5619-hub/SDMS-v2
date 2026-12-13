"""
Profile app startup, DB queries and Supabase Storage calls per page.
Run:  python -I profile_app.py

Prints timings. Never prints secrets.
"""
from __future__ import annotations

import os
import socket
import sys
import time
from contextlib import contextmanager
from urllib.parse import urlparse

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from dotenv import load_dotenv

load_dotenv(BASE_DIR / ".env")


# ---------------------------------------------------------------------------
# 1. DATABASE_URL host / region check (no secrets printed)
# ---------------------------------------------------------------------------
def check_db_region():
    db_url = os.environ.get("DATABASE_URL", "")
    if not db_url:
        print("[DB region] DATABASE_URL is not set.")
        return
    parsed = urlparse(db_url)
    host = parsed.hostname or ""
    port = parsed.port or 5432
    print(f"[DB region] Host: {host}  Port: {port}")

    # Extract Supabase region from hostname pattern:
    # aws-0-<region>.pooler.supabase.com  or  aws-1-<region>.pooler.supabase.com
    parts = host.split(".")
    if "pooler" in parts and "supabase" in parts:
        import re
        m = re.search(r"aws-\d+-(.+?)\.pooler", host)
        if m:
            region_part = m.group(1)
            print(f"[DB region] Supabase pooler region tag: {region_part}")
        else:
            print(f"[DB region] Could not extract region from hostname.")
    else:
        print(f"[DB region] Not a Supabase pooler hostname.")

    # DNS + TCP connect latency
    try:
        t0 = time.perf_counter()
        addrs = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)
        dns_ms = (time.perf_counter() - t0) * 1000
        print(f"[DB region] DNS resolve: {dns_ms:.0f} ms  ->  {addrs[0][4][0]}")
    except Exception as e:
        print(f"[DB region] DNS failed: {e}")
        return

    try:
        t0 = time.perf_counter()
        s = socket.create_connection((host, port), timeout=10)
        tcp_ms = (time.perf_counter() - t0) * 1000
        s.close()
        print(f"[DB region] TCP connect: {tcp_ms:.0f} ms")
        if tcp_ms > 100:
            print(f"[DB region] *** HIGH LATENCY — database is likely in a different continent ***")
        elif tcp_ms > 30:
            print(f"[DB region] Moderate latency — possibly a different region.")
        else:
            print(f"[DB region] Low latency — same region or nearby.")
    except Exception as e:
        print(f"[DB region] TCP connect failed: {e}")

    # Supabase Storage host
    supa_url = os.environ.get("SUPABASE_URL", "")
    if supa_url:
        supa_host = urlparse(supa_url).hostname or ""
        print(f"\n[Storage]   Host: {supa_host}")
        try:
            t0 = time.perf_counter()
            socket.getaddrinfo(supa_host, 443, socket.AF_INET, socket.SOCK_STREAM)
            dns_ms = (time.perf_counter() - t0) * 1000
            print(f"[Storage]   DNS resolve: {dns_ms:.0f} ms")
            t0 = time.perf_counter()
            s = socket.create_connection((supa_host, 443), timeout=10)
            tcp_ms = (time.perf_counter() - t0) * 1000
            s.close()
            print(f"[Storage]   TCP connect: {tcp_ms:.0f} ms")
        except Exception as e:
            print(f"[Storage]   Connect failed: {e}")


# ---------------------------------------------------------------------------
# 2. Query & Storage instrumentation
# ---------------------------------------------------------------------------
_query_log: list[dict] = []
_storage_log: list[dict] = []


def install_query_hooks(engine):
    from sqlalchemy import event

    @event.listens_for(engine, "before_cursor_execute")
    def before(conn, cursor, statement, parameters, context, executemany):
        conn.info["query_start"] = time.perf_counter()

    @event.listens_for(engine, "after_cursor_execute")
    def after(conn, cursor, statement, parameters, context, executemany):
        elapsed = (time.perf_counter() - conn.info.get("query_start", 0)) * 1000
        _query_log.append({"sql": statement.strip()[:120], "ms": elapsed})


_original_httpx_request = None


def install_storage_hooks():
    """Wrap app.storage._client() to record every HTTP call it makes."""
    import app.storage as _st
    _orig_client_fn = _st._client

    def _patched_client():
        client = _orig_client_fn()
        if getattr(client, "_instrumented", False):
            return client

        _orig_send = client.send

        def timed_send(req, **kw):
            t0 = time.perf_counter()
            resp = _orig_send(req, **kw)
            elapsed = (time.perf_counter() - t0) * 1000
            _storage_log.append({
                "method": str(req.method), "url": str(req.url)[:80],
                "status": resp.status_code, "ms": elapsed,
            })
            return resp

        client.send = timed_send
        client._instrumented = True
        return client

    _st._client = _patched_client


@contextmanager
def measure_page(label):
    _query_log.clear()
    _storage_log.clear()
    t0 = time.perf_counter()
    yield
    total_ms = (time.perf_counter() - t0) * 1000
    db_ms = sum(q["ms"] for q in _query_log)
    stor_ms = sum(s["ms"] for s in _storage_log)

    print(f"\n{'=' * 70}")
    print(f"  {label}")
    print(f"{'=' * 70}")
    print(f"  Total wall time:    {total_ms:>8.0f} ms")
    print(f"  DB queries:         {len(_query_log):>5}     ({db_ms:.0f} ms total)")
    print(f"  Storage calls:      {len(_storage_log):>5}     ({stor_ms:.0f} ms total)")
    print(f"  Other (app/crypto): {total_ms - db_ms - stor_ms:>8.0f} ms")

    if _query_log:
        print(f"\n  Top queries by time:")
        for q in sorted(_query_log, key=lambda x: -x["ms"])[:8]:
            print(f"    {q['ms']:>7.1f} ms  {q['sql'][:100]}")

    if _storage_log:
        print(f"\n  Storage calls:")
        for s in _storage_log:
            print(f"    {s['ms']:>7.0f} ms  {s['method']} {s['url']} -> {s['status']}")


# ---------------------------------------------------------------------------
# 3. Main: create app, run flows
# ---------------------------------------------------------------------------
def main():
    print("=" * 70)
    print("  SDMS Performance Profile")
    print("=" * 70)

    check_db_region()

    # -- App startup --
    print(f"\n--- App startup ---")
    t0 = time.perf_counter()
    from app import create_app
    app = create_app(WTF_CSRF_ENABLED=False, SESSION_COOKIE_SECURE=False)
    startup_ms = (time.perf_counter() - t0) * 1000

    install_storage_hooks()
    print(f"  create_app():       {startup_ms:.0f} ms")

    install_query_hooks(db_engine=None)  # will be set after app context

    with app.app_context():
        from app.extensions import db
        install_query_hooks(db.engine)

        client = app.test_client()

        # --- Login page (GET) ---
        with measure_page("GET /login"):
            resp = client.get("/login")
            assert resp.status_code == 200, f"login GET failed: {resp.status_code}"

        # --- Measure login POST (need a real user) ---
        # First, check if any user exists
        from app.models import User
        test_user = db.session.query(User).first()
        if test_user is None:
            print("\n  *** No users in the database — skipping authenticated flows ***")
            print("  Run 'python seed.py' first to create test users.")
            return

        # We can't log in without knowing a password, so we'll create a
        # temporary test user, run the flows, then clean up.
        from app.routes.auth import create_user
        from app import crypto

        test_username = "_profiler_tmp"
        test_password = "Profile-Test-Password-2024!"

        # Clean up any leftover from a prior run
        old = db.session.query(User).filter_by(username=test_username).first()
        if old:
            db.session.delete(old)
            db.session.commit()

        print("\n--- Creating temporary profiler user ---")
        t0 = time.perf_counter()
        prof_user, _rk = create_user(test_username, test_password)
        create_user_ms = (time.perf_counter() - t0) * 1000
        print(f"  create_user():      {create_user_ms:.0f} ms (Argon2 + key gen)")

        # --- LOGIN POST ---
        with measure_page("POST /login  (password verify + key unwrap + session create)"):
            resp = client.post("/login", data={
                "username": test_username,
                "password": test_password,
            }, follow_redirects=False)
            assert resp.status_code in (302, 200), f"login POST: {resp.status_code}"

        # Follow the redirect to dashboard
        with measure_page("GET /  (dashboard — 0 documents)"):
            resp = client.get("/", follow_redirects=True)
            assert resp.status_code == 200, f"dashboard: {resp.status_code}"

        # --- UPLOAD ---
        with measure_page("POST /upload  (encrypt + Storage PUT + DB insert)"):
            test_content = b"Hello, this is a test document for profiling. " * 50
            from io import BytesIO
            data = {
                "file": (BytesIO(test_content), "profile_test.txt", "text/plain"),
            }
            resp = client.post("/upload", data=data, content_type="multipart/form-data",
                               follow_redirects=False)
            assert resp.status_code in (302, 200), f"upload: {resp.status_code}"

        # Find the uploaded document
        from app.models import Document
        doc = db.session.query(Document).filter_by(owner_id=prof_user.id).first()
        if doc is None:
            print("\n  *** Upload did not create a document — skipping detail/download ***")
        else:
            # --- Document detail page ---
            with measure_page(f"GET /documents/<id>  (decrypt + verify + render)"):
                resp = client.get(f"/documents/{doc.id}")
                assert resp.status_code == 200, f"detail: {resp.status_code}"

            # --- Download ---
            with measure_page(f"GET /documents/<id>/download  (decrypt + verify + stream)"):
                resp = client.get(f"/documents/{doc.id}/download")
                assert resp.status_code == 200, f"download: {resp.status_code}"

            # --- Dashboard with 1 document ---
            with measure_page("GET /  (dashboard — 1 document)"):
                resp = client.get("/")
                assert resp.status_code == 200, f"dashboard: {resp.status_code}"

        # --- Cleanup: delete test user and their documents ---
        print("\n--- Cleaning up temporary user ---")
        if doc:
            from app import storage as stor
            stor.delete_document(doc)
        from app.models import SessionKey, AuditLog
        db.session.query(SessionKey).filter_by(user_id=prof_user.id).delete()
        # Cannot delete audit rows due to append-only triggers, but that's fine
        db.session.query(User).filter_by(id=prof_user.id).delete()
        db.session.commit()
        print("  Done.")

    # --- before_request overhead (session guard) ---
    print(f"\n{'=' * 70}")
    print("  SUMMARY")
    print(f"{'=' * 70}")
    print(f"  App startup:                       {startup_ms:>7.0f} ms")
    print(f"  User creation (Argon2 + keygen):   {create_user_ms:>7.0f} ms")
    print()
    print("  The session guard (enforce_live_session) runs a DB query on EVERY")
    print("  authenticated request to check the session is still valid.")
    print()
    print("  The dashboard decrypts the filename of EVERY document the user")
    print("  owns or has access to (N+1 query pattern for wrapped keys).")
    print()
    print("  Every document view/download makes a Supabase Storage GET to")
    print("  fetch the encrypted blob — this is the network-bound bottleneck.")


def install_query_hooks(db_engine):
    if db_engine is None:
        return
    from sqlalchemy import event

    @event.listens_for(db_engine, "before_cursor_execute")
    def before(conn, cursor, statement, parameters, context, executemany):
        conn.info["query_start"] = time.perf_counter()

    @event.listens_for(db_engine, "after_cursor_execute")
    def after(conn, cursor, statement, parameters, context, executemany):
        elapsed = (time.perf_counter() - conn.info.get("query_start", 0)) * 1000
        _query_log.append({"sql": statement.strip()[:120], "ms": elapsed})


if __name__ == "__main__":
    main()
