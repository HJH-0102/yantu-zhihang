import os
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient
from openpyxl import Workbook
import numpy as np
import pytest
from sqlalchemy import select

from app.db.session import SessionLocal
from app.importers.parser import chunk_blocks, parse_file
from app.main import app
from app.ai.local_embeddings import MODEL_DIMENSION, MODEL_FINGERPRINT, local_embedding_available, local_embeddings
from app.search import vector_index
from app.models import DocumentChunk
from app.services.open_textbook import TEXTBOOKS, textbook_path
from app.search.vector_index import documents_needing_vector_index, index_document_vectors

HEADERS = {"x-session-token": "test-token"}
ROOT = Path(__file__).resolve().parents[3]


def test_markdown_and_xlsx_parser_produce_blocks(tmp_path: Path) -> None:
    markdown = ROOT / "apps" / "desktop" / "public" / "demo" / "数据结构讲义.md"
    blocks = parse_file(markdown)
    chunks = chunk_blocks(blocks, max_chars=120)
    assert len(blocks) >= 2
    assert any("快速排序" in text for text, _, _ in chunks)

    workbook = tmp_path / "schools.xlsx"
    sample = Workbook()
    sheet = sample.active
    sheet.append(["school", "program", "score_line"])
    sheet.append(["示例院校甲", "计算机技术", 320])
    sheet.append(["示例院校乙", "软件工程", 315])
    sheet.append(["示例院校丙", "人工智能", 310])
    sample.save(workbook)
    workbook_blocks = parse_file(workbook)
    assert len(workbook_blocks) == 1
    assert any("score_line" in text for text, _, _ in workbook_blocks)


def test_structured_chunking_uses_chinese_soft_boundaries_and_overlap() -> None:
    first = "第一段说明快速排序的基本思想。" * 5
    second = "第二段说明递归边界与分区过程。" * 5
    chunks = chunk_blocks([(f"{first}\n\n{second}", 3, ["快速排序"])], max_chars=120, overlap=18)
    assert len(chunks) >= 2
    assert all(len(text) <= 120 for text, _, _ in chunks)
    assert all(page == 3 and headings == ["快速排序"] for _, page, headings in chunks)
    first_chunk, second_chunk = chunks[0][0], chunks[1][0]
    assert any(first_chunk[index : index + 8] in second_chunk for index in range(max(0, len(first_chunk) - 24), len(first_chunk) - 7))
    assert second_chunk[0] not in "，。！？；：、,.!?:;"


