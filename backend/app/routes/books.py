from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session, select

from ..clients.chaptarr import ChaptarrClient, ChaptarrError, normalize_book
from ..db import get_session
from ..models import Request, User
from ..security import current_user

router = APIRouter(prefix="/api/books", tags=["books"])


def _annotate(books: list[dict], session: Session) -> list[dict]:
    ids = [b["foreign_book_id"] for b in books]
    reqs = session.exec(select(Request).where(Request.foreign_book_id.in_(ids))).all()
    latest = {}
    for r in sorted(reqs, key=lambda r: r.created_at):
        latest[r.foreign_book_id] = r
    for b in books:
        r = latest.get(b["foreign_book_id"])
        b["request"] = {"id": r.id, "status": r.status, "user_id": r.user_id} if r else None
    return books


@router.get("/search")
async def search(q: str = Query(min_length=2), user: User = Depends(current_user), session: Session = Depends(get_session)):
    try:
        raw = await ChaptarrClient().lookup(q)
    except ChaptarrError as e:
        raise HTTPException(502, str(e))
    books = [normalize_book(b) for b in raw if b.get("foreignBookId")]
    return _annotate(books[:40], session)


@router.get("/library")
async def library(user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Recently added books in Chaptarr — used as the Discover shelf."""
    try:
        raw = await ChaptarrClient().books()
    except ChaptarrError as e:
        raise HTTPException(502, str(e))
    raw.sort(key=lambda b: b.get("added") or "", reverse=True)
    return _annotate([normalize_book(b) for b in raw[:30]], session)
