"""
provenance.py — Track the origin of every field value.

Provenance records answer *"where did this value come from?"* for each
field in the final merged profile.  Every provenance entry contains:

  * ``field``  — the canonical field name.
  * ``source`` — the source identifier (e.g. ``"resume"``, ``"recruiter_csv"``).
  * ``method`` — how the value was determined:
      - ``"direct"``  — taken as-is from the source.
      - ``"merged"``  — combined from multiple sources (e.g. skills union).
      - ``"inferred"`` — computed/derived (e.g. years_experience from dates).
      - ``"priority"`` — chosen via source-priority conflict resolution.
"""

from __future__ import annotations

from typing import Any, Dict, List


def make_provenance(
    field: str,
    source: str,
    method: str = "direct",
) -> Dict[str, str]:
    """Create a single provenance record."""
    return {
        "field": field,
        "source": source,
        "method": method,
    }


def build_provenance_list(
    merged: Dict[str, Any],
    source_map: Dict[str, str],
) -> List[Dict[str, str]]:
    """Build the full provenance list for a merged candidate profile.

    ``source_map`` is a dict mapping each canonical field name to the source
    identifier that *won* during merge (e.g. ``{"full_name": "resume"}``).
    Fields that were combined from multiple sources get ``method="merged"``.
    """
    provenance: List[Dict[str, str]] = []
    for field, source in source_map.items():
        method = "merged" if isinstance(source, list) else "direct"
        if isinstance(source, list):
            # Multiple sources contributed (e.g. skills, emails)
            for s in source:
                provenance.append(make_provenance(field, s, "merged"))
        else:
            provenance.append(make_provenance(field, source, "priority"))
    return provenance
