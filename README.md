<p align="center">
  <img src="frontend/public/icon.svg" width="96" alt="Readder logo">
</p>

<h1 align="center">Readder</h1>

<p align="center">
  <a href="https://github.com/Hladenz/readder/actions/workflows/docker.yml"><img src="https://github.com/Hladenz/readder/actions/workflows/docker.yml/badge.svg" alt="Docker image build"></a>
</p>

<p align="center">
  A book request app for your home media stack, in the spirit of Overseerr / Jellyseerr.<br>
  Search for a book, request it, and it shows up on your Kindle.
</p>

---

> [!NOTE]
> **This project was vibe coded.** It was built with an AI coding assistant (Claude Code), with a human steering, testing against a real stack and reviewing the result. It works, but read the code before trusting it with anything important, and expect rough edges. Bug reports and PRs are very welcome.

Readder sits in front of **Chaptarr** (the Readarr-compatible book manager) and **[Calibre-Web-Automated](https://github.com/crocodilestick/Calibre-Web-Automated)**. Each has one job:

- **Chaptarr is the source of truth.** Search, book details, authors, recommendations and whether a book is available all come from Chaptarr.
- **CWA handles accounts and delivery.** Readers sign in with the CWA account they already have, and finished books go to their Kindle through CWA's *Send to eReader*.

Press **Request book** and Readder:

1. adds the book to Chaptarr and starts a search,
2. follows the download through Chaptarr's queue,
3. marks it available when Chaptarr has the file, and
4. sends it to the reader's Kindle through CWA.

Each request shows where it is in that pipeline, live.

## Features

- **Sign in with CWA.** No separate user database to manage. CWA admins are Readder admins.
- **Discover page** with a featured pick, recommendations (unread books by authors you and the library already read), authors, and recently added books.
- **Smart search** over Chaptarr's metadata: series detected and ordered, popular editions first, summaries and study guides filtered out, and a best-match author card.
- **Author pages** with the full bibliography, *Request all missing*, and (for admins) *Follow new releases* so Chaptarr grabs new books automatically.
- **Request tracking** from Requested to Searching, Downloading (with progress), Available and On Kindle.
- **Send books already in the library** to your Kindle in one tap.
- **Profile page** to change your Kindle email and password (saved to CWA), toggle auto-send, and a 3-step Kindle setup guide.
- **Ebooks only.** Every request is added to Chaptarr as an ebook, in your ebook root folder and profiles.
- **Automatic Kindle delivery** to the eReader email each user set in their CWA profile. Users can turn it off per request.
- **Admin view** with connection health for Chaptarr and CWA, everyone's requests, and the reader list.
- **Installable PWA** for phones and desktops, with offline app shell and cached covers.
- **One small container:** FastAPI + SQLite + a React frontend. Nothing else to run.

## Quick start (Docker Compose)

A prebuilt image for amd64 and arm64 is published to GitHub's container registry:

```
ghcr.io/hladenz/readder:latest
```

```bash
mkdir readder && cd readder
curl -O https://raw.githubusercontent.com/Hladenz/readder/main/docker-compose.yml
curl -o .env https://raw.githubusercontent.com/Hladenz/readder/main/.env.example
# fill in .env (see Configuration below), then:
docker compose up -d
```

To update: `docker compose pull && docker compose up -d`.

Prefer to build it yourself? Clone the repo, swap `image:` for `build: .` in `docker-compose.yml`, and run `docker compose up -d --build`.

Image tags: `latest` follows `main`; release tags like `v1.2.0` publish `1.2.0` and `1.2`; every build also gets a `sha-<commit>` tag.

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
| `CHAPTARR_METADATA_PROFILE_ID` | no | first profile | Metadata profile for new authors. Set this if Chaptarr also manages audiobooks, or the first profile may be an audiobook one. |
| `CWA_USERNAME` / `CWA_PASSWORD` | no | — | Optional account used only to search the library over OPDS. Without it, Readder uses each reader's own session. |
| `CALIBRE_DB_PATH` | no | — | Path to the Calibre library's `metadata.db` (mounted read-only). Used at send time to find CWA's id for the book, instead of OPDS. Recommended. |
| `CWA_APP_DB_PATH` | no | — | Path to CWA's `app.db` (mounted read-only). Used to read each reader's Kindle email and admin role. |
| `KINDLE_SENDER_EMAIL` | no | from `app.db` | The address CWA sends Kindle email from. Shown on each reader's Profile page so they can approve it at Amazon. Read from `app.db` automatically when it's mounted. |
| `KINDLE_FORMAT` | no | `epub` | Preferred format to send. Falls back to azw3, mobi, kepub, then pdf. |
| `KINDLE_CONVERT` | no | `0` | CWA's convert flag for Send to eReader (`0` sends the file as-is). |
| `POLL_INTERVAL` | no | `60` | Seconds between checks of Chaptarr and CWA. |
| `SESSION_DAYS` | no | `30` | How long a Readder login lasts. |
| `COOKIE_SECURE` | no | `false` | Set to `true` when Readder is served over HTTPS. |

Data (SQLite) lives in `/config`. Mount it as a volume.

### Reading CWA's databases (recommended)

Readder can read CWA's SQLite databases directly instead of scraping pages. It is faster and more reliable:

- **`metadata.db`** (your Calibre library) to find CWA's id for a book when it's time to send it to a Kindle. Availability itself always comes from Chaptarr.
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

A background worker polls every `POLL_INTERVAL` seconds and moves each request along. Books still missing are searched for again once a day, and the Requests page says what was found. Chaptarr's queue gives download progress and Chaptarr's file count marks the book available. For Kindle delivery, a fuzzy title and author match finds the same book in CWA (via `metadata.db`, or OPDS if not mounted), and CWA's Send to eReader delivers it using the reader's own session.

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
  pages/                Login, Discover, Author, Requests, Settings
  components/           Shelf, Cover, BookSheet, StatusTrail
```

## Compatibility notes

- Built against Chaptarr's Readarr-compatible `/api/v1`. Other Readarr forks should work, but are untested.
- CWA's login, profile and send endpoints are HTML forms rather than a stable API. If a CWA update breaks sign-in or sending, please open an issue with your CWA version.

## Contributing

Issues and pull requests are welcome. Please run `pytest` and `npm run build` before opening a PR.

## License

[MIT](LICENSE)
