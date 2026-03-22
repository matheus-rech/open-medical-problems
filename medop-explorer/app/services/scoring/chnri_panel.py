"""CHNRI Proxy Expert Panel: LLM-simulated priority scoring.

Implements the CHNRI (Child Health and Nutrition Research Initiative)
methodology using LLM personas as proxy expert panelists. Each cluster
is evaluated by 5 expert personas answering 15 binary questions across
5 criteria: answerability, effectiveness, deliverability, burden
reduction, and equity.

The Research Priority Score (RPS) is computed as:
  RPS = sum(W_c * IS_c) / sum(W_c)
where IS_c = mean(persona answers for criterion c) and W_c = criterion weight.
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any

import yaml

from app.db import get_db_pool

logger = logging.getLogger(__name__)

_CONFIGS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "configs")

# Question-to-criterion mapping
_QUESTION_CRITERIA = {
    "Q1": "answerability", "Q2": "answerability", "Q3": "answerability",
    "Q4": "effectiveness", "Q5": "effectiveness", "Q6": "effectiveness",
    "Q7": "deliverability", "Q8": "deliverability", "Q9": "deliverability",
    "Q10": "burden_reduction", "Q11": "burden_reduction", "Q12": "burden_reduction",
    "Q13": "equity", "Q14": "equity", "Q15": "equity",
}


@dataclass
class PersonaResponse:
    persona: str
    answers: dict[str, float] = field(default_factory=dict)
    criterion_scores: dict[str, float] = field(default_factory=dict)
    rps: float = 0.0
    reasoning: str = ""


@dataclass
class PanelResult:
    cluster_id: str
    responses: list[PersonaResponse] = field(default_factory=list)
    aggregated_criteria: dict[str, float] = field(default_factory=dict)
    rps: float = 0.0
    expert_agreement: float = 0.0


def load_chnri_config() -> dict:
    path = os.path.join(_CONFIGS_DIR, "chnri_prompts.yaml")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


async def run_panel_for_cluster(
    cluster_id: str,
    scoring_run_id: str | None = None,
) -> PanelResult:
    """Run the full CHNRI proxy panel for a single cluster.

    Makes 5 API calls (one per persona), aggregates responses,
    computes RPS, and persists results to the database.
    """
    config = load_chnri_config()
    pool = await get_db_pool()

    # Load cluster data
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT canonical_problem_text,
                   care_phase::text AS care_phase,
                   why_open_tags::text[] AS why_open_tags,
                   fairness_bucket::text AS fairness_bucket
            FROM medop.problem_cluster
            WHERE cluster_id = $1::uuid
            """,
            cluster_id,
        )

    if not row:
        raise ValueError(f"Cluster {cluster_id} not found")

    cluster = dict(row)
    personas = config.get("personas", {})
    questions = config.get("questions", {})
    criterion_weights = config.get("criterion_weights", {})

    result = PanelResult(cluster_id=cluster_id)

    # Run each persona
    for persona_key, persona_def in personas.items():
        try:
            response = await _call_persona(
                persona_key=persona_key,
                persona_def=persona_def,
                cluster=cluster,
                questions=questions,
                config=config,
            )
            result.responses.append(response)
        except Exception:
            logger.warning(
                "CHNRI panel: persona %s failed for cluster %s",
                persona_key, cluster_id, exc_info=True,
            )

    if not result.responses:
        return result

    # Aggregate across personas
    result.aggregated_criteria = _aggregate_criteria(result.responses, criterion_weights)
    result.rps = _compute_rps(result.aggregated_criteria, criterion_weights)
    result.expert_agreement = _compute_agreement(result.responses)

    # Persist results
    await _persist_panel_results(result, scoring_run_id, criterion_weights, config)

    return result


