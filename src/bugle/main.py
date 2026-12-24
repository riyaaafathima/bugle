from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from bugle.api.analyses import router as analyses_router
from bugle.api.health import router as health_router
from bugle.api.repositories import router as repositories_router
from bugle.core.settings import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name)
    allowed_origins = {
        settings.frontend_origin,
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    }
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(allowed_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(repositories_router)
    app.include_router(analyses_router)
    return app


app = create_app()
