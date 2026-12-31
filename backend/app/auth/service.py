from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from threading import BoundedSemaphore
from typing import Any
from uuid import UUID, uuid4

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException, Request
from pwdlib import PasswordHash
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import Connection, RowMapping, text

from app.core.db import build_engine
from app.core.settings import Settings


def digest(value: str) -> bytes:
    return sha256(value.encode()).digest()


def audit(db: Connection, action: str, uid: UUID | None, outcome: str = "ok") -> None:
    db.execute(
        text("""INSERT INTO auth_audit(user_id,action,outcome,trace)
        VALUES(:uid,:action,:outcome,:trace)"""),
        {"uid": uid, "action": action, "outcome": outcome, "trace": uuid4()},
    )


def one(db: Connection, sql: str, **args: Any) -> RowMapping | None:
    return db.execute(text(sql), args).mappings().one_or_none()


class Auth:
    def __init__(self, settings: Settings):
        if not settings.auth_database_url or not settings.redis_url:
            raise ValueError("Authentication requires database and Redis configuration")
        self.engine = build_engine(str(settings.auth_database_url))
        self.cache: Redis = Redis.from_url(
            str(settings.redis_url), socket_timeout=2, socket_connect_timeout=2
        )
        self.now: Callable[[], datetime] = lambda: datetime.now(UTC)
        self.mailbox = settings.mailbox
        self.origin = settings.browser_origin
        self.hasher = PasswordHash.recommended()
        self.slots = BoundedSemaphore(2)
        self.dummy = self.hasher.hash(token_urlsafe(32))
        if settings.signing_key:
            key = serialization.load_pem_private_key(
                settings.signing_key.read_bytes(), None
            )
            if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
                raise ValueError("Expected RSA private key of at least 2048 bits")
            self.key = key
        else:
            self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = settings.signing_kid
        self.keys = {self.kid: self.key.public_key()}
        if settings.previous_public_key:
            previous = serialization.load_pem_public_key(
                settings.previous_public_key.read_bytes()
            )
            if (
                not isinstance(previous, rsa.RSAPublicKey)
                or settings.previous_kid == self.kid
            ):
                raise ValueError("Invalid previous key")
            self.keys[settings.previous_kid] = previous

    def limit(self, request: Request, account: str = "") -> None:
        ip = request.client.host if request.client else "unknown"
        keys = [(ip, 100)]
        if account:
            keys.append((account, 15))
        try:
            if request.url.path.endswith("/login") and self.cache.exists(
                "cooldown:" + digest(account).hex()
            ):
                raise HTTPException(429, "Try again later")
            for value, cap in keys:
                name = f"auth:{request.url.path}:{digest(value).hex()}"
                with self.cache.pipeline() as pipe:
                    pipe.incr(name)
                    pipe.expire(name, 900, nx=True)
                    count, _ = pipe.execute()
                if count > cap:
                    raise HTTPException(429, "Try again later")
        except RedisError as exc:
            raise HTTPException(503, "Authentication unavailable") from exc

    def failed_login(self, email: str) -> None:
        account = digest(email).hex()
        name = "failures:" + account
        try:
            with self.cache.pipeline() as pipe:
                pipe.incr(name)
                pipe.expire(name, 900, nx=True)
                count, _ = pipe.execute()
            if count >= 5:
                self.cache.set(
                    "cooldown:" + account, "1", ex=min(60, 2 ** min(count - 5, 6))
                )
        except RedisError as exc:
            raise HTTPException(503, "Authentication unavailable") from exc

    def hash(self, password: str) -> str:
        if (
            not 15 <= len(password) <= 128
            or len(set(password.strip())) < 5
            or password.casefold()
            in {
                "password123456789",
                "123456789012345",
                "correct horse battery staple",
                "passwordpassword",
                "qwertyuiopasdfgh",
                "letmeinletmeinletmein",
            }
        ):
            raise HTTPException(422, "Choose a stronger password of 15–128 characters")
        with self.slots:
            return self.hasher.hash(password)

    def challenge(self, db: Connection, uid: UUID, email: str, kind: str) -> None:
        raw = token_urlsafe(32)
        ttl = timedelta(hours=24) if kind == "verify" else timedelta(minutes=15)
        db.execute(
            text("""INSERT INTO challenges(user_id,kind,digest,expires)
            VALUES(:uid,:kind,:digest,:expiry)"""),
            {
                "uid": uid,
                "kind": kind,
                "digest": digest(raw),
                "expiry": self.now() + ttl,
            },
        )
        self.mailbox.mkdir(parents=True, exist_ok=True, mode=0o700)
        path: Path = self.mailbox / f"{kind}-{uuid4()}.txt"
        with path.open("x", encoding="utf-8") as letter:
            letter.write(f"{email}\n{raw}\n")

    def issue(
        self,
        db: Connection,
        uid: UUID,
        sid: UUID,
        expiry: datetime,
        parent: UUID | None = None,
    ) -> tuple[str, str]:
        raw = token_urlsafe(32)
        db.execute(
            text("""INSERT INTO tokens(family,digest,parent,expires)
            VALUES(:sid,:digest,:parent,:expiry)"""),
            {"sid": sid, "digest": digest(raw), "parent": parent, "expiry": expiry},
        )
        now = self.now()
        claims = {
            "sub": str(uid),
            "sid": str(sid),
            "iss": "memora",
            "aud": "memora-api",
            "purpose": "access",
            "iat": now,
            "nbf": now,
            "exp": now + timedelta(minutes=5),
            "jti": str(uuid4()),
        }
        return jwt.encode(
            claims, self.key, algorithm="RS256", headers={"kid": self.kid}
        ), raw

    def principal(self, db: Connection, request: Request) -> tuple[UUID, UUID]:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer":
            raise HTTPException(401, "Sign in again")
        try:
            kid = jwt.get_unverified_header(token)["kid"]
            claims = jwt.decode(
                token,
                self.keys[kid],
                algorithms=["RS256"],
                issuer="memora",
                audience="memora-api",
                options={
                    "require": [
                        "sub",
                        "sid",
                        "iss",
                        "aud",
                        "iat",
                        "nbf",
                        "exp",
                        "purpose",
                        "jti",
                    ],
                    "strict_aud": True,
                },
            )
            if claims["purpose"] != "access":
                raise ValueError
            uid, sid = UUID(claims["sub"]), UUID(claims["sid"])
        except (
            jwt.InvalidTokenError,
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
        ) as exc:
            raise HTTPException(401, "Sign in again") from exc
        if not one(
            db, "SELECT id FROM users WHERE id=:uid AND active FOR NO KEY UPDATE", uid=uid
        ) or not one(
            db,
            """SELECT id FROM sessions WHERE id=:sid AND user_id=:uid AND revoked IS NULL
                AND expires>:now AND idle_until>:now FOR UPDATE""",
            sid=sid,
            uid=uid,
            now=self.now(),
        ):
            raise HTTPException(401, "Sign in again")
        return uid, sid
