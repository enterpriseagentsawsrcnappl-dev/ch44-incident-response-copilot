"""Cause analyser: a deterministic scorer over log patterns and alarm names.

It proposes up to three causes, each with the evidence that supports it. No LLM adapter is included, so
the replay score is reproducible. A model could reword the summary later; it would not choose the causes.
"""

from __future__ import annotations

from typing import Any

from app.seed import CAUSES


def score_causes(logs: list[dict[str, Any]], alarms: list[str], max_causes: int) -> list[dict[str, Any]]:
    """Rank causes by matching log lines and alarm names. Returns up to max_causes with their evidence."""
    ranked = []
    for cause_id, spec in CAUSES.items():
        evidence = [f"log: {entry['line']}" for entry in logs
                    if any(p in entry["line"].lower() for p in spec["patterns"])]
        evidence += [f"alarm: {name}" for name in alarms if spec["alarm"] in name]
        if evidence:
            ranked.append({"cause_id": cause_id, "title": spec["title"], "score": len(evidence),
                           "evidence": evidence, "proposed_action": spec["action"]})
    ranked.sort(key=lambda c: (-c["score"], c["cause_id"]))
    return ranked[:max_causes]
