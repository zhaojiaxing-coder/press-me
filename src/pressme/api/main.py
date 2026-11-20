"""FastAPI 应用入口：uvicorn pressme.api.main:app。

静态挂载契约见 openspec/specs/web-ui/spec.md「构建与交付契约」：
- `/api/*` 先注册，静态挂载不遮蔽 API；
- 前端未构建时 `/` 返回构建提示页（200），不返回 404。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.types import Scope

from pressme.api.routes import router
from pressme.config import settings
from pressme.db import init_db

# 包内默认静态目录：src/pressme/web/dist（`make web` 的产物）
_PACKAGE_WEB = Path(__file__).resolve().parent.parent / "web" / "dist"

_NOT_BUILT_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>press-me · 前端未构建</title>
<style>
  :root { --bg:#f7f6f3; --panel:#fff; --border:#e3e0d8;
          --text:#2c2c2a; --muted:#888780; --accent:#993C1D; }
  * { box-sizing:border-box; margin:0; padding:0; }
  body { font-family:-apple-system,"PingFang SC",sans-serif;
         background:var(--bg); color:var(--text);
         display:flex; min-height:100vh; align-items:center; justify-content:center; padding:24px; }
  .card { background:var(--panel); border:1px solid var(--border); border-radius:12px;
          max-width:560px; padding:28px 32px; }
  h1 { font-size:17px; font-weight:600; margin-bottom:6px; }
  p { font-size:13px; line-height:1.8; color:var(--muted); }
  code { background:#f2f0ea; border:1px solid var(--border); border-radius:4px;
         padding:1px 6px; font-size:12px; color:var(--text); }
  pre { background:#f2f0ea; border:1px solid var(--border); border-radius:8px;
        padding:12px 14px; margin:14px 0; overflow-x:auto; }
  pre code { background:none; border:none; padding:0; line-height:1.7; }
  .links { margin-top:16px; display:flex; gap:16px; font-size:12px; }
  .links a { color:var(--accent); text-decoration:none; }
  .links a:hover { text-decoration:underline; }
</style>
</head>
<body>
  <main class="card">
    <h1>前端尚未构建</h1>
    <p>后端已就绪；工作台需要先构建前端产物（Node 22+）：</p>
    <pre><code>make web      # frontend/ → src/pressme/web/dist/
make serve    # 然后刷新本页</code></pre>
    <p>浏览器端不做任何模型调用，密钥只留在 <code>.env</code>。</p>
    <div class="links">
      <a href="/api/health">/api/health</a>
      <a href="/docs">API 文档</a>
      <a href="https://gitee.com/have-a-cup-of-java11/press-me">仓库</a>
    </div>
  </main>
</body>
</html>
"""


class SpaStaticFiles(StaticFiles):
    """前端用 history 路由，深链（如 /report/3）需回落到 index.html，否则刷新即 404。"""

    async def get_response(self, path: str, scope: Scope) -> Response:
        # 未注册的 API 路径必须 404 JSON：不能被 SPA 回落吞成 200 HTML，
        # 也不能让 StaticFiles 对 POST 报 405（路径根本不存在，405 是误导）
        if path == "api" or path.startswith("api/"):
            raise StarletteHTTPException(status_code=404, detail="Not Found")
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404:
                raise
            # 静态资源缺失保持 404；只有页面深链（无扩展名）才回落，避免 JS 请求收到 HTML
            if path.startswith("assets/") or Path(path).suffix:
                raise
            return await super().get_response("index.html", scope)


def web_dist() -> Path:
    """解析静态目录：PRESSME_WEB_DIR 优先，否则用包内 dist。"""
    return Path(settings.web_dir) if settings.web_dir else _PACKAGE_WEB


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
    app.include_router(router)

    dist = web_dist()
    if (dist / "index.html").is_file():
        app.mount("/", SpaStaticFiles(directory=dist, html=True), name="web")
    else:

        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        def web_not_built() -> HTMLResponse:
            return HTMLResponse(_NOT_BUILT_PAGE, status_code=200)

    return app


app = create_app()
