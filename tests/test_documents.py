"""
tests/test_documents.py  --  [Member A: Crypto & Storage]

Encrypted storage, integrity verification and key rotation, tested through
the real HTTP routes.
"""
from __future__ import annotations

import io

from app import crypto, storage
from app.extensions import db
from app.models import Document, DocumentACL, WrappedKey

from .conftest import audit_rows, share, upload

SECRET = b"FAKE-TOP-SECRET-CONTENT-0123456789"


def _doc(app, doc_id: str) -> Document:
    with app.app_context():
        doc = db.session.get(Document, doc_id)
        db.session.expunge_all()
        return doc


def _blob_data(world, doc_id: str) -> bytes | None:
    """Read the raw ciphertext from the in-memory blob store."""
    doc = _doc(world.app, doc_id)
    from .conftest import _blob_store
    return _blob_store.get(doc.blob_name)


# ---------------------------------------------------------------- at rest
def test_only_ciphertext_reaches_disk_and_database(world, as_user):
    doc_id = upload(as_user("alice@example.com"), "secret_plan_FAKE.txt", SECRET)

    blob = _blob_data(world, doc_id)
    assert blob is not None
    assert SECRET not in blob
    assert len(blob) == crypto.NONCE_LEN + len(SECRET) + crypto.TAG_LEN   # nonce|ct|tag only

    # Nothing in the raw database file is readable.
    raw_db = (world.folder / "test.db").read_bytes()
    assert SECRET not in raw_db
    assert b"secret_plan_FAKE" not in raw_db          # filename is encrypted too
    assert b"Test@12345" not in raw_db                # password is only hashed


def test_blob_name_is_not_the_document_id(world, as_user):
    doc_id = upload(as_user("alice@example.com"))
    assert _doc(world.app, doc_id).blob_name != doc_id


def test_download_returns_original_and_is_not_cached(as_user):
    alice = as_user("alice@example.com")
    doc_id = upload(alice, "report_FAKE.txt", SECRET)
    response = alice.get(f"/documents/{doc_id}/download")
    assert response.status_code == 200
    assert response.data == SECRET
    assert response.headers["Cache-Control"] == "no-store"
    assert "attachment" in response.headers["Content-Disposition"]
    assert "report_FAKE.txt" in response.headers["Content-Disposition"]


def test_detail_page_shows_integrity_verified(as_user):
    alice = as_user("alice@example.com")
    doc_id = upload(alice, "ok_FAKE.txt", SECRET)
    page = alice.get(f"/documents/{doc_id}")
    assert page.status_code == 200
    assert b"Integrity verified" in page.data and b"TAMPERED" not in page.data


def test_filename_is_sanitised(world, as_user):
    alice = as_user("alice@example.com")
    doc_id = upload(alice, "../../evil<script>.txt", SECRET)
    page = alice.get(f"/documents/{doc_id}")
    assert b"<script>" not in page.data and b"../" not in page.data


def test_empty_upload_is_rejected(as_user):
    response = as_user("alice@example.com").post(
        "/upload", data={"file": (io.BytesIO(b""), "empty.txt")},
        content_type="multipart/form-data")
    assert response.status_code == 400


# ---------------------------------------------------------------- tampering
def test_flipped_byte_in_blob_is_detected(world, as_user):
    alice = as_user("alice@example.com")
    doc_id = upload(alice, "tamper_FAKE.txt", SECRET)
    from .conftest import _blob_store
    blob_name = _doc(world.app, doc_id).blob_name
    data = bytearray(_blob_store[blob_name])
    data[20] ^= 0xFF
    _blob_store[blob_name] = bytes(data)

    page = alice.get(f"/documents/{doc_id}")
    assert b"TAMPERED" in page.data and b"Integrity verified" not in page.data

    download = alice.get(f"/documents/{doc_id}/download")
    assert download.status_code == 409            # tampered content is never served
    assert SECRET not in download.data

    failures = [r for r in audit_rows(world.app, "INTEGRITY_FAIL") if r.doc_id == doc_id]
    assert len(failures) >= 2 and "AES-GCM" in failures[0].details


def test_swapping_two_blobs_is_detected(world, as_user):
    """An attacker with storage access replaces one encrypted blob with another."""
    alice = as_user("alice@example.com")
    first, second = upload(alice, "a_FAKE.txt", b"AAAA"), upload(alice, "b_FAKE.txt", b"BBBB")
    from .conftest import _blob_store
    name_a = _doc(world.app, first).blob_name
    name_b = _doc(world.app, second).blob_name
    _blob_store[name_a] = _blob_store[name_b]
    assert alice.get(f"/documents/{first}/download").status_code == 409


def test_changed_hash_in_database_is_detected(world, as_user):
    alice = as_user("alice@example.com")
    doc_id = upload(alice, "hash_FAKE.txt", SECRET)
    with world.app.app_context():
        db.session.get(Document, doc_id).sha256 = "0" * 64
        db.session.commit()
    assert b"SHA-256 hash does not match" in alice.get(f"/documents/{doc_id}").data


def test_forged_signer_is_detected(world, as_user):
    """Database attacker claims that bob signed alice's document."""
    alice = as_user("alice@example.com")
    doc_id = upload(alice, "signer_FAKE.txt", SECRET)
    with world.app.app_context():
        db.session.get(Document, doc_id).signed_by = world.ids["users"]["bob"]
        db.session.commit()
    assert b"Ed25519 signature is not valid" in alice.get(f"/documents/{doc_id}").data


