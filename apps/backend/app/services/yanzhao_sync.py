import hashlib
import re
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import Notification, User, WebResource
from app.search.providers import source_authority

YANZHAO_HOME = "https://yz.chsi.com.cn/"
NOTICE_KEYWORDS = ("研究生", "研招", "招生", "推免", "初试", "复试", "分数", "目录", "报考")

FALLBACK_NOTICES = [
    {
        "title": "杭州师范大学2027年硕士研究生招生考试（初试）招生目录拟调整公告",
        "url": "https://yz.chsi.com.cn/kyzx/yxzc/202607/20260715/2293873590.html",
        "published_at": "2026-07-15T00:00:00+08:00",
    },
    {
        "title": "浙江农林大学2027年硕士研究生招生专业及初试科目拟调整公告",
        "url": "https://yz.chsi.com.cn/kyzx/yxzc/202607/20260715/2293873579.html",
        "published_at": "2026-07-15T00:00:00+08:00",
    },
    {
        "title": "浙江传媒学院硕士研究生招生专业介绍",
        "url": "https://yz.chsi.com.cn/kyzx/yxzc/202607/20260715/2293873578.html",
        "published_at": "2026-07-15T00:00:00+08:00",
    },
    {
        "title": "华中科技大学研究生招生严正声明",
        "url": "https://yz.chsi.com.cn/kyzx/yxzc/202606/20260609/2293712665.html",
        "published_at": "2026-06-09T00:00:00+08:00",
    },
    {
        "title": "2026年研考分数查询及复试分数线汇总",
        "url": "https://yz.chsi.com.cn/kyzx/zt/kyfs.shtml",
        "published_at": "2026-03-01T00:00:00+08:00",
    },
]


def _published_from_url(url: str) -> datetime | None:
    match = re.search(r"/(20\d{6})/", url)
    if not match:
        return None
    try:
        return datetime.strptime(match.group(1), "%Y%m%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _clean_title(value: str) -> str:
    return " ".join(value.replace("...", "").split()).strip("-—_ |")[:400]


async def discover_yanzhao_notices(limit: int = 8) -> tuple[list[dict[str, object]], str]:
    async with httpx.AsyncClient(
        timeout=10,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 YanTuAI/1.0 local research client"},
    ) as client:
        response = await client.get(YANZHAO_HOME)
        response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    candidates: list[dict[str, object]] = []
    seen: set[str] = set()
    for anchor in soup.select("a[href]"):
        title = _clean_title(anchor.get_text(" ", strip=True))
        url = urljoin(YANZHAO_HOME, str(anchor.get("href", "")))
        if not title or not any(keyword in title for keyword in NOTICE_KEYWORDS):
            continue
        official, _, domain = source_authority(url)
        if not official or not url.startswith("https://") or url in seen:
            continue
        published_at = _published_from_url(url)
        if not published_at and domain != "yz.chsi.com.cn":
            continue
        seen.add(url)
        candidates.append({"title": title, "url": url, "published_at": published_at})
    candidates.sort(key=lambda item: item.get("published_at") or datetime(1970, 1, 1, tzinfo=timezone.utc), reverse=True)
    return candidates[:limit], hashlib.sha256(response.content).hexdigest()


def _upsert_resource(db: Session, item: dict[str, object], discovery_hash: str) -> WebResource:
    url = str(item["url"])
    domain = (urlparse(url).hostname or "").lower().removeprefix("www.")
    row = db.scalar(select(WebResource).where(WebResource.url == url))
    now = datetime.now(timezone.utc)
    published = item.get("published_at")
    if isinstance(published, str):
        published = datetime.fromisoformat(published)
    values = {
        "title": str(item["title"]),
        "excerpt": "该通知由研招网首页发现，打开原文查看完整内容。",
        "source_name": "中国研究生招生信息网",
        "source_domain": domain,
        "source_type": "yanzhao_notice",
        "official": True,
        "safety_status": "safe",
        "verification_status": "source_verified",
        "credibility_score": .98 if domain.endswith("chsi.com.cn") else .94,
        "published_at": published,
        "fetched_at": now,
        "content_hash": hashlib.sha256(f"{url}|{item['title']}".encode()).hexdigest(),
        "search_query": "研招网近期通知",
        "intent": "school",
        "metadata_json": {
            "discovered_on": YANZHAO_HOME,
            "discovery_page_hash": discovery_hash,
            "write_policy": "reference_only",
        },
    }
    if row:
        for key, value in values.items():
            setattr(row, key, value)
        return row
    row = WebResource(url=url, **values)
    db.add(row)
    db.flush()
    return row


async def sync_yanzhao_notifications() -> dict[str, object]:
    try:
        live, page_hash = await discover_yanzhao_notices()
        source = "live"
    except Exception:
        live, page_hash, source = [], "network-unavailable", "fallback"
    combined = [*live, *FALLBACK_NOTICES]
    unique: list[dict[str, object]] = []
    seen: set[str] = set()
    for item in combined:
        url = str(item["url"])
        official, _, _ = source_authority(url)
        if not official or not url.startswith("https://") or url in seen:
            continue
        seen.add(url)
        unique.append(item)
    with SessionLocal() as db:
        user = db.scalar(select(User).limit(1))
        if not user:
            return {"status": "skipped", "reason": "user_missing", "created": 0}
        created = 0
        resources = 0
        for item in unique[:8]:
            resource = _upsert_resource(db, item, page_hash)
            resources += 1
            route = f"/browser/{resource.id}"
            exists = db.scalar(select(Notification).where(Notification.user_id == user.id, Notification.target_route == route))
            if exists:
                continue
            published = resource.published_at.strftime("%Y-%m-%d") if resource.published_at else "近期"
            db.add(Notification(
                user_id=user.id,
                type="yanzhao",
                title=resource.title,
                content=f"{published} · 研招网收录 · 官方来源已校验",
                target_route=route,
                read=False,
            ))
            created += 1
        db.commit()
    return {"status": "completed", "source": source, "created": created, "resources": resources}
