# PROJECT_OVERVIEW.md

## 1. Summary

This is a **Secure Document Management System (SDMS)** built as a semester project for the CS3002 Information Security course. It is a web application where users can upload, store, share, and manage documents with strong encryption and access control.

**What it does:**
- Encrypts every document with its own unique key (AES-256-GCM) before writing it to disk.
- Encrypts filenames so even file names are not visible at rest.
- Uses per-user cryptographic key pairs (X25519 for encryption, Ed25519 for signing) to ensure only authorized users can read documents.
- Checks the integrity of every document on every view/download (AES-GCM tag + SHA-256 hash + Ed25519 signature).
- Maintains a tamper-evident audit log using an HMAC-SHA256 hash chain.
- Provides role-based access control (admin vs. user) and per-document discretionary access control (owner, editor, viewer).

**Who uses it:**
- Regular **users** who upload, view, download, edit, share, and manage documents.
- An **admin** who manages user accounts (lock/unlock), views the audit log, and verifies audit integrity. The admin intentionally has no access to any document content.
- It is designed for local demonstration and educational purposes (the CS3002 course), not for production deployment.

**Proof:** `README.md:1-6`, `app/__init__.py:1-6`, `app/crypto.py:1-20`

---

## 2. Tech Stack

| Component | Technology | Version |
|---|---|---|
| Language | Python | 3.10+ (developed on 3.11) |
| Web Framework | Flask | 3.1.3 |
| ORM / Database | Flask-SQLAlchemy + SQLAlchemy | 3.1.1 / 2.0.44 |
| Database Engine | SQLite | (bundled with Python) |
| Authentication | Flask-Login | 0.6.3 |
| CSRF Protection | Flask-WTF | 1.3.0 |
| Rate Limiting | Flask-Limiter | 4.1.1 |
| Cryptography | pyca/cryptography | 50.0.2 |
| Password Hashing | argon2-cffi | 25.1.0 |
| TOTP (2FA) | pyotp | 2.12.0 |
| QR Code Generation | qrcode[pil] | 8.2 |
| Signed Tokens | itsdangerous | 2.2.0 |
| Environment Config | python-dotenv | 1.2.4 |
| Testing | pytest | 9.2.0 |
| Report Generation | python-docx | 1.2.0 |
| Frontend CSS | Bootstrap 5 | (bundled locally in `app/static/vendor/`) |
| Templating | Jinja2 | (bundled with Flask) |

**Proof:** `requirements.txt:1-29`

---

## 3. Architecture

### Type: Server-side rendered **monolithic MVC** application

The project is a single Flask application following the **application factory pattern**. It uses a monolithic architecture with clear internal separation:

- **Model:** SQLAlchemy ORM models in `app/models.py`
- **View:** Jinja2 HTML templates in `app/templates/`
- **Controller:** Flask route blueprints in `app/routes/`

There are four blueprints (mini-applications):
1. **auth** (`app/routes/auth.py`) - Registration, login, 2FA, logout, password change, recovery
2. **documents** (`app/routes/documents.py`) - Upload, view, download, edit, delete
3. **sharing** (`app/routes/sharing.py`) - Share, revoke, key rotation, share links
4. **admin** (`app/routes/admin.py`) - User management, audit viewer, chain verification

Cross-cutting security layers:
- **Crypto layer** (`app/crypto.py`) - All cryptographic operations
- **Storage layer** (`app/storage.py`) - Encrypted blob management
- **Authorization layer** (`app/authz.py`) - Permission checks with the `@authorize` decorator
- **Audit layer** (`app/audit.py`) - Hash-chained audit logging
- **Keystore** (`app/keystore.py`) - In-memory private key storage

### Mermaid Diagram

