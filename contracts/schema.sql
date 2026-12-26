-- The shared tables. platform/ turns this into migrations; gateway/ and evals/ rely on it.
-- Run as pelorant_owner, which must have BYPASSRLS: the access functions below read the access tables as their owner.
-- Services connect as pelorant_app (see scope.md).
--
-- Every request sets these inside its transaction, with set_config(name, value, true):
--   pelorant.org     organisation from the verified token
--   pelorant.user    user from the verified token
--   pelorant.system  'on' only in job workers and eval runs, never while serving a person
--   pelorant.groups  eval runs only: comma-separated group IDs to answer as

DO $$ BEGIN
  IF NOT (SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user) THEN RAISE EXCEPTION 'the migration role needs BYPASSRLS'; END IF;
  IF (SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = 'pelorant_app') THEN RAISE EXCEPTION 'pelorant_app must not bypass row security'; END IF;
END $$;

CREATE FUNCTION pelorant_org() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('pelorant.org', true), '')::uuid $$;
CREATE FUNCTION pelorant_user() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('pelorant.user', true), '')::uuid $$;
CREATE FUNCTION pelorant_system() RETURNS boolean LANGUAGE sql STABLE AS
$$ SELECT coalesce(current_setting('pelorant.system', true), '') = 'on' $$;

-- People and access ---------------------------------------------------------

CREATE TABLE orgs (
  org_id uuid PRIMARY KEY, slug text NOT NULL UNIQUE, name text NOT NULL,
  local_models_only boolean NOT NULL DEFAULT false,
  share_aggregates boolean NOT NULL DEFAULT false,
  tombstone_version bigint NOT NULL DEFAULT 0,
  data_key_wrapped bytea NOT NULL,               -- see scope.md, Files
  created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE users (                             -- org_id is null only for platform admins
  user_id uuid PRIMARY KEY, org_id uuid REFERENCES orgs, email text NOT NULL, name text NOT NULL,
  password_hash text NOT NULL, platform_admin boolean NOT NULL DEFAULT false, active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (org_id, user_id), CHECK (platform_admin = (org_id IS NULL)));
CREATE UNIQUE INDEX users_email ON users (lower(email));

CREATE TABLE auth_sessions (                     -- refresh tokens; only the hash is stored
  org_id uuid, auth_session_id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES users,
  family_id uuid NOT NULL, family_started_at timestamptz NOT NULL,  -- one sign-in and every token rotated from it
  token_sha256 text NOT NULL UNIQUE, expires_at timestamptz NOT NULL, revoked_at timestamptz);

CREATE TABLE domains (
  org_id uuid NOT NULL REFERENCES orgs, domain_id uuid NOT NULL, slug text NOT NULL, name text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id, domain_id), UNIQUE (org_id, slug));

CREATE TABLE role_assignments (                  -- org_admin has no domain; every other role has one
  org_id uuid NOT NULL, user_id uuid NOT NULL, role text NOT NULL CHECK (role IN ('org_admin','domain_owner','reviewer','member')),
  domain_id uuid, CHECK ((role = 'org_admin') = (domain_id IS NULL)),
  UNIQUE NULLS NOT DISTINCT (org_id, user_id, role, domain_id),
  FOREIGN KEY (org_id, user_id) REFERENCES users (org_id, user_id) ON DELETE CASCADE,
  FOREIGN KEY (org_id, domain_id) REFERENCES domains ON DELETE CASCADE);

CREATE TABLE groups (
  org_id uuid NOT NULL REFERENCES orgs, group_id uuid NOT NULL, name text NOT NULL,
  PRIMARY KEY (org_id, group_id), UNIQUE (org_id, name));
CREATE TABLE group_members (
  org_id uuid NOT NULL, group_id uuid NOT NULL, user_id uuid NOT NULL, PRIMARY KEY (org_id, group_id, user_id),
  FOREIGN KEY (org_id, group_id) REFERENCES groups ON DELETE CASCADE,
  FOREIGN KEY (org_id, user_id) REFERENCES users (org_id, user_id) ON DELETE CASCADE);

CREATE TABLE access_grants (                     -- lets one platform admin read one organisation's content for a while
  org_id uuid NOT NULL REFERENCES orgs, grant_id uuid NOT NULL, admin_id uuid NOT NULL REFERENCES users,
  granted_by uuid NOT NULL, reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL, revoked_at timestamptz, PRIMARY KEY (org_id, grant_id),
  FOREIGN KEY (org_id, granted_by) REFERENCES users (org_id, user_id),
  CHECK (expires_at <= created_at + interval '7 days'));

