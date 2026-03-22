BEGIN;

-- Core extensions (no pgvector here)
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;

CREATE SCHEMA IF NOT EXISTS medop;
SET search_path = medop, public;

-- ------------------------------------------------------------
-- Enums (schema-specific existence checks)
-- ------------------------------------------------------------
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_type t
    JOIN pg_namespace n ON n.oid = t.typnamespace
    WHERE t.typname = 'work_source_enum' AND n.nspname = 'medop'
  ) THEN
    CREATE TYPE work_source_enum AS ENUM ('pubmed', 'europepmc', 'pmc_oa');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='section_type_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE section_type_enum AS ENUM (
      'abstract', 'introduction', 'methods', 'results', 'discussion', 'limitations', 'conclusion', 'other'
    );
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='care_phase_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE care_phase_enum AS ENUM ('A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='problem_category_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE problem_category_enum AS ENUM ('B1','B2','B3','B4','B5','B6','B7','B8','B9');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='fairness_bucket_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE fairness_bucket_enum AS ENUM ('F1','F2','F3','F4','F5','F6','F7','F8','F9','F10');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='why_open_tag_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE why_open_tag_enum AS ENUM ('C1','C2','C3','C4','C5','C6','C7','C8','C9','C10');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='review_state_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE review_state_enum AS ENUM ('draft_auto', 'needs_review', 'reviewed_published', 'suppressed');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='quote_role_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE quote_role_enum AS ENUM ('supports_problem', 'supports_gap', 'supports_outcome_uncertainty', 'context');
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
    WHERE t.typname='curation_action_enum' AND n.nspname='medop'
  ) THEN
    CREATE TYPE curation_action_enum AS ENUM (
      'approve', 'approve_with_edit', 'reject', 'suppress', 'unsuppress', 'merge', 'split', 'reassign_bucket', 'reassign_taxonomy'
    );
  END IF;
END $$;

-- ------------------------------------------------------------
-- Updated-at trigger
-- ------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END; $$ LANGUAGE plpgsql;

