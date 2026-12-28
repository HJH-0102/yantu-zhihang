from app.services.evidence_service import retrieval_required, select_final_citations


def test_retrieval_skips_greetings_but_keeps_learning_questions() -> None:
    assert retrieval_required("你好", "chat", "assistant") is False
    assert retrieval_required("解释快速排序的递归边界", "chat", "assistant") is True
    assert retrieval_required("模拟复试", "interview", "assistant") is False


def test_final_citations_are_deduplicated_and_internal_context_is_removed() -> None:
    candidates = [
        {
            "source_id": 8,
            "document_name": "数据结构讲义",
            "page_number": 12,
            "heading_path": ["排序", "快速排序"],
            "excerpt": "快速排序需要正确设置递归边界。",
            "context_excerpt": "不应进入最终接口的大段全文",
            "source_type": "local_knowledge_base",
            "citation_kind": "full_document_read",
        },
        {
            "source_id": 8,
            "document_name": "数据结构讲义",
            "page_number": 12,
            "heading_path": ["排序", "快速排序"],
            "excerpt": "重复候选",
            "source_type": "local_knowledge_base",
        },
    ]
    result = select_final_citations(
        candidates, query="快速排序递归边界", content="需要检查快速排序的终止条件。"
    )
    assert len(result) == 1
    assert result[0]["source_id"] == 8
    assert "context_excerpt" not in result[0]