CREATE TABLE audit_log (                         -- append only
  org_id uuid, entry_id uuid PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), actor_id uuid, action text NOT NULL,
  object_kind text NOT NULL, object_id text NOT NULL, detail jsonb NOT NULL DEFAULT '{}', grant_id uuid);
CREATE INDEX audit_by_time ON audit_log (org_id, at DESC);

CREATE TABLE config_values (                     -- org and domain null: platform default. domain null: organisation
  org_id uuid REFERENCES orgs, domain_id uuid, key text NOT NULL, value jsonb NOT NULL,
  set_by uuid, set_at timestamptz NOT NULL DEFAULT now(), UNIQUE NULLS NOT DISTINCT (org_id, domain_id, key),
  CHECK (domain_id IS NULL OR org_id IS NOT NULL), FOREIGN KEY (org_id, domain_id) REFERENCES domains ON DELETE CASCADE);

-- Content -------------------------------------------------------------------

CREATE TABLE documents (
  org_id uuid NOT NULL, document_id uuid NOT NULL, domain_id uuid NOT NULL, external_id text NOT NULL, title text NOT NULL,
  family text NOT NULL, access_groups uuid[] NOT NULL, deleted_at timestamptz, created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, document_id), UNIQUE (org_id, domain_id, external_id), FOREIGN KEY (org_id, domain_id) REFERENCES domains);
CREATE TABLE document_versions (
  org_id uuid NOT NULL, document_id uuid NOT NULL, version text NOT NULL, content_sha256 text NOT NULL, media_type text NOT NULL,
  bytes bigint NOT NULL, effective_from date NOT NULL, effective_to date, source_url text, created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, document_id, version), FOREIGN KEY (org_id, document_id) REFERENCES documents ON DELETE CASCADE);
CREATE TABLE parsed_versions (                   -- normalised text lives in files, see positions.md
  org_id uuid NOT NULL, document_id uuid NOT NULL, version text NOT NULL, parser text NOT NULL, text_ref text NOT NULL,
  pages integer NOT NULL, words integer NOT NULL, problems jsonb NOT NULL DEFAULT '[]', layout_ref text,
  PRIMARY KEY (org_id, document_id, version, parser),
  FOREIGN KEY (org_id, document_id, version) REFERENCES document_versions ON DELETE CASCADE);
CREATE TABLE chunks (                            -- chunk_id: first 32 hex of SHA-256(document_id:version:parser:chunker:ordinal). spans: [{"start": 0, "end": 10}, ...]
  org_id uuid NOT NULL, chunk_id text NOT NULL, domain_id uuid NOT NULL, document_id uuid NOT NULL, version text NOT NULL,
  parser text NOT NULL, chunker text NOT NULL, ordinal integer NOT NULL, text text NOT NULL, context text NOT NULL DEFAULT '',
  spans jsonb NOT NULL, page integer, boxes jsonb NOT NULL DEFAULT '[]', tokens integer NOT NULL, content_sha256 text NOT NULL,
  PRIMARY KEY (org_id, chunk_id), FOREIGN KEY (org_id, document_id, version) REFERENCES document_versions ON DELETE CASCADE);
CREATE INDEX chunks_by_document ON chunks (org_id, document_id, version);
CREATE TABLE tombstones (                        -- version null: the whole document
  org_id uuid NOT NULL REFERENCES orgs, tombstone_id uuid NOT NULL, domain_id uuid NOT NULL, document_id uuid NOT NULL, version text,
  reason text NOT NULL, created_by uuid, created_at timestamptz NOT NULL DEFAULT now(), purged_at timestamptz, removed jsonb, PRIMARY KEY (org_id, tombstone_id));
CREATE TABLE embeddings (                        -- vectors already paid for, see releases.md. vector: little-endian 32-bit floats
  org_id uuid NOT NULL, domain_id uuid NOT NULL, model text NOT NULL, input_sha256 text NOT NULL, vector bytea NOT NULL,
  tokens integer NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id, domain_id, model, input_sha256),
  FOREIGN KEY (org_id, domain_id) REFERENCES domains);

-- Releases ------------------------------------------------------------------

CREATE TABLE indexes (
  org_id uuid NOT NULL, domain_id uuid NOT NULL, index_id text NOT NULL, collection text NOT NULL,
  state text NOT NULL CHECK (state IN ('building','ready','failed')), chunks integer, built_at timestamptz,
  PRIMARY KEY (org_id, domain_id, index_id), FOREIGN KEY (org_id, domain_id) REFERENCES domains);
