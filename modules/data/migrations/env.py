from alembic import context

from modules.data import schema_v1, schema_v2
from modules.data.store import engine

with engine.connect() as connection:
    context.configure(
        connection=connection, target_metadata=[schema_v1.metadata, schema_v2.metadata]
    )
    with context.begin_transaction():
        context.run_migrations()