```mermaid
graph TB
    subgraph "Client (Browser)"
        B[Browser]
    end

    subgraph "Flask Application"
        subgraph "Route Blueprints (Controller)"
            AUTH[auth.py<br/>Register, Login, 2FA,<br/>Logout, Recovery]
            DOCS[documents.py<br/>Upload, View, Download,<br/>Edit, Delete]
            SHARE[sharing.py<br/>Share, Revoke,<br/>Rotate, Links]
            ADMIN[admin.py<br/>Users, Audit,<br/>Verify Chain]
        end

        subgraph "Security Middleware"
            CSRF[CSRF Protection<br/>Flask-WTF]
            RATE[Rate Limiter<br/>Flask-Limiter]
            SESS[Session Guard<br/>Idle Timeout]
            HEADERS[Security Headers<br/>CSP, X-Frame-Options]
        end

        subgraph "Core Layers"
            AUTHZ[authz.py<br/>@authorize decorator<br/>RBAC + DAC]
            CRYPTO[crypto.py<br/>AES-256-GCM, X25519,<br/>Ed25519, Argon2id]
            STORE[storage.py<br/>Encrypt, Decrypt,<br/>Verify Integrity]
            AUDIT[audit.py<br/>HMAC Hash Chain<br/>Append-Only Log]
            KS[keystore.py<br/>In-Memory<br/>Private Keys]
        end

        MODELS[models.py<br/>User, Document,<br/>DocumentACL, WrappedKey,<br/>AuditLog]
    end

    subgraph "Persistence"
        DB[(SQLite<br/>app.db)]
        BLOBS[storage/<br/>Encrypted .bin blobs]
        ENV[.env<br/>SECRET_KEY,<br/>AUDIT_KEY]
    end

    B -->|HTTP Requests| CSRF
    CSRF --> RATE
    RATE --> SESS
    SESS --> AUTH & DOCS & SHARE & ADMIN
    AUTH --> CRYPTO & KS & AUDIT
    DOCS --> AUTHZ --> STORE --> CRYPTO
    SHARE --> AUTHZ
    ADMIN --> AUDIT
    STORE --> BLOBS
    MODELS --> DB
    AUDIT --> DB
    CRYPTO --> ENV
    HEADERS -->|HTTP Responses| B

    style CRYPTO fill:#f9d4d4,stroke:#800020
    style AUTHZ fill:#d4e6f9,stroke:#1a5276
    style AUDIT fill:#d5f5d5,stroke:#1a7a2e
    style KS fill:#fef3cd,stroke:#856404
```

**Proof:** `app/__init__.py:20-64`, `app/routes/__init__.py:1`

---

## 4. Folder Structure

