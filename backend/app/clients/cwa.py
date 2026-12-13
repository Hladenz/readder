"""Client for Calibre-Web-Automated.

CWA (like Calibre-Web) has no JSON auth API, so we drive its HTML forms:
  * POST /login with the Flask-WTF csrf_token scraped from the login page
  * scrape /me for the eReader (Kindle) email and the admin nav link
  * OPDS search to locate books
  * POST /send/<id>/<format>/<convert> to email the book to the user's eReader
"""

import re
import xml.etree.ElementTree as ET
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup

from ..config import get_settings

ATOM = "{http://www.w3.org/2005/Atom}"


class CWAError(Exception):
    pass


class CWAAuthError(CWAError):
    pass


def _csrf(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    tag = soup.find("input", {"name": "csrf_token"}) or soup.find("meta", {"name": "csrf-token"})
    if not tag:
        return ""
    return tag.get("value") or tag.get("content") or ""


def parse_opds(xml_text: str) -> list[dict]:
    """Parse an OPDS acquisition feed into [{id, title, author, formats}]."""
    out = []
    root = ET.fromstring(xml_text)
    for entry in root.iter(f"{ATOM}entry"):
        title = (entry.findtext(f"{ATOM}title") or "").strip()
        authors = [a.findtext(f"{ATOM}name") or "" for a in entry.findall(f"{ATOM}author")]
        book_id, formats = None, []
        for link in entry.findall(f"{ATOM}link"):
            m = re.search(r"/opds/download/(\d+)/([a-z0-9]+)", link.get("href", ""))
            if m:
                book_id = int(m.group(1))
                formats.append(m.group(2))
        if book_id is not None:
            out.append({"id": book_id, "title": title, "author": " & ".join(a for a in authors if a), "formats": formats})
    return out


class CWASession:
    """One logged-in CWA user session (cookies can be persisted and restored)."""

    def __init__(self, cookies: dict | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.base = get_settings().cwa_url.rstrip("/")
        self.client = httpx.AsyncClient(
            base_url=self.base, cookies=cookies or {}, timeout=30, follow_redirects=False, transport=transport
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.client.aclose()

    def cookies(self) -> dict:
        return {c.name: c.value for c in self.client.cookies.jar}

    async def _get(self, path: str, **kw) -> httpx.Response:
        try:
            return await self.client.get(path, **kw)
        except httpx.HTTPError as e:
            raise CWAError(f"CWA unreachable: {e}") from e

    async def login(self, username: str, password: str) -> None:
        page = await self._get("/login")
        data = {"username": username, "password": password, "remember_me": "on", "submit": ""}
        if token := _csrf(page.text):
            data["csrf_token"] = token
        try:
            r = await self.client.post("/login", data=data)
        except httpx.HTTPError as e:
            raise CWAError(f"CWA unreachable: {e}") from e
        # Success redirects away from /login; failure re-renders the form (200) or redirects back to /login.
        loc = r.headers.get("location", "")
        if r.status_code not in (301, 302, 303) or "/login" in loc:
            raise CWAAuthError("Invalid username or password")

    async def is_logged_in(self) -> bool:
        r = await self._get("/me")
        return r.status_code == 200

    async def profile(self) -> dict:
        r = await self._get("/me")
        if r.status_code != 200:
            raise CWAAuthError("CWA session expired")
        soup = BeautifulSoup(r.text, "html.parser")
        kindle = soup.find("input", {"id": "kindle_mail"}) or soup.find("input", {"name": "kindle_mail"})
        is_admin = bool(soup.find(id="top_admin") or soup.find("a", href=re.compile(r"/admin/view")))
        return {"kindle_email": (kindle.get("value") or "") if kindle else "", "is_admin": is_admin}

    async def search(self, query: str, auth: tuple[str, str] | None = None) -> list[dict]:
        r = await self._get(f"/opds/search/{quote(query, safe='')}", auth=auth)
        if r.status_code in (401, 403):
            raise CWAAuthError("CWA OPDS access denied")
        if r.status_code != 200:
            raise CWAError(f"CWA OPDS search failed: {r.status_code}")
        return parse_opds(r.text)

    async def send_to_ereader(self, book_id: int, fmt: str, convert: int = 0) -> str:
        page = await self._get(f"/book/{book_id}")
        if page.status_code != 200:
            raise CWAAuthError("CWA session expired") if page.status_code in (302, 401) else CWAError(
                f"CWA book {book_id} not reachable ({page.status_code})"
            )
        token = _csrf(page.text)
        headers = {"X-CSRFToken": token, "X-Requested-With": "XMLHttpRequest"} if token else {}
        try:
            r = await self.client.post(f"/send/{book_id}/{fmt}/{convert}", headers=headers, data={"csrf_token": token})
        except httpx.HTTPError as e:
            raise CWAError(f"CWA unreachable: {e}") from e
        if r.status_code in (302, 401):
            raise CWAAuthError("CWA session expired")
        if r.status_code >= 400:
            raise CWAError(f"CWA send failed: {r.status_code}")
        try:
            msgs = r.json()
        except ValueError:
            return "queued"
        msgs = msgs if isinstance(msgs, list) else [msgs]
        for m in msgs:
            if m.get("type") == "danger":
                raise CWAError(m.get("message", "CWA refused to send"))
        return "; ".join(m.get("message", "") for m in msgs) or "queued"


def _profile_form(html: str):
    """The /me form, and every field it would submit as-is (checked boxes, selected options, values)."""
    soup = BeautifulSoup(html, "html.parser")
    anchor = soup.find("input", {"name": "kindle_mail"}) or soup.find("input", {"name": "email"})
    form = anchor.find_parent("form") if anchor else soup.find("form")
    if not form:
        raise CWAError("Couldn't find the profile form on CWA's /me page")
    fields: list[tuple[str, str]] = []
    for el in form.find_all(["input", "select", "textarea"]):
        name = el.get("name")
        if not name or el.get("disabled") is not None:
            continue
        if el.name == "select":
            opt = el.find("option", selected=True) or el.find("option")
            if opt is not None:
                fields.append((name, opt.get("value", opt.text)))
        elif el.name == "textarea":
            fields.append((name, el.text))
        elif el.get("type") in ("checkbox", "radio"):
            if el.get("checked") is not None:
                fields.append((name, el.get("value", "on")))
        elif el.get("type") not in ("submit", "button", "file"):
            fields.append((name, el.get("value", "")))
    return form, fields


def _flash(html: str) -> tuple[list[str], list[str]]:
    soup = BeautifulSoup(html, "html.parser")
    def texts(sel):
        return [t.get_text(" ", strip=True) for t in soup.select(sel) if t.get_text(strip=True)]
    return texts(".alert-danger, #flash_danger"), texts(".alert-success, #flash_success")


async def update_profile(sess: "CWASession", changes: dict[str, str]) -> str:
    """Submit CWA's own profile form with only `changes` altered, so nothing else gets reset."""
    page = await sess._get("/me")
    if page.status_code != 200:
        raise CWAAuthError("CWA session expired")
    form, fields = _profile_form(page.text)
    names = {n for n, _ in fields}
    if "password" in changes and "password" not in names:
        raise CWAError("Your CWA account isn't allowed to change its password. Ask an admin.")
    data: dict[str, str | list[str]] = {}
    for n, v in [(n, v) for n, v in fields if n not in changes and n != "password"] + list(changes.items()):
        if n in data:  # repeated names (multi-selects) become lists
            data[n] = [*data[n], v] if isinstance(data[n], list) else [data[n], v]
        else:
            data[n] = v
    action = form.get("action") or "/me"
    try:
        r = await sess.client.post(action, data=data, follow_redirects=True)
    except httpx.HTTPError as e:
        raise CWAError(f"CWA unreachable: {e}") from e
    if r.status_code >= 400:
        raise CWAError(f"CWA rejected the change ({r.status_code})")
    errors, ok = _flash(r.text)
    if errors:
        raise CWAError(errors[0])
    return ok[0] if ok else "Saved"
