import os
from collections.abc import Iterator

from sqlalchemy import inspect, text
from sqlmodel import Session, SQLModel, create_engine

from .config import get_settings

_engine = None


def get_engine():
    global _engine
    if _engine is None:
        cfg = get_settings()
        os.makedirs(cfg.config_dir, exist_ok=True)
        _engine = create_engine(
            f"sqlite:///{os.path.join(cfg.config_dir, 'readder.db')}",
            connect_args={"check_same_thread": False},
        )
    return _engine


def init_db() -> None:
    from . import models  # noqa: F401

    SQLModel.metadata.create_all(get_engine())
    _add_missing_columns(get_engine())


def _add_missing_columns(engine) -> None:
    """create_all never alters existing tables, so add columns introduced after a database was created."""
    added = {"searched_at": "DATETIME", "search_note": "VARCHAR NOT NULL DEFAULT ''", "title_note": "VARCHAR NOT NULL DEFAULT ''"}
    have = {c["name"] for c in inspect(engine).get_columns("request")}
    with engine.begin() as conn:
        for name, ddl in added.items():
            if name not in have:
                conn.execute(text(f"ALTER TABLE request ADD COLUMN {name} {ddl}"))


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
