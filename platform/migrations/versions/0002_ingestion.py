"""Stored embeddings, what a purge removed, and why traffic changed."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE tombstones ADD COLUMN removed jsonb")
    op.execute("ALTER TABLE traffic_history ADD COLUMN reason text")
    op.execute(
        "CREATE TABLE embeddings ("
        "org_id uuid NOT NULL, domain_id uuid NOT NULL, model text NOT NULL, input_sha256 text NOT NULL, "
        "vector bytea NOT NULL, tokens integer NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), "
        "PRIMARY KEY (org_id, domain_id, model, input_sha256), "
        "FOREIGN KEY (org_id, domain_id) REFERENCES domains)"
    )
    op.execute("ALTER TABLE embeddings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE embeddings FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY managed ON embeddings USING (org_id = pelorant_org() "
        "AND (SELECT pelorant_may_read_content()) AND pelorant_manages(domain_id))"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON embeddings TO pelorant_app")


def downgrade() -> None:
    raise NotImplementedError(
        "restore from a backup: dropping stored embeddings would mean paying for them again"
    )
