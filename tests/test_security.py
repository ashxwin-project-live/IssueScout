from starlette.requests import Request
from fastapi import HTTPException
import pytest
from cryptography.fernet import Fernet
from app.core.security import encrypt_token, decrypt_token, require_csrf


def test_github_token_round_trip_uses_encryption_key(monkeypatch):
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode())
    encrypted = encrypt_token("gho-example-secret")
    assert encrypted != "gho-example-secret"
    assert decrypt_token(encrypted) == "gho-example-secret"


def test_csrf_rejects_missing_or_mismatched_token():
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/mutate",
        "headers": [],
        "session": {"csrf": "expected"},
        "query_string": b"",
        "server": ("test", 80),
        "client": ("test", 1),
        "scheme": "http",
    }
    request = Request(scope)
    with pytest.raises(HTTPException) as error:
        require_csrf(request)
    assert error.value.status_code == 403
    request = Request({**scope, "headers": [(b"x-csrf-token", b"wrong")]})
    with pytest.raises(HTTPException) as error:
        require_csrf(request)
    assert error.value.status_code == 403
    request = Request({**scope, "headers": [(b"x-csrf-token", b"expected")]})
    require_csrf(request)
