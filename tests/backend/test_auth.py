"""Telegram initData validation and session token tests (criterion 4)."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest

from app.security.initdata import InitDataError, validate_init_data
from app.security.session import SessionError, SessionManager
from tests.conftest import TEST_BOT_TOKEN, make_user, sign_init_data


def _fields(uid: int = 42, auth_date: int | None = None, **extra) -> dict[str, str]:
    fields = {
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
        "query_id": "AAHtest",
        "user": json.dumps({"id": uid, "first_name": "سارا", "language_code": "fa"},
                           separators=(",", ":"), ensure_ascii=False),
    }
    fields.update(extra)
    return fields


def test_valid_init_data_succeeds():
    identity = validate_init_data(sign_init_data(TEST_BOT_TOKEN, _fields()), TEST_BOT_TOKEN)
    assert identity.user_id == 42
    assert identity.first_name == "سارا"


def test_altered_user_fails():
    raw = make_user(42)
    tampered = raw.replace("42", "43")  # changes signed payload, keeps old hash
    with pytest.raises(InitDataError) as exc:
        validate_init_data(tampered, TEST_BOT_TOKEN)
    assert exc.value.code == "bad_signature"


def test_wrong_token_fails():
    raw = make_user(42)
    with pytest.raises(InitDataError):
        validate_init_data(raw, "999:AAotherTokenForThisTestOnly_000000000")


def test_duplicate_fields_rejected():
    fields = _fields()
    correct = sign_init_data(TEST_BOT_TOKEN, fields)
    # Append a duplicate auth_date with a different value.
    raw = correct + "&" + urlencode({"auth_date": str(int(time.time()) + 10)})
    with pytest.raises(InitDataError) as exc:
        validate_init_data(raw, TEST_BOT_TOKEN)
    assert exc.value.code == "duplicate_key"


def test_stale_auth_date_rejected():
    old = int(time.time()) - 90_000
    with pytest.raises(InitDataError) as exc:
        validate_init_data(sign_init_data(TEST_BOT_TOKEN, _fields(auth_date=old)),
                           TEST_BOT_TOKEN, max_age_seconds=3600)
    assert exc.value.code == "expired"


def test_future_auth_date_rejected():
    future = int(time.time()) + 3600
    with pytest.raises(InitDataError) as exc:
        validate_init_data(sign_init_data(TEST_BOT_TOKEN, _fields(auth_date=future)),
                           TEST_BOT_TOKEN)
    assert exc.value.code == "future_auth_date"


def test_missing_init_data_rejected():
    for empty in (None, "", "   "):
        with pytest.raises(InitDataError):
            validate_init_data(empty, TEST_BOT_TOKEN)


def test_missing_hash_rejected():
    raw = "auth_date=1&user=%7B%22id%22%3A42%7D"
    with pytest.raises(InitDataError):
        validate_init_data(raw, TEST_BOT_TOKEN)


def test_bad_hash_format_rejected():
    fields = _fields()
    raw = sign_init_data(TEST_BOT_TOKEN, fields)
    bad = raw[:-4] + "zzzz"
    with pytest.raises(InitDataError):
        validate_init_data(bad, TEST_BOT_TOKEN)


def test_user_id_derived_only_from_signed_payload():
    raw = sign_init_data(TEST_BOT_TOKEN, _fields(uid=777))
    identity = validate_init_data(raw, TEST_BOT_TOKEN)
    assert identity.user_id == 777


# -------------------------------------------------------------------- session
def test_session_issue_and_verify():
    mgr = SessionManager(b"y" * 48, ttl_seconds=3600)
    token, exp = mgr.issue(1, 111)
    claims = mgr.verify(token)
    assert claims.user_id == 1 and claims.telegram_user_id == 111
    assert exp > time.time()


def test_session_tampering_fails():
    mgr = SessionManager(b"y" * 48)
    token, _ = mgr.issue(1, 111)
    parts = token.split(".")
    forged_payload = parts[1][:-1] + ("A" if parts[1][-1] != "A" else "B")
    with pytest.raises(SessionError):
        mgr.verify(f"{parts[0]}.{forged_payload}.{parts[2]}")
    with pytest.raises(SessionError):
        mgr.verify(token + "x")


def test_session_expiry_enforced():
    mgr = SessionManager(b"y" * 48, ttl_seconds=1)
    token, _ = mgr.issue(1, 111, now=int(time.time()) - 10)
    with pytest.raises(SessionError) as exc:
        mgr.verify(token)
    assert exc.value.code == "expired"


def test_session_wrong_secret_fails():
    a = SessionManager(b"a" * 48)
    b = SessionManager(b"b" * 48)
    token, _ = a.issue(1, 111)
    with pytest.raises(SessionError):
        b.verify(token)


def test_no_secret_leak_in_docs():
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    needle = TEST_BOT_TOKEN
    for path in list(root.rglob("*.md")) + list(root.rglob("*.txt")):
        if "tests" in path.parts:
            continue
        assert needle not in path.read_text(encoding="utf-8", errors="ignore"), path


def test_hmac_constant_time_comparison_used():
    import inspect
    from app.security import initdata
    src = inspect.getsource(initdata)
    assert "compare_digest" in src
    assert "hashlib.sha256" in src or "sha256" in src
