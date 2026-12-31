from datetime import timedelta
from secrets import compare_digest, token_urlsafe
from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr
from sqlalchemy import Connection, text

from app.auth.service import Auth, audit, digest, one

COOKIE = "__Host-refresh"


def service(request: Request) -> Auth:
    auth = cast(Auth, request.app.state.auth)
    if request.method != "GET" and request.headers.get("origin") != auth.origin:
        raise HTTPException(403, "Origin required")
    return auth


Service = Annotated[Auth, Depends(service)]
router = APIRouter(
    prefix="/api/v1/auth",
    tags=["authentication"],
    responses={401: {"description": "Sign in required"}},
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Email(Input):
    email: EmailStr


class Credentials(Email):
    password: SecretStr = Field(max_length=128)


class Challenge(Input):
    challenge: str = Field(min_length=43, max_length=43)


class Reset(Challenge):
    new_password: SecretStr


class Confirm(Input):
    current: SecretStr = Field(max_length=128)


class Change(Confirm):
    new_password: SecretStr


def clear(response: Response) -> None:
    response.delete_cookie(
        COOKIE, path="/", secure=True, httponly=True, samesite="strict"
    )


def pair(response: Response, tokens: tuple[str, str]) -> dict[str, str | int]:
    access, raw = tokens
    response.set_cookie(
        COOKIE,
        raw,
        max_age=604800,
        secure=True,
        httponly=True,
        samesite="strict",
        path="/",
    )
    return {"access_token": access, "expires_in": 300}


def revoke(db: Connection, uid: UUID, auth: Auth) -> None:
    db.execute(
        text("UPDATE sessions SET revoked=:now WHERE user_id=:uid AND revoked IS NULL"),
        {"now": auth.now(), "uid": uid},
    )
    db.execute(
        text("UPDATE challenges SET used=:now WHERE user_id=:uid AND used IS NULL"),
        {"now": auth.now(), "uid": uid},
    )


@router.post("/register", status_code=202)
def register(body: Credentials, request: Request, auth: Service) -> dict[str, bool]:
    email = body.email.casefold()
    auth.limit(request, email)
    password_hash = auth.hash(body.password.get_secret_value())
    with auth.engine.begin() as db:
        row = one(
            db,
            """INSERT INTO users(email_key,password_hash) VALUES(:email,:pw)
                  ON CONFLICT(email_key) DO NOTHING RETURNING id""",
            email=email,
            pw=password_hash,
        )
        if row:
            auth.challenge(db, row.id, email, "verify")
            audit(db, "register", row.id)
    return {"accepted": True}


@router.post("/forgot", status_code=202)
def forgot(body: Email, request: Request, auth: Service) -> dict[str, bool]:
    email = body.email.casefold()
    auth.limit(request, email)
    with auth.engine.begin() as db:
        row = one(
            db,
            """SELECT id,active FROM users WHERE email_key=:email
            AND (active OR verified_at IS NULL) FOR UPDATE""",
            email=email,
        )
        if row:
            auth.challenge(db, row.id, email, "reset" if row.active else "verify")
            audit(db, "recovery_requested", row.id)
    return {"accepted": True}


def redeem(auth: Auth, code: str, kind: str, password: str | None = None) -> None:
    with auth.engine.begin() as db:
        user = one(
            db,
            """SELECT u.id FROM users u JOIN challenges c ON u.id=c.user_id
                  WHERE c.digest=:digest AND c.kind=:kind FOR UPDATE OF u""",
            digest=digest(code),
            kind=kind,
        )
        if not user or not one(
            db,
            """UPDATE challenges SET used=:now WHERE digest=:digest
                 AND used IS NULL AND expires>:now RETURNING id""",
            now=auth.now(),
            digest=digest(code),
        ):
            raise HTTPException(400, "Invalid or expired code")
        if kind == "verify":
            db.execute(
                text("""UPDATE users SET active=true,verified_at=:now
                 WHERE id=:id AND verified_at IS NULL"""),
                {"now": auth.now(), "id": user.id},
            )
        else:
            db.execute(
                text("UPDATE users SET password_hash=:pw WHERE id=:id AND active"),
                {"pw": password, "id": user.id},
            )
        revoke(db, user.id, auth)
        audit(db, kind, user.id)


@router.post("/verify", status_code=204)
def verify(body: Challenge, request: Request, auth: Service) -> None:
    auth.limit(request)
    redeem(auth, body.challenge, "verify")


@router.post("/reset", status_code=204)
def reset(body: Reset, request: Request, response: Response, auth: Service) -> None:
    auth.limit(request)
    redeem(
        auth, body.challenge, "reset", auth.hash(body.new_password.get_secret_value())
    )
    clear(response)


@router.post("/login")
def login(
    body: Credentials, request: Request, response: Response, auth: Service
) -> dict[str, str | int]:
    email = body.email.casefold()
    auth.limit(request, email)
    with auth.engine.connect() as db:
        row = one(
            db,
            "SELECT id,password_hash FROM users WHERE email_key=:email AND active",
            email=email,
        )
    stored = row.password_hash if row and row.password_hash else auth.dummy
    with auth.slots:
        valid, updated = auth.hasher.verify_and_update(
            body.password.get_secret_value(), stored
        )
    with auth.engine.begin() as db:
        if (
            valid
            and row
            and one(
                db,
                """SELECT id FROM users WHERE id=:uid AND active
                AND password_hash=:pw FOR UPDATE""",
                uid=row.id,
                pw=stored,
            )
        ):
            if updated:
                db.execute(
                    text("UPDATE users SET password_hash=:pw WHERE id=:uid"),
                    {"uid": row.id, "pw": updated},
                )
            now = auth.now()
            family = one(
                db,
                """INSERT INTO sessions(user_id,expires,idle_until,device,nonce)
                VALUES(:uid,:expires,:idle,:device,:nonce) RETURNING id,expires""",
                uid=row.id,
                expires=now + timedelta(days=30),
                idle=now + timedelta(days=7),
                device=request.headers.get("user-agent", "Browser")[:160],
                nonce=token_urlsafe(32),
            )
            assert family
            audit(db, "login", row.id)
            return pair(response, auth.issue(db, row.id, family.id, family.expires))
        audit(db, "login", row.id if row else None, "denied")
    auth.failed_login(email)
    raise HTTPException(401, "Invalid credentials")


def cookie(request: Request) -> bytes:
    raw = request.cookies.get(COOKIE)
    if not raw:
        raise HTTPException(401, "Sign in again")
    return digest(raw)


@router.get("/csrf")
def csrf(request: Request, auth: Service) -> dict[str, str]:
    if request.headers.get("origin", auth.origin) != auth.origin:
        raise HTTPException(403, "Origin denied")
    with auth.engine.connect() as db:
        row = one(
            db,
            """SELECT nonce FROM sessions JOIN tokens ON sessions.id=tokens.family
                  WHERE digest=:digest AND revoked IS NULL""",
            digest=cookie(request),
        )
        if not row:
            raise HTTPException(401, "Sign in again")
        return {"nonce": row.nonce}


def rotate(
    request: Request, response: Response, auth: Auth, logout: bool
) -> dict[str, str | int]:
    auth.limit(request)
    token = cookie(request)
    with auth.engine.begin() as db:
        # Serialize on the family before reading the current token in a new statement.
        family = one(
            db,
            """SELECT s.* FROM sessions s JOIN tokens t ON t.family=s.id
            JOIN users u ON u.id=s.user_id WHERE t.digest=:digest AND u.active
            AND s.revoked IS NULL FOR UPDATE OF s""",
            digest=token,
        )
        if not family:
            raise HTTPException(401, "Sign in again")
        if not compare_digest(
            request.headers.get("x-csrf-token", "").encode(), family.nonce.encode()
        ):
            raise HTTPException(403, "Invalid nonce")
        now = auth.now()
        current = one(
            db,
            """UPDATE tokens SET used=:now WHERE digest=:digest AND used IS NULL
            AND expires>:now RETURNING id""",
            now=now,
            digest=token,
        )
        if logout or not current or family.idle_until <= now or family.expires <= now:
            db.execute(
                text("UPDATE sessions SET revoked=:now WHERE id=:id"),
                {"now": now, "id": family.id},
            )
            audit(db, "logout" if logout else "refresh_revoked", family.user_id)
        else:
            db.execute(
                text(
                    "UPDATE sessions SET idle_until=least(:idle,expires) WHERE id=:id"
                ),
                {"id": family.id, "idle": now + timedelta(days=7)},
            )
            audit(db, "refresh", family.user_id)
            return pair(
                response,
                auth.issue(db, family.user_id, family.id, family.expires, current.id),
            )
    # Commit revocation before returning an error.
    clear(response)
    if not logout:
        raise HTTPException(401, "Sign in again")
    return {}


@router.post("/refresh")
def refresh(
    request: Request, response: Response, auth: Service
) -> dict[str, str | int]:
    return rotate(request, response, auth, False)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, auth: Service) -> None:
    rotate(request, response, auth, True)


