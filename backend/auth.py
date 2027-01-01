"""
ReturnSense Backend — JWT Authentication & Server-Side RBAC (AC-04 & AC-11)
- Unauthenticated requests -> HTTP 401
- Wrong-role requests (non-approver calling approve/reject) -> HTTP 403
"""
import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from backend.config import settings
from backend.db import get_conn

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)


def hash_password(password: str) -> str:
    salt = "returnsense-local-salt-v1"
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()


def verify_password(plain_password: str, stored_hash: str) -> bool:
    return hash_password(plain_password) == stored_hash


def authenticate_user(email: str, password: str) -> dict[str, Any] | None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT user_id, email, full_name, password_hash, role, is_active FROM users WHERE lower(email) = lower(%s)",
                (email.strip(),),
            )
            row = cur.fetchone()
    if not row:
        return None
    user_id, u_email, full_name, pw_hash, role, is_active = row
    if not is_active or not verify_password(password, pw_hash):
        return None
    return {"user_id": user_id, "email": u_email, "full_name": full_name, "role": role}


def create_access_token(user: dict[str, Any]) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": user["email"],
        "role": user["role"],
        "full_name": user["full_name"],
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def get_current_user(token: str | None = Depends(oauth2_scheme)) -> dict[str, Any]:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return {
        "email": payload.get("sub"),
        "role": payload.get("role"),
        "full_name": payload.get("full_name"),
    }


def require_approver(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if user.get("role") != "approver":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Category Manager (approver) role required for this action.",
        )
    return user
