import asyncio

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Notification, User, WebResource
from app.services import yanzhao_sync as service


def session_factory():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    User.__table__.create(engine)
    WebResource.__table__.create(engine)
    Notification.__table__.create(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as db:
        db.add(User(nickname="测试用户", demo_mode=False))
        db.commit()
    return factory


def test_sync_keeps_only_official_https_and_deduplicates(monkeypatch) -> None:
    factory = session_factory()

    async def discover(_limit: int = 8):
        return ([
            {"title": "高校招生公告", "url": "https://yz.chsi.com.cn/kyzx/test.html", "published_at": None},
            {"title": "广告网站", "url": "https://ads.example.com/post", "published_at": None},
            {"title": "非加密链接", "url": "http://yz.chsi.com.cn/unsafe", "published_at": None},
        ], "page-hash")

    monkeypatch.setattr(service, "SessionLocal", factory)
    monkeypatch.setattr(service, "discover_yanzhao_notices", discover)

    first = asyncio.run(service.sync_yanzhao_notifications())
    second = asyncio.run(service.sync_yanzhao_notifications())
    assert first["created"] == 6
    assert second["created"] == 0
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Notification)) == 6
        urls = set(db.scalars(select(WebResource.url)).all())
        assert "https://yz.chsi.com.cn/kyzx/test.html" in urls
        assert all("example.com" not in url for url in urls)
        assert all(url.startswith("https://") for url in urls)


def test_network_failure_uses_verified_fallback(monkeypatch) -> None:
    factory = session_factory()

    async def fail(_limit: int = 8):
        raise RuntimeError("offline")

    monkeypatch.setattr(service, "SessionLocal", factory)
    monkeypatch.setattr(service, "discover_yanzhao_notices", fail)
    payload = asyncio.run(service.sync_yanzhao_notifications())
    assert payload["status"] == "completed"
    assert payload["source"] == "fallback"
    assert payload["created"] == len(service.FALLBACK_NOTICES)
    with factory() as db:
        rows = db.scalars(select(WebResource)).all()
        assert len(rows) == len(service.FALLBACK_NOTICES)
        assert all(row.official and row.source_domain.endswith("chsi.com.cn") for row in rows)