async def _call_persona(
    persona_key: str,
    persona_def: dict,
    cluster: dict,
    questions: dict,
    config: dict,
) -> PersonaResponse:
    """Call a single LLM persona to answer 15 CHNRI questions."""
    import anthropic

    client = anthropic.Anthropic()

    # Format questions
    questions_text = _format_questions(questions)

    # Build prompts
    system_prompt = config.get("system_prompt_template", "").format(
        persona_description=persona_def.get("description", ""),
    )

    why_tags = cluster.get("why_open_tags") or []
    user_prompt = config.get("user_prompt_template", "").format(
        problem_text=cluster.get("canonical_problem_text", ""),
        care_phase=cluster.get("care_phase", "Unknown"),
        why_open_tags=", ".join(why_tags) if why_tags else "Not specified",
        fairness_bucket=cluster.get("fairness_bucket", "Unknown"),
        questions_formatted=questions_text,
    )

    model = config.get("model", "claude-sonnet-4-5-20250929")
    max_tokens = config.get("max_tokens", 2000)

    message = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    # Parse response
    response_text = message.content[0].text.strip()
    parsed = _parse_json_response(response_text)

    answers = parsed.get("answers", {})
    reasoning = parsed.get("reasoning", "")

    # Compute criterion scores
    criterion_scores = _compute_criterion_scores(answers)

    # Compute this persona's RPS
    criterion_weights = config.get("criterion_weights", {})
    rps = _compute_rps(criterion_scores, criterion_weights)

    return PersonaResponse(
        persona=persona_key,
        answers=answers,
        criterion_scores=criterion_scores,
        rps=rps,
        reasoning=reasoning,
    )


def _format_questions(questions: dict) -> str:
    """Format all 15 questions for the prompt."""
    lines = []
    for criterion, qs in questions.items():
        lines.append(f"\n### {criterion.replace('_', ' ').title()}")
        for q in qs:
            lines.append(f"- **{q['id']}**: {q['text'].strip()}")
    return "\n".join(lines)


def _parse_json_response(text: str) -> dict:
    """Extract JSON from LLM response, handling markdown code blocks."""
    # Try direct parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try extracting from markdown code block
    match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # Try finding JSON object in text
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    logger.warning("Failed to parse CHNRI response: %s", text[:200])
    return {}


def _compute_criterion_scores(answers: dict[str, float]) -> dict[str, float]:
    """Compute per-criterion scores from individual question answers."""
    criterion_sums: dict[str, float] = {}
    criterion_counts: dict[str, int] = {}

    for q_id, criterion in _QUESTION_CRITERIA.items():
        val = answers.get(q_id)
        if val is not None:
            try:
                val = float(val)
            except (ValueError, TypeError):
                continue
            criterion_sums[criterion] = criterion_sums.get(criterion, 0.0) + val
            criterion_counts[criterion] = criterion_counts.get(criterion, 0) + 1

    scores = {}
    for criterion in criterion_sums:
        count = criterion_counts.get(criterion, 1)
        scores[criterion] = criterion_sums[criterion] / count if count > 0 else 0.0

    return scores


def _compute_rps(
    criterion_scores: dict[str, float],
    criterion_weights: dict[str, float],
) -> float:
    """Compute Research Priority Score: weighted mean of criterion scores."""
    if not criterion_scores:
        return 0.0

    weighted_sum = 0.0
    weight_sum = 0.0

    for criterion, score in criterion_scores.items():
        w = criterion_weights.get(criterion, 0.20)
        weighted_sum += w * score
        weight_sum += w

    return weighted_sum / weight_sum if weight_sum > 0 else 0.0


def _aggregate_criteria(
    responses: list[PersonaResponse],
    criterion_weights: dict[str, float],
) -> dict[str, float]:
    """Aggregate criterion scores across all personas (mean)."""
    criteria_sums: dict[str, float] = {}
    criteria_counts: dict[str, int] = {}

    for resp in responses:
        for criterion, score in resp.criterion_scores.items():
            criteria_sums[criterion] = criteria_sums.get(criterion, 0.0) + score
            criteria_counts[criterion] = criteria_counts.get(criterion, 0) + 1

    aggregated = {}
    for criterion in criteria_sums:
        count = criteria_counts.get(criterion, 1)
        aggregated[criterion] = criteria_sums[criterion] / count if count > 0 else 0.0

    return aggregated


def _compute_agreement(responses: list[PersonaResponse]) -> float:
    """Compute simple agreement metric across personas.

    Returns the mean pairwise agreement: fraction of questions where
    any two personas give the same answer (within 0.25 tolerance).
    """
    if len(responses) < 2:
        return 1.0

    all_q_ids = list(_QUESTION_CRITERIA.keys())
    total_pairs = 0
    agreed_pairs = 0

    for i in range(len(responses)):
        for j in range(i + 1, len(responses)):
            for q_id in all_q_ids:
                a_i = responses[i].answers.get(q_id)
                a_j = responses[j].answers.get(q_id)
                if a_i is not None and a_j is not None:
                    total_pairs += 1
                    if abs(float(a_i) - float(a_j)) <= 0.25:
                        agreed_pairs += 1

    return agreed_pairs / total_pairs if total_pairs > 0 else 0.0


