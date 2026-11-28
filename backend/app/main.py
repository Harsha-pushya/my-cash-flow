from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings
from app.database import Base, SessionLocal, engine, get_db
from app.deps import parse_user_from_token
from app.limiter import limiter
from app.routers import auth, cards, dashboard, notifications, payments, transactions, users
from app.security import ACCESS_COOKIE
from app.ws import hub

settings = get_settings()


BLOCKED_PREFIXES = (
    "backend",
    "docker-compose",
    "dockerfile",
    "nginx",
    ".env",
    ".git",
    ".github",
    "pgdata",
)


class BlockSensitiveMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path.lstrip("/").lower()
        if any(path.startswith(prefix) for prefix in BLOCKED_PREFIXES):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["X-XSS-Protection"] = "0"
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="CardFlow API",
    version="1.0.0",
    docs_url=None if settings.is_production else "/api/docs",
    redoc_url=None if settings.is_production else "/api/redoc",
    openapi_url=None if settings.is_production else "/api/openapi.json",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(BlockSensitiveMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

API = "/api/v1"
app.include_router(auth.router, prefix=API)
app.include_router(users.router, prefix=API)
app.include_router(cards.router, prefix=API)
app.include_router(transactions.router, prefix=API)
app.include_router(payments.router, prefix=API)
app.include_router(dashboard.router, prefix=API)
app.include_router(notifications.router, prefix=API)


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "service": "cardflow"}


@app.get("/api/v1/ready")
def ready(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.websocket("/api/v1/ws/live")
async def live_feed(websocket: WebSocket):
    db = SessionLocal()
    try:
        token = websocket.cookies.get(ACCESS_COOKIE)
        user = parse_user_from_token(token, db)
        if not user:
            await websocket.close(code=4401)
            return
        user_id = user.id
        name = user.full_name
    finally:
        db.close()
    await hub.connect(user_id, websocket)
    try:
        await websocket.send_json({"event": "connected", "user": name})
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        hub.disconnect(user_id, websocket)


frontend = settings.resolved_frontend_dir
if frontend.exists():
    app.mount("/", StaticFiles(directory=str(frontend), html=True), name="frontend")