def test_missing_blob_is_reported(world, as_user):
    alice = as_user("alice@example.com")
    doc_id = upload(alice, "gone_FAKE.txt", SECRET)
    from .conftest import _blob_store
    blob_name = _doc(world.app, doc_id).blob_name
    _blob_store.pop(blob_name, None)
    assert b"TAMPERED" in alice.get(f"/documents/{doc_id}").data


# ---------------------------------------------------------------- lifecycle
def test_delete_removes_blob_keys_and_acl(world, as_user):
    alice = as_user("alice@example.com")
    doc_id = upload(alice, "delete_FAKE.txt", SECRET)
    share(alice, doc_id, "bob@example.com")
    from .conftest import _blob_store
    blob_name = _doc(world.app, doc_id).blob_name
    assert blob_name in _blob_store

    assert alice.post(f"/documents/{doc_id}/delete").status_code == 302
    assert blob_name not in _blob_store
    with world.app.app_context():
        assert db.session.get(Document, doc_id) is None
        assert db.session.query(WrappedKey).filter_by(doc_id=doc_id).count() == 0
        assert db.session.query(DocumentACL).filter_by(doc_id=doc_id).count() == 0
    assert alice.get(f"/documents/{doc_id}").status_code == 404


def test_editor_upload_is_signed_by_editor(world, as_user):
    alice, bob = as_user("alice@example.com"), as_user("bob@example.com")
    doc_id = upload(alice, "edit_FAKE.txt", b"version 1")
    share(alice, doc_id, "bob@example.com", role="editor")

    response = bob.post(f"/documents/{doc_id}/edit",
                        data={"file": (io.BytesIO(b"version 2 by bob"), "x.txt")},
                        content_type="multipart/form-data")
    assert response.status_code == 302
    assert _doc(world.app, doc_id).signed_by == world.ids["users"]["bob"]
    assert alice.get(f"/documents/{doc_id}/download").data == b"version 2 by bob"
    assert b"Integrity verified" in alice.get(f"/documents/{doc_id}").data


def test_hard_revoke_rotates_the_dek(world, as_user):
    """After rotation, a DEK saved earlier decrypts nothing on the server."""
    alice = as_user("alice@example.com")
    doc_id = upload(alice, "rotate_FAKE.txt", SECRET)
    share(alice, doc_id, "bob@example.com")
    share(alice, doc_id, "carol@example.com", role="editor")

    with world.app.app_context():
        doc = db.session.get(Document, doc_id)
        users = world.ids["users"]
        from app.models import User
        import seed
        bob_x_private, _ = seed.unlock_keys(db.session.get(User, users["bob"]), seed.TEST_PASSWORD)
        stolen_dek = storage.get_dek(doc, users["bob"], bob_x_private)   # bob saves the DEK
        old_blob_name = doc.blob_name
        assert stolen_dek is not None

    response = alice.post(f"/documents/{doc_id}/revoke",
                          data={"user_id": world.ids["users"]["bob"], "hard": "1"})
    assert response.status_code == 302

    with world.app.app_context():
        doc = db.session.get(Document, doc_id)
        assert doc.blob_name != old_blob_name
        from .conftest import _blob_store
        assert old_blob_name not in _blob_store
        result = storage.open_document(doc, stolen_dek)
        assert result.ok is False and result.plaintext is None      # old key is useless
        assert db.session.query(WrappedKey).filter_by(doc_id=doc_id).count() == 2

    # The owner and the remaining editor still read it; the filename survived.
    assert alice.get(f"/documents/{doc_id}/download").data == SECRET
    carol = as_user("carol@example.com")
    assert carol.get(f"/documents/{doc_id}/download").data == SECRET
    assert b"rotate_FAKE.txt" in carol.get(f"/documents/{doc_id}").data
    assert as_user("bob@example.com").get(f"/documents/{doc_id}").status_code == 404


def test_delete_blob_sends_http_delete_with_json_body(app):
    """Regression: httpx.delete() does not accept json=; we must use
    client.request('DELETE', ...) so the prefixes payload is sent."""
    from importlib import reload
    from unittest.mock import patch, MagicMock
    import uuid
    import app.storage as _st

    reload(_st)
    try:
        blob_id = str(uuid.uuid4())
        mock_response = MagicMock(status_code=200)
        mock_client = MagicMock()
        mock_client.request.return_value = mock_response
        mock_client.is_closed = False

        with app.app_context():
            app.config["SUPABASE_URL"] = "https://test.supabase.co"
            app.config["SUPABASE_SERVICE_KEY"] = "fake-key"
            with patch.object(_st, "_http", mock_client):
                _st.delete_blob(blob_id)
                mock_client.request.assert_called_once()
                args, kwargs = mock_client.request.call_args
                assert args[0] == "DELETE"
                assert "/storage/v1/object/documents" in args[1]
                assert kwargs["json"] == {"prefixes": [f"{blob_id}.bin"]}
    finally:
        _st._http = None
        from .conftest import _install_blob_mocks
        _install_blob_mocks()


def test_blob_path_rejects_traversal(app):
    import pytest
    with app.app_context():
        with pytest.raises(ValueError):
            storage.read_blob("../../app")
