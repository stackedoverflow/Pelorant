"""Why a test question was retired, and the stored results of the safety suites."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE test_questions ADD COLUMN retired_by uuid, ADD COLUMN retired_reason text")
    op.execute(
        "CREATE TABLE safety_checks ("
        "check_id uuid PRIMARY KEY, check_name text NOT NULL CHECK (check_name IN ('isolation','deleted_content')), "
        "code_version text NOT NULL, state text NOT NULL CHECK (state IN ('pass','fail')), "
        "attempts integer NOT NULL CHECK (attempts > 0), failures integer NOT NULL CHECK (failures >= 0), "
        "not_tried integer NOT NULL CHECK (not_tried >= 0), "
        "record jsonb NOT NULL, ran_at timestamptz NOT NULL, stored_at timestamptz NOT NULL DEFAULT now(), "
        "CHECK ((state = 'pass') = (failures = 0)))"
    )
    # The same text as contracts/schema.sql, so the two catalogs can be compared.
    op.execute(
        "CREATE FUNCTION pelorant_safety_checks(version text) RETURNS TABLE "
        "(check_name text, state text, attempts integer, failures integer, not_tried integer, "
        "ran_at timestamptz)\n"
        "LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS\n"
        "$$ SELECT DISTINCT ON (s.check_name) s.check_name, s.state, s.attempts, s.failures, s.not_tried, s.ran_at "
        "FROM safety_checks s WHERE s.code_version = version\n"
        "   ORDER BY s.check_name, s.ran_at DESC, s.stored_at DESC $$"
    )
    op.execute("REVOKE ALL ON safety_checks FROM pelorant_app")
    op.execute("REVOKE EXECUTE ON FUNCTION pelorant_safety_checks(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION pelorant_safety_checks(text) TO pelorant_app")


def downgrade() -> None:
    raise NotImplementedError("restore from a backup: dropping these would lose who retired what, and why")
