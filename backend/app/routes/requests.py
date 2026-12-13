from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from ..clients.chaptarr import ChaptarrClient, ChaptarrError
from ..db import get_session
from ..models import Request, Status, User, utcnow
from ..security import current_user

router = APIRouter(prefix="/api/requests", tags=["requests"])


class RequestIn(BaseModel):
    foreign_book_id: str
    title: str
    author: str = ""
    cover_url: str = ""
    overview: str = ""
    year: int | None = None
    send_to_kindle: bool = True


def out(r: Request, users: dict[int, str]) -> dict:
    d = r.model_dump()
    d["username"] = users.get(r.user_id, "")
    return d


def _users(session: Session) -> dict[int, str]:
    return {u.id: u.username for u in session.exec(select(User)).all()}


@router.get("")
def list_requests(scope: str = "mine", user: User = Depends(current_user), session: Session = Depends(get_session)):
    stmt = select(Request).order_by(Request.created_at.desc())
    if scope != "all" or not user.is_admin:
        stmt = stmt.where(Request.user_id == user.id)
    users = _users(session)
    return [out(r, users) for r in session.exec(stmt).all()]


@router.post("", status_code=201)
async def create(body: RequestIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    existing = session.exec(
        select(Request).where(Request.foreign_book_id == body.foreign_book_id, Request.user_id == user.id)
    ).first()
    if existing and existing.status != Status.failed:
        raise HTTPException(409, "You already requested this book")
    req = existing or Request(user_id=user.id, **body.model_dump())
    req.status, req.error, req.attempts, req.updated_at = Status.requested, "", 0, utcnow()
    try:
        book = await ChaptarrClient().request_book(body.foreign_book_id, f"{body.title} {body.author}".strip())
        req.chaptarr_book_id = book.get("id")
        if (book.get("statistics") or {}).get("bookFileCount"):
            req.status, req.progress = Status.imported, 1.0
    except ChaptarrError as e:
        req.status, req.error = Status.failed, str(e)
    session.add(req)
    session.commit()
    session.refresh(req)
    if req.status == Status.failed:
        raise HTTPException(502, req.error)
    return out(req, {user.id: user.username})


class BulkIn(BaseModel):
    books: list[RequestIn]


@router.post("/bulk")
async def bulk(body: BulkIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Request several books at once (e.g. every missing book by an author). Max 30."""
    made, skipped, errors = 0, 0, []
    for b in body.books[:30]:
        try:
            await create(b, user, session)
            made += 1
        except HTTPException as e:
            if e.status_code == 409:
                skipped += 1
            else:
                errors.append(f"{b.title}: {e.detail}")
    return {"requested": made, "skipped": skipped, "errors": errors}


def _owned(req_id: int, user: User, session: Session) -> Request:
    req = session.get(Request, req_id)
    if not req or (req.user_id != user.id and not user.is_admin):
        raise HTTPException(404, "Request not found")
    return req


@router.post("/{req_id}/retry")
async def retry(req_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    req = _owned(req_id, user, session)
    req.error, req.attempts, req.updated_at = "", 0, utcnow()
    if req.status in (Status.failed, Status.requested, Status.searching):
        try:
            if req.chaptarr_book_id:
                await ChaptarrClient().command("BookSearch", bookIds=[req.chaptarr_book_id])
            else:
                book = await ChaptarrClient().request_book(req.foreign_book_id, f"{req.title} {req.author}")
                req.chaptarr_book_id = book.get("id")
            req.status = Status.searching
        except ChaptarrError as e:
            raise HTTPException(502, str(e))
    elif req.status == Status.sent:  # resend to Kindle
        req.status, req.sent_at = Status.imported, None
    session.add(req)
    session.commit()
    return out(req, _users(session))


@router.delete("/{req_id}", status_code=204)
def delete(req_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    session.delete(_owned(req_id, user, session))
    session.commit()


@router.get("/stats")
def stats(user: User = Depends(current_user), session: Session = Depends(get_session)):
    reqs = session.exec(select(Request).where(Request.user_id == user.id)).all()
    return {
        "total": len(reqs),
        "active": sum(r.status in (Status.requested, Status.searching, Status.downloading) for r in reqs),
        "available": sum(r.status in (Status.imported, Status.in_library) for r in reqs),
        "sent": sum(r.status == Status.sent for r in reqs),
        "failed": sum(r.status == Status.failed for r in reqs),
    }