async def _persist_panel_results(
    result: PanelResult,
    scoring_run_id: str | None,
    criterion_weights: dict[str, float],
    config: dict,
) -> None:
    """Persist individual persona responses and aggregated panel score."""
    pool = await get_db_pool()
    model = config.get("model", "claude-sonnet-4-5-20250929")
    prompt_version = config.get("version", "v1")

    async with pool.acquire() as conn:
        # Individual responses
        for resp in result.responses:
            await conn.execute(
                """
                INSERT INTO medop.chnri_panel_response
                    (cluster_id, scoring_run_id, persona,
                     responses, criterion_scores, rps,
                     model_used, prompt_version, reasoning)
                VALUES ($1::uuid, $2::uuid, $3,
                        $4::jsonb, $5::jsonb, $6,
                        $7, $8, $9)
                ON CONFLICT (cluster_id, scoring_run_id, persona)
                DO UPDATE SET
                    responses = EXCLUDED.responses,
                    criterion_scores = EXCLUDED.criterion_scores,
                    rps = EXCLUDED.rps,
                    reasoning = EXCLUDED.reasoning
                """,
                result.cluster_id,
                scoring_run_id,
                resp.persona,
                json.dumps(resp.answers),
                json.dumps(resp.criterion_scores),
                resp.rps,
                model,
                prompt_version,
                resp.reasoning,
            )

        # Aggregated score
        await conn.execute(
            """
            INSERT INTO medop.chnri_panel_score
                (cluster_id, scoring_run_id,
                 answerability, effectiveness, deliverability,
                 burden_reduction, equity, rps,
                 expert_agreement, personas_completed, personas_total,
                 criterion_weights)
            VALUES ($1::uuid, $2::uuid,
                    $3, $4, $5, $6, $7, $8,
                    $9, $10, $11, $12::jsonb)
            ON CONFLICT (cluster_id, scoring_run_id)
            DO UPDATE SET
                answerability = EXCLUDED.answerability,
                effectiveness = EXCLUDED.effectiveness,
                deliverability = EXCLUDED.deliverability,
                burden_reduction = EXCLUDED.burden_reduction,
                equity = EXCLUDED.equity,
                rps = EXCLUDED.rps,
                expert_agreement = EXCLUDED.expert_agreement,
                personas_completed = EXCLUDED.personas_completed
            """,
            result.cluster_id,
            scoring_run_id,
            result.aggregated_criteria.get("answerability", 0.0),
            result.aggregated_criteria.get("effectiveness", 0.0),
            result.aggregated_criteria.get("deliverability", 0.0),
            result.aggregated_criteria.get("burden_reduction", 0.0),
            result.aggregated_criteria.get("equity", 0.0),
            result.rps,
            result.expert_agreement,
            len(result.responses),
            len(config.get("personas", {})),
            json.dumps(criterion_weights),
        )


async def run_panel_batch(
    cluster_ids: list[str] | None = None,
    scoring_run_id: str | None = None,
) -> list[PanelResult]:
    """Run CHNRI panel for multiple clusters (or all without scores)."""
    pool = await get_db_pool()

    if cluster_ids is None:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT pc.cluster_id::text
                FROM medop.problem_cluster pc
                WHERE NOT EXISTS (
                    SELECT 1 FROM medop.chnri_panel_score cps
                    WHERE cps.cluster_id = pc.cluster_id
                )
                ORDER BY pc.created_at
                """
            )
        cluster_ids = [r["cluster_id"] for r in rows]

    results = []
    for cid in cluster_ids:
        try:
            result = await run_panel_for_cluster(cid, scoring_run_id)
            results.append(result)
            logger.info(
                "CHNRI panel: cluster %s scored RPS=%.3f (%d/%d personas)",
                cid, result.rps, len(result.responses),
                len(load_chnri_config().get("personas", {})),
            )
        except Exception:
            logger.warning("CHNRI panel failed for cluster %s", cid, exc_info=True)

    return results
