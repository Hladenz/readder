import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.clients.cwa import parse_opds
from app.db import get_engine
from app.library import best_match, same_book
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


@respx.mock
def test_rate_limited_request_is_queued_then_retried():
    import asyncio
    from app.clients import chaptarr
    respx.get("http://cwa/login").respond(200, text=LOGIN_HTML)
    respx.post("http://cwa/login").respond(302, headers={"location": "/", "set-cookie": "session=abc; Path=/"})
    respx.get("http://cwa/me").respond(200, text=ME_HTML)
    respx.get("http://chaptarr/api/v1/book").respond(200, json=[])
    search = respx.get(url__regex=r"http://chaptarr/api/v1/search.*").respond(429, text="Too Many Requests")
    lookup = respx.get(url__regex=r"http://chaptarr/api/v1/book/lookup.*").respond(429, text="Too Many Requests")
    respx.get("http://chaptarr/api/v1/rootfolder").respond(200, json=[{"path": "/books"}])
    respx.get("http://chaptarr/api/v1/qualityprofile").respond(200, json=[{"id": 1}])
    respx.get("http://chaptarr/api/v1/metadataprofile").respond(200, json=[{"id": 2}])
    add = respx.post("http://chaptarr/api/v1/book").respond(201, json={"foreignBookId": "hc:506116", "id": 9})
    respx.get("http://chaptarr/api/v1/queue").respond(200, json={"records": []})
    respx.get("http://chaptarr/api/v1/book/9").respond(200, json={"id": 9, "statistics": {"bookFileCount": 0}})

    with TestClient(app) as c:
        assert c.post("/api/auth/login", json={"username": "will", "password": "pw"}).status_code == 200
        r = c.post("/api/requests", json={"foreign_book_id": "hc:506116", "title": "Hate", "author": "Tate James"})
        assert r.status_code == 201, r.text
        assert r.json()["status"] == "requested" and r.json()["error"].startswith("Queued")
        req_id = r.json()["id"]

    asyncio.run(worker.tick())  # still paused: nothing sent
    assert not add.calls

    chaptarr._paused_until.clear()
    search.respond(200, json=[{"book": {"foreignBookId": "hc:506116", "title": "Hate", "author": {"authorName": "Tate James"}}}])
    asyncio.run(worker.tick())
    assert add.calls
    with Session(get_engine()) as s:
        req = s.get(Request, req_id)
        assert req.chaptarr_book_id == 9 and req.error == "" and req.status == Status.searching


@respx.mock
def test_failed_request_is_retried_automatically():
    import asyncio
    from datetime import datetime, timedelta, timezone
    from app.models import User
    respx.get("http://chaptarr/api/v1/queue").respond(200, json={"records": []})
    cmd = respx.post("http://chaptarr/api/v1/command").respond(201, json={})
    respx.get(url__regex=r"http://chaptarr/api/v1/book/\d+$").respond(200, json={"statistics": {"bookFileCount": 0}})
    with Session(get_engine()) as s:
        uid = s.exec(__import__("sqlmodel").select(User)).first().id
        old = datetime.now(timezone.utc) - timedelta(hours=2)
        req = Request(user_id=uid, foreign_book_id="x1", title="X", chaptarr_book_id=11, status=Status.failed,
                      error="boom", updated_at=old)
        fresh = Request(user_id=uid, foreign_book_id="x2", title="Y", chaptarr_book_id=12, status=Status.failed,
                        error="boom")
        s.add(req); s.add(fresh); s.commit(); rid, fid = req.id, fresh.id
    asyncio.run(worker.tick())
    assert len(cmd.calls) == 1
    with Session(get_engine()) as s:
        assert s.get(Request, rid).status == Status.searching and s.get(Request, rid).error == ""
        assert s.get(Request, fid).status == Status.failed  # not due yet


