"""Background loop that advances requests: Chaptarr -> CWA -> Kindle."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from .clients.chaptarr import ChaptarrClient, ChaptarrError, paused_for
from .clients.cwa import CWAAuthError, CWAError
from .config import get_settings
from .db import get_engine
from .library import find_in_library, pick_format, save_session, user_session
from .models import ACTIVE_STATUSES, Request, Status, User

log = logging.getLogger("readder.worker")
MAX_SEND_ATTEMPTS = 5
AUTO_RETRY_AFTER = [timedelta(hours=1), timedelta(hours=6), timedelta(hours=24)]  # for requests Chaptarr couldn't take


def _touch(req: Request, status: Status | None = None, error: str = "") -> None:
    if status:
        req.status = status
    req.error = error
    req.updated_at = datetime.now(timezone.utc)


async def deliver(session: Session, req: Request, user: User) -> None:
    """Find the request in CWA and send it to the user's Kindle."""
    match = await find_in_library(user, req.title, req.author)
    if not match:
        return
    req.cwa_book_id = match["id"]
    if req.status != Status.in_library:
        _touch(req, Status.in_library)
    if not (req.send_to_kindle and user.auto_send):
        return
    if not user.kindle_email:
        _touch(req, error="No Kindle email set in CWA — set one in your CWA profile")
        return
    fmt = pick_format(match["formats"])
    if not fmt:
        _touch(req, error="No sendable format in CWA")
        return
    req.attempts += 1
    async with user_session(user) as sess:
        try:
            await sess.send_to_ereader(match["id"], fmt, get_settings().kindle_convert)
        except CWAAuthError:
            req.attempts -= 1
            _touch(req, error="Your CWA session expired — log in to Readder again to send")
            return
        except CWAError as e:
            _touch(req, Status.failed if req.attempts >= MAX_SEND_ATTEMPTS else None, error=str(e))
            return
        save_session(user, sess)
    req.sent_at = datetime.now(timezone.utc)
    _touch(req, Status.sent)


def _due_for_retry(req: Request, now: datetime) -> bool:
    """Failed before reaching the library (not a Kindle send failure), and its next retry slot has come."""
    if req.status != Status.failed or req.cwa_book_id or req.attempts >= len(AUTO_RETRY_AFTER):
        return False
    updated = req.updated_at if req.updated_at.tzinfo else req.updated_at.replace(tzinfo=timezone.utc)
    return now - updated >= AUTO_RETRY_AFTER[req.attempts]


async def retry_failed(session: Session, chaptarr: ChaptarrClient) -> None:
    """Give failed requests another go on a growing schedule (1h, 6h, 24h). One per tick."""
    from .routes.requests import submit
    now = datetime.now(timezone.utc)
    failed = session.exec(select(Request).where(Request.status == Status.failed)).all()
    req = next((r for r in failed if _due_for_retry(r, now)), None)
    if not req:
        return
    tries = req.attempts + 1
    try:
        if req.chaptarr_book_id:
            await chaptarr.command("BookSearch", bookIds=[req.chaptarr_book_id])
            req.status, req.error = Status.searching, ""
        else:
            req.status = Status.requested
            await submit(req)
    except ChaptarrError as e:
        _touch(req, Status.failed, f"{e} (tried again automatically {tries}x)")
    req.attempts = tries if req.status == Status.failed else 0
    req.updated_at = now
    session.add(req)
    session.commit()


async def tick() -> None:
    chaptarr = ChaptarrClient()
    with Session(get_engine()) as session:
        if not paused_for():
            try:
                await retry_failed(session, chaptarr)
            except Exception:  # noqa: BLE001
                log.exception("auto-retry failed")
        reqs = session.exec(select(Request).where(Request.status.in_(list(ACTIVE_STATUSES)))).all()
        if not reqs:
            return
        try:
            queue = {q.get("bookId"): q for q in await chaptarr.queue()}
        except ChaptarrError as e:
            log.warning("queue: %s", e)
            queue = {}

        # Requests that never reached Chaptarr (rate-limited): send one per tick once the pause is over.
        if not paused_for():
            if waiting := next((r for r in reqs if r.status == Status.requested and not r.chaptarr_book_id), None):
                from .routes.requests import submit
                try:
                    await submit(waiting)
                except ChaptarrError as e:
                    _touch(waiting, Status.failed, str(e))
                waiting.updated_at = datetime.now(timezone.utc)
                session.add(waiting)

        for req in reqs:
            try:
                if req.status in (Status.requested, Status.searching, Status.downloading) and req.chaptarr_book_id:
                    book = await chaptarr.get_book(req.chaptarr_book_id)
                    if (book.get("statistics") or {}).get("bookFileCount"):
                        req.progress = 1.0
                        _touch(req, Status.imported)
                    elif q := queue.get(req.chaptarr_book_id):
                        size = q.get("size") or 0
                        req.progress = round(1 - (q.get("sizeleft") or 0) / size, 3) if size else 0.0
                        _touch(req, Status.downloading)
                    elif req.status == Status.requested:
                        _touch(req, Status.searching)
                if req.status in (Status.imported, Status.in_library) and req.send_to_kindle:
                    user = session.get(User, req.user_id)
                    await deliver(session, req, user)
                    session.add(user)
            except (ChaptarrError, CWAError) as e:
                log.warning("request %s: %s", req.id, e)
                _touch(req, error=str(e))
            session.add(req)
        session.commit()


async def run_forever() -> None:
    interval = get_settings().poll_interval
    while True:
        try:
            await tick()
        except Exception:  # keep the loop alive
            log.exception("worker tick failed")
        await asyncio.sleep(interval)