@router.get("/sessions")
def sessions(request: Request, auth: Service) -> dict[str, Any]:
    with auth.engine.begin() as db:
        uid, sid = auth.principal(db, request)
        rows = db.execute(
            text("""SELECT id,device,created_at,expires FROM sessions
               WHERE user_id=:uid AND revoked IS NULL AND idle_until>:now AND expires>:now
               ORDER BY created_at DESC"""),
            {"uid": uid, "now": auth.now()},
        ).mappings()
        return {"items": [dict(row, current=row.id == sid) for row in rows]}


@router.delete("/sessions/{sid}", status_code=204)
def remove_session(
    sid: UUID, request: Request, response: Response, auth: Service
) -> None:
    with auth.engine.begin() as db:
        uid, current = auth.principal(db, request)
        if not one(
            db,
            """UPDATE sessions SET revoked=:now WHERE user_id=:uid AND id=:sid
                RETURNING id""",
            uid=uid,
            sid=sid,
            now=auth.now(),
        ):
            raise HTTPException(404, "Session unavailable")
        audit(db, "revoke_device", uid)
        if current == sid:
            clear(response)


@router.post("/logout-all", status_code=204)
def logout_all(request: Request, response: Response, auth: Service) -> None:
    with auth.engine.begin() as db:
        uid, _ = auth.principal(db, request)
        revoke(db, uid, auth)
        audit(db, "logout_all", uid)
    clear(response)


