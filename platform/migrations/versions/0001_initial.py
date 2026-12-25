"""The shared schema, frozen from contracts/schema.sql.

A copy, not a read of the contract: a later edit there must arrive as a new
migration. A test fails when the two drift apart.
"""

from pathlib import Path

from alembic import op
from sqlalchemy.util import await_only

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    raw = op.get_bind().connection.driver_connection
    if raw is None or not raw.is_in_transaction():
        raise RuntimeError("the schema must load inside Alembic's transaction")
    # Many statements in one string, which only the driver's simple protocol accepts.
    await_only(raw.execute((Path(__file__).parent / "0001_schema.sql").read_text(encoding="utf-8")))


def downgrade() -> None:
    raise NotImplementedError("restore from a backup: dropping the schema would destroy every tenant's data")