@respx.mock
def test_blocked_import_is_explained_then_cleared():
    import asyncio
    from app.models import User
    blocked = {"bookId": 21, "size": 100, "sizeleft": 0, "trackedDownloadState": "importBlocked", "statusMessages": [
        {"title": "x", "messages": ["Import completion could not be proven"]},
        {"title": "x.epub", "messages": ["Rejected: matched another book"]}]}
    respx.get("http://chaptarr/api/v1/queue").respond(200, json={"records": [blocked]})
    book = respx.get("http://chaptarr/api/v1/book/21").respond(200, json={"id": 21, "statistics": {"bookFileCount": 0}})
    respx.get(url__regex=r"http://chaptarr/api/v1/book/\d+$").respond(200, json={"statistics": {"bookFileCount": 0}})
    respx.post("http://chaptarr/api/v1/command").respond(201, json={})
    with Session(get_engine()) as s:
        uid = s.exec(__import__("sqlmodel").select(User)).first().id
        req = Request(user_id=uid, foreign_book_id="x21", title="Z", chaptarr_book_id=21, send_to_kindle=False)
        s.add(req); s.commit(); rid = req.id
    asyncio.run(worker.tick())
    with Session(get_engine()) as s:
        req = s.get(Request, rid)
        assert req.status == Status.downloading
        assert "manual import" in req.error and "Rejected: matched another book" in req.error
    book.respond(200, json={"id": 21, "statistics": {"bookFileCount": 1}})
    asyncio.run(worker.tick())
    with Session(get_engine()) as s:
        req = s.get(Request, rid)
        assert req.status == Status.imported and req.error == ""


def test_search_notes():
    note = worker._search_note
    assert note({"releases": []}) == "No copies found."
    assert "2 of 8 indexers" in note({"releases": [], "indexersQueried": 8, "indexersFailed": 2})
    out = note({"releases": [{"approved": False, "rejections": ["Unknown is not wanted in profile", "Not enough seeders: 2. Minimum seeders: 3"]},
                             {"approved": False, "rejections": ["Not enough seeders: 0. Minimum seeders: 3"]}]})
    assert out == "2 copies found, but none met your Chaptarr settings: too few seeders (2), file type not allowed or not stated (1)."
    assert note({"releases": [{"approved": False, "rejections": []}]}) == "1 copy found, but it didn't meet your Chaptarr settings."


def test_other_title():
    from app.library import other_title
    assert other_title("Through My Window", "A través de mi ventana")
    assert other_title("Through My Window", "Из моего окна")
    assert not other_title("The Reckoning", "Zodiac Academy 3: The Reckoning")
    assert not other_title("Bully", "Bully (Fall Away, #1)")


def test_old_database_gets_new_columns():
    from sqlalchemy import text
    from sqlmodel import create_engine
    from app.db import _add_missing_columns
    e = create_engine("sqlite://")
    with e.begin() as c:
        c.execute(text("CREATE TABLE request (id INTEGER PRIMARY KEY, title VARCHAR)"))
        c.execute(text("INSERT INTO request (title) VALUES ('Old')"))
    _add_missing_columns(e)
    _add_missing_columns(e)  # safe to repeat
    with e.begin() as c:
        assert c.execute(text("SELECT title, searched_at, search_note, title_note FROM request")).one() == ("Old", None, "", "")


@respx.mock
@pytest.mark.parametrize("approved", [False, True])
def test_missing_book_is_searched_daily_and_explained(approved):
    import asyncio
    from datetime import datetime, timedelta, timezone
    from app.models import User
    respx.get("http://chaptarr/api/v1/queue").respond(200, json={"records": []})
    respx.get("http://chaptarr/api/v1/book/51").respond(200, json={"id": 51, "title": "A través de mi ventana", "statistics": {"bookFileCount": 0}})
    respx.get(url__regex=r"http://chaptarr/api/v1/book/\d+$").respond(200, json={"statistics": {"bookFileCount": 0}})
    rel = respx.get(url__regex=r"http://chaptarr/api/v1/release.*").respond(200, json={"releases": [{"approved": True}] if approved else []})
    cmd = respx.post("http://chaptarr/api/v1/command").respond(201, json={"id": 1})
    now = datetime.now(timezone.utc)
    with Session(get_engine()) as s:
        uid = s.exec(__import__("sqlmodel").select(User)).first().id
        req = Request(user_id=uid, foreign_book_id="x51", title="Through My Window", chaptarr_book_id=51, status=Status.searching, updated_at=now)
        s.add(req); s.commit(); rid = req.id

    def load(**changes):
        with Session(get_engine()) as s:
            r = s.get(Request, rid)
            for k, v in changes.items():
                setattr(r, k, v)
            s.add(r); s.commit(); s.refresh(r)
            return r

    asyncio.run(worker.tick())
    assert not rel.calls and "A través de mi ventana" in load().title_note  # too soon to search, title already flagged
    load(updated_at=now - timedelta(minutes=11))
    asyncio.run(worker.tick())
    asyncio.run(worker.tick())
    assert len(rel.calls) == 1 and len(cmd.calls) == approved
    assert load().search_note == ("Found a copy and asked Chaptarr to download it." if approved else "No copies found.")
    load(searched_at=now - timedelta(hours=25))
    rel.respond(500)
    asyncio.run(worker.tick())
    asyncio.run(worker.tick())
    assert len(rel.calls) == 2 and load().search_note != worker.SEARCH_FAILED  # failed check: keeps the note, waits an hour
    load(searched_at=now - timedelta(hours=25), search_note="")
    asyncio.run(worker.tick())
    assert load().search_note == worker.SEARCH_FAILED
    with Session(get_engine()) as s:
        s.delete(s.get(Request, rid)); s.commit()