CREATE TABLE releases (
  org_id uuid NOT NULL, domain_id uuid NOT NULL, release_id text NOT NULL, config_id text NOT NULL, index_id text NOT NULL,
  number integer NOT NULL, manifest jsonb NOT NULL, note text NOT NULL DEFAULT '', created_by uuid, created_at timestamptz NOT NULL DEFAULT now(),
  amended_at timestamptz, PRIMARY KEY (org_id, domain_id, release_id), UNIQUE (org_id, domain_id, number),
  FOREIGN KEY (org_id, domain_id, index_id) REFERENCES indexes);
CREATE TABLE prompts (                           -- text in the clear: prompts are configuration, not content
  org_id uuid NOT NULL REFERENCES orgs, prompt_id text NOT NULL, sha256 text NOT NULL, body text NOT NULL, PRIMARY KEY (org_id, prompt_id));
CREATE TABLE domain_traffic (                    -- one row per domain: what serves now
  org_id uuid NOT NULL, domain_id uuid NOT NULL, live_release text, candidate_release text, experiment_id uuid,
  share_bp integer NOT NULL DEFAULT 0 CHECK (share_bp BETWEEN 0 AND 10000), shadow_bp integer NOT NULL DEFAULT 0 CHECK (shadow_bp BETWEEN 0 AND 10000),
  changed_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id, domain_id),
  FOREIGN KEY (org_id, domain_id) REFERENCES domains, CHECK (share_bp = 0 OR (candidate_release IS NOT NULL AND experiment_id IS NOT NULL)),
  FOREIGN KEY (org_id, domain_id, live_release) REFERENCES releases, FOREIGN KEY (org_id, domain_id, candidate_release) REFERENCES releases);
CREATE TABLE traffic_history (
  org_id uuid NOT NULL, domain_id uuid NOT NULL, change_id uuid NOT NULL, at timestamptz NOT NULL DEFAULT now(), actor_id uuid,
  change text NOT NULL CHECK (change IN ('promote','roll_back','start_canary','change_share','stop_canary','shadow')), before jsonb NOT NULL, after jsonb NOT NULL,
  decision_id uuid, reason text, PRIMARY KEY (org_id, change_id), FOREIGN KEY (org_id, domain_id) REFERENCES domains);
CREATE TABLE sessions (                          -- a conversation. Its bucket and release are fixed at the first question
  org_id uuid NOT NULL, session_id uuid NOT NULL, domain_id uuid NOT NULL, user_id uuid, experiment_id uuid, bucket integer,
  release_id text NOT NULL, role text NOT NULL CHECK (role IN ('live','candidate')), left_experiment_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id, session_id), FOREIGN KEY (org_id, domain_id) REFERENCES domains);

-- Traces and evals ----------------------------------------------------------

CREATE TABLE traces (                            -- `record` follows trace.schema.json. The columns exist to filter lists
  org_id uuid NOT NULL, trace_id uuid NOT NULL, domain_id uuid NOT NULL, session_id uuid, user_id uuid, run_id uuid, question_id text,
  kind text NOT NULL, traffic text NOT NULL, role text NOT NULL, release_id text NOT NULL, started_at timestamptz NOT NULL,
  outcome text NOT NULL, complete boolean NOT NULL, degraded boolean NOT NULL, total_us bigint NOT NULL, first_token_us bigint, cost_nano bigint NOT NULL,
  slowest_stage text, documents uuid[] NOT NULL DEFAULT '{}', record jsonb NOT NULL,
  best_score integer,                            -- highest rerank_score among passages packed for the prompt. Null when nothing was scored
  PRIMARY KEY (org_id, trace_id),
  FOREIGN KEY (org_id, domain_id) REFERENCES domains);
CREATE INDEX traces_by_time ON traces (org_id, domain_id, kind, started_at DESC, trace_id);
CREATE INDEX traces_by_total ON traces (org_id, domain_id, total_us DESC, trace_id);
CREATE INDEX traces_by_cost ON traces (org_id, domain_id, cost_nano DESC, trace_id);
CREATE INDEX traces_by_score ON traces (org_id, domain_id, coalesce(best_score, 2147483647), trace_id);
CREATE INDEX traces_by_run ON traces (org_id, run_id) WHERE run_id IS NOT NULL;
CREATE INDEX traces_by_document ON traces USING gin (documents);

