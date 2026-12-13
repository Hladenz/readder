"""Optional read-only access to CWA's SQLite databases.

* metadata.db: the Calibre library (books, authors, formats, identifiers)
* app.db: Calibre-Web's settings DB (users, their Kindle email and roles)

Mount them into the container read-only and set CALIBRE_DB_PATH / CWA_APP_DB_PATH.
They are opened with mode=ro and never written to.
"""

import os
import sqlite3
from contextlib import closing

ROLE_ADMIN = 1  # Calibre-Web role bitmask


def _connect(path: str) -> sqlite3.Connection:
    uri = "file:" + os.path.abspath(path).replace("\\", "/") + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def library_search(path: str, title: str, isbns: list[str] | None = None) -> list[dict]:
    """Candidate books from metadata.db: ISBN matches first, then title words."""
    words = [w for w in title.split() if len(w) > 2][:4] or [title]
    where = " AND ".join("b.title LIKE ?" for _ in words)
    params: list = [f"%{w}%" for w in words]
    isbns = [i for i in (isbns or []) if i]
    if isbns:
        where = f"({where}) OR b.id IN (SELECT book FROM identifiers WHERE type='isbn' AND val IN ({','.join('?' * len(isbns))}))"
        params += isbns
    sql = f"""
        SELECT b.id, b.title,
               (SELECT group_concat(a.name, ' & ') FROM books_authors_link l JOIN authors a ON a.id = l.author WHERE l.book = b.id) AS author,
               (SELECT group_concat(lower(d.format)) FROM data d WHERE d.book = b.id) AS formats
        FROM books b WHERE {where} ORDER BY b.timestamp DESC LIMIT 25"""
    with closing(_connect(path)) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [{"id": r["id"], "title": r["title"], "author": r["author"] or "",
             "formats": (r["formats"] or "").split(",") if r["formats"] else []} for r in rows]


def user_profile(path: str, username: str) -> dict | None:
    with closing(_connect(path)) as conn:
        row = conn.execute("SELECT kindle_mail, role FROM user WHERE lower(name) = lower(?)", (username,)).fetchone()
    if not row:
        return None
    return {"kindle_email": row["kindle_mail"] or "", "is_admin": bool((row["role"] or 0) & ROLE_ADMIN)}


def mail_sender(path: str) -> str:
    """The address CWA sends Kindle email from (Admin > Email server settings)."""
    with closing(_connect(path)) as conn:
        row = conn.execute("SELECT mail_from FROM settings LIMIT 1").fetchone()
    return (row["mail_from"] or "") if row else ""
