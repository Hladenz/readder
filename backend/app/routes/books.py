"""Discovery, search and authors. Chaptarr is the source of truth for everything here."""

import asyncio
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlmodel import Session, select

from ..clients.chaptarr import ChaptarrClient, ChaptarrError, normalize_author, normalize_book
from ..db import get_session
from ..models import Request, User
from ..security import admin_user, current_user

router = APIRouter(prefix="/api", tags=["books"])


def _fail(e: ChaptarrError):
    raise HTTPException(502, str(e))


async def _library(c: ChaptarrClient) -> tuple[list[dict], dict[int, dict]]:
    books, authors = await asyncio.gather(c.books(), c.authors())
    return books, {a["id"]: a for a in authors}


def _annotate(books: list[dict], session: Session, user: User, library: list[dict] | None = None) -> list[dict]:
    """Attach the latest request and Chaptarr availability to each book."""
    have = {str(b.get("foreignBookId")): b for b in library or []}
    ids = [b["foreign_book_id"] for b in books]
    latest: dict[str, Request] = {}
    for r in sorted(session.exec(select(Request).where(Request.foreign_book_id.in_(ids))).all(), key=lambda r: r.created_at):
        if r.user_id == user.id or r.foreign_book_id not in latest:
            latest[r.foreign_book_id] = r
    for b in books:
        lib = have.get(b["foreign_book_id"])
        if lib:
            b["has_file"] = bool((lib.get("statistics") or {}).get("bookFileCount"))
            b["chaptarr_id"] = lib.get("id")
            b["author_id"] = b.get("author_id") or lib.get("authorId")
        r = latest.get(b["foreign_book_id"])
        b["request"] = {"id": r.id, "status": r.status, "mine": r.user_id == user.id} if r else None
    return books


@router.get("/books/search")
async def search(q: str = Query(min_length=2), user: User = Depends(current_user), session: Session = Depends(get_session)):
    c = ChaptarrClient()
    try:
        raw, authors_raw, (library, amap) = await asyncio.gather(c.lookup(q), c.author_lookup(q), _library(c))
    except ChaptarrError as e:
        _fail(e)
    names = {i: a.get("authorName", "") for i, a in amap.items()}
    books = [normalize_book(b, names) for b in raw if b.get("foreignBookId")][:40]
    by_foreign = {a.get("foreignAuthorId"): a for a in amap.values()}
    authors = []
    for a in authors_raw[:12]:
        known = by_foreign.get(a.get("foreignAuthorId"))
        merged = normalize_author({**a, **known, "images": known.get("images") or a.get("images")} if known else a)
        authors.append(merged)
    return {"books": _annotate(books, session, user, library), "authors": authors}


@router.get("/discover")
async def discover(user: User = Depends(current_user), session: Session = Depends(get_session)):
    c = ChaptarrClient()
    try:
        library, amap = await _library(c)
    except ChaptarrError as e:
        _fail(e)
    names = {i: a.get("authorName", "") for i, a in amap.items()}
    norm = [normalize_book(b, names) for b in library if b.get("foreignBookId")]
    available = [b for b in norm if b["has_file"]]
    missing = [b for b in norm if not b["has_file"]]

    # Recommendations: unread books by the authors this reader requested, then by authors the library reads most.
    mine = session.exec(select(Request).where(Request.user_id == user.id)).all()
    my_authors = {r.author.lower() for r in mine}
    requested = {r.foreign_book_id for r in session.exec(select(Request)).all()}
    weight = Counter(b["author_id"] for b in available)

    def score(b):
        return (b["author"].lower() in my_authors, weight[b["author_id"]], b["votes"], b["rating"] or 0)

    recs = [b for b in missing if b["foreign_book_id"] not in requested and b["cover_url"]]
    recs.sort(key=score, reverse=True)
    seen, recommended = Counter(), []
    for b in recs:  # at most 3 per author so the row stays varied
        if seen[b["author_id"]] < 3:
            recommended.append(b)
            seen[b["author_id"]] += 1
        if len(recommended) == 24:
            break

    recent = sorted(available, key=lambda b: b["added"], reverse=True)[:24]
    authors = sorted((normalize_author(a) for a in amap.values()), key=lambda a: (a["available_count"], a["book_count"]), reverse=True)[:18]
    featured = next((b for b in recommended if len(b["overview"]) > 120), recommended[0] if recommended else (recent[0] if recent else None))

    rows = _annotate(recommended + recent + ([featured] if featured else []), session, user, library)
    return {
        "featured": rows[-1] if featured else None,
        "recommended": rows[: len(recommended)],
        "recent": rows[len(recommended): len(recommended) + len(recent)],
        "authors": authors,
        "stats": {"books": len(available), "authors": len(amap)},
    }


@router.get("/authors/{author_id}")
async def author(author_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    c = ChaptarrClient()
    try:
        a, (library, _) = await asyncio.gather(c.author(author_id), _library(c))
    except ChaptarrError as e:
        _fail(e)
    books = [normalize_book(b, {author_id: a.get("authorName", "")}) for b in library if b.get("authorId") == author_id]
    books.sort(key=lambda b: (b["year"] or 0), reverse=True)
    return {"author": normalize_author(a), "books": _annotate(books, session, user, library)}


@router.get("/authors/lookup/{foreign_author_id}")
async def author_lookup(foreign_author_id: str, name: str, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """An author not in the library yet: their details plus the books Chaptarr's metadata lists for them."""
    c = ChaptarrClient()
    try:
        found, raw, (library, _) = await asyncio.gather(c.author_lookup(name), c.lookup(name), _library(c))
    except ChaptarrError as e:
        _fail(e)
    a = next((x for x in found if str(x.get("foreignAuthorId")) == foreign_author_id), None)
    if not a:
        raise HTTPException(404, "Author not found in Chaptarr's metadata")
    books = [normalize_book(b) for b in raw if str((b.get("author") or {}).get("foreignAuthorId")) == foreign_author_id]
    return {"author": normalize_author(a), "books": _annotate(books, session, user, library)}


@router.post("/authors/{author_id}/follow")
async def follow(author_id: int, follow: bool = True, _: User = Depends(admin_user)):
    """Have Chaptarr monitor and grab this author's new releases."""
    c = ChaptarrClient()
    try:
        a = await c.author(author_id)
        a.update(monitored=True if follow else a.get("monitored"), monitorNewItems="all" if follow else "none")
        return normalize_author(await c.update_author(a))
    except ChaptarrError as e:
        _fail(e)


@router.get("/image")
async def image(u: str, _: User = Depends(current_user)):
    """Proxy Chaptarr's local MediaCover images, which need the API key."""
    if "/MediaCover/" not in u or ".." in u or not u.startswith("/"):
        raise HTTPException(400, "Unsupported image path")
    try:
        r = await ChaptarrClient().image(u)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e))
    if r.status_code != 200:
        raise HTTPException(r.status_code)
    return Response(r.content, media_type=r.headers.get("content-type", "image/jpeg"), headers={"Cache-Control": "public, max-age=86400"})
