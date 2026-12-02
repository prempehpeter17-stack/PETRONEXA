"""Hardened password hashing (PBKDF2-HMAC-SHA256 600k iterations), policy checks, rate limiting, and JWT helpers."""
import hashlib
import hmac
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional
from jose import jwt
from config import settings

ALGORITHM = settings.jwt_algorithm
ACCESS_TOKEN_EXPIRE_MINUTES = settings.access_token_expire_minutes
PBKDF2_ITERATIONS = 600_000

_FAILED_LOGINS: dict[str, list[float]] = defaultdict(list)


def validate_password_strength(password: str) -> tuple[bool, str]:
    """Enforce strong password complexity policy."""
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if len(password) > 128:
        return False, "Password must not exceed 128 characters."
    if not re.search(r"[A-Z]", password):
        return False, "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return False, "Password must include at least one lowercase letter."
    if not re.search(r"\d", password):
        return False, "Password must include at least one number."
    return True, "OK"


def check_rate_limit(identifier: str) -> tuple[bool, int]:
    """Check if login identifier is temporarily locked out due to repeated failed attempts."""
    key = identifier.strip().lower()
    now = time.time()
    window = settings.lockout_seconds
    attempts = [t for t in _FAILED_LOGINS[key] if now - t < window]
    _FAILED_LOGINS[key] = attempts
    if len(attempts) >= settings.max_login_attempts:
        retry_after = int(window - (now - attempts[0])) + 1
        return False, retry_after
    return True, 0


def record_failed_login(identifier: str) -> None:
    _FAILED_LOGINS[identifier.strip().lower()].append(time.time())


def clear_failed_logins(identifier: str) -> None:
    _FAILED_LOGINS.pop(identifier.strip().lower(), None)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        parts = hashed_password.split("$")
        if len(parts) == 3 and parts[0] == "pbkdf2_sha256":
            _, salt_hex, hash_hex = parts
            iterations = PBKDF2_ITERATIONS
        elif len(parts) == 2 and not hashed_password.startswith("$"):
            salt_hex, hash_hex = parts
            iterations = 100_000
        else:
            return False
        salt = bytes.fromhex(salt_hex)
        expected_hash = bytes.fromhex(hash_hex)
        new_hash = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(new_hash, expected_hash)
    except (ValueError, TypeError):
        return False


def get_password_hash(password: str) -> str:
    salt = os.urandom(32)
    hash_bytes = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${salt.hex()}${hash_bytes.hex()}"


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "iat": now, "iss": settings.app_name})
    return jwt.encode(to_encode, settings.secret, algorithm=ALGORITHM)
