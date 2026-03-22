# medop-explorer — Project Status & PhD Roadmap

## Current State (as of 2026-03-22)

### What's built and working

The system runs a complete 4-stage pipeline from raw PubMed literature to ranked, scored open medical problems:

```
PubMed → Ingest → Extract (regex + Claude) → Cluster → Score → Leaderboard
                                                          ↑
                                               WHO GHO (DALYs)
                                               ClinicalTrials.gov
                                               OpenAlex (bibliometrics)
                                               Semantic Scholar
                                               NIH Reporter (funding)
                                                          ↑
                                               CHNRI Proxy Panel (5 LLM personas)
                                               LLM Condition Mapper (GBD/ICD/MeSH)
```

**Pipeline validated with real data:**
- 20 EVT/stroke papers ingested from PubMed
- 22 candidate uncertainty sentences identified by regex patterns
- 11 confirmed research gaps classified by Claude API (with PICO extraction)
- 11 problem clusters created with fairness bucket routing
- All clusters scored against 5 external APIs with Monte Carlo credible intervals
- CHNRI proxy panel produced differentiated Research Priority Scores across 5 expert personas
- LLM condition mapper correctly identified GBD causes, ICD-10 codes, and MeSH terms

**Codebase:** ~7,500 lines across 30+ Python/SQL files, 7 database migrations, 33 tables/views, REST API with 7 router modules.

### Architecture summary

| Layer | Files | What it does |
|-------|-------|-------------|
| **Ingestion** | `ingest.py`, `ncbi_client.py`, `europe_pmc_client.py`, `jats_parser.py` | Search PubMed, fetch metadata + full-text JATS XML, parse into sections |
| **Extraction** | `gap_extractor.py`, `uncertainty_patterns.py` | Pass 1: 25+ regex patterns detect uncertainty language. Pass 2: Claude API classifies, extracts PICO, assigns C1-C10 tags |
| **Clustering** | `clusterer.py`, `canonical_text.py`, `bucket_router.py` | Cosine similarity clustering, vector centrality for canonical text, fairness bucket routing with audit |
| **Scoring** | `priority_engine.py`, 4 dimension scorers, 5 API clients | CHNRI-aligned composite: Priority = 0.30×Impact + 0.25×Feasibility + 0.25×Uncertainty + 0.20×Neglect |
| **LLM Agents** | `chnri_panel.py`, `llm_condition_mapper.py` | Proxy expert panels (5 personas × 15 questions), automated GBD/ICD/MeSH mapping |
| **API** | 7 FastAPI routers | Ingest, extract, cluster, score, schedule, route, validate — all exposed as REST endpoints |

### Key design properties

