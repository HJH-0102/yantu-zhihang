from fastapi import APIRouter

from app.api.settings import router as settings_router
from app.api.system import router as system_router
from app.api.dashboard import router as dashboard_router
from app.api.profile import router as profile_router
from app.api.schools import router as schools_router
from app.api.plans import router as plans_router
from app.api.documents import router as documents_router
from app.api.courses import router as courses_router
from app.api.questions import router as questions_router
from app.api.code import router as code_router
from app.api.ai import router as ai_router
from app.api.system_features import router as system_features_router
from app.api.global_search import router as global_search_router
from app.api.web import router as web_router
from app.api.resource_studio import router as resource_studio_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(system_router)
api_router.include_router(settings_router)
api_router.include_router(dashboard_router)
api_router.include_router(profile_router)
api_router.include_router(schools_router)
api_router.include_router(plans_router)
api_router.include_router(documents_router)
api_router.include_router(courses_router)
api_router.include_router(questions_router)
api_router.include_router(code_router)
api_router.include_router(ai_router)
api_router.include_router(system_features_router)
api_router.include_router(global_search_router)
api_router.include_router(web_router)
api_router.include_router(resource_studio_router)
