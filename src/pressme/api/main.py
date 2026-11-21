"""FastAPI 应用组合根：uvicorn pressme.api.main:app。

只做装配：挂各域 router + lifespan（建表校验）+ CORS + 静态挂载（api/web.py）。
端点实现在各能力包的 router.py，本文件不含业务。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from pressme.api import web
from pressme.api.meta import router as meta_router
from pressme.bank import models as _bank_models  # noqa: F401  建表注册（组合根职责）
from pressme.bank.router import router as bank_router
from pressme.core.db import init_db
from pressme.engine import models as _engine_models  # noqa: F401  建表注册
from pressme.engine.router import router as engine_router
from pressme.profile import models as _profile_models  # noqa: F401  建表注册
from pressme.profile.router import router as profile_router
from pressme.report import models as _report_models  # noqa: F401  建表注册
from pressme.report.router import router as report_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """启动即建表并校验结构：库过旧时立刻报错，而不是等第一个查询炸。"""
    del app
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="press-me", version="0.1.0", lifespan=lifespan)
    # 仅本地来源：同源访问无需 CORS，此处只为 Vite 开发服务器（:5173）留口
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # API 先注册：静态挂载到 "/" 后，已注册路由仍优先匹配
    app.include_router(meta_router)
    app.include_router(bank_router)
    app.include_router(engine_router)
    app.include_router(profile_router)
    app.include_router(report_router)
    web.mount_web(app)

    return app


app = create_app()