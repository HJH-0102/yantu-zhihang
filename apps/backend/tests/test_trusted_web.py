import asyncio
from datetime import datetime, timezone

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models import School, WebResource
from app.search.providers import SearchResult
from app.services import trusted_web_search as service


def result(title: str, url: str) -> SearchResult:
    return SearchResult(
        title=title,
        url=url,
        excerpt=f"{title}的检索摘要",
        source_type="web",
        searched_at=datetime.now(timezone.utc).isoformat(),
        official=False,
        imported=False,
        source_id=0,
        page_number=None,
        heading_path=[],
    )


def isolated_session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    WebResource.__table__.create(engine)
    School.__table__.create(engine)
    return Session(engine)


def test_rule_intent_fallback_without_deepseek(monkeypatch) -> None:
    monkeypatch.setattr(service.get_settings(), "deepseek_api_key", "")
    classified = asyncio.run(service.classify_intent("北京大学计算机复试分数线"))
    assert classified["intent"] == "school"
    assert classified["method"] == "rule"


def test_knowledge_source_policy_allows_open_https_but_blocks_transport_and_download_risks() -> None:
    open_source = service.source_review_profile("https://example.com/quick-sort", "knowledge")
    assert open_source["allowed"] is True
    assert open_source["level"] == "open"
    assert service.source_review_profile("http://example.com/quick-sort", "knowledge")["allowed"] is False
    assert service.source_review_profile("https://127.0.0.1/notes", "knowledge")["allowed"] is False
    assert service.source_review_profile("https://example.com/setup.exe", "knowledge")["allowed"] is False
    assert service.source_review_profile("https://example.com:8443/notes", "knowledge")["allowed"] is False
    assert service.source_review_profile("https://example.com/admission", "school")["allowed"] is False


def test_trusted_search_hard_filters_unofficial_and_does_not_write_business_data(monkeypatch) -> None:
    candidates = [
        result("教育部招生政策", "https://www.moe.gov.cn/policy/1.html"),
        result("培训机构广告", "https://ads.example.com/course"),
    ]

    async def provider_search(_self, _query: str, _limit: int = 8):
        return candidates

    async def no_agent_restore(_query, _candidates):
        return set(), "deepseek_and_rules"

    async def classification(_query: str):
        return {"intent": "school", "label": "院校与招生", "confidence": .95, "method": "deepseek"}

    for provider in (service.BaiduSearchProvider, service.SoSearchProvider, service.SogouSearchProvider, service.BingRssSearchProvider):
        monkeypatch.setattr(provider, "search", provider_search)
    monkeypatch.setattr(service, "_agent_rejections", no_agent_restore)
    monkeypatch.setattr(service, "classify_intent", classification)

    with isolated_session() as db:
        payload = asyncio.run(service.trusted_web_search(db, "计算机招生政策", 8))
        assert [item["title"] for item in payload["items"]] == ["教育部招生政策"]
        assert payload["blocked_count"] == 1
        assert payload["items"][0]["route"].startswith("/browser/")
        assert db.scalar(select(func.count()).select_from(WebResource)) == 1
        assert db.scalar(select(func.count()).select_from(School)) == 0
        resource = db.scalar(select(WebResource))
        assert resource is not None
        assert resource.metadata_json["write_policy"] == "review_required"


def test_knowledge_search_keeps_curated_learning_sources_for_agent_review(monkeypatch) -> None:
    candidates = [
        result("二叉树基础概念 - 百度百科", "https://baike.baidu.com/item/二叉树"),
        result("二叉树遍历动画讲解", "https://www.bilibili.com/video/BV1example"),
        result("算法培训课程广告", "https://ads.example.com/tree-course"),
    ]

    async def provider_search(_self, _query: str, _limit: int = 8):
        return candidates

    async def reject_advertisement(_query, reviewed_candidates):
        rejected = {
            index for index, (item, _engine) in enumerate(reviewed_candidates)
            if "广告" in item.title
        }
        return rejected, "agent_and_rules"

    async def classification(_query: str):
        return {"intent": "knowledge", "label": "知识点", "confidence": .96, "method": "agent"}

    for provider in (service.BaiduSearchProvider, service.SoSearchProvider, service.SogouSearchProvider, service.BingRssSearchProvider):
        monkeypatch.setattr(provider, "search", provider_search)
    monkeypatch.setattr(service, "_agent_rejections", reject_advertisement)
    monkeypatch.setattr(service, "classify_intent", classification)

    with isolated_session() as db:
        payload = asyncio.run(service.trusted_web_search(db, "二叉树是什么", 8))
        assert [item["title"] for item in payload["items"]] == [
            "二叉树基础概念 - 百度百科",
            "二叉树遍历动画讲解",
        ]
        assert [item["badge"] for item in payload["items"]] == ["Agent 核验来源", "Agent 核验来源"]
        assert all(item["verification_status"] == "agent_screened" for item in payload["items"])
        assert payload["blocked_count"] == 1
        assert "来源分级" in payload["policy_label"]
        resources = db.scalars(select(WebResource).order_by(WebResource.credibility_score.desc())).all()
        assert [item.source_name for item in resources] == ["百度百科", "哔哩哔哩"]
        assert all(item.official is False for item in resources)


def test_agent_can_reject_but_cannot_add_candidates(monkeypatch) -> None:
    async def provider_search(_self, _query: str, _limit: int = 8):
        return [result("疑似聚合页", "https://news.example.edu.cn/collection")]

    async def reject_first(_query, _candidates):
        return {0}, "deepseek_and_rules"

    async def classification(_query: str):
        return {"intent": "document", "label": "资料", "confidence": .9, "method": "deepseek"}

    for provider in (service.BaiduSearchProvider, service.SoSearchProvider, service.SogouSearchProvider, service.BingRssSearchProvider):
        monkeypatch.setattr(provider, "search", provider_search)
    monkeypatch.setattr(service, "_agent_rejections", reject_first)
    monkeypatch.setattr(service, "classify_intent", classification)

    with isolated_session() as db:
        payload = asyncio.run(service.trusted_web_search(db, "考试大纲", 8))
        assert payload["items"] == []
        assert payload["blocked_count"] == 1
        assert db.scalar(select(func.count()).select_from(WebResource)) == 0