CREATE TABLE test_questions (                    -- body follows fixtures.md
  org_id uuid NOT NULL, domain_id uuid NOT NULL, question_id text NOT NULL, set_name text NOT NULL CHECK (set_name IN ('dev','sealed','regression','adversarial')),
  unit_id text NOT NULL, body jsonb NOT NULL, origin text NOT NULL, accepted_by uuid, accepted_at timestamptz, retired_at timestamptz,
  documents uuid[] NOT NULL DEFAULT '{}', retired_by uuid, retired_reason text, PRIMARY KEY (org_id, domain_id, question_id), FOREIGN KEY (org_id, domain_id) REFERENCES domains,
  CHECK ((accepted_by IS NULL) = (accepted_at IS NULL)));
CREATE TABLE safety_checks (                     -- about the installation, not a customer: see eval-runs.md. Append only, written by the owner
  check_id uuid PRIMARY KEY, check_name text NOT NULL CHECK (check_name IN ('isolation','deleted_content')), code_version text NOT NULL,
  state text NOT NULL CHECK (state IN ('pass','fail')), attempts integer NOT NULL CHECK (attempts > 0), failures integer NOT NULL CHECK (failures >= 0), not_tried integer NOT NULL CHECK (not_tried >= 0),
  record jsonb NOT NULL, ran_at timestamptz NOT NULL, stored_at timestamptz NOT NULL DEFAULT now(), CHECK ((state = 'pass') = (failures = 0)));
CREATE TABLE eval_runs (                         -- record, config and report follow records.schema.json
  org_id uuid NOT NULL, run_id uuid NOT NULL, domain_id uuid NOT NULL, kind text NOT NULL, state text NOT NULL, live_release text, candidate_release text,
  test_set text NOT NULL, test_set_version text NOT NULL, record jsonb NOT NULL, config jsonb, config_sha256 text, locked_at timestamptz, report jsonb,
  created_by uuid, created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id, run_id), FOREIGN KEY (org_id, domain_id) REFERENCES domains);
CREATE TABLE sealed_looks (
  org_id uuid NOT NULL, look_id uuid NOT NULL, domain_id uuid NOT NULL, run_id uuid NOT NULL, test_set_version text NOT NULL, at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org_id, look_id), FOREIGN KEY (org_id, run_id) REFERENCES eval_runs);
CREATE TABLE question_results (
  org_id uuid NOT NULL, run_id uuid NOT NULL, question_id text NOT NULL, release_role text NOT NULL, unit_id text NOT NULL, unit_order integer NOT NULL,
  trace_id uuid, scores jsonb NOT NULL, groups text[] NOT NULL, failed text,
  lost_at text,                                  -- the step that lost the evidence, worked out by the run. Null when nothing was lost
  PRIMARY KEY (org_id, run_id, question_id, release_role),
  FOREIGN KEY (org_id, run_id) REFERENCES eval_runs ON DELETE CASCADE);
CREATE TABLE gate_decisions (
  org_id uuid NOT NULL, decision_id uuid NOT NULL, run_id uuid NOT NULL, look integer NOT NULL, decision text NOT NULL, record jsonb NOT NULL,
  decided_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id, decision_id), UNIQUE (org_id, run_id, look), FOREIGN KEY (org_id, run_id) REFERENCES eval_runs);
CREATE TABLE diagnoses (
  org_id uuid NOT NULL, diagnosis_id uuid NOT NULL, trace_id uuid NOT NULL, state text NOT NULL, cause text, record jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id, diagnosis_id), FOREIGN KEY (org_id, trace_id) REFERENCES traces ON DELETE CASCADE);
CREATE TABLE human_labels (
  org_id uuid NOT NULL, label_id uuid NOT NULL, trace_id uuid NOT NULL, metric text NOT NULL, verdict text NOT NULL, labeller uuid NOT NULL,
  sampling text NOT NULL CHECK (sampling IN ('random','chosen')), probability_bp integer NOT NULL, note text NOT NULL DEFAULT '', supersedes uuid,
  labelled_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id, label_id), FOREIGN KEY (org_id, trace_id) REFERENCES traces ON DELETE CASCADE);
CREATE TABLE judge_verdicts (
  org_id uuid NOT NULL, trace_id uuid NOT NULL, metric text NOT NULL, judge_version text NOT NULL, verdict jsonb NOT NULL, score_micro integer,
  at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (org_id, trace_id, metric, judge_version), FOREIGN KEY (org_id, trace_id) REFERENCES traces ON DELETE CASCADE);

