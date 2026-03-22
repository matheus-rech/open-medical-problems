from __future__ import annotations
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple, Literal

SortMode = Literal["relevance", "last_seen", "confidence"]

@dataclass(frozen=True)
class SearchQuery:
    q: Optional[str]
    review_state: Optional[str]
    bucket: Optional[str]
    care_phase: Optional[str]
    category: Optional[str]
    why_open: List[str]
    mesh_ids: List[str]
    has_trials: Optional[bool]
    min_confidence: Optional[float]
    sort: SortMode
    limit: int
    offset: int
    use_vector: bool
    alpha: float
    query_vec: Optional[List[float]]

def build_search_sql(params: SearchQuery) -> Tuple[str, List[Any], str, List[Any]]:
    """
    Returns:
      (count_sql, count_args, data_sql, data_args)

    Notes:
      - If params.use_vector True, caller MUST ensure embedding column exists.
      - Vector mode here is "FTS + filters + optional vector re-ranking".
    """
    args: List[Any] = []
    where: List[str] = []

    def ph(v: Any) -> str:
        args.append(v)
        return f"${len(args)}"

    # --- Filters ---
    if params.review_state:
        where.append(f"c.review_state = {ph(params.review_state)}::medop.review_state_enum")
    else:
        where.append("c.review_state = 'reviewed_published'::medop.review_state_enum")

    if params.bucket:
        where.append(f"c.fairness_bucket = {ph(params.bucket)}::medop.fairness_bucket_enum")

    if params.care_phase:
        where.append(f"c.care_phase = {ph(params.care_phase)}::medop.care_phase_enum")

    if params.category:
        where.append(f"c.problem_category = {ph(params.category)}::medop.problem_category_enum")

    if params.why_open:
        where.append(f"c.why_open_tags @> {ph(params.why_open)}::medop.why_open_tag_enum[]")

    if params.mesh_ids:
        where.append(f"c.mesh_ids && {ph(params.mesh_ids)}::text[]")

    if params.min_confidence is not None:
        where.append(f"c.extraction_confidence >= {ph(params.min_confidence)}")

    if params.has_trials is True:
        where.append("EXISTS (SELECT 1 FROM medop.trial_link tl WHERE tl.cluster_id = c.cluster_id)")
    elif params.has_trials is False:
        where.append("NOT EXISTS (SELECT 1 FROM medop.trial_link tl WHERE tl.cluster_id = c.cluster_id)")

    # --- FTS query ---
    tsquery_expr = "NULL"
    fts_rank_expr = "NULL::float"
    if params.q:
        q_ph = ph(params.q)
        tsquery_expr = f"websearch_to_tsquery('english', unaccent({q_ph}))"
        where.append(f"c.canonical_tsv @@ {tsquery_expr}")
        fts_rank_expr = f"ts_rank_cd(c.canonical_tsv, {tsquery_expr})"

    w_sql = " AND ".join(where) if where else "TRUE"

    # Count query (snapshot args BEFORE vector + limit/offset)
    count_sql = f"SELECT COUNT(*) FROM medop.problem_cluster c WHERE {w_sql}"
    count_args = list(args)

    cols = (
        "c.cluster_id, "
        "c.canonical_problem_text, "
        "c.fairness_bucket::text AS bucket, "
        "c.care_phase::text AS care_phase, "
        "c.problem_category::text AS category, "
        "c.why_open_tags::text[] AS why_open_tags, "
        "c.mesh_ids, "
        "c.extraction_confidence, "
        "c.review_state::text AS review_state, "
        "c.last_seen_at"
    )

    # Sorting without vector
    if params.sort == "last_seen":
        base_order = "c.last_seen_at DESC"
    elif params.sort == "confidence":
        base_order = "c.extraction_confidence DESC, c.last_seen_at DESC"
    else:
        # relevance
        base_order = f"{fts_rank_expr} DESC, c.last_seen_at DESC" if params.q else "c.last_seen_at DESC"

    # --- Vector branch (optional re-ranking) ---
    if params.use_vector and params.query_vec:
        vec_str = "[" + ",".join(f"{float(x):.8f}" for x in params.query_vec) + "]"
        vec_ph = ph(vec_str)

        # Similarity in [0, 1] roughly if vectors normalized; null embeddings => sim=0
        sim_expr = f"COALESCE(1 - (c.embedding <=> {vec_ph}::vector), 0.0)"

        # Weighted combo with FTS rank when q exists; otherwise just sim
        if params.q:
            alpha = max(0.0, min(1.0, float(params.alpha)))
            alpha_ph = ph(alpha)
            one_minus_alpha_ph = ph(1.0 - alpha)

            score_expr = f"(({one_minus_alpha_ph} * {fts_rank_expr}) + ({alpha_ph} * {sim_expr}))"
        else:
            score_expr = sim_expr

        data_sql = f"""
        SELECT
          {cols},
          {fts_rank_expr} AS fts_rank,
          {sim_expr} AS sim,
          {score_expr} AS score
        FROM medop.problem_cluster c
        WHERE {w_sql}
        ORDER BY score DESC, c.last_seen_at DESC
        LIMIT {ph(params.limit)} OFFSET {ph(params.offset)}
        """
        return count_sql, count_args, data_sql, args

    # --- Non-vector branch ---
    data_sql = f"""
    SELECT
      {cols},
      {fts_rank_expr} AS fts_rank
    FROM medop.problem_cluster c
    WHERE {w_sql}
    ORDER BY {base_order}
    LIMIT {ph(params.limit)} OFFSET {ph(params.offset)}
    """
    return count_sql, count_args, data_sql, args
