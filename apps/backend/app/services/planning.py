from dataclasses import dataclass


def task_priority(
    *, knowledge_gap: float, exam_importance: float, prerequisite_readiness: float,
    wrong_frequency: float, forgetting_risk: float, target_school_relevance: float,
) -> float:
    value = (
        0.30 * knowledge_gap
        + 0.20 * exam_importance
        + 0.15 * prerequisite_readiness
        + 0.15 * wrong_frequency
        + 0.10 * forgetting_risk
        + 0.10 * target_school_relevance
    )
    return round(max(0.0, min(1.0, value)), 4)


@dataclass(frozen=True)
class PlannedItem:
    title: str
    estimated_minutes: int
    priority: float
    task_type: str
    course_name: str


def fit_to_capacity(items: list[PlannedItem], available_minutes: int) -> tuple[list[PlannedItem], int]:
    capacity = max(0, int(available_minutes * 0.85))
    selected: list[PlannedItem] = []
    used = 0
    for item in sorted(items, key=lambda value: value.priority, reverse=True):
        if used + item.estimated_minutes <= capacity:
            selected.append(item)
            used += item.estimated_minutes
    return selected, capacity - used

