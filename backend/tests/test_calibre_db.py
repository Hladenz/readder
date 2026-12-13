import sqlite3

from app.clients.calibre_db import library_search, user_profile
from app.library import best_match


def make_dbs(tmp_path):
    meta = tmp_path / "metadata.db"
    c = sqlite3.connect(meta)
    c.executescript("""
      CREATE TABLE books (id INTEGER PRIMARY KEY, title TEXT, timestamp TEXT);
      CREATE TABLE authors (id INTEGER PRIMARY KEY, name TEXT);
      CREATE TABLE books_authors_link (book INTEGER, author INTEGER);
      CREATE TABLE data (book INTEGER, format TEXT, name TEXT);
      CREATE TABLE identifiers (book INTEGER, type TEXT, val TEXT);
      INSERT INTO books VALUES (5, 'Piranesi', '2026-01-01'), (6, 'Jonathan Strange & Mr Norrell', '2025-01-01');
      INSERT INTO authors VALUES (1, 'Susanna Clarke');
      INSERT INTO books_authors_link VALUES (5, 1), (6, 1);
      INSERT INTO data VALUES (5, 'EPUB', 'x'), (5, 'AZW3', 'x');
      INSERT INTO identifiers VALUES (6, 'isbn', '9780747574101');
    """)
    c.commit(); c.close()
    app_db = tmp_path / "app.db"
    c = sqlite3.connect(app_db)
    c.executescript("""
      CREATE TABLE user (id INTEGER PRIMARY KEY, name TEXT, kindle_mail TEXT, role INTEGER);
      INSERT INTO user VALUES (1, 'admin', 'a@kindle.com', 1|2|4), (2, 'reader', 'r@kindle.com', 2);
    """)
    c.commit(); c.close()
    return str(meta), str(app_db)


def test_library_search(tmp_path):
    meta, _ = make_dbs(tmp_path)
    hits = library_search(meta, "Piranesi")
    assert hits == [{"id": 5, "title": "Piranesi", "author": "Susanna Clarke", "formats": ["epub", "azw3"]}]
    assert best_match(hits, "Piranesi", "Susanna Clarke")["id"] == 5
    assert library_search(meta, "nothing here", ["9780747574101"])[0]["id"] == 6


def test_user_profile(tmp_path):
    _, app_db = make_dbs(tmp_path)
    assert user_profile(app_db, "Admin") == {"kindle_email": "a@kindle.com", "is_admin": True}
    assert user_profile(app_db, "reader") == {"kindle_email": "r@kindle.com", "is_admin": False}
    assert user_profile(app_db, "ghost") is None
