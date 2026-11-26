"""Database tables (SQLAlchemy; PostgreSQL in use, SQLite for tests)."""
from datetime import datetime, timezone
from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Event(Base):
    """One flood: its rainfall, settings and progress."""
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    rain: Mapped[list] = mapped_column(JSON)            # [[date, taluk_id, rain_mm], ...]
    people_per_unit: Mapped[float] = mapped_column(Float)
    supply_ratio: Mapped[float] = mapped_column(Float)
    seed: Mapped[int] = mapped_column(Integer)
    policy: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="active")


class Action(Base):
    """Everything that changed an event's state, in order (used to rebuild it after a restart)."""
    __tablename__ = "actions"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))       # report | road | apply | rain
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Plan(Base):
    """An allocation decision: proposed by the models, approved with a one-time passphrase."""
    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    step_i: Mapped[int] = mapped_column(Integer)
    day: Mapped[int] = mapped_column(Integer)
    wave: Mapped[int] = mapped_column(Integer)
    date: Mapped[str] = mapped_column(String(10))
    policy: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending approved rejected superseded locked
    trigger: Mapped[str] = mapped_column(String(80), default="scheduled")
    supersedes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    summary: Mapped[dict] = mapped_column(JSON)
    detail: Mapped[dict] = mapped_column(JSON)
    arrays: Mapped[dict] = mapped_column(JSON)
    otp_hash: Mapped[str] = mapped_column(String(64))
    otp_salt: Mapped[str] = mapped_column(String(32))
    otp_expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    otp_plain: Mapped[str | None] = mapped_column(String(64), nullable=True)  # demo inbox only; cleared on use
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approver: Mapped[str | None] = mapped_column(String(80), nullable=True)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Report(Base):
    """A field report (typed or free text) that changes need, roads or stock."""
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    step_i: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    kind: Mapped[str] = mapped_column(String(20))
    taluk_id: Mapped[str | None] = mapped_column(String(4), nullable=True)
    centre_id: Mapped[str | None] = mapped_column(String(10), nullable=True)
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    people: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    effect: Mapped[dict] = mapped_column(JSON)


def make_session(url):
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
    eng = create_engine(url, **kw)
    Base.metadata.create_all(eng)
    return sessionmaker(eng, expire_on_commit=False)


class Feed(Base):
    """Data scheduled to arrive during an event (from a simulated scenario or uploaded files):
    road closures and field reports, applied when the event clock reaches their day and wave."""
    __tablename__ = "feeds"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"), index=True)
    day: Mapped[int] = mapped_column(Integer)
    wave: Mapped[int] = mapped_column(Integer)
    item: Mapped[dict] = mapped_column(JSON)            # NewReport fields
    status: Mapped[str] = mapped_column(String(20), default="waiting")   # waiting | applied | failed
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