RECKONING = {"id": 31, "authorId": 1, "title": "The Reckoning", "releaseDate": "2019-10-04T00:00:00Z", "mediaType": "ebook",
             "statistics": {"bookFileCount": 0}, "editions": [
                 {"id": 1, "foreignEditionId": "paper", "isEbook": False, "monitored": False},
                 {"id": 2, "foreignEditionId": "ebook", "isEbook": True, "monitored": True}]}
DUPLICATE = {**RECKONING, "id": 70, "title": "Zodiac Academy 3: The Reckoning"}


def test_series_prefixed_titles():
    lib = [{"id": 2, "title": "Zodiac Academy 7: Heartless Sky", "author": "Caroline Peckham & Susanne Valenti"},
           {"id": 11, "title": "Zodiac Academy 3: The Reckoning: An Academy Bully Romance (Beasts)", "author": "Caroline Peckham & Susanne Valenti"}]
    assert best_match(lib, "The Reckoning", "Caroline Peckham")["id"] == 11
    assert best_match(lib, "The Reckoning", "John Grisham") is None
    assert best_match(lib, "The Awakening", "Caroline Peckham") is None
    assert same_book(RECKONING, DUPLICATE) and same_book(DUPLICATE, RECKONING)
    assert not same_book(RECKONING, {**DUPLICATE, "title": "Zodiac Academy 7: Heartless Sky"})
    assert not same_book(RECKONING, {**DUPLICATE, "releaseDate": "2020-01-01T00:00:00Z"})
    assert not same_book(RECKONING, {**DUPLICATE, "authorId": 2})


@respx.mock
# A duplicate of the requested book is imported as the requested book. A download that is really another
# book (mislabelled release) is imported as that book, and the requested one is searched for again.
@pytest.mark.parametrize("other,into", [(DUPLICATE, 31), ({**DUPLICATE, "title": "Zodiac Academy 7: Heartless Sky"}, 70)])
def test_blocked_import_of_duplicate_is_resolved_once(other, into):
    import asyncio
    import json
    from app.models import User
    worker._import_tried.clear()
    respx.get("http://chaptarr/api/v1/queue").respond(200, json={"records": [
        {"id": 77, "bookId": 31, "downloadId": "d1", "size": 1, "sizeleft": 0, "trackedDownloadState": "importBlocked"}]})
    blocked = respx.delete(url__regex=r"http://chaptarr/api/v1/queue/77.*").respond(200)
    respx.get("http://chaptarr/api/v1/book/31").respond(200, json=RECKONING)
    respx.get("http://chaptarr/api/v1/book/70").respond(200, json=other)
    respx.get(url__regex=r"http://chaptarr/api/v1/book/\d+$").respond(200, json={"statistics": {"bookFileCount": 0}})
    respx.get(url__regex=r"http://chaptarr/api/v1/manualimport.*").respond(200, json=[
        {"path": "/d/x.epub", "quality": {}, "downloadId": "d1", "rejections": [], "book": {"id": 70}}])
    cmd = respx.post("http://chaptarr/api/v1/command").respond(201, json={"id": 1})
    with Session(get_engine()) as s:
        uid = s.exec(__import__("sqlmodel").select(User)).first().id
        req = Request(user_id=uid, foreign_book_id="x31", title="The Reckoning", chaptarr_book_id=31, send_to_kindle=False)
        s.add(req); s.commit(); rid = req.id

    def sent():
        bodies = [json.loads(c.request.content) for c in cmd.calls]
        return [b["files"][0] for b in bodies if b["name"] == "ManualImport"]

    def error():
        with Session(get_engine()) as s:
            return s.get(Request, rid).error

    def searched():
        return [b for b in (json.loads(c.request.content) for c in cmd.calls) if b["name"] == "BookSearch" and b["bookIds"] == [31]]

    asyncio.run(worker.tick())
    assert len(sent()) == 1 and sent()[0]["bookId"] == into and sent()[0]["foreignEditionId"] == "ebook"
    assert bool(searched()) == (into != 31) and bool(error()) == (into != 31)
    assert blocked.called == (into != 31) and (not blocked.called or "blocklist=true" in str(blocked.calls[0].request.url))
    asyncio.run(worker.tick())  # still blocked: don't loop, tell the user
    assert len(sent()) == 1 and "manual import" in error()
    with Session(get_engine()) as s:
        s.delete(s.get(Request, rid)); s.commit()


