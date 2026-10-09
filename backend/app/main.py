import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.core.logging import logger
from app.core.redis import close_redis_client
from app.db.database import init_db
from app.api.routes.health import router as health_router
from app.api.routes.bridge import router as bridge_router
from app.api.routes.trading import router as trading_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing MT5 Trading Platform services...")
    await init_db()
    logger.info("Database schemas initialized.")
    yield
    logger.info("Shutting down MT5 Trading Platform services...")
    await close_redis_client()
    logger.info("Shutdown completed.")


app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Production-Grade MT5 Automated Trading Platform Logic Engine",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

# CORS middleware for corporate dashboard / web interface
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Static Files
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

# Mount API Routers
app.include_router(health_router, prefix=settings.API_V1_STR)
app.include_router(bridge_router, prefix=settings.API_V1_STR)
app.include_router(trading_router, prefix=settings.API_V1_STR)


@app.get("/dashboard", response_class=HTMLResponse, tags=["Dashboard"])
async def get_dashboard():
    template_path = os.path.join(os.path.dirname(__file__), "templates", "dashboard.html")
    if os.path.exists(template_path):
        with open(template_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse("<h1>Dashboard template not found</h1>", status_code=404)


@app.get("/", tags=["Root"])
async def root():
    return {
        "service": settings.PROJECT_NAME,
        "status": "ONLINE",
        "api_docs": "/docs",
        "api_prefix": settings.API_V1_STR
    }
