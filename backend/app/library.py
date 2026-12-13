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


def best_match(candidates: list[dict], title: str, author: str) -> dict | None:
    best, best_score = None, 0.0
    for c in candidates:
        t = fuzz.token_set_ratio(_clean(title), _clean(c["title"]))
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
