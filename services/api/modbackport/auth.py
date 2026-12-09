from datetime import datetime, timedelta
from hashlib import sha256
import secrets
from typing import Annotated
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from .config import COOKIE_SECURE, PUBLIC_ORIGIN, REDIS_URL, SESSION_HOURS
from .db import Session, now
from .errors import ApiError
from .models import LoginSession, User

router = APIRouter()
COOKIE = "modbackport_session"
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_urlsafe(32))
limiter = Redis.from_url(REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
RATE_SCRIPT = "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]); end; return n"


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class Account(BaseModel):
    id: UUID
    email: str
    created_at: datetime


def digest(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def origin(request: Request) -> None:
    if request.headers.get("origin") != PUBLIC_ORIGIN:
        raise ApiError(403, "origin_rejected", "The request origin was rejected.")


def rate_limit(action: str, identifier: str, maximum: int, seconds: int = 60) -> None:
    try:
        count = limiter.eval(RATE_SCRIPT, 1, f"modbackport:rate:{action}:{digest(identifier)}", seconds)
    except RedisError:
        raise ApiError(503, "rate_limit_unavailable", "Try again shortly.") from None
    if count > maximum:
        raise ApiError(429, "rate_limited", "Try again shortly.", {"Retry-After": str(seconds)})


def remote(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def current_user(request: Request) -> Account:
    token = request.cookies.get(COOKIE, "")
    if len(token) == 43:
        with Session() as db:
            user = db.scalar(
                select(User).join(LoginSession, LoginSession.user_id == User.id).where(
                    LoginSession.token_digest == digest(token),
                    LoginSession.revoked_at.is_(None),
                    LoginSession.expires_at > now(),
                )
            )
            if user:
                return account(user)
    raise ApiError(401, "authentication_required", "Sign in to continue.")


def account(user: User) -> Account:
    return Account(id=user.id, email=user.email, created_at=user.created_at)


Owner = Annotated[Account, Depends(current_user)]


def issue(db, user: User, request: Request) -> str:
    revoke(db, request)
    token = secrets.token_urlsafe(32)
    db.add(LoginSession(user_id=user.id, token_digest=digest(token), expires_at=now() + timedelta(hours=SESSION_HOURS)))
    return token


def revoke(db, request: Request) -> None:
    token = request.cookies.get(COOKIE, "")
    if len(token) == 43:
        db.execute(update(LoginSession).where(LoginSession.token_digest == digest(token)).values(revoked_at=now()))


def set_cookie(response: Response, token: str) -> None:
    response.set_cookie(COOKIE, token, max_age=SESSION_HOURS * 3600, httponly=True, secure=COOKIE_SECURE, samesite="lax")


@router.post("/auth/register", status_code=201, dependencies=[Depends(origin)])
def register(data: Credentials, request: Request, response: Response) -> Account:
    rate_limit("register-ip", remote(request), 30)
    with Session.begin() as db:
        user = User(email=str(data.email).casefold(), password_hash=hasher.hash(data.password))
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            raise ApiError(409, "registration_failed", "The account could not be created.") from None
        token = issue(db, user, request)
    set_cookie(response, token)
    return account(user)


@router.post("/auth/login", dependencies=[Depends(origin)])
def login(data: Credentials, request: Request, response: Response) -> Account:
    email = str(data.email).casefold()
    rate_limit("login-ip", remote(request), 60)
    rate_limit("login-account", email, 8)
    with Session.begin() as db:
        user = db.scalar(select(User).where(User.email == email))
        try:
            hasher.verify(user.password_hash if user else dummy_hash, data.password)
        except VerifyMismatchError:
            raise ApiError(401, "invalid_credentials", "Email or password is incorrect.") from None
        if user is None:
            raise ApiError(401, "invalid_credentials", "Email or password is incorrect.")
        if hasher.check_needs_rehash(user.password_hash):
            user.password_hash = hasher.hash(data.password)
        token = issue(db, user, request)
    set_cookie(response, token)
    return account(user)


@router.post("/auth/logout", status_code=204, dependencies=[Depends(origin)])
def logout(request: Request, response: Response) -> None:
    with Session.begin() as db:
        revoke(db, request)
    response.delete_cookie(COOKIE, httponly=True, secure=COOKIE_SECURE, samesite="lax")


@router.get("/account")
def get_account(owner: Owner) -> Account:
    return owner