-- ------------------------------------------------------------
-- Reviewer
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reviewer (
  reviewer_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  display_name text NOT NULL,
  email citext UNIQUE,
  active boolean NOT NULL DEFAULT true,
  expertise_mesh_ids text[] NOT NULL DEFAULT '{}',
  expertise_notes text,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS reviewer_set_updated_at ON reviewer;
CREATE TRIGGER reviewer_set_updated_at
BEFORE UPDATE ON reviewer
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ------------------------------------------------------------
-- Work
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS work (
  work_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  pmid integer,
  pmcid text,
  doi text,
  source work_source_enum NOT NULL,
  title text NOT NULL,
  journal text,
  year integer,
  published_date date,
  authors jsonb NOT NULL DEFAULT '[]',
  abstract_text text,
  license_type text,
  is_retracted boolean NOT NULL DEFAULT false,
  has_correction boolean NOT NULL DEFAULT false,
  flags jsonb NOT NULL DEFAULT '{}'::jsonb,
  url text,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS work_pmid_ux  ON work(pmid)  WHERE pmid  IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS work_pmcid_ux ON work(pmcid) WHERE pmcid IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS work_doi_ux   ON work(doi)   WHERE doi   IS NOT NULL;

DROP TRIGGER IF EXISTS work_set_updated_at ON work;
CREATE TRIGGER work_set_updated_at
BEFORE UPDATE ON work
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ------------------------------------------------------------
-- Immutable unaccent wrapper (needed for GENERATED columns)
-- ------------------------------------------------------------
CREATE OR REPLACE FUNCTION immutable_unaccent(text) RETURNS text AS $$
  SELECT public.unaccent('public.unaccent', $1)
$$ LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT;

-- ------------------------------------------------------------
-- Work section
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS work_section (
  work_section_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  work_id uuid NOT NULL REFERENCES work(work_id) ON DELETE CASCADE,
  section_type section_type_enum NOT NULL,
  heading text,
  text_content text NOT NULL,
  char_len integer NOT NULL GENERATED ALWAYS AS (char_length(text_content)) STORED,
  text_tsv tsvector GENERATED ALWAYS AS (
    to_tsvector('english', immutable_unaccent(coalesce(text_content, '')))
  ) STORED,
  created_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS work_section_work_idx     ON work_section(work_id);
CREATE INDEX IF NOT EXISTS work_section_type_idx     ON work_section(section_type);
CREATE INDEX IF NOT EXISTS work_section_text_tsv_gin ON work_section USING GIN (text_tsv);

-- ------------------------------------------------------------
-- Open problem candidate (sentence-level)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS open_problem_candidate (
  candidate_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  work_id uuid NOT NULL REFERENCES work(work_id) ON DELETE CASCADE,
  work_section_id uuid NOT NULL REFERENCES work_section(work_section_id) ON DELETE CASCADE,
  sentence_text text NOT NULL,
  sentence_start_offset integer NOT NULL,
  sentence_end_offset integer NOT NULL,
  trigger_pattern text,
  candidate_score real NOT NULL,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  CONSTRAINT candidate_offsets_ck CHECK (
    sentence_start_offset >= 1 AND sentence_end_offset > sentence_start_offset
  )
);

CREATE INDEX IF NOT EXISTS candidate_work_idx  ON open_problem_candidate(work_id);
CREATE INDEX IF NOT EXISTS candidate_score_idx ON open_problem_candidate(candidate_score DESC);

-- ------------------------------------------------------------
-- Open problem instance (extracted statement)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS open_problem_instance (
  instance_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  work_id uuid NOT NULL REFERENCES work(work_id) ON DELETE CASCADE,
  work_section_id uuid NOT NULL REFERENCES work_section(work_section_id) ON DELETE CASCADE,
  candidate_id uuid REFERENCES open_problem_candidate(candidate_id) ON DELETE SET NULL,
  extracted_statement text NOT NULL,
  pico jsonb NOT NULL DEFAULT '{}'::jsonb,
  why_open_tags why_open_tag_enum[] NOT NULL DEFAULT '{}',
  mesh_ids text[] NOT NULL DEFAULT '{}',
  extraction_confidence real NOT NULL,
  pipeline_version text NOT NULL DEFAULT 'v1',
  created_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS instance_work_idx ON open_problem_instance(work_id);

-- ------------------------------------------------------------
-- Problem cluster (canonical)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS problem_cluster (
  cluster_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  canonical_problem_text text NOT NULL,
  canonical_problem_short text,

  care_phase care_phase_enum NOT NULL,
  problem_category problem_category_enum NOT NULL,
  fairness_bucket fairness_bucket_enum NOT NULL,

  why_open_tags why_open_tag_enum[] NOT NULL DEFAULT '{}',
  pico jsonb NOT NULL DEFAULT '{}'::jsonb,
  mesh_ids text[] NOT NULL DEFAULT '{}',
  mesh_labels text[] NOT NULL DEFAULT '{}',
  population_modifiers jsonb NOT NULL DEFAULT '{}'::jsonb,

  extraction_confidence real NOT NULL DEFAULT 0.0,
  evidence_maturity text NOT NULL DEFAULT 'unknown',
  evidence_certainty_label text NOT NULL DEFAULT 'Ungraded',

  review_state review_state_enum NOT NULL DEFAULT 'draft_auto',
  reviewer_id uuid REFERENCES reviewer(reviewer_id) ON DELETE SET NULL,
  reviewed_at timestamptz,

  suppressed_reason text,

  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW(),
  last_seen_at timestamptz NOT NULL DEFAULT NOW(),

  canonical_tsv tsvector GENERATED ALWAYS AS (
    to_tsvector('english', immutable_unaccent(coalesce(canonical_problem_text, '')))
  ) STORED,

  CONSTRAINT cluster_review_state_ck CHECK (
    (review_state <> 'reviewed_published')
    OR (reviewer_id IS NOT NULL AND reviewed_at IS NOT NULL)
  ),

  CONSTRAINT cluster_suppressed_ck CHECK (
    (review_state <> 'suppressed')
    OR (suppressed_reason IS NOT NULL AND length(trim(suppressed_reason)) > 0)
  )
);

CREATE INDEX IF NOT EXISTS cluster_canonical_tsv_gin ON problem_cluster USING GIN (canonical_tsv);
CREATE INDEX IF NOT EXISTS cluster_last_seen_idx     ON problem_cluster(last_seen_at DESC);
CREATE INDEX IF NOT EXISTS cluster_state_idx         ON problem_cluster(review_state);
CREATE INDEX IF NOT EXISTS cluster_bucket_idx        ON problem_cluster(fairness_bucket);

DROP TRIGGER IF EXISTS cluster_set_updated_at ON problem_cluster;
CREATE TRIGGER cluster_set_updated_at
BEFORE UPDATE ON problem_cluster
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ------------------------------------------------------------
-- Cluster members
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cluster_member (
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  instance_id uuid NOT NULL REFERENCES open_problem_instance(instance_id) ON DELETE CASCADE,
  match_confidence real NOT NULL DEFAULT 0.0,
  attached_by_pipeline boolean NOT NULL DEFAULT true,
  attached_at timestamptz NOT NULL DEFAULT NOW(),
  PRIMARY KEY (cluster_id, instance_id)
);

-- ------------------------------------------------------------
-- Evidence quote (provenance)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS evidence_quote (
  quote_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  work_id uuid NOT NULL REFERENCES work(work_id) ON DELETE CASCADE,
  work_section_id uuid NOT NULL REFERENCES work_section(work_section_id) ON DELETE CASCADE,
  quote_text text NOT NULL,
  start_offset integer NOT NULL,
  end_offset integer NOT NULL,
  quote_role quote_role_enum NOT NULL DEFAULT 'supports_problem',
  verifier_score real NOT NULL DEFAULT 0.0,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  CONSTRAINT quote_offsets_ck CHECK (start_offset >= 1 AND end_offset > start_offset)
);

CREATE OR REPLACE FUNCTION validate_evidence_quote() RETURNS trigger AS $$
DECLARE st text; sl integer; et text;
BEGIN
  SELECT text_content, char_len
    INTO st, sl
  FROM work_section
  WHERE work_section_id = NEW.work_section_id;

  IF st IS NULL THEN
    RAISE EXCEPTION 'work_section_id % not found', NEW.work_section_id;
  END IF;

  IF NEW.start_offset < 1 OR NEW.end_offset > sl OR NEW.end_offset <= NEW.start_offset THEN
    RAISE EXCEPTION 'Invalid quote offsets';
  END IF;

  et := substring(st FROM NEW.start_offset FOR (NEW.end_offset - NEW.start_offset));

  IF et IS DISTINCT FROM NEW.quote_text THEN
    RAISE EXCEPTION 'Quote text mismatch';
  END IF;

  RETURN NEW;
END; $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS evidence_quote_validate ON evidence_quote;
CREATE TRIGGER evidence_quote_validate
BEFORE INSERT OR UPDATE ON evidence_quote
FOR EACH ROW EXECUTE FUNCTION validate_evidence_quote();

-- ------------------------------------------------------------
-- Trial links
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS trial_link (
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  nct_id text NOT NULL,
  trial_status text,
  brief_title text,
  conditions text[] NOT NULL DEFAULT '{}',
  interventions text[] NOT NULL DEFAULT '{}',
  study_type text,
  phase text,
  source_last_updated date,
  last_checked timestamptz NOT NULL DEFAULT NOW(),
  PRIMARY KEY (cluster_id, nct_id)
);

CREATE INDEX IF NOT EXISTS trial_link_status_idx ON trial_link(trial_status);

-- ------------------------------------------------------------
-- Curation log
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS curation_log (
  curation_log_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  actor_reviewer_id uuid REFERENCES reviewer(reviewer_id) ON DELETE SET NULL,
  action curation_action_enum NOT NULL,
  reason text,
  diff jsonb NOT NULL DEFAULT '{}'::jsonb,
  pipeline_version text,
  created_at timestamptz NOT NULL DEFAULT NOW()
);

COMMIT;
