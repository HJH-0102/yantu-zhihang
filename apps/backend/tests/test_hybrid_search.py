from types import SimpleNamespace

from app.search import hybrid


def test_hybrid_search_rewards_chunks_found_by_both_channels(monkeypatch) -> None:
    shared_chunk = SimpleNamespace(id=1, page_number=3, heading_path_json=["递归"])
    lexical_only_chunk = SimpleNamespace(id=2, page_number=None, heading_path_json=[])
    document = SimpleNamespace(id=10)
    monkeypatch.setattr(hybrid, "search_chunks", lambda *args, **kwargs: [
        (lexical_only_chunk, document, -2.0),
        (shared_chunk, document, -3.0),
    ])
    monkeypatch.setattr(hybrid, "search_vector_chunks", lambda *args, **kwargs: [
        (shared_chunk, document, 0.8),
    ])

    results = hybrid.hybrid_search_chunks(object(), "快速排序递归边界")

    assert [chunk.id for chunk, _, _ in results] == [1, 2]


def test_hybrid_search_falls_back_to_fts_when_embedding_fails(monkeypatch) -> None:
    chunk = SimpleNamespace(id=1, page_number=None, heading_path_json=[])
    document = SimpleNamespace(id=10)
    monkeypatch.setattr(
        hybrid, "search_chunks", lambda *args, **kwargs: [(chunk, document, -1.0)]
    )

    def fail(*args, **kwargs):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(hybrid, "search_vector_chunks", fail)
    results = hybrid.hybrid_search_chunks(object(), "快速排序")
    assert len(results) == 1
    assert results[0][0].id == chunk.id
