"""Новые таблицы миграции 002. Метаданные 001 остаются неизменными."""

from sqlalchemy import Column, ForeignKey, MetaData, Table
from sqlalchemy.dialects.postgresql import JSONB

from modules.data.schema_v1 import chats, revisions, timestamp

metadata = MetaData()
completed = Table(
    "completed_orders",
    metadata,
    Column("chat", ForeignKey(chats.c.id), primary_key=True),
    Column("revision", ForeignKey(revisions.c.id), nullable=False, unique=True),
    Column("parameters", JSONB, nullable=False),
    timestamp(),
)
