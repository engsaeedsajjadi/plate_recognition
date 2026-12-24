"""Password hashing, access/refresh tokens and encryption of stored secrets."""

from __future__ import annotations

import base64
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import Settings

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))
_ALGORITHM = "HS256"
_ISSUER = "anpr-api"
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_LENGTH = 128


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Constant-work check: an unknown user costs the same as a wrong password."""
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def _signing_key(settings: Settings) -> bytes:
    return hashlib.sha256(b"anpr-jwt:" + settings.secret_key.get_secret_value().encode()).digest()


def create_access_token(settings: Settings, user_id: uuid.UUID, family_id: uuid.UUID) -> str:
    now = datetime.now(UTC)
    claims = {
        "iss": _ISSUER,
        "sub": str(user_id),
        "sid": str(family_id),
        "iat": now,
        "exp": now + timedelta(seconds=settings.access_token_ttl_s),
    }
    return jwt.encode(claims, _signing_key(settings), algorithm=_ALGORITHM)


def decode_access_token(settings: Settings, token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Return ``(user_id, session_family_id)`` or None for any invalid or expired token."""
    try:
        claims = jwt.decode(
            token,
            _signing_key(settings),
            algorithms=[_ALGORITHM],
            issuer=_ISSUER,
            options={"require": ["exp", "iat", "sub", "sid", "iss"]},
        )
        return uuid.UUID(claims["sub"]), uuid.UUID(claims["sid"])
    except (jwt.PyJWTError, ValueError, TypeError):
        return None


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _fernet(settings: Settings) -> Fernet:
    configured = settings.encryption_key.get_secret_value() if settings.encryption_key else ""
    material = configured or settings.secret_key.get_secret_value()
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"anpr", info=b"stored-secrets").derive(
        material.encode()
    )
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(settings: Settings, value: str) -> str:
    return _fernet(settings).encrypt(value.encode()).decode()


def decrypt_secret(settings: Settings, token: str) -> str | None:
    try:
        return _fernet(settings).decrypt(token.encode()).decode()
    except InvalidToken:
        return None
