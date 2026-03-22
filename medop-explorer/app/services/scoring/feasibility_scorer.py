"""Feasibility dimension scorer: Can someone actually pursue this problem?

Sub-components:
  - active_trials: Number of active/recruiting trials (ClinicalTrials.gov)
  - trial_phase_distribution: Ratio of Phase 2-3 trials (higher = closer to answers)
  - trial_completion_rate: Completed / (Completed + Terminated) ratio
  - methodological_precedent: Existence of systematic reviews (OpenAlex)
  - research_infrastructure: Enrollment capacity / site count
"""
from __future__ import annotations

import math
from typing import Any


def compute_feasibility_score(
    trial_data: dict[str, Any] | None,
    openalex_data: dict[str, Any] | None,
    sub_weights: dict[str, float],
) -> tuple[float, dict[str, Any]]:
    """Compute normalized feasibility score from available data.

    Returns ``(score, details)`` where score is 0.0-1.0.
    """
    components: dict[str, float | None] = {}
    available_weight = 0.0
    weighted_sum = 0.0

    # 1. Active trials
    active_val = _score_active_trials(trial_data)
    components["active_trials"] = active_val
    if active_val is not None:
        w = sub_weights.get("active_trials", 0.30)
        weighted_sum += w * active_val
        available_weight += w

    # 2. Phase distribution
    phase_val = _score_phase_distribution(trial_data)
    components["trial_phase_distribution"] = phase_val
    if phase_val is not None:
        w = sub_weights.get("trial_phase_distribution", 0.20)
        weighted_sum += w * phase_val
        available_weight += w

    # 3. Completion rate
    completion_val = _score_completion_rate(trial_data)
    components["trial_completion_rate"] = completion_val
    if completion_val is not None:
        w = sub_weights.get("trial_completion_rate", 0.15)
        weighted_sum += w * completion_val
        available_weight += w

    # 4. Methodological precedent (systematic reviews exist?)
    method_val = _score_methodological_precedent(openalex_data)
    components["methodological_precedent"] = method_val
    if method_val is not None:
        w = sub_weights.get("methodological_precedent", 0.20)
        weighted_sum += w * method_val
        available_weight += w

    # 5. Research infrastructure (enrollment capacity)
    infra_val = _score_research_infrastructure(trial_data)
    components["research_infrastructure"] = infra_val
    if infra_val is not None:
        w = sub_weights.get("research_infrastructure", 0.15)
        weighted_sum += w * infra_val
        available_weight += w

    score = weighted_sum / available_weight if available_weight > 0 else 0.0
    score = max(0.0, min(1.0, score))

    details = {
        "components": components,
        "available_weight": available_weight,
        "total_possible_weight": sum(sub_weights.values()),
    }

    return score, details


def _score_active_trials(trial_data: dict[str, Any] | None) -> float | None:
    """Normalize active trial count to 0-1.

    Scale: 0 trials = 0.0, 50+ trials = 1.0 (log scale).
    """
    if not trial_data:
        return None
    active = trial_data.get("active_trials", 0)
    if active is None:
        return None
    if active == 0:
        return 0.0
    # Log normalize: 1 trial = 0.15, 10 = 0.59, 50 = 1.0
    return max(0.0, min(1.0, math.log10(active + 1) / math.log10(51)))


def _score_phase_distribution(trial_data: dict[str, Any] | None) -> float | None:
    """Score based on Phase 2-3 trial ratio. Higher phases = closer to answers."""
    if not trial_data:
        return None
    total = trial_data.get("total_trials", 0)
    if total == 0:
        return None
    phase3 = trial_data.get("phase3_count", 0)
    phase2 = trial_data.get("phase2_count", 0)
    advanced = phase3 + phase2
    return min(1.0, advanced / max(total, 1))


def _score_completion_rate(trial_data: dict[str, Any] | None) -> float | None:
    """Score based on trial completion rate (completed vs terminated)."""
    if not trial_data:
        return None
    rate = trial_data.get("completion_rate")
    if rate is None:
        return None
    return max(0.0, min(1.0, rate))


def _score_methodological_precedent(
    openalex_data: dict[str, Any] | None,
) -> float | None:
    """Score based on existence of systematic reviews.

    Having SRs means validated endpoints and established methodology.
    """
    if not openalex_data:
        return None
    review_count = openalex_data.get("review_count", 0)
    # 0 reviews = 0.1 (possible but harder), 5+ = 1.0
    if review_count == 0:
        return 0.1
    return max(0.0, min(1.0, 0.1 + 0.18 * review_count))


def _score_research_infrastructure(
    trial_data: dict[str, Any] | None,
) -> float | None:
    """Score based on enrollment capacity (proxy for infrastructure)."""
    if not trial_data:
        return None
    enrollment = trial_data.get("total_enrollment", 0)
    if enrollment == 0:
        return 0.0
    # Log normalize: 100 patients = 0.33, 1000 = 0.5, 10000 = 0.67
    return max(0.0, min(1.0, math.log10(enrollment + 1) / 6.0))