def update_account(
    request: Request,
    response: Response,
    auth: Auth,
    body: Confirm,
    password: str | None = None,
) -> None:
    auth.limit(request)
    with auth.engine.begin() as db:
        uid, _ = auth.principal(db, request)
        row = one(db, "SELECT password_hash FROM users WHERE id=:uid", uid=uid)
        with auth.slots:
            if not row or not auth.hasher.verify(
                body.current.get_secret_value(), row.password_hash
            ):
                raise HTTPException(403, "Current password required")
        if password is None:
            db.execute(
                text("UPDATE users SET active=false WHERE id=:uid"), {"uid": uid}
            )
            audit(db, "deactivate", uid)
        else:
            db.execute(
                text("UPDATE users SET password_hash=:pw WHERE id=:uid"),
                {"uid": uid, "pw": password},
            )
            audit(db, "change_password", uid)
        revoke(db, uid, auth)
    clear(response)


@router.put("/password", status_code=204)
def change(body: Change, request: Request, response: Response, auth: Service) -> None:
    update_account(
        request, response, auth, body, auth.hash(body.new_password.get_secret_value())
    )


@router.delete("/account", status_code=204)
def deactivate(
    body: Confirm, request: Request, response: Response, auth: Service
) -> None:
    update_account(request, response, auth, body)
