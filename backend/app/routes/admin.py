from fastapi import APIRouter, Depends
from sqlmodel import Session, func, select

from ..clients.chaptarr import ChaptarrClient, ChaptarrError
from ..clients.cwa import CWAError, CWASession
from ..config import get_settings
from ..db import get_session
from ..models import Request, User
from ..security import admin_user

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/status")
async def status(_: User = Depends(admin_user)):
    cfg = get_settings()
    out = {"chaptarr": {"url": cfg.chaptarr_url}, "cwa": {"url": cfg.cwa_url}}
    c = ChaptarrClient()
    try:
        s = await c.status()
        out["chaptarr"].update(
            ok=True,
            version=s.get("version"),
            root_folders=[f["path"] for f in await c.root_folders()],
            quality_profiles=[{"id": p["id"], "name": p["name"]} for p in await c.quality_profiles()],
            metadata_profiles=[{"id": p["id"], "name": p["name"]} for p in await c.metadata_profiles()],
        )
    except ChaptarrError as e:
        out["chaptarr"].update(ok=False, error=str(e))
    try:
        async with CWASession() as sess:
            r = await sess._get("/login")
            out["cwa"]["ok"] = r.status_code < 500
    except CWAError as e:
        out["cwa"].update(ok=False, error=str(e))
    out["settings"] = {
        "root_folder": cfg.chaptarr_root_folder or "(first)",
        "quality_profile_id": cfg.chaptarr_quality_profile_id or "(first)",
        "metadata_profile_id": cfg.chaptarr_metadata_profile_id or "(first)",
        "library_lookup": "metadata.db" if cfg.calibre_db_path else "OPDS",
        "profiles_from": "app.db" if cfg.cwa_app_db_path else "CWA profile page",
        "kindle_format": cfg.kindle_format,
        "poll_interval": cfg.poll_interval,
    }
    return out


@router.get("/users")
def users(_: User = Depends(admin_user), session: Session = Depends(get_session)):
    counts = dict(session.exec(select(Request.user_id, func.count()).group_by(Request.user_id)).all())
    return [
        {"id": u.id, "username": u.username, "is_admin": u.is_admin, "kindle_email": u.kindle_email,
         "last_login": u.last_login, "requests": counts.get(u.id, 0)}
        for u in session.exec(select(User)).all()
    ]
