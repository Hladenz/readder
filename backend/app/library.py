"""Shared logic: CWA sessions per user, library matching, Kindle delivery."""

import re

from rapidfuzz import fuzz

import asyncio
import logging
import sqlite3

from .clients import calibre_db
from .clients.cwa import CWASession
from .config import get_settings
from .models import User
from .security import decrypt_json, encrypt_json

log = logging.getLogger("readder.library")
FORMAT_ORDER = ["epub", "azw3", "mobi", "kepub", "pdf"]


def _clean(s: str) -> str:
    s = re.sub(r"\(.*?\)|\[.*?\]", "", s.lower())
    return re.sub(r"[^a-z0-9 ]+", " ", s.split(":")[0]).strip()


def _segments(title: str) -> list[str]:
    """Cleaned parts of a title: "Zodiac Academy 3: The Reckoning: A Romance" -> its series, title and subtitle."""
    title = re.sub(r"\(.*?\)|\[.*?\]", "", title)
    return [s for s in (_clean(p) for p in title.split(":")) if s]


def other_title(wanted: str, listed: str) -> bool:
    """Is `listed` a genuinely different title (e.g. the original-language one), not just a longer form?"""
    a, b = _clean(wanted), _clean(listed)
    if not a or not b:  # non-Latin titles clean to nothing
        return wanted.strip().lower() != listed.strip().lower()
    if a in _segments(listed) or b in _segments(wanted):
        return False
    return fuzz.token_set_ratio(a, b) < 85


def same_book(a: dict, b: dict) -> bool:
    """Two Chaptarr records for one work (e.g. a Hardcover and a Goodreads id).

    Deliberately strict: same author, same release day, and one's title is a whole part of the other's.
    """
    day_a, day_b = (a.get("releaseDate") or "")[:10], (b.get("releaseDate") or "")[:10]
    if not a.get("authorId") or a.get("authorId") != b.get("authorId") or not day_a or day_a != day_b:
        return False
    sa, sb = _segments(a.get("title") or ""), _segments(b.get("title") or "")
    if not sa or not sb:
        return False
    return sa == sb or (len(sa) == 1 and sa[0] in sb) or (len(sb) == 1 and sb[0] in sa)


def best_match(candidates: list[dict], title: str, author: str) -> dict | None:
    best, best_score = None, 0.0
    for c in candidates:
        t = fuzz.token_set_ratio(_clean(title), _clean(c["title"]))
        if _clean(title) in _segments(c["title"])[1:]:  # "Series 3: Title: Subtitle"
            t = 100
        a = fuzz.token_set_ratio(_clean(author), _clean(c["author"])) if author and c["author"] else 70
        score = t * 0.7 + a * 0.3
        if t >= 85 and score > best_score:
            best, best_score = c, score
    return best if best_score >= 80 else None


def user_session(user: User) -> CWASession:
    return CWASession(cookies=decrypt_json(user.cwa_cookies))


def save_session(user: User, sess: CWASession) -> None:
    user.cwa_cookies = encrypt_json(sess.cookies())


async def find_in_library(user: User, title: str, author: str) -> dict | None:
    cfg = get_settings()
    if cfg.calibre_db_path:
        try:
            results = await asyncio.to_thread(calibre_db.library_search, cfg.calibre_db_path, _clean(title))
            return best_match(results, title, author)
        except sqlite3.Error as e:  # unreadable mount, locked file...: fall back to OPDS
            log.warning("metadata.db unavailable (%s), using OPDS", e)
    async with user_session(user) as sess:
        auth = (cfg.cwa_username, cfg.cwa_password) if cfg.cwa_username else None
        results = []
        for q in (_clean(title), f"{_clean(title)} {_clean(author)}"):
            results = await sess.search(q, auth=auth)
            if results:
                break
        return best_match(results, title, author)


def pick_format(formats: list[str]) -> str | None:
    pref = get_settings().kindle_format
    order = [pref] + [f for f in FORMAT_ORDER if f != pref]
    return next((f for f in order if f in formats), formats[0] if formats else None)
