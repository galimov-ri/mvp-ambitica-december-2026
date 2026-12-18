"""Параметры выполненного заказа. SPEC-006."""

from alembic import op

from modules.data.schema_v2 import completed

revision = "002"
down_revision = "001"


def upgrade():
    completed.create(op.get_bind())


def downgrade():
    completed.drop(op.get_bind())
