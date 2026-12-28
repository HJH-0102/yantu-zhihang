from fastapi.testclient import TestClient

from app.main import app
from app.services.official_school_import import catalog_offering_pairs, load_0854_catalog


HEADERS = {"x-session-token": "test-token"}


def test_all_second_round_double_first_class_schools_are_available() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/schools",
            headers=HEADERS,
            params={"page": 1, "page_size": 100},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 147
        names = {item["name"] for item in body["items"]}
        assert "北京大学" in names

        last_page = client.get(
            "/api/v1/schools",
            headers=HEADERS,
            params={"page": 2, "page_size": 100},
        ).json()
        all_names = names | {item["name"] for item in last_page["items"]}
        assert "空军军医大学" in all_names
        assert not all_names & {"南海科技大学", "珠江工业大学", "海滨信息大学"}

        audited_school = next(
            item["school_name"]
            for program in load_0854_catalog()["programs"]
            if program["code"] == "085404"
            for item in program["schools"]
        )
        programs = client.get(
            "/api/v1/programs",
            headers=HEADERS,
            params={"search": audited_school},
        ).json()
        assert any(item["school_name"] == audited_school and item["program_code"] == "085404" for item in programs)
        assert all((item["school_name"], item["program_code"]) in catalog_offering_pairs() for item in programs)
        assert all(len(item["yearly_records"]) == 3 for item in programs)
