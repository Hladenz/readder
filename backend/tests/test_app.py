import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.clients.cwa import parse_opds
from app.db import get_engine
from app.library import best_match
from app.main import app
from app.models import Request, Status
from app import worker

LOGIN_HTML = '<form><input type="hidden" name="csrf_token" value="tok"></form>'
ME_HTML = '<a id="top_admin" href="/admin/view">Admin</a><input id="kindle_mail" value="me@kindle.com">'
BOOK_HTML = '<input type="hidden" name="csrf_token" value="tok2">'
OPDS = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Dune</title>
<author><name>Frank Herbert</name></author>
<link href="/opds/download/42/epub/" rel="http://opds-spec.org/acquisition"/>
<link href="/opds/download/42/mobi/" rel="http://opds-spec.org/acquisition"/></entry></feed>"""
LOOKUP = [{"foreignBookId": "234225", "title": "Dune", "author": {"authorName": "Frank Herbert"},
           "remoteCover": "http://img/dune.jpg", "releaseDate": "1965-08-01T00:00:00Z", "overview": "Spice"}]


def test_parse_and_match():
    books = parse_opds(OPDS)
    assert books == [{"id": 42, "title": "Dune", "author": "Frank Herbert", "formats": ["epub", "mobi"]}]
    assert best_match(books, "Dune (Dune, #1)", "Frank Herbert")["id"] == 42
    assert best_match(books, "Children of Dune Messiah", "Someone") is None


@respx.mock
def test_full_flow():
    respx.get("http://cwa/login").respond(200, text=LOGIN_HTML)
    login = respx.post("http://cwa/login").respond(302, headers={"location": "/", "set-cookie": "session=abc; Path=/"})
    respx.get("http://cwa/me").respond(200, text=ME_HTML)
    respx.get(url__regex=r"http://chaptarr/api/v1/book/lookup.*").respond(200, json=LOOKUP)
    respx.get(url__regex=r"http://chaptarr/api/v1/search.*").respond(200, json=[{"book": LOOKUP[0]}, {"author": {"foreignAuthorId": "58", "authorName": "Frank Herbert", "images": [{"coverType": "poster", "url": "/MediaCover/1/poster.jpg"}]}}])
    respx.get("http://chaptarr/api/v1/rootfolder").respond(200, json=[{"path": "/books"}])
    respx.get("http://chaptarr/api/v1/qualityprofile").respond(200, json=[{"id": 1, "name": "eBook"}])
    respx.get("http://chaptarr/api/v1/metadataprofile").respond(200, json=[{"id": 2, "name": "Std"}])
    respx.get(url__regex=r"http://chaptarr/api/v1/author/lookup.*").respond(200, json=[
        {"foreignAuthorId": "58", "authorName": "Frank Herbert", "images": [{"coverType": "poster", "url": "/MediaCover/1/poster.jpg"}]}])
    library = respx.get("http://chaptarr/api/v1/book").respond(200, json=[
        {"id": 3, "foreignBookId": "999", "title": "Children of Dune", "authorId": 1, "statistics": {"bookFileCount": 0},
         "remoteCover": "http://img/c.jpg", "ratings": {"votes": 50, "value": 4}},
        {"id": 4, "foreignBookId": "998", "title": "Dune Messiah", "authorId": 1, "statistics": {"bookFileCount": 1}, "added": "2026-01-01"}])
    respx.get("http://chaptarr/api/v1/author").respond(200, json=[
        {"id": 1, "foreignAuthorId": "58", "authorName": "Frank Herbert", "statistics": {"bookCount": 2, "bookFileCount": 1}}])
    add = respx.post("http://chaptarr/api/v1/book").respond(201, json={**LOOKUP[0], "id": 7})

    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"username": "will", "password": "pw"})
        assert r.status_code == 200, r.text
        assert r.json()["is_admin"] and r.json()["kindle_email"] == "me@kindle.com"
        assert b"csrf_token=tok" in login.calls[0].request.content

        out = c.get("/api/books/search", params={"q": "dune"}).json()
        assert out["authors"][0]["name"] == "Frank Herbert" and out["authors"][0]["id"] == 1
        assert out["authors"][0]["image_url"].startswith("/api/image?u=%2FMediaCover")
        res = out["books"]
        assert res[0]["title"] == "Dune" and res[0]["year"] == 1965 and res[0]["request"] is None

        r = c.post("/api/requests", json={"foreign_book_id": "234225", "title": "Dune", "author": "Frank Herbert"})
        assert r.status_code == 201, r.text
        sent = add.calls[0].request
        import json
        body = json.loads(sent.content)
        assert body["author"]["rootFolderPath"] == "/books" and body["addOptions"]["searchForNewBook"]
        assert c.post("/api/requests", json={"foreign_book_id": "234225", "title": "Dune"}).status_code == 409
        assert c.get("/api/books/search", params={"q": "dune"}).json()["books"][0]["request"]["status"] == "requested"

        d = c.get("/api/discover").json()
        assert [b["title"] for b in d["recommended"]] == ["Children of Dune"]
        assert [b["title"] for b in d["recent"]] == ["Dune Messiah"] and d["recent"][0]["has_file"]
        assert d["authors"][0]["available_count"] == 1 and d["featured"]["title"] == "Children of Dune"
        req_id = r.json()["id"]

    # worker: downloading -> imported -> in CWA -> sent
    respx.get("http://chaptarr/api/v1/queue").respond(200, json={"records": [{"bookId": 7, "size": 100, "sizeleft": 25}]})
    book = respx.get("http://chaptarr/api/v1/book/7").respond(200, json={"id": 7, "statistics": {"bookFileCount": 0}})
    import asyncio
    asyncio.run(worker.tick())
    with Session(get_engine()) as s:
        req = s.get(Request, req_id)
        assert req.status == Status.downloading and req.progress == 0.75

    book.respond(200, json={"id": 7, "statistics": {"bookFileCount": 1}})
    respx.get(url__regex=r"http://cwa/opds/search/.*").respond(200, text=OPDS)
    respx.get("http://cwa/book/42").respond(200, text=BOOK_HTML)
    send = respx.post("http://cwa/send/42/epub/0").respond(200, json=[{"type": "success", "message": "queued"}])
    asyncio.run(worker.tick())
    with Session(get_engine()) as s:
        req = s.get(Request, req_id)
        assert req.status == Status.sent, req.error
        assert req.cwa_book_id == 42
    assert send.calls[0].request.headers["X-CSRFToken"] == "tok2"
    assert "session=abc" in send.calls[0].request.headers.get("cookie", "")


@respx.mock
def test_bad_login():
    respx.get("http://cwa/login").respond(200, text=LOGIN_HTML)
    respx.post("http://cwa/login").respond(200, text="bad")
    with TestClient(app) as c:
        assert c.post("/api/auth/login", json={"username": "x", "password": "y"}).status_code == 401
        assert c.get("/api/requests").status_code == 401
