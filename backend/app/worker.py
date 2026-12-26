"""Background loop that advances requests: Chaptarr -> CWA -> Kindle."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from .clients.chaptarr import ChaptarrClient, ChaptarrError, paused_for
from .clients.cwa import CWAAuthError, CWAError
from .config import get_settings
from .db import get_engine
from .library import find_in_library, other_title, pick_format, same_book, save_session, user_session
from .models import ACTIVE_STATUSES, Request, Status, User

log = logging.getLogger("readder.worker")
MAX_SEND_ATTEMPTS = 5
AUTO_RETRY_AFTER = [timedelta(hours=1), timedelta(hours=6), timedelta(hours=24)]  # for requests Chaptarr couldn't take

FIRST_CHECK = timedelta(minutes=10)  # give Chaptarr's own search time to start a download first
SEARCH_EVERY = timedelta(hours=24)
SEARCH_RETRY = timedelta(hours=1)  # when the check itself failed
SEARCH_FAILED = "The last search didn't finish. Readder will try again in about an hour."
_import_tried: set[str] = set()  # download ids we already tried to import ourselves


def _touch(req: Request, status: Status | None = None, error: str = "") -> None:
    if status:
        req.status = status
    req.error = error
    req.updated_at = datetime.now(timezone.utc)


def _import_problem(q: dict) -> str:
    """Why Chaptarr can't import a finished download ("" if it isn't stuck). It needs a manual import there."""
    if q.get("trackedDownloadState") not in ("importBlocked", "importFailed"):
        return ""
    reasons = [m for s in q.get("statusMessages") or [] for m in s.get("messages") or []]
    # The per-file "Rejected: ..." line says what went wrong; the others are generic.
    reason = next((m for m in reasons if m.startswith("Rejected")), None) or next(iter(reasons), "") or q.get("errorMessage") or ""
    return "Downloaded, but Chaptarr couldn't import it. It needs a manual import in Chaptarr." + (f" {reason}" if reason else "")


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _search_note(result: dict) -> str:
    """Explain in a sentence or two what the indexers have for a book."""
    found = result.get("releases") or []
    if any(r.get("approved") for r in found):
        return "Found a copy and asked Chaptarr to download it."
    if not found:
        note = "No copies found."
        if failed := result.get("indexersFailed"):
            note += f" {failed} of {result.get('indexersQueried') or failed} indexers didn't answer."
        return note
    reasons: dict[str, int] = {}
    for r in found:
        why = set()
        for text in r.get("rejections") or []:
            low = str(text).lower()
            why.add("file type not allowed or not stated" if "not wanted in profile" in low
                    else "too few seeders" if "seeders" in low else str(text))
        for w in why:
            reasons[w] = reasons.get(w, 0) + 1
    top = sorted(reasons.items(), key=lambda kv: -kv[1])[:3]
    copies = "1 copy found, but it didn't" if len(found) == 1 else f"{len(found)} copies found, but none"
    return f"{copies} {'meet' if len(found) == 1 else 'met'} your Chaptarr settings" + (
        ": " + ", ".join(f"{w} ({n})" for w, n in top) if top else "") + "."


def _due_for_search(req: Request, now: datetime) -> bool:
    if req.status != Status.searching or not req.chaptarr_book_id:
        return False
    if req.searched_at:
        return now - _aware(req.searched_at) >= SEARCH_EVERY
    return now - _aware(req.updated_at) >= FIRST_CHECK


async def search_again(session: Session, chaptarr: ChaptarrClient) -> None:
    """Search the indexers for one book that's still missing and note what came back. One per tick.

    Call with nothing uncommitted: the search is slow and must not hold a database write lock.
    """
    now = datetime.now(timezone.utc)
    searching = session.exec(select(Request).where(Request.status == Status.searching)).all()
    due = next((r for r in searching if _due_for_search(r, now)), None)
    if not due:
        return
    req_id, book_id, note, checked = due.id, due.chaptarr_book_id, None, now
    session.commit()
    try:
        result = await chaptarr.releases(book_id)
        if any(r.get("approved") for r in result.get("releases") or []):
            await chaptarr.command("BookSearch", bookIds=[book_id])
        note = _search_note(result)
    except ChaptarrError as e:
        log.warning("search for request %s: %s", req_id, e)
        checked = now - SEARCH_EVERY + SEARCH_RETRY
    session.expire_all()
    req = session.get(Request, req_id)
    if not req or req.status != Status.searching:  # removed or moved on meanwhile
        return
    req.searched_at = checked
    if note is not None:
        req.search_note = note
    elif not req.search_note:  # keep an earlier result if there is one
        req.search_note = SEARCH_FAILED
    session.add(req)
    session.commit()


async def _import_duplicate(chaptarr: ChaptarrClient, q: dict, book: dict) -> bool:
    """Unblock a download Chaptarr matched to a duplicate record of the requested book. True if an import was started.

    A download that is cleanly another book Chaptarr has is imported as that book instead, and the
    requested book is searched again. Tried once per download; anything with rejections is left for a person.
    """
    download_id = q.get("downloadId")
    if q.get("trackedDownloadState") != "importBlocked" or not download_id or download_id in _import_tried:
        return False
    try:
        files = await chaptarr.import_candidates(download_id)
        if len(files) != 1 or files[0].get("rejections"):
            return False
        matched = (files[0].get("book") or {}).get("id")
        if not matched or matched == book["id"]:
            return False
        other = await chaptarr.get_book(matched)
        if other.get("mediaType") != book.get("mediaType"):
            return False
        _import_tried.add(download_id)
        if not same_book(book, other):
            # The release was mislabelled: it really is another book Chaptarr knows (e.g. book 12 of a series
            # grabbed for book 1). Keep the file as that book and look again for the one that was asked for.
            await chaptarr.import_file(files[0], other)
            if q.get("id"):  # or Chaptarr grabs the same mislabelled release for this book again
                await chaptarr.blocklist(q["id"])
            await chaptarr.command("BookSearch", bookIds=[book["id"]])
            log.info("%s was really %r: imported as that, searching again for %r", q.get("title"), other.get("title"), book.get("title"))
            return False
        await chaptarr.import_file(files[0], book)
    except ChaptarrError as e:
        log.warning("import of %s: %s", q.get("title"), e)
        return False
    log.info("importing %s as book %s instead of its duplicate %s", q.get("title"), book["id"], matched)
    return True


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
    if req.status != Status.failed or req.cwa_book_id or req.error == REMOVED or req.attempts >= len(AUTO_RETRY_AFTER):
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


REMOVED = ("Chaptarr no longer has this edition. It was probably removed by a metadata refresh, which often "
           "happens to box sets and foreign-language editions. Search again to add it back, or request another edition.")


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
            queue_ok = True
        except ChaptarrError as e:
            log.warning("queue: %s", e)
            queue, queue_ok = {}, False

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
                    try:
                        book = await chaptarr.get_book(req.chaptarr_book_id)
                    except ChaptarrError as e:
                        if "-> 404" not in str(e):
                            raise
                        # Chaptarr dropped the book (a metadata refresh often removes box sets and foreign
                        # editions). Forget its id so "Search again" adds it back instead of 404ing forever.
                        req.chaptarr_book_id, req.progress = None, 0.0
                        _touch(req, Status.failed, REMOVED)
                        session.add(req)
                        continue
                    if (book.get("statistics") or {}).get("bookFileCount"):
                        req.progress = 1.0
                        _touch(req, Status.imported)
                    elif q := queue.get(req.chaptarr_book_id):
                        size = q.get("size") or 0
                        req.progress = round(1 - (q.get("sizeleft") or 0) / size, 3) if size else 0.0
                        started = await _import_duplicate(chaptarr, q, book)
                        _touch(req, Status.downloading, "" if started else _import_problem(q))
                    elif req.status == Status.requested or (req.status == Status.downloading and queue_ok):
                        _touch(req, Status.searching)  # a download that left the queue without importing
                    listed = book.get("title") or ""
                    req.title_note = (
                        f"Chaptarr lists this book as \u201c{listed}\u201d and may be searching for that title. "
                        "Choosing the edition you want in Chaptarr may help."
                    ) if listed and other_title(req.title, listed) else ""
                if req.status in (Status.imported, Status.in_library) and req.send_to_kindle:
                    user = session.get(User, req.user_id)
                    await deliver(session, req, user)
                    session.add(user)
            except (ChaptarrError, CWAError) as e:
                log.warning("request %s: %s", req.id, e)
                _touch(req, error=str(e))
            session.add(req)
        session.commit()
        await search_again(session, chaptarr)


async def run_forever() -> None:
    interval = get_settings().poll_interval
    while True:
        try:
            await tick()
        except Exception:  # keep the loop alive
            log.exception("worker tick failed")
        await asyncio.sleep(interval)
