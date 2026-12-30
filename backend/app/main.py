"""
Self-Correcting API Broker — FastAPI application entry point.

Architecture invariants preserved:
- Deterministic recovery attempted before LLM
- LLM is candidate generator only, never execution authority
- Safety is fail-closed
- Maximum 2 upstream executions enforced in recovery state machine
"""

from contextlib import asynccontextmanager

import structlog
from fastapi import APIRouter, Depends, FastAPI, Request
from app.auth.scope import bind_scope
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.observability.logging import configure_logging
from app.auth.middleware import AuthMiddleware, CorrelationMiddleware

# Import routers (registered as they are implemented)
from app.api.v1 import integrations, patterns, auth, health, registry, broker, recovery, memory, graph, analytics, evaluation, approvals, audit, operations

settings = get_settings()
configure_logging(settings.log_level)
logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(
        "broker_startup",
        env=settings.app_env,
        llm_provider=settings.llm_provider,
    )
    yield
    logger.info("broker_shutdown")


app = FastAPI(
    title="Self-Correcting API Broker",
    description=(
        "Reliability layer that recovers external API failures using "
        "contextual graph learning and bounded, auditable recovery."
    ),
    version="2.0.0",
    lifespan=lifespan,
    # Disable /docs in production as an extra precaution
    openapi_url="/openapi.json" if settings.app_env != "production" else None,
    docs_url="/docs" if settings.app_env != "production" else None,
    redoc_url="/redoc" if settings.app_env != "production" else None,
)

# ── Rate limiting + auth middleware ──────────────────────────────────────────
app.add_middleware(AuthMiddleware)

# ── CORS ─────────────────────────────────────────────────────────────────────
origins = set(settings.cors_origins_list)
if settings.app_env != "production":
    origins |= {
        "http://localhost:3000", "http://localhost:3005",
        "http://127.0.0.1:3000", "http://127.0.0.1:3005",
    }

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Correlation ID middleware ─────────────────────────────────────────────────
app.add_middleware(CorrelationMiddleware)


# ── Global exception handler ──────────────────────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(
        "unhandled_exception",
        path=request.url.path,
        error=type(exc).__name__,
    )
    # Never expose raw stack traces to clients
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "correlation_id": getattr(request.state, "correlation_id", None)},
    )


# ── Routers ───────────────────────────────────────────────────────────────────
protected = APIRouter(dependencies=[Depends(bind_scope)])
protected.include_router(patterns.router, prefix="/api/v1", tags=["Failure Patterns"])
app.include_router(health.router, tags=["Health"])
app.include_router(auth.router, prefix="/api/v1", tags=["Auth"])
protected.include_router(integrations.router, prefix="/api/v1", tags=["Integrations"])
protected.include_router(registry.router, prefix="/api/v1", tags=["Registry"])
protected.include_router(broker.router, prefix="/api/v1", tags=["Broker"])
protected.include_router(recovery.router, prefix="/api/v1", tags=["Recovery"])
protected.include_router(memory.router, prefix="/api/v1", tags=["Recovery Memory"])
protected.include_router(graph.router, prefix="/api/v1", tags=["Graph"])
protected.include_router(analytics.router, prefix="/api/v1", tags=["Analytics"])
protected.include_router(evaluation.router, prefix="/api/v1", tags=["Evaluation"])
protected.include_router(approvals.router, prefix="/api/v1", tags=["Approvals"])
protected.include_router(audit.router, prefix="/api/v1", tags=["Audit"])

protected.include_router(operations.router, prefix="/api/v1", tags=["Operations"])
app.include_router(protected)