```
project-root/
├── app/                        # Main application package
│   ├── __init__.py             # App factory, session guard, security headers, error pages
│   ├── config.py               # All settings; secrets loaded from .env
│   ├── crypto.py               # ALL cryptographic operations (AES-GCM, X25519, Ed25519, Argon2id)
│   ├── storage.py              # Encrypted blob read/write, document CRUD, sharing, key rotation
│   ├── models.py               # SQLAlchemy models: User, Document, DocumentACL, WrappedKey, AuditLog
│   ├── keystore.py             # In-memory store for unwrapped private keys during sessions
│   ├── authz.py                # Authorization: @authorize decorator, permission matrix, admin_required
│   ├── audit.py                # HMAC-SHA256 hash-chained audit log, verify_chain(), triggers
│   ├── extensions.py           # Flask extension instances (db, login_manager, csrf, limiter)
│   ├── routes/
│   │   ├── __init__.py         # Blueprint imports docstring
│   │   ├── auth.py             # Registration, login, TOTP 2FA, logout, password change, recovery
│   │   ├── documents.py        # Upload, dashboard, view, download, edit, delete
│   │   ├── sharing.py          # Share with users, revoke, hard revoke (key rotation), share links
│   │   └── admin.py            # Admin user list, lock/unlock, audit viewer, chain verification
│   ├── templates/              # Jinja2 HTML templates (12 templates)
│   │   ├── base.html           # Layout with navbar
│   │   ├── login.html          # Login form
│   │   ├── register.html       # Registration form
│   │   ├── two_factor.html     # TOTP code entry
│   │   ├── recovery_key.html   # Shows one-time recovery key
│   │   ├── recover.html        # Password recovery with recovery key
│   │   ├── account.html        # Password change and TOTP setup
│   │   ├── dashboard.html      # My Documents / Shared with me
│   │   ├── upload.html         # File upload form
│   │   ├── document.html       # Document detail, integrity status, sharing controls
│   │   ├── admin_users.html    # Admin: user management
│   │   ├── admin_audit.html    # Admin: audit log viewer with filters
│   │   └── error.html          # Generic error page
│   └── static/
│       ├── app.css             # Custom burgundy/cream theme on Bootstrap 5
│       └── vendor/
│           ├── bootstrap.min.css    # Bootstrap 5 CSS (served locally, no CDN)
│           └── bootstrap.bundle.min.js  # Bootstrap 5 JS (served locally)
├── tests/                      # pytest test suite (81 tests)
│   ├── conftest.py             # Shared fixtures: app factory, login/upload/share helpers
│   ├── test_crypto.py          # Crypto round-trips, wrong-key failures, tampering
│   ├── test_documents.py       # Encrypted storage, integrity, key rotation via HTTP routes
│   ├── test_access_control.py  # IDOR, privilege escalation, revocation, sessions, TOTP
│   └── test_audit.py           # Hash chain verification, trigger protection, tampering detection
├── demos/                      # Seven attack demonstration scripts
│   ├── common.py               # Shared demo utilities
│   ├── run_all.py              # Runs all 7 demos sequentially
│   ├── demo_unauthorized_access.py   # Demo 1: carol requests alice's document
│   ├── demo_id_manipulation.py       # Demo 2: bob swaps document id
│   ├── demo_storage_exposure.py      # Demo 3: attacker reads storage/ and database
│   ├── demo_tamper.py                # Demo 4: byte flipped in stored file
│   ├── demo_privilege_misuse.py      # Demo 5: viewer sends owner requests
│   ├── demo_revocation.py           # Demo 6: bob retries after revocation
│   └── demo_audit_tamper.py         # Demo 7: audit row edited/deleted
├── docs/                       # Documentation and design documents
│   ├── design.md               # Security design document
│   ├── architecture.md         # Architecture description
│   ├── architecture.png        # Architecture diagram image
│   ├── threat_model.md         # Threat model
│   ├── ddr.md                  # Design Decision Records
│   ├── references.md           # References and acknowledgements
│   ├── test_report.md          # Test report
│   ├── burp_steps.md           # Manual Burp Suite steps for demo 2
│   ├── make_diagram.py         # Script to generate architecture diagram
│   └── evidence/               # Attack demo output/screenshots
├── storage/                    # Encrypted document blobs (git-ignored, runtime only)
├── run.py                      # Entry point: starts Flask on 127.0.0.1:5000
├── seed.py                     # Creates test accounts and sample documents
├── requirements.txt            # Pinned Python dependencies
├── .env.example                # Template for environment secrets
├── .env                        # Actual secrets (git-ignored)
├── .gitignore                  # Ignores venv/, storage/, *.db, .env, __pycache__/
├── app.db                      # SQLite database (git-ignored, runtime)
└── README.md                   # Project readme with setup and usage instructions
```

**Proof:** File listing from the repository

---

## 5. Database

### Engine and ORM

- **Database:** SQLite (file-based, `app.db`)
- **ORM:** SQLAlchemy 2.0.44 via Flask-SQLAlchemy 3.1.1

**Proof:** `app/config.py:24` (`SQLALCHEMY_DATABASE_URI = "sqlite:///" + ...`)

### Main Tables

| Table | Purpose | Key Columns |
|---|---|---|
| `users` | User accounts and credentials | `id`, `username`, `email`, `password_hash` (Argon2id), `role`, `failed_attempts`, `locked_until`, `disabled`, `totp_secret`, `totp_enabled`, `x25519_public`, `ed25519_public`, `wrapped_private_keys`, `kek_salt`, `recovery_wrapped_keys`, `recovery_salt` |
| `documents` | Document metadata (no plaintext) | `id` (UUID), `owner_id` (FK to users), `blob_name` (UUID for disk file), `enc_filename` (encrypted), `size`, `mime`, `sha256`, `signature` (Ed25519), `signed_by` (FK to users) |
| `document_acl` | Per-document access control list | `id`, `doc_id` (FK), `user_id` (FK), `role` (owner/editor/viewer), `granted_by` (FK), `expires_at` |
| `wrapped_keys` | Document DEK encrypted to each authorized user | `id`, `doc_id` (FK), `user_id` (FK), `wrapped_dek` (ECIES-encrypted DEK) |
| `audit_log` | Tamper-evident audit trail | `id`, `timestamp`, `user_id`, `action`, `doc_id`, `result` (OK/FAIL/DENIED), `ip`, `details`, `prev_hash`, `entry_hash` |

