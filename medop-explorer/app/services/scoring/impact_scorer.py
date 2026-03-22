"""Impact dimension scorer: How much does solving this problem matter?

Sub-components:
  - daly_burden: Disease burden from WHO GHO / cached condition_mapping
  - prevalence: Population affected
  - burden_trend: Is burden increasing? (signals urgency)
  - citation_velocity: Community recognition (Semantic Scholar)
  - policy_attention: Bibliometric attention (OpenAlex FWCI)
"""
from __future__ import annotations

import math
from typing import Any


def compute_impact_score(
    condition_ctx: dict[str, Any],
    who_data: dict[str, Any] | None,
    openalex_data: dict[str, Any] | None,
    semantic_data: dict[str, Any] | None,
    sub_weights: dict[str, float],
) -> tuple[float, dict[str, Any]]:
    """Compute normalized impact score from available data.

    Returns ``(score, details)`` where score is 0.0-1.0 and
    details contains sub-component breakdowns.
    """
    components: dict[str, float | None] = {}
    available_weight = 0.0
    weighted_sum = 0.0

    # 1. DALY burden
    daly_val = _extract_daly(condition_ctx, who_data)
    components["daly_burden"] = daly_val
    if daly_val is not None:
        w = sub_weights.get("daly_burden", 0.35)
        weighted_sum += w * daly_val
        available_weight += w

    # 2. Prevalence
    prev_val = _extract_prevalence(condition_ctx, who_data)
    components["prevalence"] = prev_val
    if prev_val is not None:
        w = sub_weights.get("prevalence", 0.20)
        weighted_sum += w * prev_val
        available_weight += w

    # 3. Burden trend (placeholder — requires time-series data)
    trend_val = _extract_burden_trend(who_data)
    components["burden_trend"] = trend_val
    if trend_val is not None:
        w = sub_weights.get("burden_trend", 0.15)
        weighted_sum += w * trend_val
        available_weight += w

    # 4. Citation velocity
    cite_val = _extract_citation_velocity(semantic_data)
    components["citation_velocity"] = cite_val
    if cite_val is not None:
        w = sub_weights.get("citation_velocity", 0.15)
        weighted_sum += w * cite_val
        available_weight += w

    # 5. Policy attention (FWCI proxy)
    attn_val = _extract_policy_attention(openalex_data)
    components["policy_attention"] = attn_val
    if attn_val is not None:
        w = sub_weights.get("policy_attention", 0.15)
        weighted_sum += w * attn_val
        available_weight += w

    # Normalize: redistribute weight from missing components
    score = weighted_sum / available_weight if available_weight > 0 else 0.0
    score = max(0.0, min(1.0, score))

    details = {
        "components": components,
        "available_weight": available_weight,
        "total_possible_weight": sum(sub_weights.values()),
    }

    return score, details


def _extract_daly(
    condition_ctx: dict[str, Any],
    who_data: dict[str, Any] | None,
) -> float | None:
    """Normalize DALY burden to 0-1 using log scale.

    Reference scale: log10(100) = 2 (rare) to log10(100_000_000) = 8 (massive).
    """
    daly = condition_ctx.get("daly_global")
    if daly is None and who_data:
        daly = who_data.get("daly_value")
    if daly is None or daly <= 0:
        return None
    # Log-normalize: map [100, 100M] DALYs to [0, 1]
    log_val = math.log10(max(daly, 100))
    return max(0.0, min(1.0, (log_val - 2.0) / 6.0))


def _extract_prevalence(
    condition_ctx: dict[str, Any],
    who_data: dict[str, Any] | None,
) -> float | None:
    """Normalize prevalence to 0-1 using log scale."""
    prev = condition_ctx.get("prevalence_global")
    if prev is None or prev <= 0:
        return None
    log_val = math.log10(max(prev, 100))
    return max(0.0, min(1.0, (log_val - 2.0) / 7.0))


def _extract_burden_trend(who_data: dict[str, Any] | None) -> float | None:
    """Extract burden trend signal. Returns 0.5 baseline, >0.5 if increasing."""
    # Requires time-series DALY data (future enrichment)
    return None


def _extract_citation_velocity(
    semantic_data: dict[str, Any] | None,
) -> float | None:
    """Normalize citation velocity to 0-1.

    Scale: 0-50 citations/paper/3yr maps to 0-1.
    """
    if not semantic_data:
        return None
    velocity = semantic_data.get("citation_velocity_3yr", 0)
    if velocity is None:
        return None
    # Sigmoid-like normalization: 50 cit/paper = ~0.9
    return max(0.0, min(1.0, velocity / 50.0))


def _extract_policy_attention(
    openalex_data: dict[str, Any] | None,
) -> float | None:
    """Normalize FWCI (field-weighted citation impact) to 0-1.

    FWCI of 1.0 = field average. >2.0 = highly impactful.
    """
    if not openalex_data:
        return None
    fwci = openalex_data.get("mean_fwci")
    if fwci is None:
        return None
    # Map FWCI [0, 5+] to [0, 1]
    return max(0.0, min(1.0, fwci / 5.0))
