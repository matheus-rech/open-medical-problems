"""Compiled regex patterns for detecting research gaps and uncertainty in text.

Five pattern categories covering the main ways authors express knowledge
gaps: explicit uncertainty, insufficient evidence, calls for research,
conflicting evidence, and lack of consensus.

Sentence splitting uses a simple regex heuristic (period + whitespace +
capital) to avoid heavy NLP dependencies.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Pattern categories
# ---------------------------------------------------------------------------

_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    "explicit_uncertainty": [
        re.compile(r"\bremains?\s+uncertain\b", re.I),
        re.compile(r"\bis\s+(?:still\s+)?unclear\b", re.I),
        re.compile(r"\bare\s+(?:still\s+)?unclear\b", re.I),
        re.compile(r"\bnot\s+(?:well|fully|clearly)\s+(?:understood|established|defined|known)\b", re.I),
        re.compile(r"\bpoorly\s+(?:understood|defined|characterized)\b", re.I),
        re.compile(r"\bunknown\s+(?:whether|if|how)\b", re.I),
    ],
    "evidence_insufficiency": [
        re.compile(r"\blimited\s+(?:evidence|data|information|knowledge)\b", re.I),
        re.compile(r"\binsufficient\s+(?:evidence|data)\b", re.I),
        re.compile(r"\bscarce\s+(?:evidence|data)\b", re.I),
        re.compile(r"\black\s+of\s+(?:evidence|data|consensus|studies)\b", re.I),
        re.compile(r"\bpaucity\s+of\s+(?:evidence|data|studies)\b", re.I),
    ],
    "research_needed": [
        re.compile(r"\bfurther\s+(?:research|studies|investigation|trials?|work)\s+(?:is|are)\s+(?:needed|required|warranted|necessary)\b", re.I),
        re.compile(r"\bfuture\s+(?:research|studies|trials?)\s+should\b", re.I),
        re.compile(r"\b(?:more|additional)\s+(?:research|studies|data|evidence)\s+(?:is|are)\s+needed\b", re.I),
        re.compile(r"\bwarrants?\s+further\s+(?:investigation|study|research)\b", re.I),
        re.compile(r"\brequires?\s+further\s+(?:investigation|study|evaluation)\b", re.I),
    ],
    "conflicting_evidence": [
        re.compile(r"\bconflicting\s+(?:results|evidence|findings|data)\b", re.I),
        re.compile(r"\bcontradictory\s+(?:results|evidence|findings)\b", re.I),
        re.compile(r"\binconsistent\s+(?:results|findings)\b", re.I),
        re.compile(r"\bmixed\s+(?:results|evidence|findings)\b", re.I),
        re.compile(r"\bdebate\s+(?:remains|continues|exists)\b", re.I),
    ],
    "lack_consensus": [
        re.compile(r"\bno\s+(?:clear\s+)?consensus\b", re.I),
        re.compile(r"\bcontroversial\b", re.I),
        re.compile(r"\bcontention\b", re.I),
        re.compile(r"\bunresolved\s+(?:question|issue|debate)\b", re.I),
        re.compile(r"\b(?:optimal|ideal|best)\s+(?:treatment|therapy|approach|strategy)\s+(?:remains|is)\s+(?:unclear|debated|uncertain)\b", re.I),
    ],
}

# Total number of patterns (used for normalization)
_TOTAL_PATTERNS = sum(len(v) for v in _PATTERNS.values())

# Sentence splitting regex: period (or !?) followed by whitespace + capital letter
_SENTENCE_SPLIT = re.compile(r'(?<=[.!?])\s+(?=[A-Z])')


@dataclass
class CandidateSentence:
    sentence: str
    start_offset: int  # 0-based Python index into text_content
    end_offset: int    # 0-based Python index (exclusive)
    trigger_pattern: str  # name of first matching category
    score: float  # 0.0 - 1.0, number of matching patterns / total categories


def find_candidate_sentences(text: str) -> list[CandidateSentence]:
    """Scan text for sentences containing uncertainty/gap language.

    Returns candidates sorted by score descending.
    """
    if not text or not text.strip():
        return []

    sentences = _split_sentences(text)
    candidates: list[CandidateSentence] = []

    for sent_text, start, end in sentences:
        matches: list[str] = []
        first_category: str | None = None
        match_count = 0

        for category, patterns in _PATTERNS.items():
            for pat in patterns:
                if pat.search(sent_text):
                    match_count += 1
                    if first_category is None:
                        first_category = category
                    if category not in matches:
                        matches.append(category)

        if match_count > 0 and first_category is not None:
            score = min(1.0, match_count / 5.0)  # normalize: 5+ matches = 1.0
            candidates.append(CandidateSentence(
                sentence=sent_text,
                start_offset=start,
                end_offset=end,
                trigger_pattern=first_category,
                score=score,
            ))

    candidates.sort(key=lambda c: c.score, reverse=True)
    return candidates


def _split_sentences(text: str) -> list[tuple[str, int, int]]:
    """Split text into (sentence_text, start_index, end_index) tuples.

    Uses a simple heuristic: split on [.!?] followed by whitespace + capital.
    Returns 0-based Python indices.
    """
    parts = _SENTENCE_SPLIT.split(text)
    result: list[tuple[str, int, int]] = []
    pos = 0

    for part in parts:
        # Find where this part starts in the original text
        idx = text.find(part, pos)
        if idx == -1:
            idx = pos
        start = idx
        end = start + len(part)
        stripped = part.strip()
        if stripped:
            # Adjust for leading whitespace
            ws_offset = len(part) - len(part.lstrip())
            result.append((stripped, start + ws_offset, start + ws_offset + len(stripped)))
        pos = end

    return result