CREATE TABLE jobs (                              -- claimed with FOR UPDATE SKIP LOCKED; payload holds IDs only
  job_id uuid PRIMARY KEY, org_id uuid REFERENCES orgs, kind text NOT NULL, payload jsonb NOT NULL, dedupe_key text,
  state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','running','done','failed','cancelled')), progress jsonb NOT NULL DEFAULT '{}',
  attempts integer NOT NULL DEFAULT 0, max_attempts integer NOT NULL DEFAULT 3, run_after timestamptz NOT NULL DEFAULT now(),
  leased_until timestamptz, error text, created_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz);
CREATE UNIQUE INDEX jobs_once ON jobs (org_id, dedupe_key) NULLS NOT DISTINCT WHERE dedupe_key IS NOT NULL;
CREATE INDEX jobs_ready ON jobs (run_after) WHERE state = 'queued';

-- Who may see what ----------------------------------------------------------
-- These run as the owner, so they can read the access tables themselves. They only ever answer about the current user.

CREATE FUNCTION pelorant_grant() RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT g.grant_id FROM access_grants g JOIN users u ON u.user_id = g.admin_id
   WHERE g.org_id = pelorant_org() AND g.admin_id = pelorant_user() AND u.platform_admin AND u.active
     AND g.revoked_at IS NULL AND g.expires_at > clock_timestamp() ORDER BY g.expires_at DESC LIMIT 1 $$;

CREATE FUNCTION pelorant_member() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT EXISTS (SELECT 1 FROM users WHERE user_id = pelorant_user() AND org_id = pelorant_org() AND active) $$;

CREATE FUNCTION pelorant_may_read_content() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT pelorant_org() IS NOT NULL AND (pelorant_system() OR pelorant_member() OR pelorant_grant() IS NOT NULL) $$;

