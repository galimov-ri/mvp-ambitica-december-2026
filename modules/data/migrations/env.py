from alembic import context

from modules.data import schema_v1 as schema
from modules.data.store import engine

with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=schema.metadata)
    with context.begin_transaction():
        context.run_migrations()
