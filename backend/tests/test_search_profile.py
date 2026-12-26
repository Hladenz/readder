import json
from urllib.parse import parse_qsl

import pytest
import respx

from app.clients.chaptarr import ChaptarrClient
from app.clients.cwa import CWAError, CWASession, update_profile
from app.search import clean_authors, rank_books, split_series


def bk(title, author, votes=0, series="", num=None):
    return {"title": title, "full_title": title, "author": author, "votes": votes, "series": series, "series_number": num}


def test_split_series():
    assert split_series("Mistborn: The Final Empire (Mistborn, #1)") == ("Mistborn: The Final Empire", "Mistborn", 1.0)
    assert split_series("Heartless Sky", "Zodiac Academy #7") == ("Heartless Sky", "Zodiac Academy", 7.0)
    assert split_series("Piranesi") == ("Piranesi", "", None)


def test_rank_popularity_junk_and_series():
    books = [bk("Piranesi", "Giovanni Battista Piranesi", 10), bk("Piranesi", "Susanna Clarke", 600000),
             bk("Summary of Piranesi", "aBookaDay", 900), bk("Piranesi", "Piranesi")]
    assert [b["author"] for b in rank_books(books, "piranesi")] == ["Susanna Clarke", "Giovanni Battista Piranesi"]

    hp = [bk(f"Harry Potter {n}", "J.K. Rowling", 1000 * n, "Harry Potter", n) for n in (3, 5, 1, 7, 2)]
    assert [b["series_number"] for b in rank_books(hp, "harry potter")] == [1, 2, 3, 5, 7]

    sets = [bk("Zodiac Academy, Books 1-6", "C P", 99999), bk("The Awakening", "C P", 10)]
    assert rank_books(sets, "the awakening")[0]["title"] == "The Awakening"


def test_dupes_merge_votes_and_placeholder_authors():
    books = [bk("Piranesi", "Susanna Clarke", 0), bk("Piranesi", "Susanna Clarke", 500)]
    out = rank_books(books, "piranesi")
    assert len(out) == 1 and out[0]["votes"] == 500
    authors = [{"name": "Piranesi"}, {"name": "Susanna Clarke"}, {"name": "BookBuddy"}]
    assert [a["name"] for a in clean_authors(authors, books)] == ["Susanna Clarke"]


@respx.mock
async def test_request_is_ebook_only():
    book = {"foreignBookId": "gr:1", "title": "X", "mediaType": "audiobook",
            "author": {"authorName": "A", "audiobookRootFolderPath": "/audio"}}
    respx.get("http://chaptarr/api/v1/book").respond(200, json=[])
    respx.get(url__regex=r".*/api/v1/search.*").respond(200, json=[{"book": book}])
    respx.get("http://chaptarr/api/v1/rootfolder").respond(200, json=[
        {"path": "/audio", "isEffectiveDefaultEbook": False},
        {"path": "/books/ingest", "isEffectiveDefaultEbook": True, "ebookQualityProfileId": 1, "ebookMetadataProfileId": 2}])
    post = respx.post("http://chaptarr/api/v1/book").respond(201, json={"id": 9})
    from app.clients import chaptarr
    chaptarr.clear_cache()
    await ChaptarrClient().request_book("gr:1", "X A")
    body = json.loads(post.calls[0].request.content)
    assert body["mediaType"] == "ebook" and body["ebookMonitored"] and not body["audiobookMonitored"]
    a = body["author"]
    assert a["ebookRootFolderPath"] == "/books/ingest" and "audiobookRootFolderPath" not in a
    assert a["ebookMetadataProfileId"] == 2 and a["ebookQualityProfileId"] == 1


ME = """<form method="post" action="/me">
<input type="hidden" name="csrf_token" value="c1"><input name="name" value="will">
<input name="email" value="w@x.com"><input name="kindle_mail" value="old@kindle.com">
<input type="password" name="password" value="">
<select name="locale"><option value="en">en</option><option value="de" selected>de</option></select>
<input type="checkbox" name="show_2" value="2" checked><input type="checkbox" name="show_4" value="4">
<button type="submit">Save</button></form>"""


@respx.mock
async def test_update_profile_keeps_other_fields():
    respx.get("http://cwa/me").respond(200, text=ME)
    post = respx.post("http://cwa/me").respond(200, text='<div class="alert alert-success">Profile updated</div>')
    async with CWASession() as s:
        assert await update_profile(s, {"kindle_mail": "new@kindle.com"}) == "Profile updated"
    sent = dict(parse_qsl(post.calls[0].request.content.decode(), keep_blank_values=True))
    assert sent["kindle_mail"] == "new@kindle.com" and sent["locale"] == "de" and sent["show_2"] == "2"
    assert "show_4" not in sent and "password" not in sent and sent["csrf_token"] == "c1"


@respx.mock
async def test_update_profile_reports_cwa_errors():
    respx.get("http://cwa/me").respond(200, text=ME)
    respx.post("http://cwa/me").respond(200, text='<div class="alert alert-danger">Password too short</div>')
    async with CWASession() as s:
        with pytest.raises(CWAError, match="too short"):
            await update_profile(s, {"password": "x"})


@respx.mock
async def test_rate_limit_backs_off_and_caches():
    from app.clients.chaptarr import RateLimited
    ok = respx.get(url__regex=r".*/api/v1/book/lookup.*").respond(200, json=[{"foreignBookId": "1", "title": "A"}])
    limited = respx.get(url__regex=r".*/api/v1/search.*").respond(
        503, json={"message": "Hardcover Book search failed: HTTP 429 TooManyRequests"})
    c = ChaptarrClient()
    with pytest.raises(RateLimited):
        await c.search("dune")
    with pytest.raises(RateLimited):  # paused: Chaptarr is not called again
        await c.search("dune")
    assert limited.call_count == 1
    await c.lookup("dune"); await c.lookup("Dune ")  # cached, case/space-insensitive
    assert ok.call_count == 1


def test_hardcover_edition_preferred_unless_library_has_goodreads_copy():
    gr = {"foreign_book_id": "gr:1", "title": "Bedlam", "author": "Derek Landy", "votes": 900, "series": ""}
    hc = {"foreign_book_id": "hc:2", "title": "Bedlam", "author": "Derek Landy", "votes": 10, "series": ""}
    out = rank_books([dict(gr), dict(hc)], "bedlam")
    assert len(out) == 1 and out[0]["foreign_book_id"] == "hc:2" and out[0]["votes"] == 900
    owned = {**gr, "has_file": True, "chaptarr_id": 5}
    assert rank_books([dict(hc), owned], "bedlam")[0]["foreign_book_id"] == "gr:1"


def test_extras_are_flagged_but_real_books_are_not():
    from app.search import is_extra
    for t in ["No Plan B: Free eBook Sampler", "Jack Reacher Complete Series Set (30 Books)", "The Sentinel (Special Edition)",
              "Reacher: The Stories Behind the Stories", "XXL-Leseprobe", "Jack Reacher Band 1-3", "Clifton Forge Series, #1-6",
              "Past tense ; Hope on the inside", "Reader's Digest Select Editions, volume 365"]:
        assert is_extra(t), t
    for t in ["Make Me", "61 Hours", "Catch-22", "11/22/63", "1984", "Sunrise on the Reaping", "Jack Reacher: A Mysterious Profile"]:
        assert not is_extra(t), t