@respx.mock
def test_search_skips_lookup_when_search_is_enough():
    respx.get("http://cwa/login").respond(200, text=LOGIN_HTML)
    respx.post("http://cwa/login").respond(302, headers={"location": "/", "set-cookie": "session=abc; Path=/"})
    respx.get("http://cwa/me").respond(200, text=ME_HTML)
    respx.get("http://chaptarr/api/v1/book").respond(200, json=[])
    respx.get("http://chaptarr/api/v1/author").respond(200, json=[])
    hits = [{"book": {"foreignBookId": f"hc:{i}", "title": f"Dune {i}", "author": {"authorName": "F"}}} for i in range(6)]
    respx.get(url__regex=r"http://chaptarr/api/v1/search.*").respond(200, json=hits)
    lookup = respx.get(url__regex=r"http://chaptarr/api/v1/book/lookup.*").respond(200, json=[])
    with TestClient(app) as c:
        assert c.post("/api/auth/login", json={"username": "will", "password": "pw"}).status_code == 200
        assert len(c.get("/api/books/search", params={"q": "dune"}).json()["books"]) == 6
    assert not lookup.calls


def test_request_on_behalf_of_someone_else(monkeypatch):
    from app.models import User
    from app.routes import requests as routes
    from app.security import current_user

    async def fake_submit(req):
        req.chaptarr_book_id = 5
    monkeypatch.setattr(routes, "submit", fake_submit)
    with Session(get_engine()) as s:
        admin, reader, other = User(username="boss", is_admin=True), User(username="ann"), User(username="bob")
        s.add_all([admin, reader, other]); s.commit()
        for u in (admin, reader, other):
            s.refresh(u)
        s.expunge_all()
    book = {"foreign_book_id": "behalf-1", "title": "Emma", "author": "Jane Austen"}
    with TestClient(app) as c:
        try:
            app.dependency_overrides[current_user] = lambda: admin
            r = c.post("/api/requests", json={**book, "for_user_id": reader.id})
            assert r.status_code == 201, r.text
            assert r.json()["user_id"] == reader.id and r.json()["username"] == "ann"
            assert c.post("/api/requests", json={**book, "for_user_id": reader.id}).status_code == 409
            assert c.post("/api/requests", json={**book, "for_user_id": 99999}).status_code == 404
            # the admin can still request the same book for themselves
            assert c.post("/api/requests", json=book).status_code == 201

            app.dependency_overrides[current_user] = lambda: other
            assert c.post("/api/requests", json={**book, "for_user_id": reader.id}).status_code == 403
            # someone else already asked for it: bob can still get his own copy
            assert c.post("/api/requests", json=book).status_code == 201
        finally:
            app.dependency_overrides.pop(current_user, None)


@respx.mock
def test_book_removed_from_chaptarr_and_stale_download():
    import asyncio
    from app.models import User
    respx.get("http://chaptarr/api/v1/queue").respond(200, json={"records": []})
    respx.get("http://chaptarr/api/v1/book/404404").respond(404, json={"title": "Not Found"})
    respx.get("http://chaptarr/api/v1/book/505505").respond(200, json={"id": 505505, "statistics": {"bookFileCount": 0}})
    respx.get(url__regex=r"http://chaptarr/api/v1/book/\d+$").respond(200, json={"statistics": {"bookFileCount": 0}})  # other tests' requests
    respx.post("http://chaptarr/api/v1/command").respond(201, json={})
    respx.get(url__regex=r"http://chaptarr/api/v1/release.*").respond(200, json=[])
    with Session(get_engine()) as s:
        uid = s.exec(__import__("sqlmodel").select(User)).first().id
        gone = Request(user_id=uid, foreign_book_id="gr:gone", title="Box Set", chaptarr_book_id=404404, status=Status.searching)
        stale = Request(user_id=uid, foreign_book_id="hc:stale", title="Stale", chaptarr_book_id=505505, status=Status.downloading)
        s.add(gone); s.add(stale); s.commit(); gid, sid = gone.id, stale.id
    asyncio.run(worker.tick())
    asyncio.run(worker.tick())  # removed editions are not retried on their own
    with Session(get_engine()) as s:
        g = s.get(Request, gid)
        assert g.status == Status.failed and g.error == worker.REMOVED and g.chaptarr_book_id is None
        assert s.get(Request, sid).status == Status.searching
