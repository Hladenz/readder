<p align="center">
  <img src="frontend/public/icon.svg" width="96" alt="Readder logo">
</p>

<h1 align="center">Readder</h1>

<p align="center">
  A book request app for your home media stack, in the spirit of Overseerr / Jellyseerr.<br>
  Search for a book, request it, and it shows up on your Kindle.
</p>

---

> [!NOTE]
> **This project was vibe coded.** It was built with an AI coding assistant (Claude Code), with a human steering, testing against a real stack and reviewing the result. It works, but read the code before trusting it with anything important, and expect rough edges. Bug reports and PRs are very welcome.

Readder sits in front of **Chaptarr** (the Readarr-compatible book manager) and **[Calibre-Web-Automated](https://github.com/crocodilestick/Calibre-Web-Automated)**. Readers sign in with the CWA account they already have, search for a book, and press **Request book**. Readder then:

1. adds the book to Chaptarr and starts a search,
2. follows the download through Chaptarr's queue,
3. finds the imported book in your CWA library, and
4. sends it to the reader's Kindle through CWA's own *Send to eReader*.

Each request shows where it is in that pipeline, live.

## Features

- **Sign in with CWA.** No separate user database to manage. CWA admins are Readder admins.
- **Search and request** through Chaptarr's metadata, with covers, ratings, genres and descriptions.
- **Request tracking** from Requested to Searching, Downloading (with progress), In library and On Kindle.
- **Automatic Kindle delivery** to the eReader email each user set in their CWA profile. Users can turn it off per request.
- **Admin view** with connection health for Chaptarr and CWA, everyone's requests, and the reader list.
- **Installable PWA** for phones and desktops, with offline app shell and cached covers.
- **One small container:** FastAPI + SQLite + a React frontend. Nothing else to run.

## Quick start (Docker Compose)

```bash
git clone https://github.com/<you>/readder.git
cd readder
cp .env.example .env      # then fill it in, see below
docker compose up -d --build
```

Open `http://<host>:5056` and sign in with a CWA account.

Readder must be able to reach Chaptarr and CWA. The easiest way is to put it on the same Docker network as them. Uncomment the `networks` section in `docker-compose.yml` and use container names in the URLs.

## Configuration

All settings are environment variables (see [`.env.example`](.env.example)).

| Variable | Required | Default | What it does |
| --- | --- | --- | --- |
| `SECRET_KEY` | yes | — | Signs login sessions and encrypts stored CWA session cookies. Use a long random string, e.g. `openssl rand -hex 32`. |
| `CHAPTARR_URL` | yes | `http://chaptarr:8789` | Base URL of Chaptarr. |
| `CHAPTARR_API_KEY` | yes | — | Chaptarr → Settings → General → API Key. |
| `CWA_URL` | yes | `http://calibre-web-automated:8083` | Base URL of Calibre-Web-Automated. |
| `CHAPTARR_ROOT_FOLDER` | no | first root folder | Root folder for newly added authors. |
| `CHAPTARR_QUALITY_PROFILE_ID` | no | first profile | Quality profile for new authors. IDs are listed on Readder's Settings page. |
| `CHAPTARR_METADATA_PROFILE_ID` | no | first profile | Metadata profile for new authors. |
| `CWA_USERNAME` / `CWA_PASSWORD` | no | — | Optional account used only to search the library over OPDS. Without it, Readder uses each reader's own session. |
| `CALIBRE_DB_PATH` | no | — | Path to the Calibre library's `metadata.db` (mounted read-only). Used instead of OPDS to find imported books. Recommended. |
| `CWA_APP_DB_PATH` | no | — | Path to CWA's `app.db` (mounted read-only). Used to read each reader's Kindle email and admin role. |
| `KINDLE_FORMAT` | no | `epub` | Preferred format to send. Falls back to azw3, mobi, kepub, then pdf. |
| `KINDLE_CONVERT` | no | `0` | CWA's convert flag for Send to eReader (`0` sends the file as-is). |
| `POLL_INTERVAL` | no | `60` | Seconds between checks of Chaptarr and CWA. |
| `SESSION_DAYS` | no | `30` | How long a Readder login lasts. |
| `COOKIE_SECURE` | no | `false` | Set to `true` when Readder is served over HTTPS. |

Data (SQLite) lives in `/config`. Mount it as a volume.

### Reading CWA's databases (recommended)

Readder can read CWA's SQLite databases directly instead of scraping pages. It is faster and more reliable:

- **`metadata.db`** (your Calibre library) to find a book once it has been imported, including ISBN matching.
- **`app.db`** (CWA's config) to read each reader's Kindle email and admin role.

Mount them **read-only** and point Readder at them:

```yaml
    volumes:
      - ./config:/config
      - /path/to/calibre-library:/calibre-library:ro
      - /path/to/cwa/config:/cwa-config:ro
    environment:
      CALIBRE_DB_PATH: /calibre-library/metadata.db
      CWA_APP_DB_PATH: /cwa-config/app.db
```

Readder opens them in read-only mode and never writes to them. Signing in and sending to Kindle still go through CWA itself, so passwords are checked by CWA and emails use CWA's mail settings.

### Getting books from Chaptarr into CWA

Readder looks for finished downloads in your CWA library, so Chaptarr's imports need to reach CWA. The usual setups:

- point Chaptarr's root folder (or a post-import step) at **CWA's ingest folder**, or
- use Chaptarr's Calibre integration against the same library CWA serves.

### Kindle delivery checklist

- CWA has a working **SMTP / email server** configured (Admin → Edit email server settings).
- Each reader has a **Kindle email** in their CWA profile.
- Your CWA sending address is on each reader's **Approved Personal Document E-mail List** in their Amazon account.

## How it works

```
Browser (PWA) ──► Readder (FastAPI) ──► Chaptarr API   search, add book, queue
                        │────────────► CWA            sign-in, OPDS search, Send to eReader
                        └────────────► SQLite         readers and requests
```

A background worker polls every `POLL_INTERVAL` seconds and moves each request along: Chaptarr's queue gives download progress, the book's file count marks the import, a fuzzy title and author match finds it in CWA (via `metadata.db`, or OPDS if not mounted), and CWA's Send to eReader delivers it using the reader's own session.

CWA has no JSON login API, so Readder signs in through CWA's normal login form (with its CSRF token) and keeps the resulting session cookie, encrypted, to send books later. If that session expires, the request says so, and the reader just signs in to Readder again.

## Development

Requirements: Python 3.12+, Node 20+.

```bash
# backend
cd backend
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
CONFIG_DIR=./data CHAPTARR_URL=... CHAPTARR_API_KEY=... CWA_URL=... SECRET_KEY=dev \
  uvicorn app.main:app --reload --port 5056

# frontend (in another terminal; proxies /api to :5056)
cd frontend
npm install
npm run dev
```

Project layout:

```
backend/app/
  clients/chaptarr.py   Chaptarr (Readarr v1) API client
  clients/cwa.py        CWA login, profile, OPDS search, Send to eReader
  clients/calibre_db.py read-only access to metadata.db and app.db
  routes/               auth, books, requests, admin endpoints
  worker.py             background request pipeline
frontend/src/
  pages/                Login, Discover, Requests, Settings
  components/           Cover, BookSheet, StatusTrail
```

## Compatibility notes

- Built against Chaptarr's Readarr-compatible `/api/v1`. Other Readarr forks should work, but are untested.
- CWA's login, profile and send endpoints are HTML forms rather than a stable API. If a CWA update breaks sign-in or sending, please open an issue with your CWA version.

## Contributing

Issues and pull requests are welcome. Please run `pytest` and `npm run build` before opening a PR.

## License

[MIT](LICENSE)
