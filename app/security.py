from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import get_settings

# bcrypt only looks at the first 72 bytes, so longer passwords are rejected
# at the schema level instead of being silently truncated.
MAX_PASSWORD_BYTES = 72


def hash_password(password: str) -> str:
    data = password.encode("utf-8")
    if len(data) > MAX_PASSWORD_BYTES:
        raise ValueError("Password is too long")
    return bcrypt.hashpw(data, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    data = password.encode("utf-8")
    if len(data) > MAX_PASSWORD_BYTES:
        return False
    try:
        return bcrypt.checkpw(data, password_hash.encode("utf-8"))
    except ValueError:
        return False


# A real hash to compare against when the email doesn't exist, so failed
# logins take the same time whether or not the account exists.
_DUMMY_HASH = bcrypt.hashpw(b"timing-equalizer", bcrypt.gensalt()).decode("utf-8")


def verify_password_dummy() -> None:
    bcrypt.checkpw(b"not-the-password", _DUMMY_HASH.encode("utf-8"))


def _encode(payload: dict, expires_in: timedelta) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {**payload, "iat": now, "exp": now + expires_in}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str, expected_type: str) -> dict | None:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None
    if payload.get("type") != expected_type:
        return None
    return payload


def create_access_token(user_id: int) -> str:
    settings = get_settings()
    return _encode(
        {"sub": str(user_id), "type": "access"},
        timedelta(minutes=settings.access_token_expire_minutes),
    )


def create_download_token(user_id: int, note_id: int) -> str:
    """Short-lived token that lets a browser open one note file without auth headers."""
    settings = get_settings()
    return _encode(
        {"sub": str(user_id), "note_id": note_id, "type": "download"},
        timedelta(minutes=settings.download_token_expire_minutes),
    )
