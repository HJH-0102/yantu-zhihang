import os
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.main import app
from app.services.official_school_import import load_0854_catalog


HEADERS = {"x-session-token": "test-token"}


def test_0854_catalog_filters_before_scoring_and_survives_demo_reset() -> None:
    catalog = load_0854_catalog()
    target = next(item for item in catalog["programs"] if item["code"] == "085412")
    expected_schools = {item["school_name"] for item in target["schools"]}

    with TestClient(app) as client:
        directory = client.get(
            "/api/v1/schools",
            headers=HEADERS,
            params={"major_code": "085412", "page_size": 100},
        )
        assert directory.status_code == 200
        assert directory.json()["total"] == len(expected_schools)
        assert {item["name"] for item in directory.json()["items"]} == expected_schools
        assert all(
            item["programs"] and {program["code"] for program in item["programs"]} == {"085412"}
            for item in directory.json()["items"]
        )

        recommendation = client.post(
            "/api/v1/school-recommendation",
            headers=HEADERS,
            json={
                "target_regions": ["华东", "华南"],
                "school_keyword": "",
                "major_code": "085412",
                "major_keyword": "网络与信息安全",
                "degree_type": "专硕",
                "study_mode": "全日制",
                "requires_408": True,
                "tuition_limit": 30000,
                "expected_score": 330,
                "risk_preference": "均衡",
                "exclude_school_ids": [],
                "data_year": 2025,
            },
        )
        assert recommendation.status_code == 200
        assert recommendation.json()["items"]
        assert all(item["program_code"] == "085412" for item in recommendation.json()["items"])
        assert {item["school_name"] for item in recommendation.json()["items"]} <= expected_schools
        assert all(item["region_group"] in {"华东", "华南"} for item in recommendation.json()["items"])

        lower_score = client.post(
            "/api/v1/school-recommendation",
            headers=HEADERS,
            json={
                "target_regions": [], "school_keyword": "", "major_code": "085412",
                "major_keyword": "计算机技术", "degree_type": "专硕", "study_mode": "全日制",
                "requires_408": True, "tuition_limit": 0, "expected_score": 250,
                "risk_preference": "保守", "exclude_school_ids": [], "data_year": 2025,
            },
        )
        assert lower_score.status_code == 200
        assert lower_score.json()["items"]
        assert all(item["program_code"] == "085412" for item in lower_score.json()["items"])
        assert {item["school_name"] for item in lower_score.json()["items"]} <= expected_schools

        reset = client.post("/api/v1/system/reset-demo", headers=HEADERS)
        assert reset.status_code == 200
        restored = client.get(
            "/api/v1/schools",
            headers=HEADERS,
            params={"major_code": "085412", "page_size": 100},
        )
        assert restored.status_code == 200
        assert restored.json()["total"] == len(expected_schools)
