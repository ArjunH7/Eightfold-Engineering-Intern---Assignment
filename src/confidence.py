"""
confidence.py — Compute confidence scores for candidate profiles.

The overall confidence score (0.0–1.0) reflects how much we *trust* the
merged profile.  It is computed as a weighted combination of:

  1. **Source reliability** — higher-priority sources contribute more.
  2. **Field completeness** — profiles with more non-null canonical fields
     score higher.
  3. **Corroboration** — fields confirmed by multiple sources get a bonus.

Individual skills also carry per-skill confidence based on how many sources
reported that skill and the reliability of those sources.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from src.utils import SOURCE_RELIABILITY

# Canonical fields and their weights for completeness scoring
FIELD_WEIGHTS: Dict[str, float] = {
    "full_name": 1.0,
    "emails": 0.9,
    "phones": 0.7,
    "location": 0.5,
    "headline": 0.4,
    "skills": 0.8,
    "experience": 0.8,
    "education": 0.6,
    "years_experience": 0.5,
    "links": 0.3,
}


def compute_field_completeness(profile: Dict[str, Any]) -> float:
    """Fraction of canonical fields that are non-null / non-empty.

    Returns a value between 0.0 and 1.0 weighted by field importance.
    """
    total_weight = 0.0
    present_weight = 0.0

    for field, weight in FIELD_WEIGHTS.items():
        total_weight += weight
        val = profile.get(field)
        if val is not None:
            # Lists and dicts: check non-empty
            if isinstance(val, (list, dict)) and len(val) == 0:
                continue
            # Location dict: at least city should be present
            if field == "location" and isinstance(val, dict):
                if not val.get("city"):
                    continue
            present_weight += weight

    return present_weight / total_weight if total_weight > 0 else 0.0


def compute_source_score(sources: List[str]) -> float:
    """Average reliability of the sources that contributed to this profile."""
    if not sources:
        return 0.0
    scores = [SOURCE_RELIABILITY.get(s, 0.5) for s in sources]
    return sum(scores) / len(scores)


def compute_corroboration_bonus(
    source_map: Dict[str, Any],
) -> float:
    """Bonus for fields confirmed by multiple independent sources.

    Returns a value between 0.0 and 0.2.
    """
    multi_source_fields = 0
    total_fields = 0
    for field, source in source_map.items():
        total_fields += 1
        if isinstance(source, list) and len(source) > 1:
            multi_source_fields += 1
    if total_fields == 0:
        return 0.0
    return 0.2 * (multi_source_fields / total_fields)


def compute_overall_confidence(
    profile: Dict[str, Any],
    contributing_sources: List[str],
    source_map: Dict[str, Any],
) -> float:
    """Compute the overall confidence score for a merged profile.

    Formula:
        confidence = 0.4 * source_score + 0.4 * completeness + 0.2 * corroboration_bonus

    Returns a float rounded to 2 decimal places, clamped to [0.0, 1.0].
    """
    source_score = compute_source_score(contributing_sources)
    completeness = compute_field_completeness(profile)
    corroboration = compute_corroboration_bonus(source_map)

    raw = 0.4 * source_score + 0.4 * completeness + corroboration
    return round(min(max(raw, 0.0), 1.0), 2)


def compute_skill_confidence(
    skill_name: str,
    skill_sources: List[str],
) -> float:
    """Compute confidence for an individual skill based on its sources.

    More sources and higher-reliability sources → higher confidence.
    """
    if not skill_sources:
        return 0.0
    reliabilities = [SOURCE_RELIABILITY.get(s, 0.5) for s in skill_sources]
    # Use max reliability + bonus for multiple sources
    base = max(reliabilities)
    bonus = min(0.2, 0.1 * (len(skill_sources) - 1))
    return round(min(base + bonus, 1.0), 2)
