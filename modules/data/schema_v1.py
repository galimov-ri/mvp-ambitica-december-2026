"""Immutable schema for migration 001."""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()


def key():
    return Column("id", String, primary_key=True)


def timestamp():
    return Column("created", DateTime(timezone=True), nullable=False, server_default=func.now())


snapshots = Table(
    "snapshots",
    metadata,
    key(),
    timestamp(),
    Column("report", JSONB, nullable=False),
    Column("cases", JSONB, nullable=False),
)
active = Table(
    "active", metadata, key(), Column("snapshot", ForeignKey("snapshots.id"), nullable=False)
)
offers = Table(
    "offers",
    metadata,
    Column("snapshot", ForeignKey("snapshots.id"), primary_key=True),
    key(),
    Column("city", String, nullable=False),
    Column("region", String, nullable=False),
    Column("kind", String, nullable=False),
    Column("category", String, nullable=False),
    Column("position", Integer, nullable=False),
    Column("facts", JSONB, nullable=False),
)
chats = Table(
    "chats",
    metadata,
    key(),
    timestamp(),
    Column("owner", String, nullable=False, index=True),
    Column("request", String, nullable=False),
    Column("title", String, nullable=False),
    Column("state", JSONB, nullable=False),
    Column("version", Integer, nullable=False),
    UniqueConstraint("owner", "request"),
)
revisions = Table(
    "revisions",
    metadata,
    key(),
    timestamp(),
    Column("chat", ForeignKey("chats.id"), nullable=False, index=True),
    Column("snapshot", ForeignKey("snapshots.id"), nullable=False),
    Column("plan", JSONB, nullable=False),
)
turns = Table(
    "turns",
    metadata,
    Column("chat", ForeignKey("chats.id"), primary_key=True),
    Column("request", String, primary_key=True),
    Column("digest", String, nullable=False),
    Column("seq", Integer, nullable=False),
    Column("result", JSONB, nullable=False),
    UniqueConstraint("chat", "seq"),
)
