from datetime import datetime, timezone
from enum import Enum

from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Status(str, Enum):
    requested = "requested"
    searching = "searching"
    downloading = "downloading"
    imported = "imported"  # Chaptarr has the file: the book is available
    in_library = "in_library"  # legacy, treated like imported
    sent = "sent"  # delivered to Kindle via CWA
    failed = "failed"


ACTIVE_STATUSES = {Status.requested, Status.searching, Status.downloading, Status.imported, Status.in_library}


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True)
    is_admin: bool = False
    kindle_email: str = ""
    auto_send: bool = True
    cwa_cookies: str = ""  # Fernet-encrypted JSON of the CWA session cookies
    created_at: datetime = Field(default_factory=utcnow)
    last_login: datetime = Field(default_factory=utcnow)


class Request(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    foreign_book_id: str = Field(index=True)
    title: str
    author: str = ""
    cover_url: str = ""
    overview: str = ""
    year: int | None = None
    chaptarr_book_id: int | None = None
    status: Status = Status.requested
    progress: float = 0.0
    cwa_book_id: int | None = None
    send_to_kindle: bool = True
    sent_at: datetime | None = None
    error: str = ""
    attempts: int = 0
    searched_at: datetime | None = None  # last time the worker checked what the indexers have
    search_note: str = ""  # what that check found, for the reader
    title_note: str = ""  # set when Chaptarr lists the book under another title
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
