BEGIN;
SET search_path = medop, public;

-- ------------------------------------------------------------
-- Enums (schema-specific checks)
-- ------------------------------------------------------------
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='queue_state_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE queue_state_enum AS ENUM ('queued', 'assigned', 'completed', 'skipped', 'canceled');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='synthesis_type_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE synthesis_type_enum AS ENUM (
      'systematic_review','meta_analysis','guideline','cochrane_review','consensus_statement',
      'priority_setting','registry_report','other'
    );
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='synthesis_link_role_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE synthesis_link_role_enum AS ENUM (
      'supports_gap','prioritizes_gap','evidence_summary','mentions_gap','contradicts_gap','other'
    );
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='gold_item_kind_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE gold_item_kind_enum AS ENUM ('gap_positive','gap_negative','duplicate_member','search_query');
  END IF;
END $$;

-- ------------------------------------------------------------
-- Scheduler tables
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scheduler_run (
  run_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_type text NOT NULL DEFAULT 'daily',
  scheduler_version text NOT NULL DEFAULT 'v1',
  config_snapshot jsonb NOT NULL DEFAULT '{}'::jsonb,
  started_at timestamptz NOT NULL DEFAULT NOW(),
  finished_at timestamptz,
  status text NOT NULL DEFAULT 'running',
  notes text,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS scheduler_run_set_updated_at ON scheduler_run;
CREATE TRIGGER scheduler_run_set_updated_at
BEFORE UPDATE ON scheduler_run
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE IF NOT EXISTS scheduler_bucket_stat (
  run_id uuid NOT NULL REFERENCES scheduler_run(run_id) ON DELETE CASCADE,
  fairness_bucket fairness_bucket_enum NOT NULL,
  backlog_count integer NOT NULL DEFAULT 0,
  allocated_quota integer NOT NULL DEFAULT 0,
  selected_count integer NOT NULL DEFAULT 0,
  q_min integer,
  alpha real,
  details jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  PRIMARY KEY (run_id, fairness_bucket)
);

CREATE TABLE IF NOT EXISTS review_queue_item (
  queue_item_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id uuid REFERENCES scheduler_run(run_id) ON DELETE SET NULL,
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  fairness_bucket fairness_bucket_enum NOT NULL,
  queue_state queue_state_enum NOT NULL DEFAULT 'queued',
  priority_score real NOT NULL DEFAULT 0.0,
  score_components jsonb NOT NULL DEFAULT '{}'::jsonb,
  due_at timestamptz,
  reason text,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW(),
  last_transition_at timestamptz NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS review_queue_item_set_updated_at ON review_queue_item;
CREATE TRIGGER review_queue_item_set_updated_at
BEFORE UPDATE ON review_queue_item
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE UNIQUE INDEX IF NOT EXISTS review_queue_one_active_per_cluster
  ON review_queue_item(cluster_id)
  WHERE queue_state IN ('queued','assigned');

CREATE OR REPLACE FUNCTION set_review_queue_defaults() RETURNS trigger AS $$
BEGIN
  IF NEW.fairness_bucket IS NULL THEN
    SELECT fairness_bucket INTO NEW.fairness_bucket
    FROM problem_cluster
    WHERE cluster_id = NEW.cluster_id;
  END IF;

  IF NEW.last_transition_at IS NULL THEN
    NEW.last_transition_at := NOW();
  END IF;

  RETURN NEW;
END; $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS review_queue_item_defaults ON review_queue_item;
CREATE TRIGGER review_queue_item_defaults
BEFORE INSERT ON review_queue_item
FOR EACH ROW EXECUTE FUNCTION set_review_queue_defaults();

CREATE TABLE IF NOT EXISTS review_assignment (
  assignment_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  queue_item_id uuid NOT NULL REFERENCES review_queue_item(queue_item_id) ON DELETE CASCADE,
  cluster_id uuid REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  reviewer_id uuid REFERENCES reviewer(reviewer_id) ON DELETE SET NULL,
  assigned_at timestamptz NOT NULL DEFAULT NOW(),
  unassigned_at timestamptz,
  completed_at timestamptz,
  final_action curation_action_enum,
  final_cluster_id uuid REFERENCES problem_cluster(cluster_id) ON DELETE SET NULL,
  notes text,
  created_at timestamptz NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------
-- Bucket routing explanation (audit)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS bucket_routing_explanation (
  routing_expl_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  router_version text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  bucket_selected fairness_bucket_enum NOT NULL,
  override_applied boolean NOT NULL DEFAULT false,
  override_reason text,
  matched_keywords text[] NOT NULL DEFAULT '{}',
  matched_mesh_ids text[] NOT NULL DEFAULT '{}',
  scores_by_bucket jsonb NOT NULL DEFAULT '{}'::jsonb,
  debug jsonb NOT NULL DEFAULT '{}'::jsonb
);

-- ------------------------------------------------------------
-- Evidence synthesis
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS evidence_synthesis (
  synthesis_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  synthesis_type synthesis_type_enum NOT NULL,
  title text NOT NULL,
  work_id uuid REFERENCES work(work_id) ON DELETE SET NULL,
  publisher text,
  published_date date,
  url text,
  identifier jsonb NOT NULL DEFAULT '{}'::jsonb,
  extracted_gaps jsonb NOT NULL DEFAULT '[]'::jsonb,
  notes text,
  pipeline_version text NOT NULL DEFAULT 'v1',
  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS evidence_synthesis_set_updated_at ON evidence_synthesis;
CREATE TRIGGER evidence_synthesis_set_updated_at
BEFORE UPDATE ON evidence_synthesis
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE IF NOT EXISTS cluster_synthesis_link (
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  synthesis_id uuid NOT NULL REFERENCES evidence_synthesis(synthesis_id) ON DELETE CASCADE,
  role synthesis_link_role_enum NOT NULL DEFAULT 'supports_gap',
  certainty_reported jsonb NOT NULL DEFAULT '{}'::jsonb,
  notes text,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  PRIMARY KEY (cluster_id, synthesis_id)
);

-- ------------------------------------------------------------
-- Gold sets
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gold_set (
  gold_set_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL,
  vertical text NOT NULL DEFAULT 'EVT_LVO',
  description text,
  created_by uuid REFERENCES reviewer(reviewer_id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS gold_set_name_ux ON gold_set(name);

DROP TRIGGER IF EXISTS gold_set_set_updated_at ON gold_set;
CREATE TRIGGER gold_set_set_updated_at
BEFORE UPDATE ON gold_set
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE IF NOT EXISTS gold_duplicate_group (
  duplicate_group_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  gold_set_id uuid NOT NULL REFERENCES gold_set(gold_set_id) ON DELETE CASCADE,
  description text,
  created_at timestamptz NOT NULL DEFAULT NOW()
);

-- ------------------------------------------------------------
-- Gold item (STRICT integrity)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gold_item (
  gold_item_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  gold_set_id uuid NOT NULL REFERENCES gold_set(gold_set_id) ON DELETE CASCADE,
  kind gold_item_kind_enum NOT NULL,

  duplicate_group_id uuid REFERENCES gold_duplicate_group(duplicate_group_id) ON DELETE SET NULL,

  work_id uuid REFERENCES work(work_id) ON DELETE SET NULL,
  work_section_id uuid REFERENCES work_section(work_section_id) ON DELETE SET NULL,
  start_offset integer,
  end_offset integer,
  span_text text,

  candidate_id uuid REFERENCES open_problem_candidate(candidate_id) ON DELETE SET NULL,
  instance_id uuid REFERENCES open_problem_instance(instance_id) ON DELETE SET NULL,
  cluster_id uuid REFERENCES problem_cluster(cluster_id) ON DELETE SET NULL,

  query_text text,
  expected jsonb NOT NULL DEFAULT '{}'::jsonb,
  notes text,

  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW(),

  -- Offsets must be paired if present
  CONSTRAINT gold_item_offsets_pair_ck CHECK (
    (start_offset IS NULL AND end_offset IS NULL)
    OR
    (start_offset IS NOT NULL AND end_offset IS NOT NULL)
  ),

  -- Offsets ordered if present
  CONSTRAINT gold_item_offsets_order_ck CHECK (
    start_offset IS NULL OR (start_offset >= 1 AND end_offset > start_offset)
  ),

  -- Kind requirements (strict)
  CONSTRAINT gold_item_kind_requirements_ck CHECK (
    (
      kind = 'search_query'
      AND query_text IS NOT NULL AND length(trim(query_text)) > 0
      AND work_section_id IS NULL AND start_offset IS NULL AND end_offset IS NULL AND span_text IS NULL
      AND duplicate_group_id IS NULL
    )
    OR
    (
      kind IN ('gap_positive','gap_negative')
      AND work_id IS NOT NULL AND work_section_id IS NOT NULL
      AND start_offset IS NOT NULL AND end_offset IS NOT NULL
      AND span_text IS NOT NULL AND length(span_text) > 0
    )
    OR
    (
      kind = 'duplicate_member'
      AND duplicate_group_id IS NOT NULL
      AND instance_id IS NOT NULL
      AND work_id IS NOT NULL AND work_section_id IS NOT NULL
      AND start_offset IS NOT NULL AND end_offset IS NOT NULL
      AND span_text IS NOT NULL AND length(span_text) > 0
    )
  )
);

DROP TRIGGER IF EXISTS gold_item_set_updated_at ON gold_item;
CREATE TRIGGER gold_item_set_updated_at
BEFORE UPDATE ON gold_item
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION validate_gold_item_span() RETURNS trigger AS $$
DECLARE st text; et text; sl integer;
BEGIN
  -- search_query has no span
  IF NEW.work_section_id IS NULL THEN
    RETURN NEW;
  END IF;

  SELECT text_content, char_len
    INTO st, sl
  FROM medop.work_section
  WHERE work_section_id = NEW.work_section_id;

  IF st IS NULL THEN
    RAISE EXCEPTION 'Section not found';
  END IF;

  IF NEW.start_offset IS NULL OR NEW.end_offset IS NULL THEN
    RAISE EXCEPTION 'Span offsets required when work_section_id is set';
  END IF;

  IF NEW.start_offset < 1 OR NEW.end_offset > sl OR NEW.end_offset <= NEW.start_offset THEN
    RAISE EXCEPTION 'Offsets out of bounds';
  END IF;

  et := substring(st FROM NEW.start_offset FOR (NEW.end_offset - NEW.start_offset));

  -- Critical fix: NULL-safe comparison (prevents NULL span_text from bypassing validation)
  IF et IS DISTINCT FROM NEW.span_text THEN
    RAISE EXCEPTION 'Gold span mismatch';
  END IF;

  RETURN NEW;
END; $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS gold_item_validate_span ON gold_item;
CREATE TRIGGER gold_item_validate_span
BEFORE INSERT OR UPDATE ON gold_item
FOR EACH ROW EXECUTE FUNCTION validate_gold_item_span();

-- ------------------------------------------------------------
-- Gold annotations + adjudication
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS gold_annotation (
  gold_annotation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  gold_item_id uuid NOT NULL REFERENCES gold_item(gold_item_id) ON DELETE CASCADE,
  reviewer_id uuid REFERENCES reviewer(reviewer_id) ON DELETE SET NULL,
  round smallint NOT NULL DEFAULT 1,
  label jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS gold_annotation_unique
  ON gold_annotation(gold_item_id, reviewer_id, round);

CREATE TABLE IF NOT EXISTS gold_adjudication (
  gold_adjudication_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  gold_item_id uuid NOT NULL REFERENCES gold_item(gold_item_id) ON DELETE CASCADE,
  adjudicator_id uuid REFERENCES reviewer(reviewer_id) ON DELETE SET NULL,
  final_label jsonb NOT NULL DEFAULT '{}'::jsonb,
  notes text,
  created_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS gold_adjudication_one_per_item
  ON gold_adjudication(gold_item_id);

-- ------------------------------------------------------------
-- Evaluation runs
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS evaluation_run (
  evaluation_run_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  gold_set_id uuid REFERENCES gold_set(gold_set_id) ON DELETE SET NULL,
  name text NOT NULL,
  description text,
  git_commit text,
  pipeline_versions jsonb NOT NULL DEFAULT '{}'::jsonb,
  config_versions jsonb NOT NULL DEFAULT '{}'::jsonb,
  metrics jsonb NOT NULL DEFAULT '{}'::jsonb,
  artifacts_uri text,
  created_at timestamptz NOT NULL DEFAULT NOW()
);

COMMIT;
