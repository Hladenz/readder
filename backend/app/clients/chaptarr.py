"""Client for Chaptarr's Readarr-compatible v1 API."""

import asyncio
import time
from typing import Any
from urllib.parse import quote

import httpx

from ..config import get_settings


class ChaptarrError(Exception):
    pass


def _img(img: dict) -> str:
    """Prefer the remote URL; local Chaptarr paths go through Readder's image proxy (needs the API key)."""
    if img.get("remoteUrl"):
        return img["remoteUrl"]
    url = img.get("url") or ""
    if url.startswith("/"):
        return "/api/image?u=" + quote(url, safe="")
    return url


def _cover(book: dict) -> str:
    if book.get("remoteCover"):
        return book["remoteCover"]
    for img in book.get("images") or []:
        if img.get("coverType") == "cover":
            return _img(img)
    for ed in book.get("editions") or []:
        for img in ed.get("images") or []:
            if img.get("remoteUrl"):
                return img["remoteUrl"]
    return ""


def normalize_author(a: dict) -> dict:
    stats = a.get("statistics") or {}
    image = next((_img(i) for i in a.get("images") or [] if i.get("coverType") in ("poster", "headshot")), "")
    return {
        "id": a.get("id") or None,
        "foreign_author_id": str(a.get("foreignAuthorId") or ""),
        "name": a.get("authorName") or "",
        "overview": a.get("overview") or "",
        "image_url": image or a.get("remotePoster") or "",
        "book_count": stats.get("bookCount") or stats.get("totalBookCount") or 0,
        "available_count": stats.get("bookFileCount") or 0,
        "monitored": bool(a.get("monitored")),
        "follows_new": (a.get("ebookMonitorNewItems") or a.get("monitorNewItems") or "none") != "none",
        "genres": a.get("genres") or [],
        "rating": (a.get("ratings") or {}).get("value"),
    }


def normalize_book(book: dict, author_names: dict[int, str] | None = None) -> dict:
    """Flatten a Chaptarr book resource into what the UI needs."""
    author = book.get("author") or {}
    release = book.get("releaseDate") or ""
    stats = book.get("statistics") or {}
    from ..search import is_extra, split_series

    title, series, number = split_series(book.get("title") or "", book.get("seriesTitle") or "")
    if not release:  # Chaptarr sometimes only dates the editions
        release = next((e.get("releaseDate") for e in book.get("editions") or [] if e.get("releaseDate")), "") or ""
    return {
        "foreign_book_id": str(book.get("foreignBookId") or ""),
        "chaptarr_id": book.get("id") or None,
        "title": title,
        "full_title": book.get("title") or "",
        "series": series,
        "series_number": number,
        "omnibus": bool(book.get("isOmnibus")),
        "extra": is_extra(book.get("title") or "", bool(book.get("isOmnibus"))),
        "extra": is_extra(book.get("title") or "", bool(book.get("isOmnibus"))),
        "author": author.get("authorName") or (author_names or {}).get(book.get("authorId"), "") or book.get("authorTitle") or "",
        "author_id": book.get("authorId") or author.get("id") or None,
        "foreign_author_id": str(author.get("foreignAuthorId") or ""),
        "votes": (book.get("ratings") or {}).get("votes") or 0,
        "added": book.get("added") or "",
        "overview": book.get("overview") or "",
        "cover_url": _cover(book),
        "year": int(release[:4]) if release[:4].isdigit() else None,
        "release_date": release[:10] if release[:4].isdigit() else "",
        "rating": (book.get("ratings") or {}).get("value"),
        "pages": book.get("pageCount"),
        "genres": book.get("genres") or [],
        "has_file": bool(stats.get("bookFileCount") or book.get("hasFiles")),
    }


_cache: dict[str, tuple[float, Any]] = {}
CACHE_TTL = 60

