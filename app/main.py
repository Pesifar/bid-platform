"""FastAPI 入口"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import auth, bids, images, knowledge, materials, models, scoring
from app.api.auth import get_current_user
from app.config import check_production_security, get_settings
from app.db import init_db

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    check_production_security(settings)
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    description="招标文件解读 → 评分预评估 → 素材匹配 → Word 投标文件生成",
    version="0.1.0-p4",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/auth", tags=["认证"])
app.include_router(
    bids.router,
    prefix="/api/bids",
    tags=["标书任务"],
    dependencies=[Depends(get_current_user)],
)
app.include_router(
    scoring.router,
    prefix="/api/scoring",
    tags=["评分预评估"],
    dependencies=[Depends(get_current_user)],
)
app.include_router(
    knowledge.router,
    prefix="/api/knowledge",
    tags=["知识库"],
    dependencies=[Depends(get_current_user)],
)
app.include_router(
    materials.router,
    prefix="/api/materials",
    tags=["素材管理"],
    dependencies=[Depends(get_current_user)],
)
app.include_router(
    models.router,
    prefix="/api/models",
    tags=["模型管理"],
    dependencies=[Depends(get_current_user)],
)
app.include_router(
    images.router,
    prefix="/api/images",
    tags=["图片库"],
    dependencies=[Depends(get_current_user)],
)


@app.get("/health")
def health():
    return {"status": "ok", "app": settings.app_name}


_FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=_FRONTEND_DIST / "assets"), name="assets")

    @app.get("/")
    def serve_frontend():
        index = _FRONTEND_DIST / "index.html"
        return FileResponse(index)

    @app.get("/{full_path:path}")
    def spa_fallback(full_path: str):
        reserved = {"health", "docs", "redoc", "openapi.json"}
        if full_path.startswith("api") or full_path in reserved:
            from fastapi import HTTPException

            raise HTTPException(404)
        index = _FRONTEND_DIST / "index.html"
        if index.is_file():
            return FileResponse(index)
        from fastapi import HTTPException

        raise HTTPException(404)
