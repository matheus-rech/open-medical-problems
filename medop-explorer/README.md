# medop-explorer — Actionable Open Problems in Medicine

> A clinician, a funder at NIH, a philanthropist, or a government health agency wakes up thinking:
> *"I want to solve a real problem in medicine. Not something abstract like 'cure cancer' — something specific, something with a real research question behind it, something that hasn't been answered yet, and something where directing effort could actually make progress."*
>
> **medop-explorer** is the system that answers that question.

---

## What this project does

Medical knowledge systems are excellent at retrieving *what is known*. They are terrible at retrieving **what is explicitly unknown** — the specific, actionable gaps that represent the frontier of medical science.

These gaps already exist, scattered across thousands of papers:

- *"The optimal blood pressure target post-EVT remains uncertain…"*
- *"Evidence is insufficient to recommend thrombectomy in patients with low ASPECTS scores…"*
- *"Further randomized trials are needed to compare general anesthesia vs conscious sedation…"*

Each of these is a **specific, pursuable research question**. Someone could design a trial, write a grant, launch a registry, or run a meta-analysis to address it. But today, these statements are buried in prose — unsearchable, unranked, uncounted.

**medop-explorer** extracts these open problems from the literature and transforms them into a structured, searchable, prioritized index — so that the people who allocate scientific effort (researchers, funders, guideline authors, health systems) can make better decisions about **where to direct their work**.

---

## The core idea

Think of it like a mathematician surveying unsolved theorems. The probability of solving any one may be low, but it isn't zero — and if many people coordinate their efforts, and if the problem is well-chosen, the expected value is high:

```
Expected Value = P(solvable) × Impact(if solved)
```

medop-explorer aims to surface the medical problems where that expected value is highest: **specific enough to act on, important enough to matter, feasible enough to attempt, and genuinely unanswered**.

### Five properties of a problem worth surfacing

| Property | Meaning | Example |
|----------|---------|---------|
| **Specific** | A concrete research question, not a moonshot | "Does tenecteplase improve outcomes vs alteplase in LVO stroke?" — not "cure stroke" |
| **Unanswered** | Not yet resolved in the published literature | Multiple papers explicitly note this as uncertain |
| **Important** | Solving it would meaningfully improve patient outcomes | Affects treatment decisions for thousands of patients annually |
| **Feasible** | Pursuable through known scientific methodology | An RCT, a meta-analysis, a registry study, or a genomics pipeline could address it |
| **Actionable** | Someone can start working on it | The research question is well-formed enough to design a study protocol |

---

## Who this is for

### Funders and grant agencies (NIH, Wellcome Trust, philanthropists)
*"Where should we direct the next round of funding to maximize impact on patient outcomes?"*

The system provides an evidence-grounded inventory of what medicine doesn't yet know, ranked by importance and feasibility — replacing anecdote-driven priority setting with data-driven allocation.

### Clinician-researchers and trainees
*"I want to do research that matters. What questions are genuinely unanswered and within reach?"*

Instead of rediscovering a gap that 40 other papers already noted, the system shows you the canonical list of open problems, how many sources mention each one, and whether anyone is already running a trial to address it.

### Guideline authors and professional societies
*"Our guideline says 'evidence is insufficient' in 23 places. Which of those 23 gaps is closest to being answerable?"*

The system tracks uncertainty statements from guidelines and systematic reviews as first-class objects, linked to the specific text that states the gap.

### Health systems and quality improvement teams
*"Practice varies because evidence is weak. Where exactly is it weak, and could we generate evidence locally?"*

The system identifies the specific unknowns that explain practice variation, enabling targeted registry studies or quality improvement projects.

### Global health and equity programs
*"Are some patient populations systematically under-researched?"*

Fairness buckets and a quota-based scheduler ensure that no population, care phase, or disease subgroup is neglected in the review queue.

---

## How it works (the pipeline)

The system operates as a three-stage pipeline that progressively refines raw literature into actionable, ranked open problems.

### Stage 1 — Ingest: Gather the literature
```
PubMed / Europe PMC  →  Structured paper records  →  Section-level text (abstract, discussion, limitations…)
```
Papers are stored with full metadata, and their text is split into typed sections. The system is idempotent — re-ingesting a paper is safe.

### Stage 2 — Extract: Find the gaps
```
Section text  →  Regex pre-filter (25+ uncertainty patterns)  →  LLM classification (PICO extraction + taxonomy tagging)
```

**Pass 1 (regex)** scans for uncertainty language across five categories: explicit uncertainty, evidence insufficiency, calls for research, conflicting evidence, and lack of consensus. This creates *candidates* with exact character offsets back to the source text.

