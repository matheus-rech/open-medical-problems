"""Uncertainty dimension scorer: How weak is the current evidence?

Higher uncertainty = higher priority for new research (per VOI framework).

Sub-components:
  - extraction_confidence_inverse: Inverted pipeline confidence (lower = more uncertain)
  - why_open_tag_severity: C1-C10 tags mapped to severity weights
  - evidence_volume_inverse: Fewer studies = more uncertain
  - conflicting_signals: Presence of conflicting/contradictory evidence
  - recency_of_evidence: Older evidence = more likely outdated
"""
from __future__ import annotations

import datetime
from typing import Any

# Severity weights for why-open tags (C1-C10)
# Higher weight = stronger signal of genuine uncertainty
_WHY_OPEN_SEVERITY: dict[str, float] = {
    "C1": 0.6,   # Insufficient sample size
    "C2": 0.9,   # No RCT
    "C3": 0.8,   # Conflicting results
    "C4": 0.7,   # Heterogeneity
    "C5": 0.5,   # Short follow-up
    "C6": 0.6,   # Surrogate endpoints
    "C7": 0.8,   # Population gaps
    "C8": 0.7,   # No head-to-head comparison
    "C9": 0.5,   # Implementation gap
    "C10": 0.4,  # Other
}


def compute_uncertainty_score(
    cluster: dict[str, Any],
    openalex_data: dict[str, Any] | None,
    sub_weights: dict[str, float],
) -> tuple[float, dict[str, Any]]:
    """Compute normalized uncertainty score from cluster data and bibliometrics.

    Uses existing pipeline data (extraction_confidence, why_open_tags)
    enriched with bibliometric signals. This is the one dimension that
    works fully without external APIs.

    Returns ``(score, details)`` where score is 0.0-1.0.
    """
    components: dict[str, float | None] = {}
    available_weight = 0.0
    weighted_sum = 0.0

    # 1. Extraction confidence inverse (pipeline already computed this)
    conf_inv = _score_confidence_inverse(cluster)
    components["extraction_confidence_inverse"] = conf_inv
    if conf_inv is not None:
        w = sub_weights.get("extraction_confidence_inverse", 0.20)
        weighted_sum += w * conf_inv
        available_weight += w

    # 2. Why-open tag severity
    tag_val = _score_why_open_severity(cluster)
    components["why_open_tag_severity"] = tag_val
    if tag_val is not None:
        w = sub_weights.get("why_open_tag_severity", 0.20)
        weighted_sum += w * tag_val
        available_weight += w

    # 3. Evidence volume inverse
    vol_val = _score_evidence_volume_inverse(openalex_data)
    components["evidence_volume_inverse"] = vol_val
    if vol_val is not None:
        w = sub_weights.get("evidence_volume_inverse", 0.20)
        weighted_sum += w * vol_val
        available_weight += w

    # 4. Conflicting signals
    conflict_val = _score_conflicting_signals(cluster)
    components["conflicting_signals"] = conflict_val
    if conflict_val is not None:
        w = sub_weights.get("conflicting_signals", 0.20)
        weighted_sum += w * conflict_val
        available_weight += w

    # 5. Recency of evidence
    recency_val = _score_recency_inverse(openalex_data)
    components["recency_of_evidence"] = recency_val
    if recency_val is not None:
        w = sub_weights.get("recency_of_evidence", 0.20)
        weighted_sum += w * recency_val
        available_weight += w

    score = weighted_sum / available_weight if available_weight > 0 else 0.0
    score = max(0.0, min(1.0, score))

    details = {
        "components": components,
        "available_weight": available_weight,
        "total_possible_weight": sum(sub_weights.values()),
    }

    return score, details


def _score_confidence_inverse(cluster: dict[str, Any]) -> float | None:
    """Invert extraction confidence: low confidence = high uncertainty."""
    conf = cluster.get("extraction_confidence")
    if conf is None:
        return None
    return max(0.0, min(1.0, 1.0 - float(conf)))


def _score_why_open_severity(cluster: dict[str, Any]) -> float | None:
    """Aggregate severity from why-open tags.

    Takes the maximum severity among all tags (worst-case reasoning).
    """
    tags = cluster.get("why_open_tags") or []
    if not tags:
        return None
    severities = [_WHY_OPEN_SEVERITY.get(t, 0.4) for t in tags]
    if not severities:
        return None
    # Use max severity, boosted slightly by tag count
    max_sev = max(severities)
    count_boost = min(0.1, 0.02 * len(tags))
    return max(0.0, min(1.0, max_sev + count_boost))


def _score_evidence_volume_inverse(
    openalex_data: dict[str, Any] | None,
) -> float | None:
    """Fewer total works = higher uncertainty.

    Scale: 1000+ works = 0.0 (well-studied), 0 works = 1.0 (unstudied).
    """
    if not openalex_data:
        return None
    total = openalex_data.get("total_works", 0)
    if total is None:
        return None
    if total == 0:
        return 1.0
    if total >= 1000:
        return 0.0
    # Linear decay: 0→1.0, 1000→0.0
    return max(0.0, 1.0 - (total / 1000.0))


def _score_conflicting_signals(cluster: dict[str, Any]) -> float | None:
    """Score based on presence of conflicting evidence tags."""
    tags = cluster.get("why_open_tags") or []
    # C3 = conflicting results, C4 = heterogeneity
    conflict_tags = {"C3", "C4"}
    has_conflict = bool(set(tags) & conflict_tags)
    if not tags:
        return None
    return 0.9 if has_conflict else 0.2


def _score_recency_inverse(
    openalex_data: dict[str, Any] | None,
) -> float | None:
    """Older most-recent publication = higher uncertainty (evidence may be stale).

    Scale: current year = 0.0, 10+ years old = 1.0.
    """
    if not openalex_data:
        return None
    most_recent = openalex_data.get("most_recent_year")
    if most_recent is None:
        return None
    current_year = datetime.datetime.now().year
    years_old = current_year - most_recent
    if years_old <= 0:
        return 0.0
    return max(0.0, min(1.0, years_old / 10.0))
