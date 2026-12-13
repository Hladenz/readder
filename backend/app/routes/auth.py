import asyncio
import logging
import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlmodel import Session, select

from ..clients import calibre_db
from ..clients.cwa import CWAAuthError, CWAError, CWASession
from ..config import get_settings
from ..db import get_session
from ..library import save_session
from ..models import User
from ..security import COOKIE, current_user, make_token

log = logging.getLogger("readder.auth")


async def profile_for(sess: CWASession, username: str) -> dict:
    """Kindle email + admin flag: from CWA's app.db when mounted, else scraped from /me."""
    path = get_settings().cwa_app_db_path
    if path:
        try:
            if prof := await asyncio.to_thread(calibre_db.user_profile, path, username):
                return prof
        except sqlite3.Error as e:
            log.warning("app.db lookup failed, falling back to /me: %s", e)
    return await sess.profile()


router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str
    password: str


def user_out(u: User) -> dict:
    return {"id": u.id, "username": u.username, "is_admin": u.is_admin, "kindle_email": u.kindle_email, "auto_send": u.auto_send}


@router.post("/login")
async def login(body: LoginIn, response: Response, session: Session = Depends(get_session)):
    async with CWASession() as sess:
        try:
            await sess.login(body.username, body.password)
            prof = await profile_for(sess, body.username)
        except CWAAuthError:
            raise HTTPException(401, "Invalid CWA username or password")
        except CWAError as e:
            raise HTTPException(502, str(e))
        user = session.exec(select(User).where(User.username == body.username)).first() or User(username=body.username)
        user.is_admin = prof["is_admin"]
        user.kindle_email = prof["kindle_email"]
        user.last_login = datetime.now(timezone.utc)
        save_session(user, sess)
    session.add(user)
    session.commit()
    session.refresh(user)
    cfg = get_settings()
    response.set_cookie(
        COOKIE, make_token(user.id), httponly=True, samesite="lax", secure=cfg.cookie_secure, max_age=cfg.session_days * 86400
    )
    return user_out(user)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


class PrefsIn(BaseModel):
    auto_send: bool


@router.patch("/me")
def update_me(body: PrefsIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    user.auto_send = body.auto_send
    session.add(user)
    session.commit()
    return user_out(user)
