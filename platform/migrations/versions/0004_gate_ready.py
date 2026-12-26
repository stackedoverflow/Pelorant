"""Why a test question was retired, and the stored results of the safety suites."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# contracts/schema.sql puts the new columns before `documents`, and Postgres can only add a column
# at the end. So the table is made again as the contract has it, and its rows carried over.
_COLUMNS = (
    "org_id, domain_id, question_id, set_name, unit_id, body, origin, accepted_by, accepted_at, "
    "retired_at, documents"
)
_GUARD = "assay_manages(domain_id) OR assay_reviews(domain_id)"


def upgrade() -> None:
    op.execute("CREATE TEMP TABLE kept_questions ON COMMIT DROP AS SELECT * FROM test_questions")
    # The rows are under forced row security, which the owner obeys too unless it is a superuser.
    op.execute(
        "DO $$ BEGIN IF NOT (SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user) "
        "THEN RAISE 'run this migration as a database owner that bypasses row security'; END IF; END $$"
    )
    op.execute("DROP TABLE test_questions")
    op.execute(
        "CREATE TABLE test_questions ("
        "org_id uuid NOT NULL, domain_id uuid NOT NULL, question_id text NOT NULL, set_name text NOT NULL "
        "CHECK (set_name IN ('dev','sealed','regression','adversarial')), "
        "unit_id text NOT NULL, body jsonb NOT NULL, origin text NOT NULL, accepted_by uuid, "
        "accepted_at timestamptz, retired_at timestamptz, retired_by uuid, retired_reason text, "
        "documents uuid[] NOT NULL DEFAULT '{}', PRIMARY KEY (org_id, domain_id, question_id), "
        "FOREIGN KEY (org_id, domain_id) REFERENCES domains, "
        "CHECK ((accepted_by IS NULL) = (accepted_at IS NULL)))"
    )
    op.execute(f"INSERT INTO test_questions ({_COLUMNS}) SELECT {_COLUMNS} FROM kept_questions")  # noqa: S608
    op.execute("ALTER TABLE test_questions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE test_questions FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant ON test_questions USING (org_id = assay_org() "
        "AND (SELECT assay_may_read_content()))"
    )
    op.execute(
        f"CREATE POLICY guard_insert ON test_questions AS RESTRICTIVE FOR INSERT WITH CHECK ({_GUARD})"
    )
    op.execute(f"CREATE POLICY guard_update ON test_questions AS RESTRICTIVE FOR UPDATE USING ({_GUARD})")
    op.execute(f"CREATE POLICY guard_delete ON test_questions AS RESTRICTIVE FOR DELETE USING ({_GUARD})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON test_questions TO assay_app")

    op.execute(
        "CREATE TABLE safety_checks ("
        "check_id uuid PRIMARY KEY, check_name text NOT NULL CHECK (check_name IN ('isolation','deleted_content')), "
        "code_version text NOT NULL, state text NOT NULL CHECK (state IN ('pass','fail')), "
        "attempts integer NOT NULL CHECK (attempts > 0), failures integer NOT NULL CHECK (failures >= 0), "
        "record jsonb NOT NULL, ran_at timestamptz NOT NULL, stored_at timestamptz NOT NULL DEFAULT now(), "
        "CHECK ((state = 'pass') = (failures = 0)))"
    )
    # The same text as contracts/schema.sql, so the two catalogs can be compared.
    op.execute(
        "CREATE FUNCTION assay_safety_checks(version text) RETURNS TABLE "
        "(check_name text, state text, attempts integer, failures integer, ran_at timestamptz)\n"
        "LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS\n"
        "$$ SELECT DISTINCT ON (s.check_name) s.check_name, s.state, s.attempts, s.failures, s.ran_at "
        "FROM safety_checks s WHERE s.code_version = version\n"
        "   ORDER BY s.check_name, s.ran_at DESC, s.stored_at DESC $$"
    )
    op.execute("REVOKE ALL ON safety_checks FROM assay_app")
    op.execute("REVOKE EXECUTE ON FUNCTION assay_safety_checks(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION assay_safety_checks(text) TO assay_app")


def downgrade() -> None:
    raise NotImplementedError("restore from a backup: dropping these would lose who retired what, and why")
