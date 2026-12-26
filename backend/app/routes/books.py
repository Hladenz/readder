"""Discovery, search and authors. Chaptarr is the source of truth for everything here."""

import asyncio
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlmodel import Session, select

from ..clients.chaptarr import ChaptarrClient, ChaptarrError, RateLimited, normalize_author, normalize_book
from ..db import get_session
from ..models import Request, User
from ..search import best_author, clean_authors, rank_books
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


THIN = 5  # fewer /search books than this and we also ask /book/lookup


async def _lookup_if_thin(c: ChaptarrClient, term: str, mixed) -> list | Exception:
    """Each provider call counts against Hardcover's rate limit: only make the second when the first fell short."""
    if not isinstance(mixed, Exception) and sum(1 for i in mixed if i.get("book")) >= THIN:
        return []
    try:
        return await c.lookup(term)
    except ChaptarrError as e:
        return e


@router.get("/books/search")
async def search(q: str = Query(min_length=3), user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Merged, cleaned and ranked results from Chaptarr (see app/search.py)."""
    c = ChaptarrClient()
    mixed, lib = await asyncio.gather(c.search(q), _library(c), return_exceptions=True)
    if isinstance(lib, Exception):
        _fail(lib)
    library, amap = lib
    lookup = await _lookup_if_thin(c, q, mixed)
    # Either source alone still gives a usable page; only fail if both did.
    if isinstance(mixed, Exception) and isinstance(lookup, Exception):
        raise HTTPException(429 if isinstance(mixed, RateLimited) else 502, str(mixed))
    notice = str(mixed) if isinstance(mixed, Exception) else ""
    mixed = [] if isinstance(mixed, Exception) else mixed
    lookup = [] if isinstance(lookup, Exception) else lookup
    names = {i: a.get("authorName", "") for i, a in amap.items()}
    votes = {str(b.get("foreignBookId")): b for b in lookup}

    books, seen = [], set()
    for raw in [i["book"] for i in mixed if i.get("book")] + lookup:
        fid = str(raw.get("foreignBookId") or "")
        if not fid or fid in seen:
            continue
        seen.add(fid)
        b = normalize_book(raw, names)
        if extra := votes.get(fid):  # /search lacks popularity; /book/lookup has it
            b["votes"] = b["votes"] or (extra.get("ratings") or {}).get("votes") or 0
            b["rating"] = b["rating"] or (extra.get("ratings") or {}).get("value")
        books.append(b)
    raw_books = books
    books = rank_books(books, q)[:48]

    by_foreign = {a.get("foreignAuthorId"): a for a in amap.values()}
    authors, seen_a = [], set()
    for raw in [i["author"] for i in mixed if i.get("author")]:
        fa = raw.get("foreignAuthorId")
        if fa in seen_a:
            continue
        seen_a.add(fa)
        known = by_foreign.get(fa)
        authors.append(normalize_author({**raw, **known, "images": known.get("images") or raw.get("images")} if known else raw))
    authors = clean_authors(authors, raw_books)
    # authors with books in the results first, then the rest
    in_results = Counter(b["author"] for b in books)
    authors.sort(key=lambda a: in_results[a["name"]], reverse=True)
    top = best_author(authors, q)
    return {"books": _annotate(books, session, user, library), "authors": authors[:18], "top_author": top,
            "notice": "Showing fewer results: " + notice if notice else ""}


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

    recs = [b for b in missing if b["foreign_book_id"] not in requested and b["cover_url"] and not b.get("extra")]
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
    """An author not in the library yet: their details plus every book Chaptarr's search lists for them."""
    c = ChaptarrClient()
    mixed, lib = await asyncio.gather(c.search(name), _library(c), return_exceptions=True)
    if isinstance(lib, Exception):
        _fail(lib)
    library = lib[0]
    lookup = await _lookup_if_thin(c, name, mixed)
    if isinstance(mixed, Exception):
        raise HTTPException(429 if isinstance(mixed, RateLimited) else 502, str(mixed))
    lookup = [] if isinstance(lookup, Exception) else lookup
    a = next((i["author"] for i in mixed if i.get("author") and str(i["author"].get("foreignAuthorId")) == foreign_author_id), None)
    if not a:
        raise HTTPException(404, "Author not found in Chaptarr's metadata")
    raws = [i["book"] for i in mixed if i.get("book")] + lookup
    seen, books = set(), []
    for r in raws:
        fid = str(r.get("foreignBookId") or "")
        same = str((r.get("author") or {}).get("foreignAuthorId")) == foreign_author_id or (r.get("author") or {}).get("authorName") == a.get("authorName")
        if fid and same and fid not in seen:
            seen.add(fid)
            books.append(normalize_book(r))
    books = [b for b in rank_books(books, name)]
    books.sort(key=lambda b: (b["series"] or "~", b["series_number"] or 0, -(b["year"] or 0)))
    return {"author": normalize_author(a), "books": _annotate(books, session, user, library)}


@router.post("/authors/{author_id}/follow")
async def follow(author_id: int, follow: bool = True, _: User = Depends(admin_user)):
    """Have Chaptarr monitor and grab this author's new releases."""
    c = ChaptarrClient()
    try:
        a = await c.author(author_id)
        mode = "all" if follow else "none"
        a.update(monitored=True if follow else a.get("monitored"), monitorNewItems=mode, ebookMonitorNewItems=mode,
                 ebookMonitored=True if follow else a.get("ebookMonitored"))
        return normalize_author(await c.update_author(a))
    except ChaptarrError as e:
        _fail(e)


@router.get("/image")
async def image(u: str, _: User = Depends(current_user)):
    """Proxy Chaptarr's local MediaCover images, which need the API key."""
    if not ("/MediaCover/" in u or "/MediaCoverProxy/" in u) or ".." in u or not u.startswith("/"):
        raise HTTPException(400, "Unsupported image path")
    try:
        r = await ChaptarrClient().image(u)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, str(e))
    if r.status_code != 200:
        raise HTTPException(r.status_code)
    return Response(r.content, media_type=r.headers.get("content-type", "image/jpeg"), headers={"Cache-Control": "public, max-age=86400"})
