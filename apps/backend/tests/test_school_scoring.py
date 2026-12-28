import os
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.main import app
from app.services.official_school_import import load_0854_catalog
from app.services.school_scoring import RiskComponents, ScoreComponents, fit_score, risk_score, score_program

HEADERS = {"x-session-token": "test-token"}


def test_fit_and_risk_formulas_use_spec_weights() -> None:
    fit = fit_score(ScoreComponents(1, 1, 1, 1, 1, 1, 1, 1))
    assert fit == 1.0
    assert fit_score(ScoreComponents(0, 0, 0, 0, 0, 0, 0, 0)) == 0.0
    risk = risk_score(RiskComponents(1, 1, 1, 1, 1, 1))
    assert risk == 1.0


def test_region_match_only_applies_to_the_program_region() -> None:
    base = {
        "expected_score": 330, "target_regions": ["华南"], "tuition_limit": 20000,
        "requires_408": True, "tuition": 10000, "score_lines": [300, 305, 310],
        "enrollments": [30, 30, 30], "exemption_count": 2, "interview_weight": 0.3,
        "completeness": 0.9,
    }
    assert score_program(region="华南", **base)["fit_components"]["region_match"] == 1.0
    assert score_program(region="华东", **base)["fit_components"]["region_match"] == 0.45


def test_recommendation_is_deterministic_and_traceable() -> None:
    payload = {
        "target_regions": ["华南"], "major_code": "085404", "major_keyword": "计算机技术",
        "degree_type": "专硕", "study_mode": "全日制", "requires_408": True,
        "tuition_limit": 20000, "expected_score": 330, "risk_preference": "均衡",
        "exclude_school_ids": [], "data_year": 2026,
    }
    with TestClient(app) as client:
        first = client.post("/api/v1/school-recommendation", headers=HEADERS, json=payload)
        second = client.post("/api/v1/school-recommendation", headers=HEADERS, json=payload)
        assert first.status_code == 200
        assert first.json() == second.json()
        body = first.json()
        assert body["total"] > 0
        assert all(item["program_code"] == "085404" for item in body["items"])
        assert all(item["region_group"] == "华南" for item in body["items"])
        assert body["generated_by"] == "deterministic-v1"
        categories = {item["category"] for item in body["items"]}
        assert {"冲刺", "稳妥", "保底"}.issubset(categories)
        for item in body["items"]:
            assert item["demo_data"] is False
            assert item["latest"]["year"] == 2025
            assert item["latest"]["source_id"]
            assert "录取概率" not in item["disclaimer"]


def test_recommendation_can_search_by_school_name() -> None:
    payload = {
        "school_keyword": "海南大学", "major_code": "085404", "major_keyword": "计算机技术",
        "degree_type": "专硕", "study_mode": "全日制", "requires_408": True,
        "tuition_limit": 20000, "expected_score": 330, "risk_preference": "均衡",
        "exclude_school_ids": [], "data_year": 2026,
    }
    with TestClient(app) as client:
        response = client.post("/api/v1/school-recommendation", headers=HEADERS, json=payload)
        assert response.status_code == 200
        items = response.json()["items"]
        assert items
        assert {item["school_name"] for item in items} == {"海南大学"}


def test_compare_and_target_school_persist() -> None:
    with TestClient(app) as client:
        programs = client.get("/api/v1/programs", headers=HEADERS).json()
        current_id = client.get("/api/v1/target-school/impact", headers=HEADERS).json()["target_program_id"]
        ids = [program["id"] for program in programs if program["id"] != current_id][:2]
        compared = client.post("/api/v1/school-compare", headers=HEADERS, json={"program_ids": ids})
        assert compared.status_code == 200
        assert len(compared.json()["items"]) == 2
        target = client.post("/api/v1/target-school", headers=HEADERS, json={"program_id": ids[0]})
        assert target.status_code == 200
        assert target.json()["plan_impact"]["preview_required"] is True
        impact = client.get("/api/v1/target-school/impact", headers=HEADERS)
        assert impact.json()["target_program_id"] == ids[0]
