import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .db import init_db
from .routes import admin, auth, books, requests
from .worker import run_forever

logging.basicConfig(level=logging.INFO)
STATIC_DIR = os.environ.get("STATIC_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if get_settings().secret_key == "change-me":
        logging.warning("SECRET_KEY is not set: sessions and stored CWA cookies use an insecure default key")
    task = asyncio.create_task(run_forever()) if os.environ.get("DISABLE_WORKER") != "1" else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="Readder", lifespan=lifespan)
for r in (auth.router, books.router, requests.router, admin.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    return {"ok": True, "version": os.environ.get("APP_VERSION", "dev")}


if os.path.isdir(STATIC_DIR):
    app.mount("/assets", StaticFiles(directory=os.path.join(STATIC_DIR, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            from fastapi import HTTPException

            raise HTTPException(404)
        file = os.path.join(STATIC_DIR, path)
        if path and os.path.isfile(file) and os.path.realpath(file).startswith(os.path.realpath(STATIC_DIR)):
            return FileResponse(file)
        return FileResponse(os.path.join(STATIC_DIR, "index.html"))
