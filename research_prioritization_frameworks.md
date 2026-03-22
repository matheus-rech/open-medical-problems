# Frameworks, Scores, and Methodologies for Prioritizing Open Medical Research Questions

## A Comprehensive Technical Reference for Automated Research Prioritization

---

## Executive Summary

This report surveys ten domains of methodology relevant to building an automated system that ranks open medical problems by expected value (impact x feasibility). For each domain, it details the specific scoring criteria used, programmatic data access, automation potential, and key references. The final section proposes a concrete composite scoring architecture that synthesizes these frameworks into a computable priority score.

---

## 1. James Lind Alliance Priority Setting Partnerships (JLA PSPs)

### Methodology Overview

The James Lind Alliance, hosted by the UK National Institute for Health and Care Research (NIHR), convenes patients, carers, and clinicians to identify and rank unanswered research questions. The process is deliberately consensus-based rather than metric-driven, following an eight-step protocol.

### The Eight-Step Process

1. **Form a Steering Group** -- multistakeholder governance (patients, clinicians, researchers)
2. **Gather uncertainties** -- open survey collecting treatment uncertainties from all stakeholders
3. **Categorize responses** -- collate raw submissions into 40-70 summary questions
4. **Verify uncertainty** -- check each summary question against existing systematic reviews to confirm it is genuinely unanswered
5. **Interim prioritization survey** -- stakeholders rank the longlist to produce a shortlist of 20-30 questions
6. **Final priority-setting workshop** -- nominal group technique (individual ranking, small-group discussion, re-ranking) to produce a Top 10
7. **Publish and disseminate** -- share both the shortlist and Top 10 with funders and research commissioners
8. **Monitor and evaluate** -- track whether the Top 10 influences funded research

### Scoring Criteria

The JLA does **not** use quantitative scores in the traditional sense. Instead, it uses:

- **Nominal Group Technique (NGT)**: Pre-workshop individual ranking followed by iterative rounds of small-group discussion and re-ranking
- **Rank aggregation**: Individual rank orders are combined across participants using positional scoring (e.g., a question ranked #1 by a participant scores higher than one ranked #5)
- **Uncertainty verification**: Binary check -- is this question already adequately answered by existing evidence? (yes/no)
- **Stakeholder representativeness**: Balanced input from patients, carers, and clinicians is structurally required

### Programmatic Access

- No public API exists for JLA outputs
- Published Top 10 lists are available on the JLA website (jla.nihr.ac.uk) and in peer-reviewed publications
- The NIHR database of funded research can be cross-referenced to assess uptake
- Over 150 PSPs have been completed across disease areas, producing structured lists of uncertainties

### Automation Potential

The JLA methodology is inherently qualitative and stakeholder-driven, making full automation infeasible. However, several components can be computationally assisted:

- **Uncertainty verification** can be automated by checking questions against Cochrane systematic review databases and evidence gap maps
- **De-duplication and categorization** of submitted questions can use NLP clustering (semantic similarity via sentence embeddings)
- **Published Top 10 outputs** can be ingested as a "community importance" signal in a composite score

### Key References

- Cowan K, Oliver S (2013). "The James Lind Alliance Guidebook." Version 5. NIHR.
- Crowe S, Fenton M, Hall M, Cowan K, Chalmers I (2015). "Patients', clinicians' and the research community's priorities for treatment research." BMJ 349:g6817.
- Bhaumik S, Rana S, et al. (2022). "A proposed methodology for uncertainty extraction and verification in priority setting partnerships with the James Lind Alliance." BMC Medical Research Methodology 22:301.

---

## 2. WHO/CHNRI Research Priority-Setting Method

### Methodology Overview

The Child Health and Nutrition Research Initiative (CHNRI) method, developed by Igor Rudan and colleagues, is the most widely used quantitative framework for research priority setting in global health. Over 50 applications have been documented. It produces a numerical Research Priority Score (RPS) ranging from 0 to 100%.

### The Five Standard Criteria

Each research option is scored against five criteria, each assessed via three yes/no questions (15 total questions per research option):

| Criterion | What It Measures | Example Question |
|-----------|-----------------|------------------|
| **Answerability** | Can this research question be ethically answered with a well-framed study design and defined endpoints? | "Is this research question well-framed and endpoints clearly defined?" |
| **Effectiveness** | Will the research produce an efficacious/effective intervention? | "Would the intervention be efficacious and effective?" |
| **Deliverability** | Can results be implemented affordably and sustainably in context? | "Would the intervention be affordable, sustainable, and acceptable?" |
| **Maximum Burden Reduction** | Potential to remove 5%+ of disease burden in the target population | "Could the research remove at least 5% of disease burden?" |
| **Equity** | Does it benefit underprivileged populations and reduce health inequity? | "Would it primarily benefit underprivileged populations?" |

### Exact Scoring Formula

**Step 1 -- Binary Expert Scoring:**
- "I agree" = 1 point
- "I disagree" = 0 points
- "Undecided / insufficiently informed" = 0.5 points
- Blank (no answer) = excluded from calculation

**Step 2 -- Intermediate Score (IS) per criterion:**

```
IS_c = (Sum of all informed responses for criterion c) / (Number of informed responses for criterion c)
```

This yields a value between 0 and 1 (expressed as 0-100%).

**Step 3 -- Research Priority Score (RPS):**

```
RPS = [W1 x IS1 + W2 x IS2 + ... + Wn x ISn] / (W1 + W2 + ... + Wn)
```

Where W_i are stakeholder-assigned weights.

**Worked Example (from Rudan et al. 2008):**
- Weights: Answerability=$15, Effectiveness=$15, Deliverability=$15, Burden Reduction=$30, Equity=$25
- Intermediate Scores: 60%, 80%, 70%, 60%, 80%
- RPS = [(15x0.6) + (15x0.8) + (15x0.7) + (30x0.6) + (25x0.8)] / 100 = **69.5%**

**Step 4 -- Threshold Filtering:**
Stakeholders set minimum acceptable scores per criterion. Any research option failing a threshold is disqualified (e.g., minimum 50% on Answerability, 60% on Equity).

**Step 5 -- Expert Agreement:**
Agreement is measured using kappa statistics. Undecided (0.5) responses are recoded as missing for kappa calculation, restricting analysis to binary yes/no. High kappa indicates consensus; low kappa flags controversial priorities.

### Programmatic Access

- No dedicated API exists, but published CHNRI exercises include full scoring tables in supplementary materials
- The method is straightforward to implement computationally -- the formulas are simple weighted averages
- The main bottleneck is expert panel input, which could potentially be approximated using LLM-based scoring or bibliometric proxies

### Automation Potential

**High**. The CHNRI framework maps directly to a computable algorithm:
- **Answerability** can be approximated by: study design feasibility (trial registry data), existence of validated endpoints, methodological precedent
- **Effectiveness** can be proxied by: effect sizes in existing studies, systematic review conclusions
- **Deliverability** can be estimated from: cost-effectiveness data, health system capacity indicators, WHO essential medicines coverage
- **Burden Reduction** maps directly to DALY/prevalence data from GBD
- **Equity** can be derived from: disease burden distribution across income groups, WHO health equity datasets

### Key References

- Rudan I, El Arifeen S, Black RE, Campbell H (2007). "Childhood pneumonia and diarrhoea: setting our priorities right." Lancet Infectious Diseases 7(1):56-61.
- Rudan I, Gibson JL, Ameratunga S, et al. (2008). "Setting priorities in global child health research investments: guidelines for implementation of the CHNRI method." Croatian Medical Journal 49(6):720-733.
- Yoshida S (2016). "Setting health research priorities using the CHNRI method: IV. Key conceptual advances." Journal of Global Health 6(1):010501.
- Rudan I, Yoshida S, Chan KY, et al. (2017). "Setting health research priorities using the CHNRI method: VII. A review of the first 50 applications of the CHNRI method." Journal of Global Health 7(1):011004.

---

## 3. GRADE and GRADE-CERQual Evidence Certainty Frameworks

### GRADE Framework

The Grading of Recommendations Assessment, Development, and Evaluation (GRADE) system is the dominant global standard for rating certainty of evidence in clinical guidelines. Adopted by over 100 organizations including WHO, Cochrane, and NICE.

### Scoring Criteria (Five Downgrade Factors + Three Upgrade Factors)

**Starting point:** RCTs start at "high certainty"; observational studies start at "low certainty."

**Factors that decrease certainty (downgrade):**

| Factor | Definition | Rating |
|--------|-----------|--------|
| **Risk of bias** | Limitations in study design/execution (allocation concealment, blinding, attrition, selective reporting) | Serious (-1) or Very serious (-2) |
| **Inconsistency** | Unexplained heterogeneity in results across studies | Serious (-1) or Very serious (-2) |
| **Indirectness** | Evidence not directly applicable to the question (different population, intervention, comparator, or outcome) | Serious (-1) or Very serious (-2) |
| **Imprecision** | Wide confidence intervals; insufficient sample size | Serious (-1) or Very serious (-2) |
| **Publication bias** | Systematic non-publication of unfavorable results | Likely (-1) or Very likely (-2) |

**Factors that increase certainty (upgrade, for observational studies):**

| Factor | Definition | Rating |
|--------|-----------|--------|
| **Large effect** | RR >2 or <0.5 based on consistent evidence | +1 or +2 |
| **Dose-response** | Gradient between exposure and outcome | +1 |
| **Residual confounding** | All plausible confounders would reduce the effect | +1 |

**Final certainty levels:** High, Moderate, Low, Very Low (mapped to ordinal scale 4, 3, 2, 1).

### GRADE-CERQual (for Qualitative Evidence)

CERQual assesses confidence in qualitative evidence synthesis findings using four components:

1. **Methodological limitations** -- quality of underlying qualitative studies
2. **Coherence** -- consistency of the finding across studies
3. **Adequacy of data** -- richness and quantity of supporting data
4. **Relevance** -- applicability to the review question context

Each component is rated as "no or very minor concerns," "minor concerns," "moderate concerns," or "serious concerns." The overall CERQual assessment yields: High, Moderate, Low, or Very Low confidence.

### Automation Tools and Potential

**Existing automation:**

- **RobotReviewer** (Marshall et al.): ML system for automated risk-of-bias assessment using logistic regression on bag-of-words features. Achieves AUC >0.72 for article-level risk classification across sequence generation, allocation concealment, and blinding. Can classify >33% of articles with certainty equivalent to a human reviewer.
- **GRADEpro GDT**: Web application that semi-automates GRADE assessment. Integrates with RevMan Web for statistical data transfer. Automatically generates Evidence Profiles and Summary of Findings tables. However, no public API is available.
- **EPPI-Reviewer**: Incorporates ML-assisted screening and coding for evidence synthesis, with prioritization screening capabilities.

**Automation feasibility by GRADE domain:**

| Domain | Automation Feasibility | Approach |
|--------|----------------------|----------|
| Risk of bias | **High** | RobotReviewer, NLP on trial reports (AUC >0.72) |
| Inconsistency | **High** | Computable from I-squared and prediction intervals in meta-analyses |
| Indirectness | **Medium** | NLP extraction of PICO elements, semantic similarity to target question |
| Imprecision | **High** | Computable from confidence intervals and optimal information size |
| Publication bias | **Medium** | Funnel plot asymmetry tests (Egger's test), trial registry comparison |

### GRADE as Input to Prioritization

GRADE certainty maps directly to "how uncertain is the evidence?" -- a core input to research prioritization:
- **Very Low certainty** = high uncertainty = high potential value of new research
- **High certainty** = low uncertainty = diminishing returns from further research (unless the question itself has changed)

This can be encoded as: `uncertainty_signal = 5 - GRADE_level` (where High=4, Moderate=3, Low=2, Very Low=1), yielding a 1-4 scale where higher values indicate greater need for research.

### Key References

- Guyatt GH, Oxman AD, Vist GE, et al. (2008). "GRADE: an emerging consensus on rating quality of evidence and strength of recommendations." BMJ 336(7650):924-926.
- Balshem H, Helfand M, Schunemann HJ, et al. (2011). "GRADE guidelines: 3. Rating the quality of evidence." Journal of Clinical Epidemiology 64(4):401-406.
- Lewin S, Booth A, Glenton C, et al. (2018). "Applying GRADE-CERQual to qualitative evidence synthesis findings: introduction to the series." Implementation Science 13(Suppl 1):2.
- Marshall IJ, Kuiper J, Wallace BC (2016). "RobotReviewer: evaluation of a system for automatically assessing bias in clinical trials." Journal of the American Medical Informatics Association 23(1):193-201.

---

## 4. Disease Burden Metrics (DALYs, QALYs, Prevalence, Incidence)

### Core Metrics

**DALY (Disability-Adjusted Life Year):**
```
DALY = YLL + YLD
```
- **YLL** = Years of Life Lost (premature mortality) = N x L, where N = number of deaths, L = standard life expectancy at age of death
- **YLD** = Years Lived with Disability = I x DW x L, where I = incidence, DW = disability weight (0-1 scale), L = average duration of disability

**QALY (Quality-Adjusted Life Year):**
```
QALY = Years of life x Quality weight (0-1)
```
QALYs measure health gain from interventions; DALYs measure population disease burden. For research prioritization, DALYs are the standard metric because they quantify the "size of the problem" independent of any specific intervention.

### Databases and Programmatic Access

| Database | Coverage | Access Method | Rate Limits |
|----------|---------|---------------|-------------|
| **IHME Global Burden of Disease (GBD)** | 369 diseases, 204 countries, 1990-2023 | Web tool (vizhub.healthdata.org/gbd-results), bulk CSV download, max 100K rows per request. No REST API. Commercial use requires license. | 100K rows per request |
| **WHO Global Health Observatory (GHO)** | DALY/YLL/YLD estimates 2000-2021, 194 member states | **OData REST API**: `https://ghoapi.azureedge.net/api/{IndicatorCode}?$filter=Dim1 eq 'VALUE'`. No authentication required. | No published limit. API being deprecated late 2025, replacement TBD |
| **WHO Global Health Estimates** | Cause-specific DALYs by age/sex, 2000-2021 | Downloadable Excel/CSV at who.int/data/gho | N/A |
| **Our World in Data** | GBD data, cleaned and visualized | GitHub CSV files, open access | N/A |
| **GHDx (Global Health Data Exchange)** | IHME's data catalog | Web download portal | N/A |

### WHO GHO OData API -- Concrete Usage

```
# List all indicators
GET https://ghoapi.azureedge.net/api/Indicator

# Get DALY data for a specific indicator
GET https://ghoapi.azureedge.net/api/{IndicatorCode}

# Filter by country and year
GET https://ghoapi.azureedge.net/api/DALY_RATE?$filter=SpatialDim eq 'USA' and TimeDim eq 2019

# Search indicators containing "DALY"
GET https://ghoapi.azureedge.net/api/Indicator?$filter=contains(IndicatorName,'DALY')
```

Python client: `ghoclient` package (github.com/fccoelho/ghoclient)
R client: `rgho` package (CRAN)

### Use in Research Prioritization

Disease burden metrics serve as the **impact** dimension of expected value:

```
Impact_score = f(DALY_burden, prevalence, trend_direction, unmet_need)
```

Where:
- `DALY_burden`: Total DALYs for the condition (from GBD/GHO)
- `prevalence`: Number of affected individuals
- `trend_direction`: Is burden increasing or decreasing? (signals urgency)
- `unmet_need`: Proportion of burden not addressed by existing interventions

### Key References

- Murray CJL, Lopez AD (1996). "The Global Burden of Disease." Harvard University Press.
- GBD 2021 Diseases and Injuries Collaborators (2024). "Global incidence, prevalence, and years lived with disability for 354 diseases and injuries." Lancet 403(10440):2162-2209.
- Drummond MF, Sculpher MJ, Claxton K, et al. (2015). "Methods for the Economic Evaluation of Health Care Programmes." 4th ed. Oxford University Press.

---

## 5. NIH and Major Funder Priority Criteria

### NIH Peer Review Framework (Effective January 2025)

NIH reorganized its five regulatory criteria (Significance, Investigators, Innovation, Approach, Environment) into three scored factors under the **Simplified Peer Review Framework**:

| Factor | Components | Score | Definition |
|--------|-----------|-------|------------|
| **Factor 1: Importance of the Research** | Significance + Innovation | 1-9 scale (1=exceptional, 9=poor) | Does the research address an important gap? Would it create a valuable conceptual or technical advance? Does it apply novel concepts, methods, or technologies? |
| **Factor 2: Rigor and Feasibility** | Approach | 1-9 scale | Is the experimental design rigorous? Are sample sizes justified? Can the studies be completed within the proposed timeline? |
| **Factor 3: Expertise and Resources** | Investigators + Environment | Binary (Sufficient / Insufficient) | Do investigators have appropriate background and training? Are institutional resources adequate? |

**Overall Impact Score:** Each reviewer assigns a single holistic score (1-9) reflecting "the likelihood that the project will exert a sustained, powerful influence on its field." An application does not need to be strong in all factors to receive an outstanding impact score.

**Mapping to automated scoring:**

| NIH Factor | Automated Proxy |
|------------|----------------|
| Significance (gap importance) | GRADE uncertainty level + DALY burden + publication gap analysis |
| Innovation (novelty) | Semantic novelty of proposed approach vs. existing literature (embedding distance) |
| Rigor/Feasibility | Existing trial infrastructure (ClinicalTrials.gov), validated endpoints, reproducibility signals |
| Impact (overall) | Composite of above |

### Wellcome Trust Assessment Criteria

Wellcome uses weighted scoring across three dimensions:

| Dimension | Weight | What It Assesses |
|-----------|--------|-----------------|
| **Project Quality** | 50% | "Bold" (significant shift in understanding) + "Creative" (novel approach, new concepts/methods/technologies) |
| **Skills and Experience** | 25% | Investigator track record and qualifications |
| **Research Environment Plan** | 25% | Inclusive research environment, mentoring, training |

Scoring is performed privately by advisory committee members to avoid bias; scores are collated by Wellcome staff to produce a final ranking. External expert review is added at shortlisting stage.

### Gates Foundation Priority Framework

The Bill & Melinda Gates Foundation uses a structured priority-setting process:

1. **Grand Challenges framework**: Identifies "roadblocks" (obstacles to progress) and formulates challenges around overcoming them
2. **Criteria**: Scientific/technological innovation potential + global impact potential + feasibility
3. **Priority areas**: Infectious disease, pregnancy/birth outcomes, child growth, disease surveillance, vaccines/drugs/diagnostics
4. **Process**: Open call for ideas (>1,000 submissions for original Grand Challenges), categorization by topic and criteria fit, scientific board review
5. **Cost-effectiveness emphasis**: Increasingly aligned with formal cost-effectiveness analysis (cost per DALY averted) following advocacy from organizations like the Center for Global Development

### Programmatic Access

- **NIH Reporter API**: `https://api.reporter.nih.gov/` -- REST API providing funded project data, abstracts, spending, outcomes. Can analyze what research areas receive funding.
- **NIH iCite**: `https://icite.od.nih.gov/api` -- API providing Relative Citation Ratio (RCR), a field-normalized citation metric for NIH-funded papers.
- **Wellcome/Gates**: No public APIs for grant review data. Published strategy documents available online.

### Key References

- NIH (2024). "Simplified Review Framework for NIH Research Project Grant Applications." NOT-OD-24-010.
- Varmus H, Klausner R, Zerhouni E, Acharya T, Daar AS, Singer PA (2003). "Grand Challenges in Global Health." Science 302(5644):398-399.
- Hutchins BI, Yuan X, Anderson JM, Santangelo GM (2016). "Relative Citation Ratio (RCR): a new metric that uses citation rates to measure influence at the article level." PLoS Biology 14(9):e1002541.

---

## 6. Evidence Gap Maps (EGMs)

### Structure and Methodology

Evidence Gap Maps are systematic evidence synthesis products that display available evidence in a structured intervention-outcome matrix. Primary producers include 3ie (International Initiative for Impact Evaluation), Campbell Collaboration, and Cochrane.

### Matrix Structure

- **Rows**: Intervention categories (typically 4-6 main categories, each with 4-6 subcategories)
- **Columns**: Outcome domains (8-12 domains with subdomains)
- **Cells**: Contain bubbles representing studies
- **Bubble properties**: Size indicates study count; color indicates study type and confidence level
- **Target dimensions**: Ideally 20-25 x 20-25 rows and columns
- **Filters**: Study design (RCT, quasi-experimental, observational), geographic location, population subgroup, publication status, critical appraisal rating

### Gap Identification and Scoring

EGMs identify gaps through:

1. **Empty cells**: Intervention-outcome combinations with zero or very few studies
2. **Low-confidence cells**: Cells populated only with low-quality or non-experimental studies
3. **Absence of systematic reviews**: Cells with primary studies but no synthesis
4. **Geographic or population gaps**: Evidence concentrated in certain settings but absent in others

**Confidence assessment** uses established tools:
- **AMSTAR 2** for systematic review quality
- **Cochrane Risk of Bias tool** for RCTs
- Critical Appraisal Skills Programme (CASP) checklists

### Software and Automation Tools

| Tool | Function | Automation |
|------|---------|------------|
| **EPPI-Reviewer** | Search, screening, coding, data extraction | ML-assisted prioritization screening, Microsoft Academic integration |
| **EPPI-Mapper** | Interactive map generation from JSON export | Automated visualization from coded data |
| **3ie EGM Platform** | Mapping and gap analysis for international development | Interactive online maps with filtering |
| **EviAtlas** | Open-source R package for evidence map visualization | Programmatic map generation |

**Data flow**: EPPI-Reviewer exports coded data as JSON -> EPPI-Mapper renders interactive HTML map -> published online with filtering capability.

### Automation Potential for Research Prioritization

**High**. An EGM-style matrix can be computationally generated:

1. Define intervention and outcome taxonomies (e.g., using MeSH terms or SNOMED CT)
2. Populate cells by querying systematic review databases (Cochrane Library API, PubMed) and trial registries
3. Score each cell by: study count, study design quality, GRADE certainty, recency
4. Empty or low-scoring cells = evidence gaps = candidate open problems

```python
# Pseudocode for gap scoring
gap_score(cell) = (
    w1 * (1 - normalized_study_count) +      # fewer studies = bigger gap
    w2 * (1 - max_study_quality) +            # lower quality = bigger gap
    w3 * (1 - recency_score) +                # older evidence = bigger gap
    w4 * (1 - systematic_review_exists)        # no synthesis = bigger gap
)
```

### Key References

- Snilstveit B, Vojtkova M, Bhavsar A, Stevenson J, Gaarder M (2016). "Evidence & Gap Maps: A tool for promoting evidence informed policy and strategic research agendas." Journal of Clinical Epidemiology 79:120-129.
- White H, Albers B, Gaarder M, et al. (2020). "Guidance for producing a Campbell evidence and gap map." Campbell Systematic Reviews 16(4):e1125.
- Saran A, White H (2018). "Evidence and gap maps: a comparison of different approaches." Campbell Systematic Reviews 14(1):1-38.

---

## 7. Research Waste and ROI Frameworks

### The Lancet "Increasing Value, Reducing Waste" Framework (2014)

This landmark five-paper series identified that approximately 85% of biomedical research investment is wasted. The framework organizes waste into five stages:

| Stage | Paper | Lead Author | Core Issue |
|-------|-------|-------------|------------|
| **1. Priority Setting** | "How to increase value and reduce waste when research priorities are set" | Chalmers, Glasziou | Research questions not informed by systematic reviews of existing evidence |
| **2. Design, Conduct, Analysis** | "Increasing value and reducing waste in research design, conduct, and analysis" | Ioannidis, Greenland, et al. | Poor protocols, underpowered studies, arbitrary analytical choices |
| **3. Regulation & Management** | "Increasing value and reducing waste in biomedical research regulation and management" | Salman, Brocklehurst, et al. | Inefficient ethics review, bureaucratic delays |
| **4. Accessibility** | "Increasing value and reducing waste: role of full publication and access" | Chan, Song, et al. | Non-publication, selective outcome reporting |
| **5. Reporting** | "Increasing value and reducing waste: addressing inaccessible research" | Glasziou, Altman, et al. | Incomplete, unusable reporting |

### Value of Information (VOI) Framework

VOI is a formal decision-theoretic framework for quantifying "is this research worth doing?" It is the most rigorous approach to research prioritization, recommended by NICE in the UK.

**Core Formulas:**

**Expected Value of Perfect Information (EVPI):**
```
EVPI = E_theta[max_d NB(d, theta)] - max_d E_theta[NB(d, theta)]
```
Where NB = net benefit, d = decision option, theta = uncertain parameters.

In plain terms: EVPI = (expected value if we knew everything) - (expected value given current uncertainty). This is the maximum amount worth spending on further research.

**Expected Value of Partial Perfect Information (EVPPI):**
```
EVPPI(phi) = E_phi[max_d E_{theta|phi}[NB(d, theta)]] - max_d E_theta[NB(d, theta)]
```
Where phi is a subset of uncertain parameters. This identifies **which specific parameters** are worth investigating (e.g., is it more valuable to reduce uncertainty about drug efficacy or about long-term side effects?).

**Expected Value of Sample Information (EVSI):**
```
EVSI = E_X[max_d E_{theta|X}[NB(d, theta)]] - max_d E_theta[NB(d, theta)]
```
Where X = data from a proposed study. This is the value of conducting a **specific** study design.

**Population-level EVPI:**
```
Population_EVPI = Per_patient_EVPI x Affected_population x Decision_horizon
```
At a willingness-to-pay threshold of GBP 20,000-30,000 per QALY (UK NICE standard), the population EVPI determines whether funding a study is cost-effective.

### Software for VOI Computation

- **Sheffield Accelerated Value of Information (SAVI)**: Free web tool (savi.shef.ac.uk) for EVPPI calculations
- **BCEA** R package: Bayesian Cost-Effectiveness Analysis including VOI
- **TreeAge Pro**: Commercial decision analysis software with EVPI calculation
- **VoI** R package: Comprehensive VOI computation

### Metrics for Quantifying Research Waste

| Metric | Definition | Data Source |
|--------|-----------|-------------|
| **Systematic review coverage** | Proportion of new studies preceded by systematic review of existing evidence | Cochrane Library, PROSPERO |
| **Protocol registration rate** | Proportion of studies with prospectively registered protocols | ClinicalTrials.gov, PROSPERO, OSF |
| **Selective outcome reporting** | Discrepancies between registered and reported outcomes | COMPare project, trial registry comparison |
| **Replication rate** | Proportion of key findings independently replicated | Reproducibility projects |
| **Full publication rate** | Proportion of completed studies eventually published | Trial registry completion vs. publication matching |

### Automation Potential

**High**. VOI can be computed programmatically given:
1. A decision model (cost-effectiveness model for the clinical question)
2. Parameter distributions (from meta-analyses or expert elicitation)
3. Willingness-to-pay threshold
4. Affected population size (from epidemiological data)

For an automated system, a simplified VOI proxy could be:
```
VOI_proxy = DALY_burden x Evidence_uncertainty x (1 - Active_research_coverage)
```

### Key References

- Chalmers I, Glasziou P (2009). "Avoidable waste in the production and reporting of research evidence." Lancet 374(9683):86-89.
- Ioannidis JPA, Greenland S, Hlatky MA, et al. (2014). "Increasing value and reducing waste in research design, conduct, and analysis." Lancet 383(9912):166-175.
- Claxton K, Palmer S, Longworth L, et al. (2012). "Informing a decision framework for when NICE should recommend the use of health technologies only in the context of an appropriately designed programme of evidence development." Health Technology Assessment 16(46).
- Fenwick E, Claxton K, Sculpher M (2008). "The value of implementation and the value of information: combined and uneven development." Medical Decision Making 28(1):21-32.
- Heath A, Manolopoulou I, Baio G (2017). "A Review of Methods for Analysis of the Expected Value of Information." Medical Decision Making 37(7):747-758.

---

## 8. Computational Approaches to Research Prioritization

### Existing Systems and Methods

#### LDA-Based Research Priority Prediction (Vishnu et al., 2024)

The most directly relevant computational system uses Latent Dirichlet Allocation (LDA) topic modeling on scientific literature to predict research priorities.

**Pipeline:**
1. Corpus: ~77,000 papers from high-impact journals (1998-2010)
2. NLP preprocessing: SciSpacy lemmatization, SingleRank keyword extraction, manual curation (399 features retained from initial extraction)
3. LDA topic modeling: 125 topics optimized via UMass coherence
4. Three scoring metrics computed per topic:

| Metric | Formula | What It Measures |
|--------|---------|-----------------|
| **Topic Contribution Score (TCS)** | `TCS(t) = Sum of I(t,d) across all documents` | Total representation of topic t in corpus |
| **TCS Compound Annual Growth Rate (TCS_CAGR)** | `TCS_CAGR(t) = [TCS(t,yf) / TCS(t,y0)]^(1/P) - 1` | Growth trajectory over time |
| **Research Interest (RI)** | `RI(t) = [TCS_CAGR(t) + O] x TCS(t)` where O=0.05 offset | Combined popularity + growth rate |

**Validation results:**
- RI correlated 0.62 (Pearson) / 0.57 (Spearman) with expert-generated priorities (Decadal Survey)
- TCS_CAGR correlated 0.75 (Pearson) with Mean Lifetime Citation Rate
- 59% of topics showed >50% cosine similarity across stochastic runs

#### Systematic Review Automation Tools

| Tool | Method | Application | Performance |
|------|--------|-------------|-------------|
| **RobotReviewer** | Logistic regression, bag-of-words | Risk-of-bias assessment | AUC >0.72 article-level, >0.98 sentence-level |
| **ASReview** | Active learning (various classifiers) | Title/abstract screening | 95% recall at ~20% work savings |
| **Cochrane RCT Classifier** | Ensemble ML | RCT identification | Sensitivity >99% |
| **Trialstreamer** | BERT-based NLP | PICO extraction from trials | F1 ~0.8 for population, intervention extraction |
| **SWIFT-Review** | SVM text classification | Literature prioritization | AUC 0.88-0.95 for work prioritization |

#### LLM-Based Approaches (Emerging)

- **GPT-4/Claude for PICO extraction**: Recent work shows LLMs can extract structured PICO elements from abstracts with accuracy comparable to trained annotators
- **Embedding-based gap detection**: Using sentence-transformers (e.g., all-mpnet-base-v2, PubMedBERT) to embed research claims and identify semantic gaps via sparse regions in embedding space
- **Automated uncertainty detection**: Regex + LLM classification for identifying hedging language and uncertainty statements in published text (as implemented in the medop-explorer pipeline)

### Key References

- Vishnu S, Kerzendorf WE, Fields BD (2024). "Determining Research Priorities Using Machine Learning." arXiv:2407.02533.
- Marshall IJ, Noel-Storr A, Kuiper J, Thomas J, Wallace BC (2018). "Machine learning for identifying randomized controlled trials: an evaluation and practitioner's guide." Research Synthesis Methods 9(4):602-614.
- van de Schoot R, de Bruin J, Schram R, et al. (2021). "An open source machine learning framework for efficient and transparent systematic reviews." Nature Machine Intelligence 3:125-133.
- Thomas J, McDonald S, Noel-Storr A, Shemilt I, Elliott J, Mavergames C, Marshall IJ (2021). "Machine learning reduced workload with minimal risk of missing studies." Journal of Clinical Epidemiology 133:40-49.

---

## 9. ClinicalTrials.gov as a Feasibility Signal

### API Access (v2.0)

**Base URL:** `https://clinicaltrials.gov/api/v2/`

**Key endpoints:**

| Endpoint | Purpose |
|----------|---------|
| `GET /studies` | Search and list studies with filtering |
| `GET /studies/{nctId}` | Get detailed study record |
| `GET /stats/size` | Get total count of matching studies |

**Query parameters for feasibility analysis:**

```
# Find all recruiting trials for a condition
GET /studies?query.cond=stroke+thrombectomy&filter.overallStatus=RECRUITING&format=json&pageSize=100

# Filter by phase
GET /studies?query.cond=stroke&filter.phase=PHASE3&format=json

# Filter by date range
GET /studies?query.cond=stroke&filter.advanced=AREA[StartDate]RANGE[2023-01-01,MAX]&format=json
```

**Key data fields for feasibility assessment:**

| Field | Path | Use for Prioritization |
|-------|------|----------------------|
| Overall Status | `protocolSection.statusModule.overallStatus` | Is the problem being actively researched? |
| Phase | `protocolSection.designModule.phases` | What stage of investigation? |
| Enrollment | `protocolSection.designModule.enrollmentInfo.count` | Scale of ongoing research effort |
| Start Date | `protocolSection.statusModule.startDateStruct` | Recency of research activity |
| Primary Completion | `protocolSection.statusModule.primaryCompletionDateStruct` | When will results be available? |
| Study Type | `protocolSection.designModule.studyType` | Interventional vs. observational |
| Conditions | `protocolSection.conditionsModule.conditions` | Disease mapping |
| Interventions | `protocolSection.armsInterventionsModule.interventions` | Treatment landscape |

**Rate limits:** No authentication required. Reasonable use expected (no published hard limit). Maximum 100 studies per request; pagination via `pageToken`.

### Feasibility Signals Derivable from Trial Data

| Signal | Calculation | Interpretation |
|--------|------------|----------------|
| **Trial density** | Count of trials for condition/intervention | High density = problem is recognized and actively worked on |
| **Phase distribution** | Ratio of Phase 3 to Phase 1 trials | More Phase 3 = closer to clinical answers |
| **Active recruitment rate** | Recruiting trials / Total trials | High rate = active investment |
| **Enrollment velocity** | Total enrollment across active trials | Scale of ongoing evidence generation |
| **Trial completion rate** | Completed / (Completed + Terminated + Withdrawn) | High rate = feasible research area |
| **Time to completion** | Median (completion date - start date) | Shorter = faster answers possible |
| **Stale gaps** | Conditions with zero active trials but high burden | Neglected research areas |

### Live Example: EVT/Stroke Research Landscape

A query for "endovascular thrombectomy stroke" with active/recruiting status returns **88 active trials**, including Phase 3 RCTs with enrollment up to 2,105 patients. This indicates a highly active research area with substantial ongoing investment, suggesting that some open questions may be addressed by existing trials while others (those not covered) remain genuine gaps.

### MCP Tool Available

The Clinical Trials MCP server provides direct programmatic access with structured search by condition, intervention, status, phase, sponsor, location, and eligibility criteria. This enables real-time feasibility scoring within the medop-explorer pipeline.

### Key References

- Zarin DA, Tse T, Williams RJ, Califf RM, Ide NC (2011). "The ClinicalTrials.gov results database--update and key issues." New England Journal of Medicine 364(9):852-860.
- Fleminger J, Goldacre B (2018). "Prevalence of clinical trial status discrepancies: a cross-sectional study of 10,492 trials registered on both ClinicalTrials.gov and the European Union Clinical Trials Register." PLoS One 13(3):e0193088.

---

## 10. Bibliometric Signals

### Available APIs and Data Sources

| API | Coverage | Key Fields | Access | Rate Limit |
|-----|---------|------------|--------|------------|
| **OpenAlex** | 250M+ works, all disciplines | `cited_by_count`, `fwci` (field-weighted citation impact), `citation_normalized_percentile`, `counts_by_year`, `topics`, `concepts`, `sustainable_development_goals` | Free (API key required). 100K calls/day free tier; $1/1K calls beyond. DOI lookups free. | 10 req/sec |
| **Semantic Scholar** | 225M+ papers, 2.8B+ citation edges | `citationCount`, `influentialCitationCount`, `citationVelocity` (3-year weighted average), citation acceleration, `fieldsOfStudy`, `publicationTypes`, SPECTER2 embeddings | Free. API key recommended. | 1 req/sec with key; shared pool without |
| **Altmetric** | Tracks online attention for research outputs | Altmetric Attention Score (weighted: news=8, blogs=5, Twitter=1, Facebook=0.25, etc.), source breakdown, geographic data | Free "Counts Only" access for researchers; Full Access requires institutional subscription | Not published |
| **Dimensions** | 140M+ publications | Citations, Altmetric data, grants, patents, clinical trials, policy documents | Free for research (limited); commercial license required | Varies |
| **Crossref** | DOI metadata, 150M+ records | Reference counts, citation counts (via Event Data), funder information | Free, open API. Polite pool with email in User-Agent | 50 req/sec (polite pool) |

### Bibliometric Signals for Research Prioritization

| Signal | Source | Formula/Method | What It Proxies |
|--------|--------|---------------|-----------------|
| **Citation velocity** | Semantic Scholar | Weighted average of citations over last 3 years | Current community interest |
| **Citation acceleration** | Semantic Scholar | Change in citation velocity over 2 years | Emerging vs. declining interest |
| **Field-Weighted Citation Impact (FWCI)** | OpenAlex | Actual citations / Expected citations for field, age, type | Impact relative to field norms |
| **Highly Influential Citations** | Semantic Scholar | ML-classified citations where citing paper uses/extends the work (vs. incidental mention) | Genuine intellectual influence |
| **Altmetric Attention Score** | Altmetric | Weighted sum: news(8) + blogs(5) + policy(3) + Twitter(1) + Facebook(0.25) + ... | Societal attention and policy relevance |
| **Publication trend (CAGR)** | OpenAlex/PubMed | Compound annual growth rate of publications on topic | Growing vs. saturated field |
| **Review-to-primary ratio** | PubMed | Systematic reviews / Primary studies for a topic | Evidence synthesis maturity |
| **Semantic novelty** | Sentence embeddings | Distance of new claim from existing publication embeddings | Novelty of research direction |

### OpenAlex API -- Concrete Usage for Trend Analysis

```python
# Get publication counts by year for a topic
GET https://api.openalex.org/works?filter=concepts.id:C71924100&group_by=publication_year

# Get highly-cited works in a field
GET https://api.openalex.org/works?filter=concepts.id:C71924100,cited_by_count:>50&sort=cited_by_count:desc

# Get field-weighted citation impact distribution
GET https://api.openalex.org/works?filter=concepts.id:C71924100&sort=fwci:desc&per_page=100
```

### Altmetric Score Interpretation

The Altmetric Attention Score is a weighted count of mentions across platforms:

| Source | Weight | Rationale |
|--------|--------|-----------|
| News outlets | 8 | Professional editorial judgment |
| Blog posts | 5 | Expert commentary |
| Policy documents | 3 | Direct policy relevance |
| Wikipedia | 3 | Long-term reference value |
| Peer review (Publons) | 1 | Academic validation |
| Twitter/X | 1 | Broad attention |
| Facebook | 0.25 | General public interest |
| Reddit | 0.25 | Community discussion |

**Predictive value:** Altmetric score has a positive but weak correlation with future citations (pooled r = 0.19 in health sciences). It is best used as a complementary signal for societal relevance rather than a replacement for citation metrics.

### Key References

- Priem J, Taraborelli D, Groth P, Neylon C (2010). "Altmetrics: A manifesto." altmetrics.org/manifesto.
- Bornmann L, Haunschild R (2018). "Do altmetrics correlate with the quality of papers? A large-scale empirical study based on F1000Prime data." PLoS One 13(5):e0197133.
- Kinney R, Anastasiades C, Authur R, et al. (2023). "The Semantic Scholar Open Data Platform." arXiv:2301.10140.
- Priem J, Piwowar H, Orr R (2022). "OpenAlex: A fully-open index of scholarly works, authors, venues, institutions, and concepts." arXiv:2205.01833.

---

## Synthesis: Designing an Automated Composite Priority Score

### Proposed Architecture

Based on the ten frameworks surveyed, an automated research priority score can be decomposed into four major dimensions, each computationally derivable from the data sources identified:

```
Priority_Score = w_I * Impact + w_F * Feasibility + w_U * Uncertainty + w_N * Neglect
```

### Dimension 1: IMPACT (How much does this problem matter?)

| Component | Data Source | Metric | Normalization |
|-----------|-----------|--------|---------------|
| Disease burden | WHO GHO API, IHME GBD | DALYs for the condition | Log-scale, percentile rank across all conditions |
| Affected population | GBD prevalence data | Global/regional prevalence | Log-scale normalization |
| Burden trend | GBD time series | CAGR of DALYs 2010-2023 | Signed value (positive = growing burden) |
| Equity gap | GBD by SDI quintile | Ratio of burden in low-SDI to high-SDI regions | 0-1 scale |
| Policy attention | Altmetric API | Altmetric score for key papers on the topic | Log-scale, percentile |
| Community recognition | OpenAlex/Semantic Scholar | Citation velocity + FWCI of related literature | Percentile rank |

**Mapping from CHNRI**: This dimension covers "Maximum Burden Reduction" and "Equity" criteria.
**Mapping from NIH**: This dimension covers "Significance" (Factor 1).

### Dimension 2: FEASIBILITY (Can this problem be solved?)

| Component | Data Source | Metric | Normalization |
|-----------|-----------|--------|---------------|
| Active trials | ClinicalTrials.gov API | Count of Phase 2-3 trials for condition/intervention | Log-scale |
| Trial success rate | ClinicalTrials.gov | Completed / (Completed + Terminated) ratio | 0-1 |
| Methodological readiness | PubMed + GRADE data | Validated endpoints exist? Measurement tools available? | Binary or ordinal |
| Existing infrastructure | ClinicalTrials.gov | Number of sites, enrollment capacity | Percentile |
| Technology readiness | Literature NLP | Semantic similarity to successfully translated research | 0-1 similarity score |
| Cost estimate | Literature extraction | Estimated cost per DALY averted (if available) | Inverse log-scale |

**Mapping from CHNRI**: This dimension covers "Answerability" and "Deliverability" criteria.
**Mapping from NIH**: This dimension covers "Rigor and Feasibility" (Factor 2).

### Dimension 3: UNCERTAINTY (How much do we not know?)

| Component | Data Source | Metric | Normalization |
|-----------|-----------|--------|---------------|
| GRADE certainty | Cochrane Library, GRADEpro exports | Lowest GRADE level across key outcomes | Ordinal 1-4 (Very Low=4, High=1) |
| Systematic review gaps | Cochrane + PROSPERO | Absence of up-to-date systematic review | Binary + recency weight |
| Conflicting evidence | Literature NLP | Presence of contradictory findings (regex + LLM classification) | Count of conflicting claims |
| Effect size precision | Meta-analysis data | Width of confidence intervals for key outcomes | Normalized CI width |
| Evidence volume | OpenAlex/PubMed | Number of primary studies + systematic reviews | Inverse log-scale (fewer = more uncertain) |
| VOI proxy | DALY burden x Uncertainty | Simplified Expected Value of Information | Continuous |

**Mapping from GRADE**: Directly uses the five downgrade factors.
**Mapping from VOI**: Approximates EVPI without requiring a full decision model.

### Dimension 4: NEGLECT (Is anyone working on this?)

| Component | Data Source | Metric | Normalization |
|-----------|-----------|--------|---------------|
| Trial coverage | ClinicalTrials.gov | Active trials / Disease burden ratio | 0-1 (low ratio = neglected) |
| Funding coverage | NIH Reporter API | Funded projects / Disease burden ratio | 0-1 |
| Publication recency | OpenAlex | Years since last systematic review or major study | Linear scale |
| Researcher density | OpenAlex/Semantic Scholar | Active authors publishing on the topic per year | Inverse log-scale |
| Pipeline gaps | EGM analysis | Empty cells in intervention-outcome matrix | Binary per cell |
| JLA alignment | JLA published Top 10s | Is this question in a published JLA Top 10? | Binary + recency weight |

**Mapping from research waste framework**: Directly addresses Stage 1 waste (setting wrong priorities) by identifying under-researched areas relative to their burden.
**Mapping from EGMs**: Operationalizes the gap identification methodology.

### Composite Score Formula

```python
def compute_priority_score(problem):
    # Normalize each component to [0, 1]
    impact = (
        w_daly * norm(problem.daly_burden) +
        w_prev * norm(problem.prevalence) +
        w_trend * norm(problem.burden_trend) +
        w_equity * norm(problem.equity_gap) +
        w_attn * norm(problem.altmetric_score) +
        w_cite * norm(problem.citation_velocity)
    )

    feasibility = (
        w_trial * norm(problem.active_trial_count) +
        w_success * norm(problem.trial_success_rate) +
        w_method * norm(problem.methodological_readiness) +
        w_infra * norm(problem.research_infrastructure) +
        w_tech * norm(problem.technology_readiness) +
        w_cost * norm(problem.cost_effectiveness)
    )

    uncertainty = (
        w_grade * norm(problem.grade_certainty_inverse) +
        w_sr * norm(problem.systematic_review_gap) +
        w_conflict * norm(problem.conflicting_evidence) +
        w_precision * norm(problem.ci_width) +
        w_volume * norm(problem.evidence_volume_inverse)
    )

    neglect = (
        w_trial_cov * norm(problem.trial_coverage_inverse) +
        w_fund * norm(problem.funding_coverage_inverse) +
        w_recency * norm(problem.publication_recency) +
        w_researcher * norm(problem.researcher_density_inverse) +
        w_egm * norm(problem.egm_gap_score) +
        w_jla * norm(problem.jla_top10_flag)
    )

    # Weighted composite (weights tunable via stakeholder input, a la CHNRI)
    score = (
        W_impact * impact +
        W_feasibility * feasibility +
        W_uncertainty * uncertainty +
        W_neglect * neglect
    ) / (W_impact + W_feasibility + W_uncertainty + W_neglect)

    return score  # 0-1 scale, higher = higher priority
```

### Suggested Default Weights (Based on Framework Synthesis)

Drawing from the CHNRI default weighting, NIH emphasis on significance, and VOI framework emphasis on uncertainty:

| Dimension | Weight | Rationale |
|-----------|--------|-----------|
| Impact | 0.30 | CHNRI assigns 30% to burden reduction; NIH Factor 1 is highest weighted |
| Feasibility | 0.25 | CHNRI's answerability + deliverability = 30%; gated by practical constraints |
| Uncertainty | 0.25 | Core insight from VOI: value of research is proportional to uncertainty |
| Neglect | 0.20 | Captures research waste Stage 1; prevents duplication |

These weights should be adjustable by stakeholders (CHNRI $100 allocation method) or tuned via sensitivity analysis.

### Data Pipeline Architecture

```
[PubMed/Europe PMC] --> Ingest papers
        |
        v
[NLP Extraction] --> Identify uncertainty statements, PICO elements
        |
        v
[Clustering] --> Group into problem clusters
        |
        v
[Scoring Engine] <-- WHO GHO API (DALYs)
                 <-- ClinicalTrials.gov API (trial landscape)
                 <-- OpenAlex API (bibliometrics, FWCI, trends)
                 <-- Semantic Scholar API (citation velocity, influential citations)
                 <-- Cochrane Library (GRADE, systematic reviews)
                 <-- NIH Reporter API (funding landscape)
                 <-- Altmetric API (societal attention)
        |
        v
[Priority Score] --> Ranked list of open problems
        |
        v
[Scheduler] --> Fairness-aware allocation across research domains
```

### API Summary Table

| Data Source | Endpoint | Auth Required | Free Tier | Key Data |
|-------------|----------|--------------|-----------|----------|
| WHO GHO | `ghoapi.azureedge.net/api/` | No | Unlimited (being deprecated late 2025) | DALYs, prevalence, mortality by country/year |
| ClinicalTrials.gov | `clinicaltrials.gov/api/v2/studies` | No | Unlimited (reasonable use) | Trial status, phase, enrollment, conditions |
| OpenAlex | `api.openalex.org/works` | API key (free) | 100K calls/day | Citations, FWCI, topics, trends |
| Semantic Scholar | `api.semanticscholar.org/graph/v1/` | Optional (recommended) | 1 req/sec with key | Citation velocity, influential citations, embeddings |
| Altmetric | `api.altmetric.com/v1/` | API key | Researcher access (counts only) | Attention score, source breakdown |
| NIH Reporter | `api.reporter.nih.gov/` | No | Unlimited | Funded projects, spending, outcomes |
| NIH iCite | `icite.od.nih.gov/api` | No | Unlimited | Relative Citation Ratio per paper |
| PubMed E-utilities | `eutils.ncbi.nlm.nih.gov/entrez/` | API key (free, optional) | 10 req/sec with key, 3 without | Article metadata, MeSH terms, abstracts |
| Crossref | `api.crossref.org/` | No (email in UA) | 50 req/sec (polite pool) | DOI metadata, references, funder info |
| PROSPERO | Manual search only | N/A | Free | Registered systematic review protocols |
| Cochrane Library | No public API | N/A | Abstracts free | Systematic reviews, GRADE assessments |

---

## Appendix: Mapping Existing Frameworks to Composite Score Dimensions

| Framework/Source | Impact | Feasibility | Uncertainty | Neglect |
|-----------------|--------|-------------|-------------|---------|
| CHNRI | Burden reduction, Equity | Answerability, Deliverability, Effectiveness | (implicit in answerability) | (not directly addressed) |
| NIH Review | Significance (Factor 1) | Rigor & Feasibility (Factor 2) | (implicit in significance) | Innovation (Factor 1) |
| Wellcome Trust | Project boldness (50%) | Skills & experience (25%) | (implicit in project quality) | Creativity/novelty (50%) |
| Gates Foundation | Global health impact | Scientific feasibility | (implicit) | Roadblock identification |
| GRADE | -- | -- | All 5 downgrade factors | -- |
| VOI/EVPI | Population affected x WTP | Study cost | Parameter uncertainty | -- |
| Lancet Waste | Priority setting (Stage 1) | Design quality (Stage 2) | Existing evidence base | Duplication avoidance |
| EGMs | Outcome importance | Study design quality | Confidence assessment | Empty matrix cells |
| Bibliometrics | Citation velocity, FWCI | -- | Contradictory findings | Low publication volume |
| ClinicalTrials.gov | -- | Trial count, phase, enrollment | -- | Zero active trials for condition |
| JLA PSPs | Patient/clinician consensus | -- | Uncertainty verification | Top 10 unaddressed items |

---

*Report generated 2026-03-22. For the medop-explorer project at /Users/matheusrech/open_medical_problems/medop-explorer/.*