# --- metadata searches (go out to Hardcover/Goodreads through Chaptarr) ---
SEARCH_TTL = 600  # seconds a search result is reused
BACKOFF = 60  # seconds to stop calling an endpoint after it is rate-limited
_search_cache: dict[tuple[str, str], tuple[float, list]] = {}
_inflight: dict[tuple[str, str], "asyncio.Future"] = {}
_paused_until: dict[str, float] = {}
_known_books: dict[str, dict] = {}  # foreignBookId -> full resource seen in any search, so requests need no new search


def _remember(data: list) -> None:
    for item in data:
        b = item.get("book") if "book" in item or "author" in item else item
        if b and b.get("foreignBookId"):
            _known_books[str(b["foreignBookId"])] = b
    while len(_known_books) > 5000:
        _known_books.pop(next(iter(_known_books)))


class RateLimited(ChaptarrError):
    pass


def _is_rate_limit(e: Exception) -> bool:
    msg = str(e).lower()
    return "429" in msg or "toomanyrequests" in msg or "too many requests" in msg or "rate limit" in msg


async def _metadata_call(kind: str, term: str, fetch) -> list:
    key = (kind, " ".join(term.lower().split()))
    now = time.monotonic()
    hit = _search_cache.get(key)
    if hit and now - hit[0] < SEARCH_TTL:
        return hit[1]
    if _paused_until.get(kind, 0) > now:
        if hit:  # stale is better than nothing
            return hit[1]
        raise RateLimited(f"Book search is resting for {int(_paused_until[kind] - now)}s after hitting the metadata provider's rate limit")
    if key in _inflight:  # same search already on its way
        return await asyncio.shield(_inflight[key])
    fut = asyncio.get_running_loop().create_future()
    _inflight[key] = fut
    try:
        data = await fetch() or []
        _remember(data)
        _search_cache[key] = (time.monotonic(), data)
        if len(_search_cache) > 500:
            for k, _ in sorted(_search_cache.items(), key=lambda kv: kv[1][0])[:100]:
                _search_cache.pop(k, None)
        fut.set_result(data)
        return data
    except ChaptarrError as e:
        if _is_rate_limit(e):
            _paused_until[kind] = time.monotonic() + BACKOFF
            e = RateLimited("The book metadata provider is rate-limiting searches. Try again in about a minute.")
        fut.set_exception(e)
        fut.exception()  # mark retrieved
        if hit:
            return hit[1]
        raise e
    finally:
        _inflight.pop(key, None)


def paused_for() -> float:
    """Seconds until metadata searches may be tried again (0 if they can go now)."""
    now = time.monotonic()
    return max([0.0] + [t - now for t in _paused_until.values()])


def clear_cache() -> None:
    _cache.clear()