**Pass 2 (LLM)** classifies each candidate as a genuine research gap, extracts structured PICO fields (population, intervention, comparison, outcome), and assigns *why-open* tags explaining why the evidence is uncertain (e.g., insufficient sample size, no RCT, conflicting results).

### Stage 3 — Cluster: Deduplicate and canonicalize
```
Individual gap instances  →  Cosine similarity clustering  →  Canonical problem clusters
```
The same gap mentioned across 15 papers becomes one canonical problem, with all 15 sources linked as provenance. The most representative statement is selected via vector centrality.

### Provenance guarantee

Every open problem in the system traces back to a **verbatim quote** in a source paper. Database triggers enforce that stored quotes exactly match their source text at the declared character offsets. No free-floating claims.

```
problem_cluster  →  cluster_member  →  open_problem_instance  →  open_problem_candidate  →  work_section  →  evidence_quote
```

---

## Domain taxonomy

Each problem cluster is labeled along four axes, enabling structured filtering and prioritization:

| Axis | Codes | Question it answers |
|------|-------|-------------------|
| **Care phase** | A1–A7 | *Where* in the care continuum does this problem live? (prehospital, imaging, procedure, post-acute…) |
| **Problem category** | B1–B9 | *What type* of problem is this? (treatment efficacy, diagnostic accuracy, prognostic uncertainty…) |
| **Why-open tags** | C1–C10 | *Why* is the evidence insufficient? (no RCT, conflicting results, short follow-up, population gaps…) |
| **Fairness bucket** | F1–F10 | *Who or what* is underserved? (equity, access, system-level gaps, specific populations…) |

This enables queries like:
- *"Show me all treatment efficacy gaps (B1) in the post-procedure phase (A4) where evidence is conflicting (C3)"*
- *"Which fairness bucket (F10: equity/access) has the most unreviewed problems?"*

---

## Fairness scheduling: "No one gets left behind"

A daily scheduler distributes review attention across fairness buckets using a three-phase allocation:

1. **Minimum quotas** — Every bucket with backlog gets at least `q_min` review slots (prevents total neglect)
2. **Weighted distribution** — Remaining budget distributed proportional to `backlog^alpha` (larger backlogs get more attention, but not all of it)
3. **Greedy dust** — Any remaining budget fills the largest remaining gaps (100% utilization when capacity exists)

This is not just an operational convenience — it's a structural mechanism to prevent the system from only reviewing "popular" problems while equity-relevant or low-volume problems accumulate unreviewed.

---

## Validation: Gold sets and evaluation

The system includes a complete evaluation framework for measuring extraction and clustering quality:

- **Gold sets**: Curated collections of positive gaps, negative examples, duplicate groups, and search queries
- **Annotations**: Multiple reviewers per item, with round tracking
- **Adjudication**: Conflict resolution with final labels
- **Evaluation runs**: Metrics snapshots tied to git commits and pipeline versions

This makes the system publishable and auditable — not just a tool, but a measurable instrument.

---

## Current state and roadmap

### What works today (v1)
- Full ingestion from PubMed / Europe PMC with JATS XML parsing
- Two-pass extraction (regex + Claude API) with provenance tracking
- Embedding-based clustering with configurable similarity threshold
- Fairness-aware review scheduling with SLA monitoring
- FTS search with optional vector re-ranking
- REST API with six router modules
- Gold set schema (ready for annotation, not yet populated)

### What's next: Impact and feasibility scoring

The current system answers: *"What is unknown?"*

The next layer answers: *"What is unknown **and worth pursuing**?"*

**Impact scoring** (planned):
- Disease burden (prevalence, mortality, morbidity)
- Frequency of mention across the literature (community recognition)
- Whether guidelines or systematic reviews flag it as a priority
- Link to evidence synthesis documents that call for this research

**Feasibility scoring** (planned):
- Whether active clinical trials already target this problem
- Methodological complexity (RCT vs novel biomarker discovery)
- Availability of preliminary data or pilot results
- Estimated cost/complexity tier

**Composite ranking** (planned):
```
priority_score = w_impact × impact_score + w_feasibility × feasibility_score + w_novelty × novelty_score
```

This transforms the system from a gap *database* into a gap *recommender* — the layer that a funder or researcher actually interacts with when deciding where to invest.

### Cross-domain generalization (planned)
The initial vertical is EVT/LVO stroke. The schema and pipeline are designed to generalize — new domains require only a new `bucket_router.yaml` configuration and domain-specific ingestion queries. Planned expansions: neurocritical care, surgical oncology.

---

## Quick start

### Install
```bash
cd medop-explorer
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt                   # core
pip install -r requirements-vector.txt            # optional: vector search
```

### Start Postgres
```bash
docker-compose up -d db
```

