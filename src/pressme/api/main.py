"""FastAPI 应用入口：uvicorn pressme.api.main:app。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from pressme.api.routes import router


def create_app() -> FastAPI:
    app = FastAPI(title="press-me", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)
    return app


app = create_app()
