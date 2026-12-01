from __future__ import annotations

import math
from datetime import UTC, datetime

from signal_stack.domain.value_objects import (
    ImpactType,
    PriorityBreakdown,
    SignalScores,
    UrgencyLevel,
)

PRIORITY_WEIGHTS: dict[str, float] = {
    "relevance": 0.30,
    "impact": 0.20,
    "urgency": 0.20,
    "source_credibility": 0.12,
    "recency": 0.10,
    "novelty": 0.08,
}

_URGENCY_VALUE: dict[UrgencyLevel, float] = {
    UrgencyLevel.HIGH: 1.0,
    UrgencyLevel.MEDIUM: 0.6,
    UrgencyLevel.LOW: 0.25,
}


def compute_priority(
    *,
    scores: SignalScores,
    impact_type: ImpactType,
    urgency: UrgencyLevel,
    reference_time: datetime,
    now: datetime | None = None,
    max_existing_similarity: float = 0.0,
) -> tuple[float, PriorityBreakdown]:
    current = now or datetime.now(UTC)
    ref = reference_time if reference_time.tzinfo else reference_time.replace(tzinfo=UTC)
    age_days = max(0.0, (current - ref).total_seconds() / 86400.0)

    urgency_val = _URGENCY_VALUE[urgency]
    if impact_type == ImpactType.NEUTRAL:
        impact_val = 0.25
    elif urgency == UrgencyLevel.HIGH:
        impact_val = 1.0
    elif urgency == UrgencyLevel.MEDIUM:
        impact_val = 0.8
    else:
        impact_val = 0.55

    recency_val = math.exp(-age_days / 14.0)
    novelty_val = max(0.0, min(1.0, 1.0 - max(0.0, max_existing_similarity)))

    rel_comp = round(scores.strategic_relevance * PRIORITY_WEIGHTS["relevance"], 4)
    imp_comp = round(impact_val * PRIORITY_WEIGHTS["impact"], 4)
    urg_comp = round(urgency_val * PRIORITY_WEIGHTS["urgency"], 4)
    cred_comp = round(scores.source_reliability * PRIORITY_WEIGHTS["source_credibility"], 4)
    rec_comp = round(recency_val * PRIORITY_WEIGHTS["recency"], 4)
    nov_comp = round(novelty_val * PRIORITY_WEIGHTS["novelty"], 4)

    total = round(rel_comp + imp_comp + urg_comp + cred_comp + rec_comp + nov_comp, 4)

    drivers: list[str] = []
    if scores.strategic_relevance >= 0.7:
        drivers.append(f"strong strategic relevance ({scores.strategic_relevance:.2f})")
    if urgency == UrgencyLevel.HIGH:
        drivers.append("high urgency")
    if impact_type != ImpactType.NEUTRAL:
        drivers.append(f"direct {impact_type}")
    if scores.source_reliability >= 0.75:
        drivers.append(f"reliable source ({scores.source_reliability:.2f})")
    if novelty_val >= 0.8:
        drivers.append("novel development")
    if age_days > 14:
        drivers.append(f"aged {int(age_days)}d (recency decay applied)")

    explanation = (
        "Ranked by " + ", ".join(drivers) + "."
        if drivers
        else "Weighted sum across relevance, impact, urgency, credibility, recency, and novelty."
    )

    return total, PriorityBreakdown(
        relevance_component=rel_comp,
        impact_component=imp_comp,
        urgency_component=urg_comp,
        credibility_component=cred_comp,
        recency_component=rec_comp,
        novelty_component=nov_comp,
        weights=dict(PRIORITY_WEIGHTS),
        explanation=explanation,
    )
