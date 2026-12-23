import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

import app.models  # noqa: F401  (register every model)
from app.api.activities import router as activities_router
from app.api.admin import router as admin_router
from app.api.ai import router as ai_router
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router
from app.api.chat import ws_router as chat_ws_router
from app.api.cockpit import router as cockpit_router
from app.api.companies import router as companies_router
from app.api.contacts import router as contacts_router
from app.api.dashboard import router as dashboard_router
from app.api.health import router as health_router
from app.api.leads import router as leads_router
from app.api.notifications import router as notifications_router
from app.api.notifications import ws_router as notifications_ws_router
from app.api.opportunities import router as opportunities_router
from app.api.oversight import router as oversight_router
from app.api.reports import router as reports_router
from app.api.timeline import router as timeline_router
from app.core.audit_middleware import audit_request
from app.core.config import get_settings
from app.core.database import engine
from app.core.dependencies import business_user
from app.core.docs_auth import DocsAuthMiddleware, register_docs_auth_routes
from app.core.rate_limit import RateLimitMiddleware
from app.core.security_headers import SecurityHeadersMiddleware
from app.services.email_outbox import email_outbox_worker
from app.services.scheduler import notification_scheduler

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(notification_scheduler()) if settings.enable_scheduler else None
    email_task = asyncio.create_task(email_outbox_worker()) if settings.enable_email_worker else None
    yield
    if task:
        task.cancel()
    if email_task:
        email_task.cancel()


app = FastAPI(
    title=settings.app_name,
    version="0.3.0",
    lifespan=lifespan,
    docs_url=settings.docs_path if settings.docs_enabled else None,
    redoc_url=settings.redoc_path if settings.docs_enabled else None,
    openapi_url=settings.openapi_path if settings.docs_enabled else None,
    swagger_ui_oauth2_redirect_url=(
        f"{settings.docs_path}/oauth2-redirect" if settings.docs_enabled else None
    ),
)

# Middleware order: the last added runs first. Security headers wrap everything
# so even error responses carry them; rate limiting is applied before routing.
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Return validation errors without echoing the submitted values.

    FastAPI's default 422 body includes the offending ``input`` (and sometimes
    ``ctx``). For password and token fields that copies credentials straight
    into the response, browser devtools, and any error reporter, so only the
    field location and a human-readable message are returned.
    """
    safe_errors = [
        {
            "loc": list(error.get("loc", ())),
            "msg": error.get("msg", "Invalid value"),
            "type": error.get("type", "value_error"),
        }
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": safe_errors})

# Swagger/ReDoc expose the whole API surface, so they require a signed-in
# documentation session. Docs are only enabled when DOCS_USERNAME and
# DOCS_PASSWORD are configured; there is no anonymous or Basic-auth fallback.
if settings.docs_enabled:
    app.add_middleware(
        DocsAuthMiddleware,
        username=settings.docs_username,
        password=settings.docs_password,
        secret_key=settings.secret_key,
        login_path=settings.docs_login_path,
        protected_paths=(
            settings.docs_path,
            settings.redoc_path,
            settings.openapi_path,
            f"{settings.docs_path}/oauth2-redirect",
        ),
    )

# Every mutating request is audited with a request ID; private bodies are redacted.
app.middleware("http")(audit_request)

# CORS configuration. Explicit origins only; credentials are allowed because the
# refresh token is sent from the same trusted frontend origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list if settings.is_production else [settings.frontend_url, "http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID", "Accept"],
    expose_headers=["X-Request-ID", "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Window", "X-Export-Rows", "X-Export-Truncated", "Content-Disposition", "Retry-After"],
    max_age=600,
)
# Superadmin accounts are confined to account administration, audit, and
# monitoring. These dependencies enforce that boundary at the API layer.
business_only = [Depends(business_user)]

app.include_router(health_router, prefix=settings.api_prefix, tags=["system"])
app.include_router(auth_router, prefix=settings.api_prefix, tags=["authentication"])
app.include_router(leads_router, prefix=settings.api_prefix, tags=["leads"], dependencies=business_only)
app.include_router(companies_router, prefix=settings.api_prefix, tags=["companies"], dependencies=business_only)
app.include_router(contacts_router, prefix=settings.api_prefix, tags=["contacts"], dependencies=business_only)
app.include_router(opportunities_router, prefix=settings.api_prefix, tags=["opportunities"], dependencies=business_only)
app.include_router(activities_router, prefix=settings.api_prefix, tags=["activities"], dependencies=business_only)
app.include_router(timeline_router, prefix=settings.api_prefix, tags=["timeline"], dependencies=business_only)
app.include_router(dashboard_router, prefix=settings.api_prefix, tags=["dashboard"])
app.include_router(cockpit_router, prefix=settings.api_prefix, tags=["cockpit"], dependencies=business_only)
app.include_router(ai_router, prefix=settings.api_prefix, tags=["ai"], dependencies=business_only)
app.include_router(notifications_router, prefix=settings.api_prefix, tags=["notifications"], dependencies=business_only)
app.include_router(notifications_ws_router, prefix=settings.api_prefix, tags=["notifications"])
app.include_router(chat_router, prefix=settings.api_prefix, tags=["chat"], dependencies=business_only)
app.include_router(chat_ws_router, prefix=settings.api_prefix, tags=["chat"])
app.include_router(reports_router, prefix=settings.api_prefix, tags=["reports"], dependencies=business_only)
app.include_router(oversight_router, prefix=settings.api_prefix, tags=["oversight"], dependencies=business_only)
app.include_router(admin_router, prefix=settings.api_prefix, tags=["administration"])

if settings.docs_enabled:
    register_docs_auth_routes(app, settings)


@app.get("/")
def root():
    return {"message": "AI CRM API is running"}


@app.get("/health", include_in_schema=False)
def health_alias():
    """Root-level health probe; the canonical route is /api/v1/health."""
    return {"status": "healthy"}


@app.get("/db-test")
def database_test():
    # Integrated development aid only; never exposed on a production deployment.
    if settings.is_production:
        raise HTTPException(status_code=404, detail="Not Found")
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))
        return {"database": "connected", "result": result.scalar()}
