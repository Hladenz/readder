import os
from collections.abc import Iterator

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


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
