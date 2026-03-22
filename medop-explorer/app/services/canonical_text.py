"""Generate canonical problem text from cluster members.

Selects the instance text closest to the cluster centroid (vector centrality)
for a deterministic, LLM-free canonical text.
"""
from __future__ import annotations

from typing import Sequence


def generate_canonical(
    instance_texts: Sequence[str],
    instance_embeddings: Sequence[list[float]] | None = None,
) -> tuple[str, str]:
    """Pick the most representative text from a set of instance texts.

    If embeddings are provided, picks the text closest to the centroid.
    Otherwise, picks the longest text (heuristic: more detail = better).

    Returns: ``(canonical_problem_text, canonical_problem_short)``
    """
    if not instance_texts:
        return ("", "")

    if len(instance_texts) == 1:
        full = instance_texts[0]
        return (full, _make_short(full))

    if instance_embeddings and len(instance_embeddings) == len(instance_texts):
        best_idx = _closest_to_centroid(instance_embeddings)
        full = instance_texts[best_idx]
    else:
        # Fallback: longest text
        full = max(instance_texts, key=len)

    return (full, _make_short(full))


def _make_short(text: str, max_len: int = 120) -> str:
    """Truncate text at a word boundary, adding ellipsis if needed."""
    if len(text) <= max_len:
        return text
    truncated = text[:max_len]
    # Trim to last space
    last_space = truncated.rfind(" ")
    if last_space > max_len // 2:
        truncated = truncated[:last_space]
    return truncated.rstrip(".,;:") + "..."


def _closest_to_centroid(embeddings: Sequence[list[float]]) -> int:
    """Return index of the embedding closest to the centroid."""
    n = len(embeddings)
    dim = len(embeddings[0])

    # Compute centroid
    centroid = [0.0] * dim
    for emb in embeddings:
        for j in range(dim):
            centroid[j] += emb[j]
    for j in range(dim):
        centroid[j] /= n

    # Find closest
    best_idx = 0
    best_sim = -2.0
    for i, emb in enumerate(embeddings):
        sim = _cosine_sim(emb, centroid)
        if sim > best_sim:
            best_sim = sim
            best_idx = i

    return best_idx


def _cosine_sim(a: list[float] | Sequence[float], b: list[float] | Sequence[float]) -> float:
    """Cosine similarity between two vectors."""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(x * x for x in b) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
