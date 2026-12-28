from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import WebResource
from app.services.school_intelligence import school_intelligence_context, sync_school_intelligence_notifications
from app.services.yanzhao_sync import sync_yanzhao_notifications
from app.services.trusted_web_search import trusted_web_search

router = APIRouter(tags=["web-resources", "trusted-search"])


def web_resource_payload(resource: WebResource) -> dict[str, object]:
    return {
        "id": resource.id,
        "title": resource.title,
        "url": resource.url,
        "excerpt": resource.excerpt,
        "source_name": resource.source_name,
        "source_domain": resource.source_domain,
        "source_type": resource.source_type,
        "official": resource.official,
        "safety_status": resource.safety_status,
        "verification_status": resource.verification_status,
        "credibility_score": resource.credibility_score,
        "published_at": resource.published_at,
        "fetched_at": resource.fetched_at,
        "intent": resource.intent,
        "evidence": {
            "content_hash": resource.content_hash,
            "discovered_on": resource.metadata_json.get("discovered_on"),
            "write_policy": resource.metadata_json.get("write_policy", "review_required"),
            "agent_screened": bool(resource.metadata_json.get("agent_screened")),
        },
    }


@router.get("/web-resources/{resource_id}")
def get_web_resource(resource_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    resource = db.get(WebResource, resource_id)
    if not resource:
        raise HTTPException(status_code=404, detail="网页资源不存在")
    return web_resource_payload(resource)


@router.post("/web-resources/{resource_id}/verify")
def verify_web_resource(resource_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    resource = db.get(WebResource, resource_id)
    if not resource:
        raise HTTPException(status_code=404, detail="网页资源不存在")
    resource.verification_status = "user_verified"
    resource.metadata_json = {
        **resource.metadata_json,
        "user_verified_at": datetime.now(timezone.utc).isoformat(),
        "write_policy": "review_required",
    }
    db.commit()
    return web_resource_payload(resource)


@router.post("/notifications/sync-yanzhao")
async def sync_yanzhao() -> dict[str, object]:
    return await sync_yanzhao_notifications()


@router.get("/school-intelligence/context")
def get_school_intelligence_context(db: Session = Depends(get_db)) -> dict[str, object]:
    return {"items": school_intelligence_context(db)}


@router.post("/notifications/sync-school-intelligence")
async def sync_school_intelligence() -> dict[str, object]:
    return await sync_school_intelligence_notifications()


@router.get("/trusted-web-search")
async def search_trusted_web(q: str, limit: int = 8, db: Session = Depends(get_db)) -> dict[str, object]:
    if not q.strip():
        return {"query": q, "items": [], "blocked_count": 0}
    return await trusted_web_search(db, q, max(1, min(12, limit)))
