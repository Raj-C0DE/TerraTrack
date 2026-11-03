from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_db
from .models import AdminUser, Device

password_hash = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)


def hash_secret(secret: str) -> str:
    return password_hash.hash(secret)


def verify_secret(secret: str, hashed: str) -> bool:
    return password_hash.verify(secret, hashed)


def new_device_key() -> str:
    return f"ttk_{token_urlsafe(32)}"


def create_access_token(subject: str) -> tuple[str, int]:
    settings = get_settings()
    expires = timedelta(minutes=settings.jwt_expire_minutes)
    now = datetime.now(UTC)
    payload = {"sub": subject, "iat": now, "exp": now + expires, "scope": "admin"}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256"), int(expires.total_seconds())


async def require_admin(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminUser:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin token required")
    try:
        payload = jwt.decode(credentials.credentials, get_settings().jwt_secret, algorithms=["HS256"])
        subject = payload.get("sub")
        if payload.get("scope") != "admin" or not subject:
            raise ValueError
    except (JWTError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin token")
    admin = await db.scalar(select(AdminUser).where(AdminUser.email == subject, AdminUser.is_active.is_(True)))
    if not admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin account unavailable")
    return admin


async def require_device(
    db: Annotated[AsyncSession, Depends(get_db)],
    x_device_api_key: Annotated[str | None, Header()] = None,
) -> Device:
    if not x_device_api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Device API key required")
    # The prefix is a lookup hint; the full secret is always verified with Argon2.
    prefix = x_device_api_key[:16]
    devices = (await db.scalars(select(Device).where(Device.api_key_prefix == prefix))).all()
    for device in devices:
        if verify_secret(x_device_api_key, device.api_key_hash):
            return device
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid device API key")


async def require_registration_token(
    x_registration_token: Annotated[str | None, Header()] = None,
) -> None:
    if x_registration_token != get_settings().device_registration_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Registration token required")
