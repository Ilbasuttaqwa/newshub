from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .extensions import db


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Sources:
    name: str
    description: str
    url: str
    identifier: str = ""


@dataclass
class Articles:
    source: Sources
    author: str
    title: str
    description: str
    url: str
    urlToImage: str
    publishedAt: str

    @classmethod
    def from_api(cls, data):
        source_data = data.get("source") or {}
        source = Sources(
            name=source_data.get("name") or "Sumber tidak diketahui",
            description="",
            url="",
            identifier=source_data.get("id") or "",
        )
        return cls(
            source=source,
            author=data.get("author") or "Redaksi",
            title=data.get("title") or "Tanpa judul",
            description=data.get("description") or "",
            url=data.get("url") or "",
            urlToImage=data.get("urlToImage") or "",
            publishedAt=data.get("publishedAt") or "",
        )


class Source(db.Model):
    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint(
            "fetch_interval_minutes >= 15",
            name="ck_sources_fetch_interval_minimum",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    homepage_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    feed_url: Mapped[str] = mapped_column(
        String(2048), unique=True, nullable=False
    )
    method: Mapped[str] = mapped_column(String(16), nullable=False, default="rss")
    robots_checked_at: Mapped[datetime | None] = mapped_column(
        db.DateTime(timezone=True)
    )
    robots_allowed: Mapped[bool] = mapped_column(default=False, nullable=False)
    robots_crawl_delay: Mapped[float | None] = mapped_column(db.Float)
    tos_url: Mapped[str] = mapped_column(String(2048), default="", nullable=False)
    license_notes: Mapped[str] = mapped_column(
        String(1000), default="", nullable=False
    )
    permission_verified: Mapped[bool] = mapped_column(
        default=False, nullable=False
    )
    enabled: Mapped[bool] = mapped_column(default=False, nullable=False)
    fetch_interval_minutes: Mapped[int] = mapped_column(
        default=30, nullable=False
    )
    etag: Mapped[str | None] = mapped_column(String(512))
    last_modified: Mapped[str | None] = mapped_column(String(256))
    last_fetched_at: Mapped[datetime | None] = mapped_column(
        db.DateTime(timezone=True), index=True
    )
    last_status: Mapped[str] = mapped_column(
        String(500), default="Belum pernah diambil", nullable=False
    )
    fail_count: Mapped[int] = mapped_column(default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        db.DateTime(timezone=True), default=_utc_now, nullable=False
    )
    items: Mapped[list["ExternalItem"]] = relationship(
        back_populates="source",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    fetch_logs: Mapped[list["SourceFetchLog"]] = relationship(
        back_populates="source",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="desc(SourceFetchLog.started_at)",
    )


class ExternalItem(db.Model):
    __tablename__ = "external_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    summary: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    url_hash: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False
    )
    author: Mapped[str] = mapped_column(String(150), default="", nullable=False)
    category: Mapped[str] = mapped_column(
        String(40), default="", nullable=False, index=True
    )
    published_at: Mapped[datetime | None] = mapped_column(
        db.DateTime(timezone=True), index=True
    )
    fetched_at: Mapped[datetime] = mapped_column(
        db.DateTime(timezone=True), default=_utc_now, nullable=False, index=True
    )
    source: Mapped[Source] = relationship(back_populates="items")


class SourceFetchLog(db.Model):
    __tablename__ = "source_fetch_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(
        ForeignKey("sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    item_count: Mapped[int] = mapped_column(default=0, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        db.DateTime(timezone=True), default=_utc_now, nullable=False, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        db.DateTime(timezone=True)
    )
    source: Mapped[Source] = relationship(back_populates="fetch_logs")


class TakedownRequest(db.Model):
    __tablename__ = "takedown_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    contact_email: Mapped[str] = mapped_column(String(254), nullable=False)
    item_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), default="pending", nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        db.DateTime(timezone=True), default=_utc_now, nullable=False, index=True
    )