1. **Provenance guarantee**: Every open problem traces to a verbatim quote in a source paper. DB triggers enforce offset integrity.
2. **Graceful degradation**: Each missing dependency (API key, pgvector, external API) reduces quality but never breaks the pipeline.
3. **Fairness-aware scheduling**: Min-quota → weighted → greedy-dust allocation ensures under-represented problems get review attention.
4. **Bayesian uncertainty**: Monte Carlo sensitivity analysis produces credible intervals and ranking stability metrics.
5. **Methodological grounding**: The scoring framework implements CHNRI (WHO's priority-setting methodology), not an invented metric.

---

## What's NOT ready yet

### For a PhD thesis

| # | Gap | Why it matters | Estimated effort |
|---|-----|---------------|-----------------|
| 1 | **No gold standard validation** | Cannot report precision/recall/F1. No paper without these numbers. | 2-3 weeks annotation |
| 2 | **No CHNRI panel validation** | LLM proxy panel scores are unvalidated against real human expert panels. | 1-2 weeks |
| 3 | **No baseline comparisons** | Reviewers will ask: "why not just keyword search?" Need regex-only vs Claude-only vs regex+Claude vs keyword baseline. | 1 week |
| 4 | **Pipeline at demo scale only** | 20 papers is a demo. A publication needs 500-1000+ papers showing the system at scale. | 1 week (compute time) |
| 5 | **No cross-domain validation** | Only EVT/stroke vertical. Does the pipeline generalize to cardiology, oncology? | 2-4 weeks |
| 6 | **No unit/integration tests** | Not a PhD blocker, but a credibility issue for the codebase. | Ongoing |
| 7 | **No papers written** | The system is the instrument, not the contribution. The evaluation IS the contribution. | 4-8 weeks per paper |

### For production deployment

| Gap | Notes |
|-----|-------|
| No authentication on API | Anyone can trigger scoring runs |
| No frontend/UI | Stakeholders can't browse the leaderboard |
| No CI/CD | |
| No monitoring/alerting | |
| Docker volume not persisting across Docker Desktop restarts | Use named volumes or external Postgres |
| Semantic Scholar rate-limited without API key | Apply for a free key |

---

## PhD Roadmap

### Phase 1: Scale & Validate (weeks 1-6)

**Goal:** Produce the numbers needed for Paper 1.

1. **Scale to 500+ papers** (week 1)
   - Ingest 500 EVT/stroke papers from PubMed
   - Run full pipeline: extract → cluster → score
   - Report: total clusters, fairness distribution, scoring statistics

2. **Build gold standard** (weeks 2-4)
   - Sample 200-300 sentences from `open_problem_candidate` table
   - Two independent reviewers label each: genuine gap / not a gap / ambiguous
   - Use the existing gold set schema (`gold_set`, `gold_item`, `gold_annotation`, `gold_adjudication` tables)
   - Compute Cohen's kappa for inter-annotator agreement (target: κ ≥ 0.65)
   - Compute precision/recall/F1 for the pipeline against gold labels

3. **Baseline comparisons** (week 4-5)
   - Keyword-only baseline (search for "uncertain", "further research needed", etc.)
   - Regex-only (Pass 1 without Pass 2)
   - Claude-only (skip regex, send all sentences to Claude)
   - Regex + Claude (current pipeline)
   - Compare P/R/F1 across all four approaches

4. **Validate CHNRI proxy panel** (weeks 5-6)
   - Find 2-3 published CHNRI exercises in stroke/neurology/neuroscience
   - Run the proxy panel on the same problems
   - Report Spearman rank correlation (target: ρ ≥ 0.55)
   - Report per-criterion correlation and inter-persona agreement

### Phase 2: Write Paper 1 (weeks 7-12)

**Title:** "Automated extraction and prioritization of open medical problems: a CHNRI-aligned NLP pipeline validated on EVT/stroke literature"

**Target journal:** JAMIA (Journal of the American Medical Informatics Association) or Journal of Clinical Epidemiology

**Structure:**
- Introduction: research waste problem, manual priority-setting limitations
- Methods: pipeline architecture, CHNRI framework, scoring formula
- Results: extraction accuracy (P/R/F1), baseline comparisons, CHNRI validation, sample leaderboard
- Discussion: implications for research funding, limitations, generalizability

### Phase 3: Cross-domain + LLM Paper (weeks 13-20)

**Paper 2:** "Can LLM panels approximate expert research priority setting? A validation study across clinical domains"

- Expand to 2-3 additional clinical verticals (e.g., cardiac surgery, oncology, orthopedics)
- Test whether LLM CHNRI panel scores correlate with human expert rankings across domains
- This is the paper that demonstrates scalability and generalizability

### Phase 4: Domain Application Paper (weeks 20-28)

**Paper 3:** "Open problems in endovascular thrombectomy for large vessel occlusion: a computational evidence gap analysis"

- Run at maximum scale (all EVT literature from PubMed, 2015-2026)
- Produce a comprehensive catalog of open problems with priority rankings
- Have 3-5 stroke neurologists review and validate the top 20 problems
- Publish in a clinical journal (Stroke, International Journal of Stroke)

---

## Academic Positioning

### Best-fit PhD programs

| Tier | Program | Why |
|------|---------|-----|
| **1** | **University of Edinburgh, Usher Institute** | Igor Rudan (CHNRI inventor) is here. Your system automates his methodology. |
| **1** | **Stanford, Biomedical Data Science / METRICS** | John Ioannidis's research waste agenda. Your system operationalizes it. |
| **1** | **McMaster, Health Research Methods** | Gordon Guyatt (GRADE inventor). Evidence synthesis + informatics. |
| **1** | **Oxford, Centre for EBM** | Carl Heneghan. Evidence gaps in clinical practice. |
| **2** | **Harvard, Biomedical Informatics** | NLP + clinical informatics. Strong publication record. |
| **2** | **LSHTM** | Global health equity, CHNRI collaborations. |
| **2** | **Columbia, Biomedical Informatics** | Clinical trial matching, NLP. |

### The thesis framing

> "Can we automatically identify, classify, and prioritize actionable open problems in medicine to guide research investment?"

Three contributions:
1. **Methodological**: CHNRI criteria can be computationally approximated from public data sources
2. **Empirical**: First automated evidence gap map for EVT/stroke, validated by domain experts
3. **Theoretical**: Expert-intensive priority-setting methods can be democratized via LLM proxy panels, giving low-resource health systems access to a process that currently requires 50 experts in a room

---

## Technical Debt & Improvements

| Item | Priority | Notes |
|------|----------|-------|
| Add `load_dotenv()` to `score_clusters.py` CLI | High | Currently relies on shell env vars |
| Fix Semantic Scholar rate limiting | Medium | Apply for free API key |
| Add retry logic to external API clients | Medium | Currently single-attempt with graceful failure |
| Integrate CHNRI RPS into composite priority score | Medium | Currently separate — should be a 5th dimension or modifier |
| Add pagination to leaderboard API | Low | Currently limited to 100 results |
| Write unit tests for dimension scorers | Medium | Pure functions, easy to test |
| Add Dockerfile for the API service | Low | docker-compose api service config exists but untested |
| Persist Docker volumes across restarts | High | Data lost when Docker Desktop restarts |
