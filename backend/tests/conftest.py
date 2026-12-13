"""Shared auth helpers: a local EC key plays Supabase's JWT signing key."""

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.core import security
from app.core.config import Settings

URL = "http://supabase.test"
KEY = ec.generate_private_key(ec.SECP256R1())  # plays Supabase's signing key
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())  # an attacker's key


def fake_settings() -> Settings:
    return Settings(
        _env_file=None, supabase_url=URL, tool_webhook_secret="s3cret", database_backend="memory"
    )


def make_token(key=KEY, algorithm="ES256", **overrides) -> str:
    now = int(time.time())
    claims = {
        "sub": "user-1",
        "email": "owner@example.test",
        "aud": "authenticated",
        "iss": f"{URL}/auth/v1",
        "iat": now,
        "exp": now + 3600,
    } | overrides
    return jwt.encode(claims, key, algorithm=algorithm)


@pytest.fixture
def trust_test_key(monkeypatch):
    """Make get_current_user verify tokens with KEY instead of fetching JWKS."""
    monkeypatch.setattr(security, "_signing_key", lambda token, s: KEY.public_key())