class ChaptarrClient:
    def __init__(self, url: str | None = None, api_key: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        cfg = get_settings()
        self.base = (url or cfg.chaptarr_url).rstrip("/") + "/api/v1"
        self.headers = {"X-Api-Key": api_key if api_key is not None else cfg.chaptarr_api_key}
        self.transport = transport

    async def _req(self, method: str, path: str, timeout: float = 30, **kw) -> Any:
        async with httpx.AsyncClient(headers=self.headers, timeout=timeout, transport=self.transport) as c:
            try:
                r = await c.request(method, self.base + path, **kw)
            except httpx.HTTPError as e:
                raise ChaptarrError(f"Chaptarr unreachable: {e}") from e
        if r.status_code >= 400:
            raise ChaptarrError(f"Chaptarr {method} {path} -> {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else None

    async def status(self) -> dict:
        return await self._req("GET", "/system/status")

    async def get_book(self, book_id: int) -> dict:
        return await self._req("GET", f"/book/{book_id}")

    async def _cached(self, key: str, path: str, **kw) -> Any:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_TTL:
            return hit[1]
        data = await self._req("GET", path, **kw)
        _cache[key] = (time.monotonic(), data)
        return data

    async def books(self) -> list[dict]:
        """Every book Chaptarr knows (whole bibliographies of library authors). Cached briefly."""
        return await self._cached("books", "/book") or []

    async def authors(self) -> list[dict]:
        return await self._cached("authors", "/author") or []

    async def author(self, author_id: int) -> dict:
        return await self._req("GET", f"/author/{author_id}")

    async def author_lookup(self, term: str) -> list[dict]:
        return await self._req("GET", "/author/lookup", params={"term": term}) or []

    async def update_author(self, author: dict) -> dict:
        clear_cache()
        return await self._req("PUT", f"/author/{author['id']}", json=author)

    async def image(self, path: str) -> httpx.Response:
        root = self.base[: -len("/api/v1")]
        async with httpx.AsyncClient(headers=self.headers, timeout=30, transport=self.transport) as c:
            return await c.get(root + path)

    async def queue(self) -> list[dict]:
        data = await self._req("GET", "/queue", params={"pageSize": 500, "includeBook": "true"})
        return data.get("records", []) if isinstance(data, dict) else (data or [])

    async def releases(self, book_id: int) -> dict:
        """Ask every indexer what it has for a book, without downloading. Slow (often 10-60s)."""
        data = await self._req("GET", "/release", timeout=120, params={"bookId": book_id})
        return data if isinstance(data, dict) else {"releases": data or []}

    async def import_candidates(self, download_id: str) -> list[dict]:
        """Files of a finished download, with the book Chaptarr would import each one as."""
        return await self._req("GET", "/manualimport", params={"downloadId": download_id, "filterExistingFiles": "false"}) or []

    async def import_file(self, file: dict, book: dict) -> dict:
        """Import a downloaded file as `book`, overriding Chaptarr's own match. Runs in the background there."""
        editions = book.get("editions") or await self._req("GET", "/edition", params={"bookId": book["id"]}) or []
        ebooks = [e for e in editions if e.get("isEbook")]
        edition = next((e for e in ebooks if e.get("monitored")), None) or next(iter(ebooks), None)
        if not edition:
            raise ChaptarrError("Chaptarr has no ebook edition to import this download as")
        clear_cache()
        return await self.command("ManualImport", importMode="auto", replaceExistingFiles=False, files=[{
            "path": file["path"], "authorId": book["authorId"], "bookId": book["id"],
            "editionId": edition["id"], "foreignEditionId": edition["foreignEditionId"],
            "quality": file["quality"], "indexerFlags": file.get("indexerFlags") or 0,
            "downloadId": file.get("downloadId"), "disableReleaseSwitching": True,
        }])

    async def blocklist(self, queue_id: int) -> None:
        """Drop a release from the queue and blocklist it, so it isn't grabbed again for the same book."""
        await self._req("DELETE", f"/queue/{queue_id}", params={"removeFromClient": "false", "blocklist": "true", "skipRedownload": "true"})

    async def root_folders(self) -> list[dict]:
        return await self._req("GET", "/rootfolder") or []

    async def quality_profiles(self) -> list[dict]:
        return await self._req("GET", "/qualityprofile") or []

    async def metadata_profiles(self) -> list[dict]:
        return await self._req("GET", "/metadataprofile") or []

    async def command(self, name: str, **body) -> dict:
        return await self._req("POST", "/command", json={"name": name, **body})

    async def search(self, term: str) -> list[dict]:
        """Chaptarr's combined search: [{"book": {...}} | {"author": {...}}], richer than /book/lookup.

        Chaptarr forwards this to Hardcover, which rate-limits hard, so: cached, de-duplicated
        while in flight, and paused for a while after a 429.
        """
        return await _metadata_call("search", term, lambda: self._req("GET", "/search", params={"term": term}))

    async def lookup(self, term: str) -> list[dict]:
        return await _metadata_call("lookup", term, lambda: self._req("GET", "/book/lookup", params={"term": term}))

    async def _defaults(self) -> tuple[str, int, int]:
        """Ebook root folder and profiles: env overrides, else the root folder Chaptarr marks as the ebook default."""
        cfg = get_settings()
        folders = await self.root_folders()
        ebook_folders = [f for f in folders if f.get("isEffectiveDefaultEbook")] or folders
        if cfg.chaptarr_root_folder:
            folder = next((f for f in folders if f["path"].rstrip("/") == cfg.chaptarr_root_folder.rstrip("/")), {"path": cfg.chaptarr_root_folder})
        elif ebook_folders:
            folder = ebook_folders[0]
        else:
            raise ChaptarrError("Chaptarr has no root folder configured")
        qp = cfg.chaptarr_quality_profile_id or folder.get("ebookQualityProfileId") or (await self.quality_profiles())[0]["id"]
        mp = cfg.chaptarr_metadata_profile_id or folder.get("ebookMetadataProfileId") or (await self.metadata_profiles())[0]["id"]
        return folder["path"], qp, mp

    async def find_book(self, foreign_book_id: str, term: str, title: str = "") -> dict | None:
        """Chaptarr's own resource for a book: library first, then search, then lookup.

        Raises RateLimited rather than returning None while searches are paused, because a
        paused search answers from stale cache and a miss then means nothing.
        """
        known = next((b for b in await self.books() if str(b.get("foreignBookId")) == foreign_book_id), None)
        if known:
            return known
        if seen := _known_books.get(foreign_book_id):  # the user found it in a search we already made
            return seen
        for q in dict.fromkeys(q for q in (term, title) if q):
            for item in await self.search(q):
                if str((item.get("book") or {}).get("foreignBookId")) == foreign_book_id:
                    return item["book"]
        for q in (term, foreign_book_id):
            hit = next((b for b in await self.lookup(q) if str(b.get("foreignBookId")) == foreign_book_id), None)
            if hit:
                return hit
        if paused_for():
            raise RateLimited("The book metadata provider is rate-limiting searches")
        return None

    async def request_book(self, foreign_book_id: str, term: str, title: str = "") -> dict:
        """Add (or monitor + search) a book as an EBOOK. Returns the Chaptarr book resource.

        `term` is the text the user saw the book under (title + author), used to find
        Chaptarr's full resource so we can post it back.
        """
        book = await self.find_book(foreign_book_id, term, title)
        if book is None:
            raise ChaptarrError("Book not found in Chaptarr metadata")
        clear_cache()

        if book.get("id"):  # already in Chaptarr: make sure the ebook is monitored, then search
            updated = {**book, "monitored": True, "ebookMonitored": True, "mediaType": "ebook"}
            try:
                book = await self._req("PUT", f"/book/{book['id']}", json=updated) or updated
            except ChaptarrError:
                await self._req("PUT", "/book/monitor", json={"bookIds": [book["id"]], "monitored": True})
            await self.command("BookSearch", bookIds=[book["id"]])
            return book

        root, qp, mp = await self._defaults()
        author = dict(book.get("author") or {})
        for k in ("audiobookRootFolderPath", "audiobookQualityProfileId", "audiobookMetadataProfileId", "audiobookFolder"):
            author.pop(k, None)
        author.update(
            # Chaptarr's ebook-specific fields...
            ebookRootFolderPath=root, ebookQualityProfileId=qp, ebookMetadataProfileId=mp,
            ebookMonitored=True, ebookMonitorNewItems="none", lastSelectedMediaType="ebook",
            # ...plus the Readarr-style ones, which Chaptarr also accepts
            rootFolderPath=root, qualityProfileId=qp, metadataProfileId=mp,
            monitored=True, monitorNewItems="none",
            addOptions={"monitor": "none", "searchForMissingBooks": False},
        )
        payload = {**book, "author": author, "mediaType": "ebook", "monitored": True,
                   "ebookMonitored": True, "audiobookMonitored": False,
                   "addOptions": {"searchForNewBook": True}}
        return await self._req("POST", "/book", json=payload)
