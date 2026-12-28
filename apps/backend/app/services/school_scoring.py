from dataclasses import asdict, dataclass
from statistics import pstdev


@dataclass(frozen=True)
class ScoreComponents:
    score_match: float
    subject_match: float
    major_match: float
    region_match: float
    tuition_match: float
    enrollment_stability: float
    user_preference: float
    data_completeness: float


@dataclass(frozen=True)
class RiskComponents:
    score_gap_risk: float
    enrollment_volatility: float
    recommendation_exemption_risk: float
    interview_elimination_risk: float
    subject_change_risk: float
    data_uncertainty: float


def clamp(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 4)


def fit_score(components: ScoreComponents) -> float:
    return clamp(
        0.25 * components.score_match
        + 0.15 * components.subject_match
        + 0.15 * components.major_match
        + 0.10 * components.region_match
        + 0.10 * components.tuition_match
        + 0.10 * components.enrollment_stability
        + 0.10 * components.user_preference
        + 0.05 * components.data_completeness
    )


def risk_score(components: RiskComponents) -> float:
    return clamp(
        0.30 * components.score_gap_risk
        + 0.20 * components.enrollment_volatility
        + 0.15 * components.recommendation_exemption_risk
        + 0.15 * components.interview_elimination_risk
        + 0.10 * components.subject_change_risk
        + 0.10 * components.data_uncertainty
    )


def score_program(
    *, expected_score: int, target_regions: list[str], tuition_limit: int,
    requires_408: bool, region: str, tuition: int, score_lines: list[int],
    enrollments: list[int], exemption_count: int, interview_weight: float,
    completeness: float, degree_match: bool = True,
) -> dict[str, object]:
    latest_line = score_lines[-1]
    score_gap = expected_score - latest_line
    score_match = clamp(0.72 + score_gap / 100) if score_gap >= 0 else clamp(0.72 + score_gap / 45)
    enrollment_cv = pstdev(enrollments) / max(1, sum(enrollments) / len(enrollments))
    enrollment_stability = clamp(1 - enrollment_cv * 2)
    components = ScoreComponents(
        score_match=score_match,
        subject_match=1.0 if requires_408 else 0.65,
        major_match=1.0,
        region_match=1.0 if region in target_regions else 0.45,
        tuition_match=1.0 if tuition <= tuition_limit else clamp(1 - (tuition - tuition_limit) / max(1, tuition_limit)),
        enrollment_stability=enrollment_stability,
        user_preference=0.95 if degree_match else 0.65,
        data_completeness=completeness,
    )
    risk_components = RiskComponents(
        score_gap_risk=clamp((latest_line + 20 - expected_score) / 40),
        enrollment_volatility=clamp(enrollment_cv * 3),
        recommendation_exemption_risk=clamp(exemption_count / max(1, enrollments[-1])),
        interview_elimination_risk=clamp((interview_weight - 0.25) / 0.35),
        subject_change_risk=0.08,
        data_uncertainty=clamp(1 - completeness),
    )
    fit = fit_score(components)
    risk = risk_score(risk_components)
    if fit < 0.63:
        category = "不建议"
    elif expected_score < latest_line + 5 or risk >= 0.42:
        category = "冲刺"
    elif expected_score >= latest_line + 20 and risk < 0.25:
        category = "保底"
    else:
        category = "稳妥"
    return {
        "fit_score": fit,
        "risk_score": risk,
        "category": category,
        "fit_components": asdict(components),
        "risk_components": asdict(risk_components),
        "suggested_score": latest_line + 15,
    }
