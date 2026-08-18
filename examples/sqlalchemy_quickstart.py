#!/usr/bin/env python3
# Needs a freebase.cloud account (free, no card): https://freebase.cloud
"""SQLAlchemy 2.0 against a hosted Postgres instance.

Models the same bookshelf that bookshelf.sql builds, so you can run either one
first. This script creates its tables if they are missing, logs a reading
session, and prints a progress report.

    pip install "sqlalchemy>=2.0" "psycopg[binary]"
    export FREEBASE_DSN='postgresql://user:pw@host:5432/appdb?sslmode=require'
    python3 sqlalchemy_quickstart.py
    python3 sqlalchemy_quickstart.py --log "Eloquent JavaScript" --pages 25

The DSN comes from the environment. Do not put one in this file.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

from sqlalchemy import (
    Boolean, CheckConstraint, Date, ForeignKey, Integer, String, Text,
    create_engine, func, select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import (
    DeclarativeBase, Mapped, Session, mapped_column, relationship,
)


class Base(DeclarativeBase):
    pass


class Shelf(Base):
    __tablename__ = "shelves"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)

    books: Mapped[list["Book"]] = relationship(back_populates="shelf")


class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True)
    shelf_id: Mapped[int] = mapped_column(ForeignKey("shelves.id", ondelete="CASCADE"))
    isbn13: Mapped[str | None] = mapped_column(String(13), unique=True)
    title: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(Text)
    page_count: Mapped[int] = mapped_column(Integer)
    finished: Mapped[bool] = mapped_column(Boolean, default=False)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)

    shelf: Mapped[Shelf] = relationship(back_populates="books")
    sessions: Mapped[list["ReadingSession"]] = relationship(back_populates="book")

    __table_args__ = (CheckConstraint("page_count > 0", name="books_pages_positive"),)


class ReadingSession(Base):
    __tablename__ = "reading_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"))
    read_on: Mapped[dt.date] = mapped_column(Date, default=dt.date.today)
    pages_read: Mapped[int] = mapped_column(Integer)
    minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)

    book: Mapped[Book] = relationship(back_populates="sessions")


SEED = [
    ("reading", "9781593279509", "Eloquent JavaScript", "Marijn Haverbeke", 472,
     {"edition": 3, "language": "en"}),
    ("reading", "9780262033848", "Introduction to Algorithms", "Cormen et al.", 1292,
     {"edition": 3, "hardcover": True}),
    ("to-read", "9781449373320", "Designing Data-Intensive Applications",
     "Martin Kleppmann", 616, {"tags": ["databases", "distributed-systems"]}),
]


def ensure_seed(session: Session) -> None:
    for shelf_name in ("to-read", "reading", "finished"):
        if not session.scalar(select(Shelf).where(Shelf.name == shelf_name)):
            session.add(Shelf(name=shelf_name))
    session.flush()

    shelves = {s.name: s for s in session.scalars(select(Shelf))}
    for shelf_name, isbn, title, author, pages, details in SEED:
        if session.scalar(select(Book).where(Book.isbn13 == isbn)):
            continue
        session.add(Book(shelf=shelves[shelf_name], isbn13=isbn, title=title,
                         author=author, page_count=pages, details=details))
    session.commit()


def log_session(session: Session, title: str, pages: int, minutes: int | None) -> None:
    book = session.scalar(select(Book).where(Book.title.ilike(f"%{title}%")))
    if book is None:
        sys.exit(f"No book matching {title!r}. Run without --log to see the list.")
    session.add(ReadingSession(book=book, pages_read=pages, minutes=minutes))
    session.commit()
    print(f"Logged {pages} pages of {book.title!r} on {dt.date.today()}.\n")


def report(session: Session) -> None:
    read = func.coalesce(func.sum(ReadingSession.pages_read), 0)
    rows = session.execute(
        select(
            Book.title,
            Book.page_count,
            read.label("pages_read"),
            func.max(ReadingSession.read_on).label("last_session"),
        )
        .outerjoin(ReadingSession, ReadingSession.book_id == Book.id)
        .group_by(Book.id)
        .order_by(read.desc())
    ).all()

    width = max((len(r.title) for r in rows), default=10)
    print(f"{'title'.ljust(width)}  {'read':>6}  {'total':>6}  {'pct':>5}  last")
    print("-" * (width + 30))
    for r in rows:
        pct = 100.0 * r.pages_read / r.page_count if r.page_count else 0.0
        last = r.last_session.isoformat() if r.last_session else "never"
        print(f"{r.title.ljust(width)}  {r.pages_read:>6}  {r.page_count:>6}  "
              f"{pct:>4.0f}%  {last}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", metavar="TITLE", help="log a reading session for TITLE")
    ap.add_argument("--pages", type=int, default=20)
    ap.add_argument("--minutes", type=int, default=None)
    args = ap.parse_args()

    dsn = os.environ.get("FREEBASE_DSN")
    if not dsn:
        sys.exit("FREEBASE_DSN is not set. See the README in this folder.")

    # psycopg 3 is the driver; SQLAlchemy needs the prefix to pick it.
    if dsn.startswith("postgresql://"):
        dsn = dsn.replace("postgresql://", "postgresql+psycopg://", 1)

    # pool_size stays small on purpose. Free tiers hand out few connections,
    # and a default-sized pool from two processes will exhaust them.
    engine = create_engine(dsn, pool_size=2, max_overflow=0, pool_pre_ping=True)

    with engine.connect() as conn:
        version = conn.exec_driver_sql("SELECT version()").scalar_one()
    print(f"connected: {version.split(' on ')[0]}\n")

    Base.metadata.create_all(engine)

    with Session(engine) as session:
        ensure_seed(session)
        if args.log:
            log_session(session, args.log, args.pages, args.minutes)
        report(session)

    engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