def test_document_import_indexes_and_returns_citations(monkeypatch: pytest.MonkeyPatch) -> None:
    if not local_embedding_available():
        # Exercise the indexing pipeline without shipping model weights.
        monkeypatch.setattr(vector_index, "local_embedding_available", lambda: True)
        def fixture_embeddings(texts: list[str]) -> np.ndarray:
            vectors = np.zeros((len(texts), MODEL_DIMENSION), dtype=np.float32)
            vectors[:, 0] = 1.0
            return vectors
        monkeypatch.setattr(local_embeddings, "embed", fixture_embeddings)
    content = "# 快速排序导入测试\n\n递归边界是快速排序实现的关键。本讲义用紫金枢轴标记分区点。"
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/documents/import", headers=HEADERS,
            files={"file": ("测试讲义.md", content.encode("utf-8"), "text/markdown")},
            data={"document_type": "讲义", "course_id": "1"},
        )
        assert response.status_code == 200
        document_id = response.json()["document_id"]
        chunks = client.get(f"/api/v1/documents/{document_id}/chunks", headers=HEADERS)
        assert chunks.status_code == 200
        assert chunks.json()
        document = client.get(f"/api/v1/documents/{document_id}", headers=HEADERS).json()
        assert document["index_status"] == "completed"
        assert document["metadata"]["search_index_backend"] == "sqlite_fts5_cjk_v1"
        assert document["metadata"]["vector_index_status"] == "completed"
        assert document["metadata"]["embedding_dimension"] == MODEL_DIMENSION
        assert document["metadata"]["embedding_fingerprint"] == MODEL_FINGERPRINT
        artifact_dir = Path(os.environ["YANTU_DATA_DIR"]) / document["metadata"]["parsed_artifact_dir"]
        assert {"content.md", "metadata.json", "artifact.json", "semantic-units.jsonl"}.issubset(
            path.name for path in artifact_dir.iterdir()
        )
        with SessionLocal() as db:
            stored_chunks = list(db.scalars(
                select(DocumentChunk).where(DocumentChunk.document_id == document_id)
            ).all())
            assert stored_chunks and all(
                chunk.vector_id == f"{MODEL_FINGERPRINT}:{chunk.id}" for chunk in stored_chunks
            )
            vector_rows = db.connection().exec_driver_sql(
                "select dimension, fingerprint, length(vector) from document_chunk_vectors "
                "where document_id = ?",
                (document_id,),
            ).all()
            assert len(vector_rows) == len(stored_chunks)
            assert all(
                dimension == MODEL_DIMENSION
                and fingerprint == MODEL_FINGERPRINT
                and byte_count == MODEL_DIMENSION * 4
                for dimension, fingerprint, byte_count in vector_rows
            )
            db.connection().exec_driver_sql(
                "update document_chunk_vectors set fingerprint = 'stale' "
                "where chunk_id = ?", (stored_chunks[0].id,),
            )
            assert document_id in documents_needing_vector_index(db)
            assert index_document_vectors(db, document_id) == len(stored_chunks)
            assert document_id not in documents_needing_vector_index(db)
            db.commit()
        ingestion_run_id = document["metadata"]["ingestion_run_id"]
        trace = client.get(f"/api/v1/ai/runs/{ingestion_run_id}", headers=HEADERS)
        assert trace.status_code == 200
        assert trace.json()["run"]["task_type"] == "document_ingestion"
        assert trace.json()["run"]["status"] == "completed"
        agent_names = {step["agent_name"] for step in trace.json()["steps"]}
        assert {
            "DocumentIntakeAgent", "DocumentParseAgent", "DocumentChunkingAgent",
            "DocumentIndexAgent", "DocumentSegmentationAgent", "CurriculumRoutingAgent",
            "ChapterSummaryAgent", "VerificationAgent",
        }.issubset(agent_names)
        result = client.get("/api/v1/search", headers=HEADERS, params={"q": "紫金枢轴标记", "course_id": "1", "limit": 10})
        assert result.status_code == 200
        assert any(
            hit["source_type"] == "local_knowledge_base" and hit["source_id"] == document_id
            for hit in result.json()
        )

        deleted = client.delete(f"/api/v1/documents/{document_id}", headers=HEADERS)
        assert deleted.status_code == 200
        with SessionLocal() as db:
            assert db.connection().exec_driver_sql(
                "select count(*) from document_chunk_vectors where document_id = ?",
                (document_id,),
            ).scalar_one() == 0


@pytest.mark.skipif(not all(textbook_path(spec.filename).is_file() for spec in TEXTBOOKS), reason="Optional third-party textbook files are not distributed")
def test_open_textbook_is_indexed_for_data_structure_workspace() -> None:
    with TestClient(app) as client:
        courses = client.get("/api/v1/courses", headers=HEADERS).json()
        course = next(item for item in courses if item["name"] == "数据结构")
        documents = client.get(
            "/api/v1/documents", headers=HEADERS, params={"search": "开源教材"},
        ).json()["items"]
        textbook = next(item for item in documents if item["course_id"] == course["id"])
        detail = client.get(f"/api/v1/documents/{textbook['id']}", headers=HEADERS).json()
        assert detail["metadata"]["license"] == "CC BY-NC-SA 4.0"
        assert detail["metadata"]["source_url"] == "https://github.com/krahets/hello-algo"

        result = client.get(
            "/api/v1/search", headers=HEADERS,
            params={"q": "快速排序", "course_id": course["id"], "limit": 5},
        )
        assert result.status_code == 200
        assert result.json()
        textbook_hits = [item for item in result.json() if item["document_id"] == textbook["id"]]
        assert textbook_hits
        assert any("快速排序" in item["excerpt"] for item in textbook_hits)
        assert all(item["source_url"] == "https://github.com/krahets/hello-algo" for item in textbook_hits)

        all_documents = client.get(
            "/api/v1/documents", headers=HEADERS, params={"page_size": 100},
        ).json()["items"]
        supplement = next(item for item in all_documents if "OI Wiki" in item["title"])
        supplement_detail = client.get(
            f"/api/v1/documents/{supplement['id']}", headers=HEADERS,
        ).json()
        assert supplement_detail["metadata"]["license"] == "CC BY-SA 4.0 + SATA"
        assert supplement_detail["metadata"]["source_url"] == "https://github.com/OI-wiki/OI-wiki"

        supplement_result = client.get(
            "/api/v1/search", headers=HEADERS,
            params={"q": "并查集 路径压缩", "course_id": course["id"], "limit": 10},
        )
        assert supplement_result.status_code == 200
        supplement_hits = [
            item for item in supplement_result.json()
            if item["document_id"] == supplement["id"]
        ]
        assert supplement_hits
        assert any("并查集" in item["excerpt"] for item in supplement_hits)
        assert all(item["source_url"] == "https://github.com/OI-wiki/OI-wiki" for item in supplement_hits)


