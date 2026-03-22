"""Neglect dimension scorer: Is anyone working on this problem?

High neglect = high priority (underserved problem, addresses research waste).

Sub-components:
  - trial_coverage_ratio: Active trials relative to disease burden
  - funding_coverage_ratio: NIH funding relative to disease burden
  - publication_recency_inverse: Years since last major publication
  - researcher_density_inverse: Few active researchers = neglected
"""
from __future__ import annotations

import datetime
import math
from typing import Any


def compute_neglect_score(
    condition_ctx: dict[str, Any],
    trial_data: dict[str, Any] | None,
    nih_data: dict[str, Any] | None,
    openalex_data: dict[str, Any] | None,
    sub_weights: dict[str, float],
) -> tuple[float, dict[str, Any]]:
    """Compute normalized neglect score from available data.

    Returns ``(score, details)`` where score is 0.0-1.0.
    Higher = more neglected = higher priority.
    """
    components: dict[str, float | None] = {}
    available_weight = 0.0
    weighted_sum = 0.0

    # 1. Trial coverage ratio (trials per DALY)
    trial_cov = _score_trial_coverage(condition_ctx, trial_data)
    components["trial_coverage_ratio"] = trial_cov
    if trial_cov is not None:
        w = sub_weights.get("trial_coverage_ratio", 0.30)
        weighted_sum += w * trial_cov
        available_weight += w

    # 2. Funding coverage ratio
    fund_cov = _score_funding_coverage(condition_ctx, nih_data)
    components["funding_coverage_ratio"] = fund_cov
    if fund_cov is not None:
        w = sub_weights.get("funding_coverage_ratio", 0.25)
        weighted_sum += w * fund_cov
        available_weight += w

    # 3. Publication recency inverse
    pub_rec = _score_publication_recency(openalex_data)
    components["publication_recency_inverse"] = pub_rec
    if pub_rec is not None:
        w = sub_weights.get("publication_recency_inverse", 0.25)
        weighted_sum += w * pub_rec
        available_weight += w

    # 4. Researcher density inverse
    res_dens = _score_researcher_density(openalex_data)
    components["researcher_density_inverse"] = res_dens
    if res_dens is not None:
        w = sub_weights.get("researcher_density_inverse", 0.20)
        weighted_sum += w * res_dens
        available_weight += w

    score = weighted_sum / available_weight if available_weight > 0 else 0.0
    score = max(0.0, min(1.0, score))

    details = {
        "components": components,
        "available_weight": available_weight,
        "total_possible_weight": sum(sub_weights.values()),
    }

    return score, details


def _score_trial_coverage(
    condition_ctx: dict[str, Any],
    trial_data: dict[str, Any] | None,
) -> float | None:
    """Inverse of trial density relative to burden. Fewer trials per DALY = more neglected."""
    if not trial_data:
        return None

    active = trial_data.get("active_trials", 0)
    daly = condition_ctx.get("daly_global")

    if daly is None or daly <= 0:
        # Without burden data, just look at absolute trial count
        if active == 0:
            return 1.0  # No trials at all = very neglected
        if active >= 20:
            return 0.2  # Many trials = not neglected
        return max(0.0, 1.0 - (active / 20.0))

    # Trials per million DALYs — higher is less neglected
    ratio = (active * 1_000_000) / daly
    # Scale: 0 ratio = 1.0 (neglected), 100+ = 0.0 (well-covered)
    if ratio >= 100:
        return 0.0
    return max(0.0, 1.0 - (ratio / 100.0))


def _score_funding_coverage(
    condition_ctx: dict[str, Any],
    nih_data: dict[str, Any] | None,
) -> float | None:
    """Inverse of funding relative to burden. Less funding per DALY = more neglected."""
    if not nih_data:
        return None

    total_projects = nih_data.get("total_projects", 0)
    total_funding = nih_data.get("total_funding", 0)

    if total_projects == 0 and total_funding == 0:
        return 1.0  # Zero NIH funding = very neglected

    daly = condition_ctx.get("daly_global")

    if daly is None or daly <= 0:
        # Without burden data, use absolute project count
        if total_projects >= 50:
            return 0.1
        return max(0.0, 1.0 - (total_projects / 50.0))

    # Funding per DALY — higher is less neglected
    funding_per_daly = total_funding / daly if daly > 0 else 0
    # Scale: $0/DALY = 1.0, $100+/DALY = 0.0
    if funding_per_daly >= 100:
        return 0.0
    return max(0.0, 1.0 - (funding_per_daly / 100.0))


def _score_publication_recency(
    openalex_data: dict[str, Any] | None,
) -> float | None:
    """Years since most recent publication. Older = more neglected."""
    if not openalex_data:
        return None
    most_recent = openalex_data.get("most_recent_year")
    if most_recent is None:
        return None
    current_year = datetime.datetime.now().year
    years_since = current_year - most_recent
    if years_since <= 0:
        return 0.0
    # Scale: 0 years = 0.0, 10+ years = 1.0
    return max(0.0, min(1.0, years_since / 10.0))


def _score_researcher_density(
    openalex_data: dict[str, Any] | None,
) -> float | None:
    """Inverse of total works as proxy for researcher density."""
    if not openalex_data:
        return None
    total = openalex_data.get("total_works", 0)
    if total is None:
        return None
    if total == 0:
        return 1.0
    # Log-inverse: 1 work = 0.95, 100 = 0.50, 10000 = 0.0
    log_val = math.log10(total + 1)
    return max(0.0, min(1.0, 1.0 - (log_val / 4.0)))
