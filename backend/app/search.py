"""Turning Chaptarr's raw search results into a good results page.

Chaptarr's /search gives ~30 mixed book/author hits with dates and author photos;
/book/lookup gives 5 books with popularity (votes). We merge both, then:
  * pull series info out of titles: "Mistborn: The Final Empire (Mistborn, #1)"
  * drop junk (summaries, study guides) and push box sets / split parts down
  * rank by how well the title/author matches the query, then popularity
  * order a series by its number when the query is the series name
"""

import re

from rapidfuzz import fuzz

SERIES_RE = re.compile(r"\s*\(([^()#]+?),?\s*#\s*([\d.]+)[^()]*\)\s*$")
JUNK_RE = re.compile(
    r"^(summary|study guide|analysis|workbook|sparknotes|cliffsnotes|quicklet|book summary)\b|"
    r"\b(summary (&|and) analysis|a summary of|study guide|by instaread|book companion|trivia|conversation starters|"
    r"a novel by .+ \||reader'?s guide|discussion guide|sidekick|sampler|series order|reading order|book list)\b",
    re.I,
)
COLLECTION_RE = re.compile(r"\b(box(ed)? set|books? \d+\s*[-–]\s*\d+|collection|omnibus|complete series|trilogy set)\b", re.I)
# Listings that aren't a book to go and find: samplers, sets, special editions, companions, compilations.
EXTRA_RE = re.compile(
    r"\b(sampler|leseprobe|preview|excerpt|free e-?book|special edition|collector'?s edition|deluxe edition|"
    r"anniversary edition|box(ed)? set|complete series|series set|books? set|\d+[- ]books?\b|collection \d+|omnibus|"
    r"(books?|band|b\u00e4nde|nos?\.?) ?\d+ ?[-\u2013] ?\d+|behind the stories|companion|select editions|reader'?s digest)\b"
    r"|#\d+ ?[-\u2013] ?\d+",
    re.I,
)
PART_RE = re.compile(r"\bpart \d+ of \d+\b", re.I)


def split_series(title: str, series_title: str = "") -> tuple[str, str, float | None]:
    """-> (clean title, series name, number). Uses Chaptarr's seriesTitle like 'Zodiac Academy #7' when present."""
    clean, name, num = title, "", None
    m = SERIES_RE.search(title)
    if m:
        clean, name, num = title[: m.start()].strip(), m.group(1).strip(), float(m.group(2))
    if series_title:
        sm = re.match(r"(.+?)\s*#\s*([\d.]+)", series_title)
        if sm:
            name, num = sm.group(1).strip(), float(sm.group(2))
        else:
            name = name or series_title
    return clean or title, name, num


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", s.lower()).strip()


JUNK_AUTHORS = {"abookaday", "instaread", "quickread", "bright summaries", "daily books", "conversation starters", "avery library",
                "bookbuddy", "titan read", "readtrepreneur publishing", "worth books", "supersummary"}


def is_placeholder_author(author: str, titles: set[str]) -> bool:
    """Chaptarr sometimes lists a title or series as its own 'author' (e.g. author 'Zodiac Academy')."""
    a = _norm(author)
    return not a or a in titles


def is_junk(title: str, author: str) -> bool:
    return bool(JUNK_RE.search(title)) or _norm(author) in JUNK_AUTHORS


def is_extra(title: str, omnibus: bool = False) -> bool:
    """A sampler, box set, special edition, companion or multi-title compilation rather than a book itself."""
    return omnibus or bool(EXTRA_RE.search(title) or COLLECTION_RE.search(title)) or ";" in title


def _edition_rank(b: dict) -> tuple:
    """Which of two listings of one work to keep: in the library with a file, known to Chaptarr, from Hardcover."""
    return (bool(b.get("has_file")), bool(b.get("chaptarr_id")), str(b.get("foreign_book_id", "")).startswith("hc:"))


def rank_books(books: list[dict], query: str) -> list[dict]:
    """Books are normalized dicts (see clients.chaptarr.normalize_book) with 'title', 'author', 'series', 'votes'."""
    q = _norm(query)
    is_isbn = bool(re.fullmatch(r"[\d\- ]{10,17}x?", query.strip(), re.I))
    max_votes = max((b.get("votes") or 0 for b in books), default=0) or 1
    titles = {_norm(b["title"]) for b in books} | {_norm(b.get("series") or "") for b in books} | {q}
    # Same work listed twice (e.g. a Goodreads and a Hardcover id): keep one, with the best popularity.
    # Prefer the copy already in the library, then the Hardcover edition: Goodreads ids are more often box
    # sets or translations, and Chaptarr's metadata refreshes tend to drop them later.
    merged: dict[tuple, dict] = {}
    for b in books:
        key = (_norm(b["title"]), _norm(b["author"]))
        if key in merged:
            if _edition_rank(b) > _edition_rank(merged[key]):
                merged[key], b = b, merged[key]
            m = merged[key]
            m["votes"] = max(m.get("votes") or 0, b.get("votes") or 0)
            m["rating"] = m.get("rating") or b.get("rating")
            m["year"] = m.get("year") or b.get("year")
            m["release_date"] = m.get("release_date") or b.get("release_date") or ""
            m["has_file"] = m.get("has_file") or b.get("has_file")
        else:
            merged[key] = b
    books = list(merged.values())
    max_votes = max((b.get("votes") or 0 for b in books), default=0) or 1
    out = []
    for pos, b in enumerate(books):
        if is_junk(b["title"], b["author"]) or is_placeholder_author(b["author"], titles):
            continue
        t, a, s = _norm(b["title"]), _norm(b["author"]), _norm(b.get("series") or "")
        match = max(
            fuzz.ratio(q, t) * 1.0,
            fuzz.token_set_ratio(q, t) * 0.92,
            fuzz.token_set_ratio(q, f"{t} {a}") * 0.88,
            fuzz.token_set_ratio(q, a) * 0.85,
            fuzz.token_set_ratio(q, s) * 0.9 if s else 0,
        )
        if is_isbn:
            match = 100
        # popularity settles ties between equally good title matches (several books called "Piranesi")
        score = match + 25 * ((b.get("votes") or 0) / max_votes) ** 0.5 - pos * 0.3
        if COLLECTION_RE.search(b["title"]) or PART_RE.search(b["title"]) or b.get("omnibus"):
            score -= 25
        out.append((score, b))
    out.sort(key=lambda x: x[0], reverse=True)
    ranked = [b for _, b in out]

    # A query that names a series ("harry potter", "mistborn") reads best in series order.
    series = [b for b in ranked if b.get("series") and fuzz.partial_ratio(q, _norm(b["series"])) >= 90]
    if len(series) >= 3:
        series.sort(key=lambda b: (b.get("series_number") is None, b.get("series_number") or 0))
        ranked = series + [b for b in ranked if b not in series]
    return ranked


def clean_authors(authors: list[dict], books: list[dict]) -> list[dict]:
    """Drop placeholder 'authors' named after a book or series, and junk publishers."""
    titles = {_norm(b["title"]) for b in books} | {_norm(b.get("full_title") or "") for b in books} | {_norm(b.get("series") or "") for b in books}
    return [a for a in authors if not is_placeholder_author(a["name"], titles) and _norm(a["name"]) not in JUNK_AUTHORS]


def best_author(authors: list[dict], query: str) -> dict | None:
    """The author the query most likely means, if it's clearly a name search."""
    q = _norm(query)
    scored = sorted(((fuzz.token_sort_ratio(q, _norm(a["name"])), a) for a in authors), key=lambda x: x[0], reverse=True)
    return scored[0][1] if scored and scored[0][0] >= 85 else None
