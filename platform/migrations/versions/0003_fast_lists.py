"""Sort answers by score, time and cost without opening records, and check access once per query."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

BEST_SCORE = """
UPDATE traces SET best_score = (SELECT max((p->>'rerank_score')::int) FROM jsonb_array_elements(record->'passages') p
  WHERE p->>'prompt_position' IS NOT NULL)
"""
READABLE = """
CREATE POLICY readable ON traces USING (org_id = pelorant_org() AND (SELECT pelorant_may_read_content()) AND ((SELECT pelorant_system())
  OR domain_id = ANY(ARRAY(SELECT a.domain_id FROM pelorant_access() a WHERE a.every_group))
  OR (domain_id = ANY(ARRAY(SELECT a.domain_id FROM pelorant_access() a)) AND (user_id = (SELECT pelorant_user()) OR pelorant_reviews(domain_id))
      AND NOT EXISTS (SELECT 1 FROM unnest(traces.documents) x WHERE NOT EXISTS (SELECT 1 FROM documents d WHERE d.org_id = traces.org_id AND d.document_id = x)))))
"""


def upgrade() -> None:
    op.execute("ALTER TABLE traces ADD COLUMN best_score integer")
    op.execute(BEST_SCORE)
    op.execute("ALTER TABLE question_results ADD COLUMN lost_at text")
    op.execute("CREATE INDEX traces_by_total ON traces (org_id, domain_id, total_us DESC, trace_id)")
    op.execute("CREATE INDEX traces_by_cost ON traces (org_id, domain_id, cost_nano DESC, trace_id)")
    op.execute(
        "CREATE INDEX traces_by_score ON traces (org_id, domain_id, coalesce(best_score, 2147483647), trace_id)"
    )
    op.execute("DROP POLICY readable ON traces")
    op.execute(READABLE)


def downgrade() -> None:
    raise NotImplementedError("restore from a backup, or write a new migration")