### Apply migrations
```bash
psql "$DATABASE_URL" -f migrations/001_init_core.sql
psql "$DATABASE_URL" -f migrations/002_vector_optional.sql
psql "$DATABASE_URL" -f migrations/004_alignment_expansion.sql
psql "$DATABASE_URL" -f migrations/005_scheduler_views.sql
```

### Run the pipeline
```bash
# Stage 1: Ingest papers
python -m app.scripts.ingest_pubmed --query "EVT stroke" --max 200

# Stage 2: Extract gaps
python -m app.scripts.extract_gaps --unprocessed --limit 50

# Stage 3: Cluster
python -m app.scripts.cluster_instances --threshold 0.70
```

### Start API
```bash
uvicorn app.main:app --reload
# Docs: http://localhost:8000/docs
```

### Search
```bash
# FTS search
curl "http://localhost:8000/v1/problems/search?q=blood%20pressure&limit=10"

# Filtered search
curl "http://localhost:8000/v1/problems/search?q=perfusion&bucket=F2&min_confidence=0.6"

# Run fairness scheduler
curl -X POST "http://localhost:8000/api/scheduler/runs" \
  -H "Content-Type: application/json" \
  -d '{"run_type":"daily"}'
```

---

## Conceptual foundations

This project sits at the intersection of:

**Evidence-Based Medicine and knowledge synthesis** — Systematic reviews and guidelines encode uncertainty statements. Mapping them creates a structured "evidence gap registry" — a concept discussed in the literature but never operationalized at scale with NLP.

**Meta-research and research waste** — A significant fraction of funded research is redundant or misaligned with the most important unanswered questions ([Chalmers & Glasziou, 2009](https://doi.org/10.1016/S0140-6736(09)60329-9)). A searchable gap index reduces duplication and improves alignment.

**Research priority setting** — Organizations like the James Lind Alliance run manual priority-setting workshops. medop-explorer automates and scales this process: instead of 30 people in a room voting, the entire literature is mined.

**PICO and structured clinical questions** — Extracted problems store Population, Intervention, Comparison, and Outcome fields to keep gaps actionable and protocol-ready.

**Fairness-aware resource allocation** — The scheduler implements coverage constraints borrowed from fair division literature, ensuring under-represented problems receive review attention proportional to their need, not their popularity.

---

## Architecture

```
medop-explorer/
├── app/
│   ├── main.py                    # FastAPI app, search endpoint
│   ├── search.py                  # FTS + vector SQL builder
│   ├── db.py                      # asyncpg pool management
│   ├── config.py                  # YAML config loading
│   ├── embeddings.py              # Embedding interface
│   ├── api/                       # REST routers
│   │   ├── ingest.py              # Paper ingestion endpoints
│   │   ├── extract.py             # Gap extraction endpoints
│   │   ├── cluster.py             # Clustering endpoints
│   │   ├── scheduler.py           # Fairness scheduler
│   │   ├── router.py              # Bucket routing + audit
│   │   └── validation.py          # Gold sets + evaluation
│   ├── services/                  # Core business logic
│   │   ├── ingest.py              # PubMed ingestion orchestrator
│   │   ├── gap_extractor.py       # Two-pass extraction (regex + LLM)
│   │   ├── uncertainty_patterns.py # 25+ compiled regex patterns
│   │   ├── clusterer.py           # Greedy threshold clustering
│   │   ├── canonical_text.py      # Vector centrality selection
│   │   ├── bucket_router.py       # Keyword/MeSH fairness routing
│   │   ├── ncbi_client.py         # PubMed API client
│   │   ├── europe_pmc_client.py   # Europe PMC full-text client
│   │   ├── jats_parser.py         # JATS/NLM XML parser
│   │   ├── ncbi_rate_limiter.py   # Token-bucket rate limiter
│   │   └── vector_ready.py        # Runtime pgvector checks
│   ├── scripts/                   # CLI entry points
│   └── validation/                # Gold set models
├── configs/                       # YAML configs (scheduler, router)
├── migrations/                    # PostgreSQL DDL (001–005)
├── docker-compose.yml
└── requirements.txt
```

**Database**: PostgreSQL with optional pgvector. Schema `medop`, 15+ tables, DB-level provenance triggers.

**Graceful degradation**: No NCBI key → slower ingestion. No Anthropic key → regex-only extraction. No pgvector → text-heuristic clustering. Each missing dependency reduces quality but never breaks the pipeline.

---

## Safety and non-goals

- This system **does not provide medical advice** and does not recommend treatments.
- It indexes *uncertainties in evidence*, not clinical recommendations.
- Any downstream product must include disclaimers and avoid patient-specific outputs.
- The system is a **research infrastructure tool**, not a clinical decision support system.

---

## License

[TBD]