**Proof:** `app/models.py:23-143`

### Design Rule

> The database holds METADATA and WRAPPED (encrypted) keys only. It never holds a plaintext document, a plaintext filename, a password, a private key or a DEK.

**Proof:** `app/models.py:7-8`

### ER Diagram

```mermaid
erDiagram
    users {
        int id PK
        string username UK
        string email UK
        string password_hash
        string role
        int failed_attempts
        datetime locked_until
        bool disabled
        string totp_secret
        bool totp_enabled
        int totp_last_step
        blob x25519_public
        blob ed25519_public
        blob wrapped_private_keys
        blob kek_salt
        blob recovery_wrapped_keys
        blob recovery_salt
        datetime created_at
    }

    documents {
        string id PK "UUID"
        int owner_id FK
        string blob_name UK "UUID"
        blob enc_filename
        int size
        string mime
        string sha256
        blob signature
        int signed_by FK
        datetime created_at
        datetime updated_at
    }

    document_acl {
        int id PK
        string doc_id FK
        int user_id FK
        string role "owner|editor|viewer"
        int granted_by FK
        datetime expires_at
        datetime created_at
    }

    wrapped_keys {
        int id PK
        string doc_id FK
        int user_id FK
        blob wrapped_dek
    }

    audit_log {
        int id PK
        string timestamp
        int user_id
        string action
        string doc_id
        string result "OK|FAIL|DENIED"
        string ip
        string details
        string prev_hash
        string entry_hash
    }

    users ||--o{ documents : "owns"
    users ||--o{ document_acl : "has access"
    users ||--o{ wrapped_keys : "holds key"
    documents ||--o{ document_acl : "access list"
    documents ||--o{ wrapped_keys : "encrypted DEKs"
    documents }o--|| users : "signed_by"
    document_acl }o--|| users : "granted_by"
```

### Migrations

There is **no migration system** (no Alembic or Flask-Migrate). Tables are created by calling `db.create_all()` in the app factory (`app/__init__.py:57`). To reset, `seed.py --reset` drops all tables and recreates them. This is acceptable for a course project but would not work in production.

**Proof:** `app/__init__.py:56-58`, `seed.py:110-116`

---

## 6. API (Routes)

This is a server-side rendered application; all endpoints return HTML pages (not JSON). There is no REST API.

### Authentication Routes (`auth` blueprint, prefix: `/`)

| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/register` | Create a new account; shows recovery key on success |
| GET/POST | `/login` | Email + password login |
| GET/POST | `/login/2fa` | TOTP second factor entry |
| POST | `/logout` | Sign out, wipe keys from memory |
| GET | `/account` | Account settings page |
| POST | `/account/password` | Change password (re-wraps private keys) |
| POST | `/account/2fa/setup` | Generate TOTP secret and show QR code |
| POST | `/account/2fa/enable` | Verify and enable TOTP |
| POST | `/account/2fa/disable` | Disable TOTP (requires password) |
| GET/POST | `/recover` | Reset password with recovery key |

**Proof:** `app/routes/auth.py:152-449`

### Document Routes (`documents` blueprint, prefix: `/`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Dashboard: "My Documents" and "Shared with me" |
| GET/POST | `/upload` | Upload a new document (encrypted in memory) |
| GET | `/documents/<doc_id>` | View document detail + integrity status |
| GET | `/documents/<doc_id>/download` | Download decrypted document (blocked if tampered) |
| POST | `/documents/<doc_id>/edit` | Upload new version (owner or editor) |
| POST | `/documents/<doc_id>/delete` | Delete document, all keys, and ACL entries |

**Proof:** `app/routes/documents.py:84-186`

### Sharing Routes (`sharing` blueprint, prefix: `/`)

| Method | Path | Purpose |
|---|---|---|
| POST | `/documents/<doc_id>/share` | Share document with another user (viewer/editor + expiry) |
| POST | `/documents/<doc_id>/revoke` | Revoke access; optional hard revoke (key rotation) |
| POST | `/documents/<doc_id>/rotate` | Rotate DEK without removing anyone |
| POST | `/documents/<doc_id>/link` | Create a signed 15-minute share link |
| GET | `/s/<token>` | Open a share link (requires login + ACL) |

**Proof:** `app/routes/sharing.py:51-163`

### Admin Routes (`admin` blueprint, prefix: `/admin`)

| Method | Path | Purpose |
|---|---|---|
| GET | `/admin/` | User list + suspicious activity + active session count |
| POST | `/admin/users/<user_id>/lock` | Lock (disable) a user account |
| POST | `/admin/users/<user_id>/unlock` | Unlock a user account |
| GET | `/admin/audit` | Audit log viewer with filters (user, action, date, failures) |
| GET/POST | `/admin/audit/verify` | Recompute and verify the HMAC hash chain |

**Proof:** `app/routes/admin.py:30-138`

---

## 7. Main Flows

### Document Upload Flow

1. User submits a file via POST `/upload`
2. Flask enforces `MAX_CONTENT_LENGTH` (10 MB limit) before the route runs
3. `_read_upload()` reads the file fully into memory
4. Filename is sanitized via `werkzeug.utils.secure_filename`
5. `current_keys()` retrieves the user's Ed25519 private key from the in-memory keystore
6. `storage.create_document()`:
   - Generates a random UUID for the document ID and a separate UUID for the blob filename
   - Generates a fresh random DEK (256-bit)
   - Encrypts the document with AES-256-GCM using the DEK (document ID as AAD)
   - Writes ciphertext to `storage/<blob_uuid>.bin` atomically
   - Encrypts the filename with the DEK
   - Computes SHA-256 of the plaintext
   - Signs the hash with the user's Ed25519 private key
   - Wraps the DEK to the owner's X25519 public key (ECIES)
   - Creates `Document`, `DocumentACL` (owner role), and `WrappedKey` rows
   - Commits to database
7. Audit event `UPLOAD` is logged
8. User is redirected to the document detail page

**Proof:** `app/routes/documents.py:111-126`, `app/storage.py:67-97`

### Document View/Download Flow

1. Request hits `@authorize("read")` decorator
2. The decorator loads the document and the user's ACL row; returns 404 if no access
3. `current_keys()` gets the user's X25519 private key from the keystore
4. `storage.get_dek()` unwraps the user's copy of the DEK
5. `storage.open_document()` runs three integrity checks:
   - **AES-GCM tag**: decrypts the blob; rejects if tampered
   - **SHA-256**: compares plaintext hash against the recorded hash
   - **Ed25519 signature**: verifies the signer's signature over the hash
6. If any check fails: `INTEGRITY_FAIL` logged, page shows "TAMPERED", download returns 409
7. If all pass: plaintext is returned (for download) or previewed (for text files)
8. `VIEW` or `DOWNLOAD` event is logged
9. Response includes `Cache-Control: no-store` so decrypted content is not cached

**Proof:** `app/routes/documents.py:50-80`, `app/storage.py:129-155`

### Login Flow

1. User submits email + password to POST `/login`
2. Rate limiter checks per-IP limit (10/minute)
3. If email not found: a dummy Argon2id hash is verified (to equalize timing), `LOGIN_FAIL` logged, generic error returned
4. If account is locked: password is not checked (prevents continued guessing), `LOGIN_FAIL` logged
5. `crypto.verify_password()` checks the Argon2id hash
6. If wrong: `failed_attempts` incremented; if >= 5, account locked for 15 minutes; `LOGIN_FAIL` logged
7. If correct: KEK is derived from password + stored salt; private keys are unwrapped from the database
8. If TOTP is enabled: keys are stored in a pending keystore entry; user redirected to `/login/2fa`
   - User enters 6-digit code; code is verified against current/adjacent time steps; replay blocked by tracking `totp_last_step`
9. `_complete_login()`: clears old session, creates new session ID (session fixation defense), stores key entry ID in session, calls `login_user()`, logs `LOGIN_OK`
10. User is redirected to the dashboard (or the `next` URL if safe)

**Proof:** `app/routes/auth.py:190-268`

### Session Lifecycle

- On every request, `enforce_live_session()` runs:
  - Checks if the keystore has a valid, non-expired entry for the session ID
  - If idle > 15 minutes, or account locked, or keystore entry missing: keys are wiped, user is logged out
- On logout: keys are wiped from memory via `keystore.destroy()`
- On server restart: all keys are lost (memory-only), all sessions end

**Proof:** `app/__init__.py:67-94`, `app/keystore.py:60-76`

---

## 8. Authentication and Security

### Authentication

| Feature | Implementation | Proof |
|---|---|---|
| Password hashing | Argon2id (m=64 MiB, t=3, p=2) | `app/crypto.py:53-58, 201-219` |
| Brute-force protection | 5 failures = 15-minute lockout + per-IP rate limit (10/min) | `app/config.py:39-43`, `app/routes/auth.py:96-108` |
| Timing attack prevention | Dummy hash verified for unknown emails | `app/routes/auth.py:43-44, 204-206` |
| Session management | Random 256-bit session ID; regenerated on every login | `app/keystore.py:46-57` |
| Idle timeout | 15-minute inactivity wipes keys and ends session | `app/config.py:35`, `app/__init__.py:67-94` |
| TOTP 2FA | Optional; replay-protected by tracking last time step | `app/routes/auth.py:130-146` |
| Recovery key | 160-bit random key shown once at registration; wraps a second copy of private keys | `app/crypto.py:181-190` |
| CSRF protection | Flask-WTF CSRF token required on every POST form | `app/extensions.py:15` |
| Session cookie | HttpOnly, SameSite=Strict, optional Secure flag for HTTPS | `app/config.py:31-34` |
| Session protection | Flask-Login "strong" mode: session dropped if IP/browser changes | `app/__init__.py:43` |
| Password policy | Minimum 10 characters, maximum 128 | `app/routes/auth.py:53-60` |

### Authorization (Roles)

**System roles (RBAC):**
- `admin` - Can manage users (lock/unlock), view audit log, verify chain. **Cannot read any document.**
- `user` - Can upload documents, manage their own documents.

**Document roles (DAC per document):**

| Role | read | edit | share | revoke | delete |
|---|---|---|---|---|---|
| owner | Yes | Yes | Yes | Yes | Yes |
| editor | Yes | Yes | No | No | No |
| viewer | Yes | No | No | No | No |

**Proof:** `app/authz.py:31-35`

### Cryptographic Design

```
password --Argon2id--> KEK --AES-256-GCM--> user's private keys  (at rest in DB)
random DEK --AES-256-GCM--> document                             (storage/*.bin)
DEK --X25519 + HKDF + AES-256-GCM--> one wrapped copy per user
SHA-256(plaintext) --Ed25519--> signature by uploader
```

Defence-in-depth: even if the ACL check has a bug, a user without a wrapped DEK cannot decrypt the document (enforced by cryptography).

**Proof:** `app/crypto.py:12-18`

### Security Headers

| Header | Value | Purpose |
|---|---|---|
| Content-Security-Policy | `default-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; form-action 'self'; base-uri 'self'` | Limits XSS damage |
| X-Content-Type-Options | `nosniff` | Prevents MIME sniffing |
| X-Frame-Options | `DENY` | Prevents clickjacking |
| Referrer-Policy | `no-referrer` | URLs contain document IDs |
| Cache-Control | `no-store` | Decrypted content not cached |

**Proof:** `app/__init__.py:97-111`

---

## 9. External Services

**There are no external services.** This project is entirely self-contained:

- No third-party APIs are called
- No payment integration
- No email sending
- No cloud storage (files stored locally in `storage/`)
- No CDN (Bootstrap CSS/JS bundled locally in `app/static/vendor/`)
- No external authentication providers (no OAuth, SAML, etc.)
- The application binds to `127.0.0.1` only and is not reachable from the network

**Proof:** `run.py:15`, `app/static/vendor/` (local Bootstrap files), no outbound HTTP calls anywhere in the codebase.

---

## 10. Setup

### Prerequisites

- Python 3.10 or newer (developed on 3.11)
- git

### Installation

```bash
# 1. Create and activate a virtual environment
python -m venv venv
# Windows:
venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Create .env from template
cp .env.example .env     # (or copy on Windows)

# 4. Generate secrets and paste into .env
python -c "import secrets; print('SECRET_KEY=' + secrets.token_hex(32)); print('AUDIT_KEY=' + secrets.token_hex(32))"
```

### Configuration (Environment Variables)

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Signs session cookies, CSRF tokens, and share links |
| `AUDIT_KEY` | HMAC key for the tamper-evident audit log hash chain |
| `SESSION_COOKIE_SECURE` | Set to `1` for HTTPS; keep `0` for local HTTP demos |

**Proof:** `.env.example:1-12`

The app **refuses to start** if `SECRET_KEY` or `AUDIT_KEY` is missing or still the placeholder value (`app/__init__.py:26-31`).

### Running

```bash
# Seed test data (fake accounts and documents)
python seed.py

# Start the server
python run.py
# Open http://127.0.0.1:5000
```

### Testing

```bash
python -m pytest -v
```

81 tests across 4 files. Tests use a temporary database and storage directory; they never touch `app.db` or `storage/`.

### Deployment

This project is designed for **local demonstration only** (binds to `127.0.0.1`, debug=False). For any other deployment:
- Use HTTPS and set `SESSION_COOKIE_SECURE=1`
- Use a production WSGI server (gunicorn, waitress) instead of Flask's built-in server
- Replace SQLite with PostgreSQL for concurrent access and proper `GRANT`-based audit protection
- The in-memory keystore and rate limiter assume a single server process

**Proof:** `run.py:8-9, 15`, `README.md:185-194`

---

## 11. Problems and Risks

### Security Risks

| Risk | Severity | Details | File |
|---|---|---|---|
| **Server sees plaintext in memory** | Medium | While a user is logged in, their private keys and any document they view exist in server RAM. A fully compromised server process can read them. | `app/keystore.py:15-16` |
| **Metadata not encrypted** | Low | File sizes, timestamps, ownership, and the sharing graph are stored in plaintext in the database. | `app/models.py:79-80` |
| **AUDIT_KEY in .env on same server** | Medium | If an attacker steals both the database and the `.env` file, they can rebuild a valid audit chain. Mitigation: export the chain head hash off-site regularly. | `app/audit.py:20-24` |
| **SQLite has no per-user grants** | Low | The append-only triggers on the audit table can be dropped by anyone with file access. The hash chain is the backup detection layer. | `app/audit.py:139-154` |
| **Single-process assumption** | Low | The in-memory keystore and rate limiter don't work across multiple processes/servers. | `app/keystore.py:42`, `app/config.py:42` |
| **No HTTPS in default setup** | Medium | Running on HTTP exposes session cookies and document content to network sniffing. The README warns about this. | `app/config.py:33-34` |

### Code Quality Issues

| Issue | Details | File |
|---|---|---|
| **No migration system** | Schema changes require dropping and recreating all tables, losing data. | `app/__init__.py:57` |
| **No logging framework** | Only the audit log exists; no application-level logging (e.g., Python `logging`). Debug/error diagnostics rely on console output. | N/A (absent) |
| **No input validation library** | Form validation is done manually in route handlers rather than using WTForms form classes. | `app/routes/auth.py:157-173` |
| **Dashboard decrypts all filenames** | The dashboard loads every document's DEK to decrypt its filename, which is O(n) cryptographic operations. Could be slow with many documents. | `app/routes/documents.py:86-108` |

### Missing Tests

| Gap | Details |
|---|---|
| **No frontend/UI tests** | No Selenium, Playwright, or similar browser testing. |
| **No load/performance tests** | The Argon2id cost and per-request decryption are intentionally expensive but untested at scale. |
| **No test for `make_report.py`** | The report generator script is not covered by any test. |
| **No test for demo scripts** | The 7 demo scripts in `demos/` are not tested in CI. |

### Suggested Improvements

1. **Add Alembic migrations** for schema evolution without data loss.
2. **Add Python `logging`** for application diagnostics alongside the security audit log.
3. **Use WTForms classes** for form validation instead of manual checks in routes.
4. **Cache decrypted filenames** in session to avoid re-decrypting on every dashboard load.
5. **Export the audit chain head** automatically to an off-site location.
6. **Add CSP nonce-based inline script** support if any JS is ever needed in templates.
7. **Implement account deletion** functionality (currently absent).
8. **Add Docker/Compose setup** for reproducible deployments.

---

## 12. New Developer Guide

### Files to Read First (in order)

1. **`README.md`** - Project overview, setup, test accounts, project layout.
2. **`app/config.py`** - All settings in one place; understand what's configurable.
3. **`app/models.py`** - The database schema; understand what data exists and what is encrypted.
4. **`app/crypto.py`** - The cryptographic design; this is the security core.
5. **`app/__init__.py`** - The app factory; how everything is wired together, session guard, security headers.
6. **`app/authz.py`** - The permission model; how `@authorize` works.
7. **`app/routes/auth.py`** - Login flow, registration, 2FA, session management.
8. **`app/routes/documents.py`** - Document upload/view/download; how encryption integrates with routes.
9. **`app/storage.py`** - How documents are stored, decrypted, shared, and integrity-checked.
10. **`app/audit.py`** - The hash-chained audit log.
11. **`tests/conftest.py`** - How the test suite is set up; shared fixtures.
12. **`seed.py`** - What test data exists and how it's created.

### Key Concepts to Understand

- **Envelope encryption**: Each document has its own DEK; the DEK is wrapped (encrypted) to each authorized user's public key.
- **Defence in depth**: Access is enforced by BOTH the ACL check AND cryptographic key availability. If one fails, the other still protects.
- **Private keys never leave memory**: They are unwrapped from the database at login, stored in a Python dict in RAM, and wiped on logout/timeout.
- **The admin cannot read documents**: This is by design (separation of duties). The admin has no wrapped DEK.

### Team Responsibilities

| Member | Layer | Files |
|---|---|---|
| Member A | Cryptography, storage, audit | `crypto.py`, `storage.py`, `audit.py`, `routes/documents.py` |
| Member B | Authentication, access control, UI, integration | `__init__.py`, `config.py`, `models.py`, `keystore.py`, `authz.py`, `routes/auth.py`, `routes/sharing.py`, `routes/admin.py`, templates, CSS |

**Proof:** File headers and `README.md:176-182`

---

## Quick Summary (10 lines)

1. **Architecture:** A monolithic, server-side rendered Flask application using the application factory pattern with four route blueprints (auth, documents, sharing, admin).
2. **Database:** SQLite with SQLAlchemy ORM; five tables: `users`, `documents`, `document_acl`, `wrapped_keys`, `audit_log`. No migration tool.
3. **Tech Stack:** Python 3.11, Flask 3.1.3, SQLAlchemy 2.0.44, pyca/cryptography 50.0.2, argon2-cffi 25.1.0, Bootstrap 5 (local), Jinja2 templates.
4. **Security Core:** Envelope encryption with per-document AES-256-GCM keys, per-user X25519/Ed25519 key pairs, and Argon2id password hashing.
5. **Access Control:** Hybrid RBAC (admin/user) + DAC per document (owner/editor/viewer), enforced by both ACL checks and cryptographic key availability.
6. **Integrity:** Three-layer verification on every access: AES-GCM tag, SHA-256 hash, Ed25519 signature.
7. **Audit:** HMAC-SHA256 hash-chained append-only log with SQLite triggers and admin verification UI.
8. **Authentication:** Argon2id hashing, brute-force lockout, rate limiting, optional TOTP 2FA, 15-minute idle timeout, session regeneration, CSRF protection.
9. **No external dependencies:** Fully self-contained; no third-party APIs, no CDN, no cloud services. Binds to localhost only.
10. **Designed for education:** A CS3002 course project with 81 tests and 7 attack demonstrations; not intended for production use.
