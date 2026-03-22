BEGIN;
SET search_path = medop, public;

-- ============================================================
-- SCORING ENGINE: Stage 4 of the medop-explorer pipeline
--
-- Computes priority scores for problem clusters using a
-- CHNRI-aligned four-dimension composite:
--   Priority = w_I*Impact + w_F*Feasibility + w_U*Uncertainty + w_N*Neglect
--
-- Each dimension is fed by external data sources (WHO GHO,
-- ClinicalTrials.gov, OpenAlex, Semantic Scholar, NIH Reporter)
-- with graceful degradation when sources are unavailable.
-- ============================================================

-- ------------------------------------------------------------
-- Condition mapping (MeSH → GBD / ICD / ClinicalTrials.gov)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS condition_mapping (
  condition_mapping_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  mesh_id text NOT NULL,
  mesh_label text,
  gbd_cause_id text,
  gbd_cause_name text,
  icd10_codes text[] NOT NULL DEFAULT '{}',
  ct_gov_condition text,
  daly_global real,
  prevalence_global real,
  mapping_confidence real NOT NULL DEFAULT 0.5,
  source text NOT NULL DEFAULT 'manual',
  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS condition_mapping_mesh_ux
  ON condition_mapping(mesh_id);

DROP TRIGGER IF EXISTS condition_mapping_set_updated_at ON condition_mapping;
CREATE TRIGGER condition_mapping_set_updated_at
BEFORE UPDATE ON condition_mapping
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ------------------------------------------------------------
-- Scoring config (stakeholder-adjustable weight profiles)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scoring_config (
  scoring_config_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL,
  description text,
  weights jsonb NOT NULL DEFAULT '{}'::jsonb,
  dimension_weights jsonb NOT NULL DEFAULT '{}'::jsonb,
  min_thresholds jsonb NOT NULL DEFAULT '{}'::jsonb,
  monte_carlo jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_by uuid REFERENCES reviewer(reviewer_id) ON DELETE SET NULL,
  active boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS scoring_config_name_ux
  ON scoring_config(name);

-- Only one config can be active at a time
CREATE UNIQUE INDEX IF NOT EXISTS scoring_config_active_ux
  ON scoring_config(active)
  WHERE active = true;

DROP TRIGGER IF EXISTS scoring_config_set_updated_at ON scoring_config;
CREATE TRIGGER scoring_config_set_updated_at
BEFORE UPDATE ON scoring_config
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ------------------------------------------------------------
-- Scoring run (one execution of the scoring engine)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS scoring_run (
  scoring_run_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  scoring_config_id uuid NOT NULL REFERENCES scoring_config(scoring_config_id) ON DELETE CASCADE,
  run_type text NOT NULL DEFAULT 'incremental',
  pipeline_version text NOT NULL DEFAULT 'v1',
  clusters_scored integer NOT NULL DEFAULT 0,
  clusters_failed integer NOT NULL DEFAULT 0,
  data_sources_status jsonb NOT NULL DEFAULT '{}'::jsonb,
  started_at timestamptz NOT NULL DEFAULT NOW(),
  finished_at timestamptz,
  status text NOT NULL DEFAULT 'running',
  notes text,
  created_at timestamptz NOT NULL DEFAULT NOW(),
  updated_at timestamptz NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS scoring_run_set_updated_at ON scoring_run;
CREATE TRIGGER scoring_run_set_updated_at
BEFORE UPDATE ON scoring_run
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ------------------------------------------------------------
-- Cluster score (composite score per cluster per run)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS cluster_score (
  cluster_score_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  scoring_run_id uuid NOT NULL REFERENCES scoring_run(scoring_run_id) ON DELETE CASCADE,
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  scoring_config_id uuid NOT NULL REFERENCES scoring_config(scoring_config_id) ON DELETE CASCADE,

  -- Four dimension scores (each 0.0 - 1.0)
  impact_score real NOT NULL DEFAULT 0.0,
  feasibility_score real NOT NULL DEFAULT 0.0,
  uncertainty_score real NOT NULL DEFAULT 0.0,
  neglect_score real NOT NULL DEFAULT 0.0,

  -- Composite
  priority_score real NOT NULL DEFAULT 0.0,
  priority_percentile real,

  -- Bayesian uncertainty about the score itself (Monte Carlo)
  score_ci_lower real,
  score_ci_upper real,
  score_stability real,

  -- Metadata
  dimension_details jsonb NOT NULL DEFAULT '{}'::jsonb,
  data_completeness real NOT NULL DEFAULT 0.0,
  created_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS cluster_score_run_cluster_ux
  ON cluster_score(scoring_run_id, cluster_id);

CREATE INDEX IF NOT EXISTS cluster_score_priority_idx
  ON cluster_score(priority_score DESC);

CREATE INDEX IF NOT EXISTS cluster_score_cluster_idx
  ON cluster_score(cluster_id);

-- ------------------------------------------------------------
-- Score data cache (raw API responses, refreshable)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS score_data_cache (
  score_data_cache_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  data_source text NOT NULL,
  query_params jsonb NOT NULL DEFAULT '{}'::jsonb,
  response_data jsonb NOT NULL DEFAULT '{}'::jsonb,
  fetched_at timestamptz NOT NULL DEFAULT NOW(),
  expires_at timestamptz,
  status text NOT NULL DEFAULT 'ok'
);

CREATE UNIQUE INDEX IF NOT EXISTS score_data_cache_cluster_source_ux
  ON score_data_cache(cluster_id, data_source);

CREATE INDEX IF NOT EXISTS score_data_cache_expires_idx
  ON score_data_cache(expires_at)
  WHERE expires_at IS NOT NULL;

-- ------------------------------------------------------------
-- View: latest priority scores per cluster (active config)
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW medop.v_cluster_priority AS
WITH latest_run AS (
  SELECT sr.scoring_run_id
  FROM medop.scoring_run sr
  JOIN medop.scoring_config sc ON sr.scoring_config_id = sc.scoring_config_id
  WHERE sc.active = true
    AND sr.status IN ('success', 'partial')
  ORDER BY sr.finished_at DESC NULLS LAST
  LIMIT 1
)
SELECT
  pc.cluster_id,
  pc.canonical_problem_text,
  pc.canonical_problem_short,
  pc.care_phase::text AS care_phase,
  pc.problem_category::text AS problem_category,
  pc.fairness_bucket::text AS fairness_bucket,
  pc.why_open_tags::text[] AS why_open_tags,
  pc.review_state::text AS review_state,
  pc.extraction_confidence,
  pc.last_seen_at,

  cs.priority_score,
  cs.priority_percentile,
  cs.impact_score,
  cs.feasibility_score,
  cs.uncertainty_score,
  cs.neglect_score,
  cs.score_ci_lower,
  cs.score_ci_upper,
  cs.score_stability,
  cs.data_completeness,
  cs.dimension_details,
  cs.created_at AS scored_at

FROM medop.problem_cluster pc
LEFT JOIN latest_run lr ON true
LEFT JOIN medop.cluster_score cs
  ON cs.cluster_id = pc.cluster_id
  AND cs.scoring_run_id = lr.scoring_run_id;

-- ------------------------------------------------------------
-- Seed condition mappings for EVT/LVO stroke vertical
-- ------------------------------------------------------------
INSERT INTO condition_mapping (mesh_id, mesh_label, gbd_cause_id, gbd_cause_name, icd10_codes, ct_gov_condition, daly_global, mapping_confidence, source)
VALUES
  ('D020521', 'Stroke', '494', 'Stroke', ARRAY['I60','I61','I62','I63','I64','I65','I66','I67'], 'Stroke', NULL, 0.95, 'manual'),
  ('D002544', 'Cerebral Infarction', '494', 'Ischemic stroke', ARRAY['I63'], 'Ischemic Stroke', NULL, 0.90, 'manual'),
  ('D016893', 'Carotid Artery Thrombosis', '494', 'Ischemic stroke', ARRAY['I63.0','I63.1'], 'Large Vessel Occlusion', NULL, 0.85, 'manual'),
  ('D000072222', 'Endovascular Procedures', NULL, NULL, ARRAY[]::text[], 'Endovascular Thrombectomy', NULL, 0.80, 'manual'),
  ('D017131', 'Thrombectomy', NULL, NULL, ARRAY[]::text[], 'Mechanical Thrombectomy', NULL, 0.85, 'manual'),
  ('D015912', 'Thrombolytic Therapy', NULL, NULL, ARRAY[]::text[], 'Thrombolysis', NULL, 0.80, 'manual'),
  ('D020246', 'Venous Thromboembolism', '495', 'Ischemic stroke', ARRAY['I63.6'], 'Cerebral Venous Thrombosis', NULL, 0.70, 'manual'),
  ('D002545', 'Cerebral Hemorrhage', '496', 'Intracerebral hemorrhage', ARRAY['I61'], 'Intracerebral Hemorrhage', NULL, 0.90, 'manual'),
  ('D013345', 'Subarachnoid Hemorrhage', '497', 'Subarachnoid hemorrhage', ARRAY['I60'], 'Subarachnoid Hemorrhage', NULL, 0.90, 'manual'),
  ('D001927', 'Brain Diseases', '494', 'Stroke', ARRAY['I60','I61','I63','I64','G93'], 'Cerebrovascular Disorder', NULL, 0.60, 'manual')
ON CONFLICT (mesh_id) DO NOTHING;

-- Seed a default scoring config (CHNRI-aligned)
INSERT INTO scoring_config (name, description, weights, dimension_weights, min_thresholds, monte_carlo, active)
VALUES (
  'chnri_default',
  'Default CHNRI-aligned scoring profile: Impact 30%, Feasibility 25%, Uncertainty 25%, Neglect 20%',
  '{"impact": 0.30, "feasibility": 0.25, "uncertainty": 0.25, "neglect": 0.20}'::jsonb,
  '{
    "impact": {"daly_burden": 0.35, "prevalence": 0.20, "burden_trend": 0.15, "citation_velocity": 0.15, "policy_attention": 0.15},
    "feasibility": {"active_trials": 0.30, "trial_phase_distribution": 0.20, "trial_completion_rate": 0.15, "methodological_precedent": 0.20, "research_infrastructure": 0.15},
    "uncertainty": {"extraction_confidence_inverse": 0.20, "why_open_tag_severity": 0.20, "evidence_volume_inverse": 0.20, "conflicting_signals": 0.20, "recency_of_evidence": 0.20},
    "neglect": {"trial_coverage_ratio": 0.30, "funding_coverage_ratio": 0.25, "publication_recency_inverse": 0.25, "researcher_density_inverse": 0.20}
  }'::jsonb,
  '{"feasibility": 0.10}'::jsonb,
  '{"n_simulations": 1000, "weight_noise_std": 0.05, "ci_percentiles": [5, 95]}'::jsonb,
  true
)
ON CONFLICT (name) DO NOTHING;

COMMIT;
