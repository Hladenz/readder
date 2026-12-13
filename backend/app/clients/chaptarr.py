"""Client for Chaptarr's Readarr-compatible v1 API."""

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
        "follows_new": (a.get("monitorNewItems") or "none") != "none",
        "genres": a.get("genres") or [],
        "rating": (a.get("ratings") or {}).get("value"),
    }


def normalize_book(book: dict, author_names: dict[int, str] | None = None) -> dict:
    """Flatten a Chaptarr book resource into what the UI needs."""
    author = book.get("author") or {}
    release = book.get("releaseDate") or ""
    stats = book.get("statistics") or {}
    return {
        "foreign_book_id": str(book.get("foreignBookId") or ""),
        "chaptarr_id": book.get("id") or None,
        "title": book.get("title") or "",
        "author": author.get("authorName") or (author_names or {}).get(book.get("authorId"), "") or book.get("authorTitle") or "",
        "author_id": book.get("authorId") or author.get("id") or None,
        "foreign_author_id": str(author.get("foreignAuthorId") or ""),
        "votes": (book.get("ratings") or {}).get("votes") or 0,
        "added": book.get("added") or "",
        "overview": book.get("overview") or "",
        "cover_url": _cover(book),
        "year": int(release[:4]) if release[:4].isdigit() else None,
        "rating": (book.get("ratings") or {}).get("value"),
        "pages": book.get("pageCount"),
        "genres": book.get("genres") or [],
        "has_file": bool(stats.get("bookFileCount")),
    }


_cache: dict[str, tuple[float, Any]] = {}
CACHE_TTL = 60


def clear_cache() -> None:
    _cache.clear()


class ChaptarrClient:
    def __init__(self, url: str | None = None, api_key: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        cfg = get_settings()
        self.base = (url or cfg.chaptarr_url).rstrip("/") + "/api/v1"
        self.headers = {"X-Api-Key": api_key if api_key is not None else cfg.chaptarr_api_key}
        self.transport = transport

    async def _req(self, method: str, path: str, **kw) -> Any:
        async with httpx.AsyncClient(headers=self.headers, timeout=30, transport=self.transport) as c:
            try:
                r = await c.request(method, self.base + path, **kw)
            except httpx.HTTPError as e:
                raise ChaptarrError(f"Chaptarr unreachable: {e}") from e
        if r.status_code >= 400:
            raise ChaptarrError(f"Chaptarr {method} {path} -> {r.status_code}: {r.text[:300]}")
        return r.json() if r.content else None

    async def status(self) -> dict:
        return await self._req("GET", "/system/status")

    async def lookup(self, term: str) -> list[dict]:
        return await self._req("GET", "/book/lookup", params={"term": term}) or []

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

    async def root_folders(self) -> list[dict]:
        return await self._req("GET", "/rootfolder") or []

    async def quality_profiles(self) -> list[dict]:
        return await self._req("GET", "/qualityprofile") or []

    async def metadata_profiles(self) -> list[dict]:
        return await self._req("GET", "/metadataprofile") or []

    async def command(self, name: str, **body) -> dict:
        return await self._req("POST", "/command", json={"name": name, **body})

    async def _defaults(self) -> tuple[str, int, int]:
        cfg = get_settings()
        root = cfg.chaptarr_root_folder
        if not root:
            folders = await self.root_folders()
            if not folders:
                raise ChaptarrError("Chaptarr has no root folder configured")
            root = folders[0]["path"]
        qp = cfg.chaptarr_quality_profile_id or (await self.quality_profiles())[0]["id"]
        mp = cfg.chaptarr_metadata_profile_id or (await self.metadata_profiles())[0]["id"]
        return root, qp, mp

    async def request_book(self, foreign_book_id: str, term: str) -> dict:
        """Add (or monitor + search) a book. Returns the Chaptarr book resource.


        `term` is the search text the user saw the book under (title + author); we re-run
        the lookup so we post Chaptarr's own full resource back to it.
        """
        book = None
        for q in (term, foreign_book_id):
            results = await self.lookup(q)
            book = next((b for b in results if str(b.get("foreignBookId")) == foreign_book_id), None)
            if book:
                break
        if book is None:
            raise ChaptarrError("Book not found in Chaptarr metadata")

        clear_cache()
        if not book.get("id"):  # lookup may not flag books Chaptarr already tracks
            known = next((b for b in await self.books() if str(b.get("foreignBookId")) == foreign_book_id), None)
            if known:
                book = known
        if book.get("id"):  # already known to Chaptarr: monitor and search
            await self._req("PUT", "/book/monitor", json={"bookIds": [book["id"]], "monitored": True})
            await self.command("BookSearch", bookIds=[book["id"]])
            return book

        root, qp, mp = await self._defaults()
        author = dict(book.get("author") or {})
        author.update(
            qualityProfileId=qp,
            metadataProfileId=mp,
            rootFolderPath=root,
            monitored=True,
            monitorNewItems="none",
            addOptions={"monitor": "none", "searchForMissingBooks": False},
        )
        payload = dict(book)
        payload.update(author=author, monitored=True, addOptions={"searchForNewBook": True})
        return await self._req("POST", "/book", json=payload)
