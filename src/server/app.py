"""
FastAPI 应用工厂：注册路由、管理进程级单例（storage / profiles / sessions）的
startup / shutdown，最后由 uvicorn 拉起。
"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.config import db_path
from src.models import AppConfig
from src.storage import init_storage
from src.profiles.manager import ProfileManager
from src.actors.registry import ActorRegistry
from src.sessions.manager import SessionManager
from src.server.errors import install_error_handlers
from src.server.routes import actors, sessions, profiles, data

logger = logging.getLogger(__name__)


def create_app(config: AppConfig) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # ---- startup ----
        app.state.config = config
        app.state.storage = init_storage(db_path(config), config.storage.dedup)
        app.state.profiles = ProfileManager(config.profiles)
        app.state.sessions = SessionManager(app.state.storage, app.state.profiles)
        ActorRegistry.discover()
        logger.info(f"Server ready: {len(ActorRegistry._actors)} actors, "
                    f"{len(config.profiles)} profiles, db={config.storage.path}")
        yield
        # ---- shutdown：收尾所有 session，释放浏览器，落库 ----
        await app.state.sessions.close_all()
        app.state.storage.close()
        logger.info("Server shutdown complete")

    app = FastAPI(
        title="Info-Spider Server",
        description="Actor × Session：能力即服务。POST /api/actors/{actor}/run 实例化 → session_id 调 action",
        version="2.0.0",
        lifespan=lifespan,
    )
    install_error_handlers(app)
    # 业务接口统一挂在 /api 前缀下；/health 留在根路径供存活探测
    app.include_router(actors.router, prefix="/api")
    app.include_router(sessions.router, prefix="/api")
    app.include_router(profiles.router, prefix="/api")
    app.include_router(data.router, prefix="/api")

    @app.get("/health")
    async def health():
        return {"status": "ok", "server": "info-spider"}

    @app.get("/api")
    async def api_map():
        return {
            "server": "Info-Spider",
            "version": "2.0.0",
            "docs": "/docs",
            "endpoints": {
                "actors": "GET /api/actors",
                "actor_detail": "GET /api/actors/{actor}",
                "run": "POST /api/actors/{actor}/run  {profile, url, params} → session_id",
                "sessions": "GET /api/sessions",
                "sessions_history": "GET /api/sessions-history?limit=50  （sessions 表会话实体 + action_runs 汇总）",
                "invoke": "POST /api/sessions/{sid}/actions/{action}  {params}",
                "close": "POST /api/sessions/{sid}/close",
                "discard": "DELETE /api/sessions/{sid}",
                "profiles": "GET /api/profiles",
                "create_profile": "POST /api/profiles  {name, mode, browser_host, port, browser_type} → 写回 config.yaml 并热加载",
                "check_profile": "POST /api/profiles/{name}/check",
                "resources": "GET /api/resources?platform=&actor=&resource_type=&q=&author=&first_seen_after/before=&created_after/before=&min_likes=&min_views=&min_captures=&has_comments=&has_outputs=&session=&sort=&limit=&offset=",
                "resource_detail": "GET /api/resources/{pk}",
                "stats": "GET /api/stats",
                "stats_daily": "GET /api/stats/daily?days=30",
                "stats_composition": "GET /api/stats/composition",
                "stats_actors": "GET /api/stats/actors",
                "stats_growth": "GET /api/stats/growth?movers=10",
                "stats_lineage": "GET /api/stats/lineage?limit=15",
                "stats_keywords": "GET /api/stats/keywords?limit=60",
                "actions_log": "GET /api/actions-log",
            },
        }

    # ---- Web UI：web-ui/dist 存在时挂为站点根（SPA fallback：未命中路径回 index.html）----
    ui_dist = Path(__file__).resolve().parents[2] / "web-ui" / "dist"
    if ui_dist.is_dir():

        class SPAStaticFiles(StaticFiles):
            async def get_response(self, path: str, scope):
                try:
                    response = await super().get_response(path, scope)
                except StarletteHTTPException as e:
                    if e.status_code == 404:  # 前端路由（/resources/31 等）→ index.html
                        response = await super().get_response("index.html", scope)
                    else:
                        raise
                # HTML 永远回源校验（浏览器启发式缓存会让新版 UI 刷不出来）；
                # 带内容哈希的 /assets/ 长缓存
                if response.status_code == 200:
                    if response.headers.get("content-type", "").startswith("text/html"):
                        response.headers["Cache-Control"] = "no-cache"
                    elif path.startswith("assets/"):
                        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                return response

        app.mount("/", SPAStaticFiles(directory=ui_dist, html=True), name="ui")
        logger.info(f"Web UI mounted from {ui_dist}")

    return app


def run_server(config: AppConfig, host: str | None = None, port: int | None = None):
    """阻塞式启动（CLI --server start 调用；PID 文件由 CLI 写/删）

    host/port 未传时用 config.server（CLI 已按 标志 > .env > config.yaml 解析好传入）。
    """
    import uvicorn
    app = create_app(config)
    host = host or config.server.host
    port = port or config.server.port
    logger.info(f"Starting Info-Spider server on http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")
