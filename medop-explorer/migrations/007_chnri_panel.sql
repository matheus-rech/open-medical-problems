BEGIN;
SET search_path = medop, public;

-- ============================================================
-- CHNRI PROXY EXPERT PANEL
--
-- Stores results from LLM-simulated expert panels that answer
-- 15 binary CHNRI questions per cluster across 5 personas.
-- Each panel run produces one Research Priority Score (RPS)
-- per cluster, feeding into the composite priority engine.
-- ============================================================

-- ------------------------------------------------------------
-- Individual persona responses
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chnri_panel_response (
  panel_response_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  scoring_run_id uuid REFERENCES scoring_run(scoring_run_id) ON DELETE SET NULL,
  persona text NOT NULL,

  -- Raw answers: {"Q1": 1, "Q2": 0, "Q3": 0.5, ...}
  -- 1 = yes, 0 = no, 0.5 = uncertain
  responses jsonb NOT NULL DEFAULT '{}'::jsonb,

  -- Per-criterion intermediate scores (0.0-1.0)
  -- {"answerability": 0.67, "effectiveness": 0.33, ...}
  criterion_scores jsonb NOT NULL DEFAULT '{}'::jsonb,

  -- This persona's Research Priority Score
  rps real,

  -- LLM metadata
  model_used text NOT NULL DEFAULT 'claude-sonnet-4-5-20250929',
  prompt_version text NOT NULL DEFAULT 'v1',
  reasoning text,

  created_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS chnri_panel_response_cluster_idx
  ON chnri_panel_response(cluster_id);

CREATE INDEX IF NOT EXISTS chnri_panel_response_run_idx
  ON chnri_panel_response(scoring_run_id);

-- Prevent duplicate persona responses per cluster per run
CREATE UNIQUE INDEX IF NOT EXISTS chnri_panel_response_unique_idx
  ON chnri_panel_response(cluster_id, scoring_run_id, persona);

-- ------------------------------------------------------------
-- Aggregated panel score per cluster (all personas combined)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS chnri_panel_score (
  panel_score_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  cluster_id uuid NOT NULL REFERENCES problem_cluster(cluster_id) ON DELETE CASCADE,
  scoring_run_id uuid REFERENCES scoring_run(scoring_run_id) ON DELETE SET NULL,

  -- Aggregated criterion scores (mean across personas)
  answerability real NOT NULL DEFAULT 0.0,
  effectiveness real NOT NULL DEFAULT 0.0,
  deliverability real NOT NULL DEFAULT 0.0,
  burden_reduction real NOT NULL DEFAULT 0.0,
  equity real NOT NULL DEFAULT 0.0,

  -- Composite Research Priority Score (weighted mean of criteria)
  rps real NOT NULL DEFAULT 0.0,

  -- Agreement metrics
  expert_agreement real,                     -- Fleiss' kappa or simple agreement %
  personas_completed integer NOT NULL DEFAULT 0,
  personas_total integer NOT NULL DEFAULT 5,

  -- Metadata
  criterion_weights jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS chnri_panel_score_cluster_run_ux
  ON chnri_panel_score(cluster_id, scoring_run_id);

CREATE INDEX IF NOT EXISTS chnri_panel_score_rps_idx
  ON chnri_panel_score(rps DESC);

COMMIT;