-- One row per domain the current user may use, with the groups in force there. Admins and owners read every group.
CREATE FUNCTION pelorant_access() RETURNS TABLE (domain_id uuid, group_ids uuid[], every_group boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH named AS (SELECT string_to_array(nullif(current_setting('pelorant.groups', true), ''), ',')::uuid[] AS ids),
  mine AS (SELECT coalesce(array_agg(m.group_id ORDER BY m.group_id), '{}') AS ids FROM group_members m
           WHERE m.org_id = pelorant_org() AND m.user_id = pelorant_user()),
  roles AS (SELECT r.role, r.domain_id FROM role_assignments r WHERE r.org_id = pelorant_org() AND r.user_id = pelorant_user() AND pelorant_member())
  SELECT d.domain_id,
         CASE WHEN pelorant_system() THEN coalesce((SELECT ids FROM named), '{}') ELSE (SELECT ids FROM mine) END,
         CASE WHEN pelorant_system() THEN (SELECT ids FROM named) IS NULL
              ELSE pelorant_grant() IS NOT NULL OR EXISTS (SELECT 1 FROM roles r WHERE r.role = 'org_admin' OR (r.role = 'domain_owner' AND r.domain_id = d.domain_id)) END
  FROM domains d WHERE d.org_id = pelorant_org()
    AND (pelorant_system() OR pelorant_grant() IS NOT NULL OR EXISTS (SELECT 1 FROM roles r WHERE r.role = 'org_admin' OR r.domain_id = d.domain_id)) $$;

CREATE FUNCTION pelorant_platform_admin() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT EXISTS (SELECT 1 FROM users WHERE user_id = pelorant_user() AND platform_admin AND active) $$;

-- Write guards. The services check permissions.json first; these stop a missed check from becoming a takeover.
CREATE FUNCTION pelorant_org_admin() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT pelorant_system() OR (pelorant_member() AND EXISTS (SELECT 1 FROM role_assignments r WHERE r.org_id = pelorant_org() AND r.user_id = pelorant_user() AND r.role = 'org_admin')) $$;
CREATE FUNCTION pelorant_manages(d uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT pelorant_org_admin() OR (pelorant_member() AND EXISTS (SELECT 1 FROM role_assignments r WHERE r.org_id = pelorant_org() AND r.user_id = pelorant_user()
     AND r.role = 'domain_owner' AND r.domain_id = d)) $$;

-- Creating an organisation and its first admin: platform admins only, or the owner from the command line.
CREATE FUNCTION pelorant_create_org(new_org uuid, new_slug text, new_name text, new_key bytea, admin uuid, admin_email text, admin_name text, admin_hash text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF session_user = 'pelorant_app' AND NOT pelorant_platform_admin() THEN RAISE EXCEPTION 'not allowed' USING ERRCODE = '42501'; END IF;
  INSERT INTO orgs (org_id, slug, name, data_key_wrapped) VALUES (new_org, new_slug, new_name, new_key);
  INSERT INTO users (user_id, org_id, email, name, password_hash) VALUES (admin, new_org, admin_email, admin_name, admin_hash);
  INSERT INTO role_assignments (org_id, user_id, role) VALUES (new_org, admin, 'org_admin');
  INSERT INTO audit_log (org_id, entry_id, actor_id, action, object_kind, object_id) VALUES (new_org, gen_random_uuid(), pelorant_user(), 'org.create', 'org', new_org::text);
END $$;
CREATE FUNCTION pelorant_set_own_password(new_hash text) RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS
$$ UPDATE users SET password_hash = new_hash WHERE user_id = pelorant_user() AND active $$;

-- Signs a person out everywhere: themselves, or an organisation admin for someone in their organisation.
CREATE FUNCTION pelorant_end_sessions(target uuid) RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE ended integer;
BEGIN
  IF target IS DISTINCT FROM pelorant_user() AND NOT (pelorant_org_admin() AND EXISTS (SELECT 1 FROM users u WHERE u.user_id = target AND u.org_id = pelorant_org()))
    THEN RAISE EXCEPTION 'not allowed' USING ERRCODE = '42501'; END IF;
  DELETE FROM auth_sessions WHERE user_id = target;
  GET DIAGNOSTICS ended = ROW_COUNT;
  RETURN ended;
END $$;

-- Numbers only, for platform admins without a grant ("aggregate" in permissions.json). Never names, titles or text.
CREATE FUNCTION pelorant_org_totals() RETURNS TABLE (org_id uuid, members bigint, domains bigint, documents bigint, bytes numeric,
  questions_30d bigint, failed_30d bigint, cost_nano_30d numeric, last_question_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT o.org_id, (SELECT count(*) FROM users u WHERE u.org_id = o.org_id AND u.active), (SELECT count(*) FROM domains d WHERE d.org_id = o.org_id),
    (SELECT count(*) FROM documents d WHERE d.org_id = o.org_id AND d.deleted_at IS NULL),
    (SELECT coalesce(sum(v.bytes), 0) FROM document_versions v WHERE v.org_id = o.org_id), t.asked, t.failed, t.cost, t.latest
  FROM orgs o CROSS JOIN LATERAL (SELECT count(*) AS asked, count(*) FILTER (WHERE x.outcome = 'error') AS failed, coalesce(sum(x.cost_nano), 0) AS cost,
    max(x.started_at) AS latest FROM traces x WHERE x.org_id = o.org_id AND x.kind = 'live' AND x.started_at > now() - interval '30 days') t
  WHERE pelorant_platform_admin() $$;
-- The newest stored safety results for one version of the code. The service role can't read or write the table itself.
CREATE FUNCTION pelorant_safety_checks(version text) RETURNS TABLE (check_name text, state text, attempts integer, failures integer, not_tried integer, ran_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT DISTINCT ON (s.check_name) s.check_name, s.state, s.attempts, s.failures, s.not_tried, s.ran_at FROM safety_checks s WHERE s.code_version = version
   ORDER BY s.check_name, s.ran_at DESC, s.stored_at DESC $$;
-- An organisation admin may see who holds access to their organisation.
CREATE FUNCTION pelorant_grant_holders() RETURNS TABLE (admin_id uuid, name text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT DISTINCT u.user_id, u.name FROM access_grants g JOIN users u ON u.user_id = g.admin_id WHERE g.org_id = pelorant_org() AND pelorant_org_admin() $$;

-- Signing in happens before an organisation is known.
CREATE FUNCTION pelorant_refresh_lookup(token_hash text) RETURNS TABLE (auth_session_id uuid, user_id uuid, org_id uuid, family_id uuid, family_started_at timestamptz, expires_at timestamptz, revoked_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT s.auth_session_id, s.user_id, u.org_id, s.family_id, s.family_started_at, s.expires_at, s.revoked_at FROM auth_sessions s JOIN users u ON u.user_id = s.user_id
   WHERE s.token_sha256 = token_hash AND u.active $$;
CREATE FUNCTION pelorant_sign_in_lookup(address text) RETURNS TABLE (user_id uuid, org_id uuid, password_hash text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT u.user_id, u.org_id, u.password_hash FROM users u WHERE lower(u.email) = lower(address) AND u.active $$;

DO $$
DECLARE t text;
BEGIN
  -- Rows of the current organisation, for its members, its jobs and granted admins.
  FOREACH t IN ARRAY ARRAY['domains','role_assignments','groups','group_members','indexes','releases','prompts','domain_traffic','traffic_history',
    'tombstones','eval_runs','sealed_looks','question_results','gate_decisions','test_questions'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t); EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON %I USING (org_id = pelorant_org() AND (SELECT pelorant_may_read_content()))', t);
  END LOOP;
  -- Rows that also depend on a readable document. The inner query is itself under row security.
  FOREACH t IN ARRAY ARRAY['document_versions','parsed_versions','chunks'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t); EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON %1$I USING (org_id = pelorant_org() AND EXISTS (SELECT 1 FROM documents d WHERE d.org_id = %1$I.org_id AND d.document_id = %1$I.document_id))', t);
  END LOOP;
  -- Rows that hang off a trace.
  FOREACH t IN ARRAY ARRAY['diagnoses','human_labels','judge_verdicts'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t); EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant ON %1$I USING (org_id = pelorant_org() AND EXISTS (SELECT 1 FROM traces x WHERE x.org_id = %1$I.org_id AND x.trace_id = %1$I.trace_id))', t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['orgs','users','auth_sessions','access_grants','audit_log','config_values','documents','sessions','traces','jobs','embeddings'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t); EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
  END LOOP;
END $$;

CREATE POLICY tenant ON orgs USING (org_id = pelorant_org() OR (SELECT pelorant_platform_admin())) WITH CHECK (org_id = pelorant_org());
CREATE POLICY tenant ON users USING ((org_id = pelorant_org() AND (SELECT pelorant_may_read_content())) OR user_id = pelorant_user()) WITH CHECK (org_id = pelorant_org());
CREATE POLICY own ON auth_sessions USING (user_id = pelorant_user())
  WITH CHECK (user_id = pelorant_user() AND org_id IS NOT DISTINCT FROM (SELECT u.org_id FROM users u WHERE u.user_id = pelorant_user()));
CREATE POLICY tenant ON access_grants USING (org_id = pelorant_org() AND ((SELECT pelorant_may_read_content()) OR admin_id = pelorant_user())) WITH CHECK (org_id = pelorant_org() AND (SELECT pelorant_member()));
CREATE POLICY readable ON audit_log FOR SELECT USING ((org_id = pelorant_org() AND (SELECT pelorant_may_read_content())) OR (org_id IS NULL AND (SELECT pelorant_platform_admin())));
CREATE POLICY append ON audit_log FOR INSERT WITH CHECK (org_id IS NOT DISTINCT FROM pelorant_org());
-- Platform defaults hold no tenant data, so any signed-in person or job reads them. Only platform admins change them.
CREATE POLICY readable ON config_values FOR SELECT USING ((org_id IS NULL AND (pelorant_user() IS NOT NULL OR (SELECT pelorant_system())))
  OR (org_id = pelorant_org() AND (SELECT pelorant_may_read_content())));
CREATE POLICY writable ON config_values USING ((org_id = pelorant_org() AND (SELECT pelorant_may_read_content())) OR (org_id IS NULL AND (SELECT pelorant_platform_admin())));
-- A deleted document disappears at once for people and for evals that answer as a group. Other jobs still see it, to purge it.
CREATE FUNCTION pelorant_purging() RETURNS boolean LANGUAGE sql STABLE AS
$$ SELECT pelorant_system() AND nullif(current_setting('pelorant.groups', true), '') IS NULL $$;
CREATE POLICY readable ON documents USING (org_id = pelorant_org() AND (SELECT pelorant_may_read_content()) AND (deleted_at IS NULL OR (SELECT pelorant_purging()))
  AND EXISTS (SELECT 1 FROM pelorant_access() a WHERE a.domain_id = documents.domain_id AND (a.every_group OR a.group_ids && documents.access_groups)));
CREATE POLICY own ON sessions USING (org_id = pelorant_org() AND (SELECT pelorant_may_read_content()) AND (user_id = pelorant_user() OR (SELECT pelorant_system())
  OR EXISTS (SELECT 1 FROM pelorant_access() a WHERE a.domain_id = sessions.domain_id AND a.every_group)));
-- People see their own traces. Owners, admins and reviewers of the domain see the rest, but a trace shows only if every document in it is readable.
CREATE FUNCTION pelorant_reviews(d uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS
$$ SELECT EXISTS (SELECT 1 FROM role_assignments r WHERE r.org_id = pelorant_org() AND r.user_id = pelorant_user() AND r.role = 'reviewer' AND r.domain_id = d) $$;
-- The access lookups run once for a query, not once for a row, so long lists stay fast.
CREATE POLICY readable ON traces USING (org_id = pelorant_org() AND (SELECT pelorant_may_read_content()) AND ((SELECT pelorant_system())
  OR domain_id = ANY(ARRAY(SELECT a.domain_id FROM pelorant_access() a WHERE a.every_group))
  OR (domain_id = ANY(ARRAY(SELECT a.domain_id FROM pelorant_access() a)) AND (user_id = (SELECT pelorant_user()) OR pelorant_reviews(domain_id))
      AND NOT EXISTS (SELECT 1 FROM unnest(traces.documents) x WHERE NOT EXISTS (SELECT 1 FROM documents d WHERE d.org_id = traces.org_id AND d.document_id = x)))));
-- Someone who loses access while their answer is written still leaves a record. Reading it back needs the policy above.
CREATE POLICY append ON traces FOR INSERT WITH CHECK (org_id = pelorant_org() AND user_id = pelorant_user());
-- Vectors can be turned back into rough text, so only jobs and the people who run the domain reach them.
CREATE POLICY managed ON embeddings USING (org_id = pelorant_org() AND (SELECT pelorant_may_read_content()) AND pelorant_manages(domain_id));
CREATE POLICY tenant ON jobs USING ((org_id = pelorant_org() AND (SELECT pelorant_may_read_content())) OR (SELECT pelorant_system()));

-- Restrictive policies are added to the ones above: both must agree before a row is written.
DO $$
DECLARE t text; c text; test text;
BEGIN
  FOREACH c IN ARRAY ARRAY['INSERT','UPDATE','DELETE'] LOOP
    FOREACH t IN ARRAY ARRAY['orgs','users','role_assignments','groups','group_members','access_grants','domains','prompts',
      'documents','document_versions','parsed_versions','chunks','indexes','releases','domain_traffic','traffic_history','tombstones',
      'eval_runs','sealed_looks','question_results','gate_decisions','config_values','test_questions','jobs'] LOOP
      test := CASE
        WHEN t IN ('orgs','users','role_assignments','groups','group_members','access_grants','domains') THEN '(SELECT pelorant_org_admin())'
        WHEN t IN ('document_versions','parsed_versions') THEN format('EXISTS (SELECT 1 FROM documents d WHERE d.org_id = %1$I.org_id AND d.document_id = %1$I.document_id AND pelorant_manages(d.domain_id))', t)
        WHEN t IN ('sealed_looks','chunks','documents','indexes','releases','domain_traffic','traffic_history','tombstones','eval_runs') THEN 'pelorant_manages(domain_id)'
        WHEN t = 'test_questions' THEN 'pelorant_manages(domain_id) OR pelorant_reviews(domain_id)'
        WHEN t IN ('question_results','gate_decisions') THEN '(SELECT pelorant_system())'
        WHEN t = 'config_values' THEN 'CASE WHEN org_id IS NULL THEN (SELECT pelorant_platform_admin()) WHEN domain_id IS NULL THEN (SELECT pelorant_org_admin()) ELSE pelorant_manages(domain_id) END'
        ELSE '(SELECT pelorant_org_admin()) OR EXISTS (SELECT 1 FROM role_assignments r WHERE r.org_id = pelorant_org() AND r.user_id = pelorant_user() AND r.role = ''domain_owner'')' END;
      EXECUTE format('CREATE POLICY %I ON %I AS RESTRICTIVE FOR %s ', 'guard_' || lower(c), t, c)
        || CASE c WHEN 'INSERT' THEN 'WITH CHECK (' || test || ')' ELSE 'USING (' || test || ')' END;
    END LOOP;
  END LOOP;
END $$;

GRANT USAGE ON SCHEMA public TO pelorant_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO pelorant_app;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log, traffic_history, sealed_looks, gate_decisions FROM pelorant_app;
-- A manifest never changes. Only the "amended" mark may.
REVOKE ALL ON safety_checks FROM pelorant_app;
REVOKE UPDATE, DELETE ON releases FROM pelorant_app; GRANT UPDATE (amended_at, note) ON releases TO pelorant_app;
-- Nobody reads a password hash except through pelorant_sign_in_lookup.
REVOKE SELECT, UPDATE ON users FROM pelorant_app;
GRANT SELECT (user_id, org_id, email, name, platform_admin, active, created_at), UPDATE (email, name, active) ON users TO pelorant_app;
-- The database sets a grant's start, so nobody can stretch the 7-day limit. A grant only ever changes by being revoked.
REVOKE INSERT, UPDATE, DELETE ON access_grants FROM pelorant_app;
GRANT INSERT (org_id, grant_id, admin_id, granted_by, reason, expires_at), UPDATE (revoked_at) ON access_grants TO pelorant_app;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO pelorant_app;
