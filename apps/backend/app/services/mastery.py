from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


HINT_FACTORS = {0: 1.0, 1: 0.9, 2: 0.75, 3: 0.55, 4: 0.3}


def answer_quality(
    *, correct_score: float, difficulty_factor: float = 1.0,
    time_factor: float = 1.0, hint_level: int = 0,
) -> float:
    hint_factor = HINT_FACTORS.get(max(0, min(4, hint_level)), 0.3)
    return round(max(0.0, min(1.2, correct_score * difficulty_factor * time_factor * hint_factor)), 4)


def update_mastery(old_mastery: float, quality: float, correct: bool) -> float:
    updated = old_mastery * 0.75 + quality * 0.25
    if not correct:
        updated = max(old_mastery - 0.15, updated)
    return round(max(0.0, min(1.0, updated)), 4)


def review_interval_days(mastery: float, consecutive_passes: int = 0) -> int:
    if mastery < 0.4:
        days = 1
    elif mastery < 0.6:
        days = 3
    elif mastery <= 0.8:
        days = 7
    else:
        days = 14
    if consecutive_passes >= 2:
        days = round(days * 1.5)
    return days


def next_review(mastery: float, consecutive_passes: int = 0) -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=review_interval_days(mastery, consecutive_passes))


def forgetting_risk(days_since_review: int, review_interval: int) -> float:
    return round(days_since_review / max(1, review_interval), 4)

