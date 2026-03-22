# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**medop-explorer** is a research investment decision system that surfaces **actionable open problems in medicine** — specific, unanswered research questions that are important enough to matter and feasible enough to pursue. It answers: *"What specific medical problem could a funder, clinician-researcher, or health agency direct effort toward today, with real chances of progress?"*

The system operates as a FastAPI + PostgreSQL backend with a four-stage data pipeline (ingest → extract → cluster → score), provenance-grounded storage, fairness-aware scheduling, LLM agent layer (CHNRI proxy panels + condition mapper), and FTS/vector search. The pipeline extracts uncertainty statements from medical literature, deduplicates them into canonical problem clusters, and ranks them by expected value using the CHNRI framework (WHO's research priority-setting methodology). The initial vertical is EVT/LVO stroke, but the schema generalizes to any clinical domain.

All application code lives under `medop-explorer/`.

## Development Commands

```bash
# Setup (from medop-explorer/)
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt                   # core + pipeline deps
pip install -r requirements-vector.txt            # adds sentence-transformers + torch

# Start Postgres (pgvector-capable)
docker-compose up -d db

# Apply migrations (order matters, no migration 003)
# Note: use docker exec if local psql connects to a different Postgres
psql "$DATABASE_URL" -f migrations/001_init_core.sql
psql "$DATABASE_URL" -f migrations/002_vector_optional.sql
psql "$DATABASE_URL" -f migrations/004_alignment_expansion.sql
psql "$DATABASE_URL" -f migrations/005_scheduler_views.sql
psql "$DATABASE_URL" -f migrations/006_scoring_engine.sql
psql "$DATABASE_URL" -f migrations/007_chnri_panel.sql

# Run API
uvicorn app.main:app --reload

# Run with Docker (both db + api)
docker-compose up
```

### Data Pipeline CLI

```bash
# Stage 1: Ingest papers from PubMed
python -m app.scripts.ingest_pubmed --query "EVT stroke" --max 200
python -m app.scripts.ingest_pubmed --pmids 35486828,36100234

# Stage 2: Extract research gaps (regex pre-filter + Claude API classification)
python -m app.scripts.extract_gaps --work-id <uuid>
python -m app.scripts.extract_gaps --unprocessed --limit 50
python -m app.scripts.extract_gaps --unprocessed --regex-only   # skip Claude API

# Stage 3: Cluster instances into problem_clusters
python -m app.scripts.cluster_instances --threshold 0.70
python -m app.scripts.cluster_instances --recluster-all

# Stage 4: Score clusters (CHNRI-aligned priority ranking)
python -m app.scripts.score_clusters                      # incremental, active config
python -m app.scripts.score_clusters --full               # rescore all clusters
python -m app.scripts.score_clusters --config equity      # use named weight profile
python -m app.scripts.score_clusters --dry-run            # show what would be scored

# Backfill embeddings (requires vector deps + EMBEDDING_PROVIDER set)
python -m app.scripts.backfill_embeddings
```

### Gold Standard & Validation

```bash
# Build gold set: sample 300 candidates, create annotation items
python -m app.scripts.build_gold_standard --sample 300

# Export CSV for human reviewers
python -m app.scripts.build_gold_standard --export gold_annotations.csv

# Run LLM annotation (Claude as preliminary Reviewer A)
python -m app.scripts.build_gold_standard --llm-annotate

# Compute precision/recall/F1 and inter-annotator agreement
python -m app.scripts.build_gold_standard --metrics
```

No test suite exists yet. No linter is configured.

## Architecture

### Database (PostgreSQL, schema `medop`)

All tables live under `CREATE SCHEMA medop`. The connection pool sets `search_path TO medop, public` on init (`app/db.py`). Every SQL query uses explicit `medop.` schema prefixes.

**Core provenance chain**: `work` → `work_section` → `open_problem_candidate` → `open_problem_instance` → `cluster_member` → `problem_cluster` → `evidence_quote`

DB triggers enforce quote integrity — `evidence_quote` and `gold_item` inserts validate that `quote_text`/`span_text` exactly matches `substring(text_content FROM start_offset FOR length)`. This is a hard invariant; you cannot insert a quote that doesn't match its source section.

**Enum types** are schema-qualified (`medop.fairness_bucket_enum`, `medop.review_state_enum`, etc.) and used extensively in casts. When writing SQL, always cast enum values: `$1::medop.fairness_bucket_enum`.

**Offset convention**: The database uses 1-based offsets (PostgreSQL `substring(FROM pos FOR len)` is 1-based). Python strings are 0-based. Translation: `db_offset = python_index + 1`. The `open_problem_candidate` CHECK constraint requires `sentence_start_offset >= 1`.

### Four-Stage Data Pipeline

The pipeline populates the empty schema with real data. Each stage is a service module under `app/services/`, exposed via both CLI scripts (`app/scripts/`) and API endpoints (`app/api/`).

**Stage 1 — Ingestion** (`app/services/ingest.py`):
- Search PubMed via NCBI E-utilities (`ncbi_client.py`) → fetch metadata → fetch full-text JATS XML from Europe PMC (`europe_pmc_client.py`) → parse sections (`jats_parser.py`) → store in `work` + `work_section`
- Rate-limited by token bucket (`ncbi_rate_limiter.py`): 10 req/s with `NCBI_API_KEY`, 3 without
- Idempotent: `ON CONFLICT (pmid) DO NOTHING` — safe to re-run

**Stage 2 — Extraction** (`app/services/gap_extractor.py`):
- **Pass 1 (regex)**: `uncertainty_patterns.py` scans sections for ~25 compiled patterns across 5 categories (explicit uncertainty, evidence insufficiency, research needed, conflicting evidence, lack of consensus) → creates `open_problem_candidate` rows with exact character offsets
- **Pass 2 (Claude API)**: Batches candidates (up to 20 per call) to `claude-sonnet-4-5-20250929` for classification, PICO extraction, and C1-C10 taxonomy tagging → creates `open_problem_instance` rows
- Offset validation happens in Python before DB insert to catch mismatches early

**Stage 3 — Clustering** (`app/services/clusterer.py`):
- Greedy threshold-based assignment: compare each unassigned instance against existing cluster centroids via cosine similarity
- If similarity >= threshold (default 0.70) → assign to cluster; otherwise → create new cluster
- Canonical text selected via vector centrality (`canonical_text.py`): pick member closest to centroid
- Each new/modified cluster routed through `BucketRouter` for fairness bucket assignment with audit trail

**Stage 4 — Scoring** (`app/services/scoring/priority_engine.py`):
- CHNRI-aligned composite: `Priority = 0.30×Impact + 0.25×Feasibility + 0.25×Uncertainty + 0.20×Neglect`
- Data enrichment from 5 external APIs: WHO GHO (DALYs), ClinicalTrials.gov (trial landscape), OpenAlex (bibliometrics), Semantic Scholar (citation velocity), NIH Reporter (funding)
- Condition mapping: MeSH → GBD cause → API query strings (`condition_mapper.py`)
- Monte Carlo sensitivity analysis: perturb weights → credible intervals + rank stability
- Stakeholder-adjustable weights via `scoring_config` table
- CLI: `python -m app.scripts.score_clusters [--full] [--config NAME] [--dry-run]`

**LLM Agent Layer** (integrated into Stage 4):
- **CHNRI proxy panel** (`app/services/scoring/chnri_panel.py`): 5 LLM personas (stroke neurologist, epidemiologist, health economist, patient advocate, implementation scientist) answer 15 CHNRI binary questions per cluster → Research Priority Score (RPS)
- **LLM condition mapper** (`app/services/scoring/llm_condition_mapper.py`): Auto-maps cluster text to GBD causes, ICD-10 codes, MeSH terms, and ClinicalTrials.gov conditions for cross-domain generalization
- Prompt config: `configs/chnri_prompts.yaml`

**Graceful degradation**: No NCBI key → slower rate limit. No `ANTHROPIC_API_KEY` → regex-only extraction (skip Pass 2), no CHNRI panel, no LLM condition mapping. No pgvector → clustering uses text-length heuristic for canonical text. No external scoring APIs → uncertainty dimension still works from pipeline data, other dimensions score 0 with low `data_completeness`. Each missing dependency reduces quality but doesn't break the pipeline.

### Two-tier dependency model

- **Core** (`requirements.txt`): fastapi, asyncpg, pydantic, pyyaml, httpx, lxml, anthropic
- **Vector-enabled** (`requirements-vector.txt`): adds sentence-transformers, torch, numpy
- `002_vector_optional.sql` gracefully skips if pgvector isn't installed
- Runtime checks in `app/services/vector_ready.py` gate vector features via `ENABLE_VECTOR_RERANK` env var

### API structure (`app/`)

`main.py` mounts seven routers and hosts `/health` + `/v1/problems/search`:

| Router | Prefix | Purpose |
|--------|--------|---------|
| `api/scheduler.py` | `/api/scheduler` | Fairness scheduler: min-quota → weighted → greedy-dust allocation |
| `api/router.py` | `/api/router` | Bucket routing: keyword/MeSH scoring, audit explanations |
| `api/validation.py` | `/api/validation` | Gold set and evaluation run listing |
| `api/ingest.py` | `/api/ingest` | `POST /search`, `POST /pmids` — PubMed ingestion |
| `api/extract.py` | `/api/extract` | `POST /work/{id}`, `POST /batch` — gap extraction |
| `api/cluster.py` | `/api/cluster` | `POST /run` — clustering |
| `api/scoring.py` | `/api/scoring` | Priority scoring: runs, leaderboard, configs |

### Service modules (`app/services/`)

| Module | Purpose |
|--------|---------|
| `ncbi_rate_limiter.py` | Token-bucket async rate limiter for NCBI |
| `ncbi_client.py` | Async httpx client for esearch + efetch with PubMed XML parsing |
| `jats_parser.py` | JATS/NLM XML → typed sections with heading + plain text |
| `europe_pmc_client.py` | Full-text JATS XML retrieval from Europe PMC |
| `ingest.py` | Orchestrator: search → deduplicate → fetch → parse → store |
| `uncertainty_patterns.py` | 25+ compiled regex patterns for gap detection |
| `gap_extractor.py` | Two-pass extraction: regex pre-filter → Claude API classification |
| `clusterer.py` | Threshold-based greedy clustering with incremental assignment |
| `canonical_text.py` | Select representative text via vector centrality |
| `bucket_router.py` | Config-driven keyword/MeSH scoring with override rules |
| `vector_ready.py` | Runtime checks for pgvector availability |
| `scoring/priority_engine.py` | Stage 4 orchestrator: enrich → score dimensions → composite → MC sensitivity |
| `scoring/condition_mapper.py` | MeSH → GBD/ICD/ClinicalTrials.gov condition mapping |
| `scoring/impact_scorer.py` | Impact dimension: DALY burden, prevalence, citation velocity, FWCI |
| `scoring/feasibility_scorer.py` | Feasibility dimension: active trials, phase distribution, completion rate |
| `scoring/uncertainty_scorer.py` | Uncertainty dimension: extraction confidence inverse, why-open severity, evidence volume |
| `scoring/neglect_scorer.py` | Neglect dimension: trial/funding coverage ratios, publication recency |
| `scoring/data_sources/` | External API clients: WHO GHO, ClinicalTrials.gov, OpenAlex, Semantic Scholar, NIH Reporter |
| `scoring/chnri_panel.py` | LLM proxy expert panel: 5 personas × 15 CHNRI questions → Research Priority Score |
| `scoring/llm_condition_mapper.py` | Auto-maps cluster text to GBD/ICD/MeSH/ClinicalTrials.gov conditions via Claude |

### Key domain taxonomy

| Code range | Meaning |
|-----------|---------|
| A1–A7 | Care phase (where in care continuum) |
| B1–B9 | Problem category (what type of uncertainty) |
| C1–C10 | Why-open tags (why evidence is uncertain) |
| F1–F10 | Fairness buckets (equity/system coverage) |

### Gold standard schema

Migration 004 provides `gold_set`, `gold_item`, `gold_annotation`, `gold_adjudication` tables. Migration 007 adds `chnri_panel_response` and `chnri_panel_score`. The `gold_item.kind` enum includes `gap_positive` and `gap_negative`. The `gold_item_validate_span` trigger enforces that `span_text` matches source text at declared offsets when `start_offset` is set. Annotations use `label jsonb` (e.g. `{"is_gap": 1, "confidence": 0.9, "reason": "..."}`).

### Search SQL generation

`app/search.py:build_search_sql()` returns `(count_sql, count_args, data_sql, data_args)` — count args are snapshotted before vector/limit params are appended. The default filter is `review_state = 'reviewed_published'`. Vector mode blends FTS rank with cosine similarity using a configurable alpha weight. For pipeline-produced data, use `review_state=draft_auto` to query unreviewed clusters.

## Environment Variables

Copy `.env.example` to `.env`. Key variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `DATABASE_URL` | — | PostgreSQL connection string (required) |
| `NCBI_API_KEY` | — | NCBI E-utilities key (optional, faster rate limit) |
| `ANTHROPIC_API_KEY` | — | Claude API for gap classification (optional, regex-only without) |
| `ENABLE_VECTOR_RERANK` | `false` | Toggle vector search features |
| `EMBEDDING_DIM` | `768` | Must match DB embedding column dimension |
| `EMBEDDING_PROVIDER` | `none` | `none` or `sentence_transformers` |
| `EMBEDDING_MODEL` | `sentence-transformers/all-mpnet-base-v2` | HF model name |
| `DB_POOL_MIN` / `DB_POOL_MAX` | `5` / `20` | asyncpg pool sizing |
| `ENABLE_SCORING` | `true` | Toggle scoring engine |
| `SCORING_MC_SIMULATIONS` | `1000` | Monte Carlo simulations for sensitivity analysis |
| `OPENALEX_API_KEY` | — | OpenAlex API key (optional, higher rate limit) |
| `OPENALEX_EMAIL` | — | Email for OpenAlex polite pool |
| `SEMANTIC_SCHOLAR_API_KEY` | — | Semantic Scholar API key (optional, higher rate limit) |

## Git Workflow

- Main branch: `main`
- Remote: `github.com/matheus-rech/open-medical-problems`
- Branch naming: `feature/`, `bugfix/`
- Conventional commits: `feat:`, `fix:`, `docs:`, `refactor:`
- Docker Compose maps Postgres to port **5433** (5432 is used by local Postgres)

## Pipeline Run Statistics (as of 2026-03-22)

| Stage | Metric | Count |
|-------|--------|-------|
| Ingest | Papers | 536 |
| Ingest | Sections | 4,938 |
| Extract | Regex candidates | 772 |
| Extract | Claude-confirmed instances | 318 |
| Cluster | Problem clusters | 318 |
| Score | Above feasibility threshold | 259 |
| Score | Disqualified (infeasible) | 59 |
| Score | Avg priority score | 0.572 |
| Score | Avg data completeness | 59% |
| Score | Avg rank stability | 99.8% |
| Gold | Items sampled | 255 |
| Gold | LLM-annotated | 255/255 |
| Gold | Preliminary precision | 0.769 |
| Gold | Preliminary F1 | 0.869 |

## Known Issues / Technical Debt

- `score_clusters.py` relies on shell env vars (no `load_dotenv()`)
- Semantic Scholar rate-limited without API key (apply for free key)
- asyncpg returns jsonb as `str` — use `_parse_jsonb()` helper in priority_engine.py
- `immutable_unaccent()` wrapper needed for GENERATED columns (in migration 001)
- `clusterer.py` requires `json.dumps()` for jsonb columns passed to asyncpg
- Docker volume data may be lost on Docker Desktop restarts (use named volumes for persistence)
- Gold standard negatives: sentence boundary detection + 1-based offset matching causes ~15% skip rate in `build_gold_standard.py`