def test_one_document_routes_semantic_sections_into_multiple_408_courses() -> None:
    content = """# 408 跨课程复习摘录

## Cache 与主存映射

Cache 命中率、组相联映射和替换策略属于存储系统的重要内容。

## TCP 可靠传输

TCP 通过序号、确认、超时重传和滑动窗口实现可靠传输。
"""
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/documents/import", headers=HEADERS,
            files={"file": ("跨课程归并测试.md", content.encode("utf-8"), "text/markdown")},
            data={"document_type": "教材"},
        )
        assert response.status_code == 200
        document_id = response.json()["document_id"]
        document = client.get(f"/api/v1/documents/{document_id}", headers=HEADERS).json()
        metadata = document["metadata"]
        routes = metadata["curriculum_routes"]
        assert {item["course"] for item in routes} >= {"计算机组成原理", "计算机网络"}
        assert metadata["curriculum_routing_version"] == 2
        assert len(metadata["agent_summary_document_ids"]) >= 2

        tasks = client.get("/api/v1/import-tasks", headers=HEADERS).json()
        task = next(item for item in tasks if item["document_id"] == document_id)
        assert task["extraction_progress"] == 100
        assert task["extraction_status"] in {"completed", "partial"}

        derived = client.get(
            "/api/v1/documents", headers=HEADERS, params={"search": "跨课程归并测试"},
        ).json()["items"]
        derived_courses = {item["course_id"] for item in derived if item["document_type"] == "Agent归并讲义"}
        assert len(derived_courses) >= 2


def test_courses_graph_formulas_and_note_autosave_api() -> None:
    with TestClient(app) as client:
        courses = client.get("/api/v1/courses", headers=HEADERS)
        assert courses.status_code == 200
        assert len(courses.json()) >= 4
        course = courses.json()[0]
        assert course["knowledge_point_count"] == 20
        curriculum = client.get(
            f"/api/v1/courses/{course['id']}/curriculum", headers=HEADERS,
        )
        assert curriculum.status_code == 200
        assert curriculum.json()["units"]
        assert all(
            unit["lesson_count"] > 0
            and unit["question_count"] > 0
            and all(lesson["question_count"] > 0 for lesson in unit["lessons"])
            for unit in curriculum.json()["units"]
        )
        graph = client.get(f"/api/v1/courses/{course['id']}/knowledge-graph", headers=HEADERS)
        assert graph.status_code == 200
        assert len(graph.json()["nodes"]) == 20
        assert graph.json()["edges"]
        assert all(isinstance(node["point_id"], int) for node in graph.json()["nodes"])
        formulas = client.get("/api/v1/formula-cards", headers=HEADERS)
        assert len(formulas.json()) >= 20
        formula = formulas.json()[0]
        updated = client.put(f"/api/v1/formula-cards/{formula['id']}", headers=HEADERS, json={
            "course_id": formula["course_id"], "chapter_id": formula["chapter_id"],
            "knowledge_point_id": formula["knowledge_point_id"],
            "title": formula["title"] + "（已校对）", "latex": formula["latex"],
            "explanation": formula["explanation"], "conditions": formula["conditions"],
            "common_mistakes": formula["common_mistakes"],
        })
        assert updated.status_code == 200
        assert updated.json()["title"].endswith("（已校对）")
        scheduled = client.post(f"/api/v1/formula-cards/{formula['id']}/schedule", headers=HEADERS)
        assert scheduled.status_code == 200
        repeated = client.post(f"/api/v1/formula-cards/{formula['id']}/schedule", headers=HEADERS)
        assert repeated.json()["status"] == "already_scheduled"
        notes = client.get(f"/api/v1/courses/{course['id']}/notes", headers=HEADERS).json()
        assert notes
        saved = client.put(
            f"/api/v1/notes/{notes[0]['id']}", headers=HEADERS,
            json={"title": notes[0]["title"], "content_markdown": "# 已自动保存"},
        )
        assert saved.status_code == 200
        assert saved.json()["content_markdown"] == "# 已自动保存"
