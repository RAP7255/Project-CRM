from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.auth import router as auth_router
from app.api.activities import router as activities_router
from app.api.ai import router as ai_router
from app.api.admin import router as admin_router
from app.api.companies import router as companies_router
from app.api.dashboard import router as dashboard_router
from app.api.contacts import router as contacts_router
from app.api.health import router as health_router
from app.api.leads import router as leads_router
from app.api.opportunities import router as opportunities_router
from app.api.notifications import router as notifications_router
from app.api.timeline import router as timeline_router
from app.core.config import get_settings
from sqlalchemy import text
from app.core.database import engine
from app.models import Company, Contact, Lead, Opportunity, User
settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0")

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        settings.frontend_url,
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(health_router, prefix=settings.api_prefix, tags=["system"])
app.include_router(auth_router, prefix=settings.api_prefix, tags=["authentication"])
app.include_router(leads_router, prefix=settings.api_prefix, tags=["leads"])
app.include_router(companies_router, prefix=settings.api_prefix, tags=["companies"])
app.include_router(contacts_router, prefix=settings.api_prefix, tags=["contacts"])
app.include_router(opportunities_router, prefix=settings.api_prefix, tags=["opportunities"])
app.include_router(activities_router, prefix=settings.api_prefix, tags=["activities"])
app.include_router(timeline_router, prefix=settings.api_prefix, tags=["timeline"])
app.include_router(dashboard_router, prefix=settings.api_prefix, tags=["dashboard"])
app.include_router(ai_router, prefix=settings.api_prefix, tags=["ai"])
app.include_router(notifications_router, prefix=settings.api_prefix, tags=["notifications"])
app.include_router(admin_router, prefix=settings.api_prefix, tags=["administration"])

@app.get("/")
def root():
    return {
        "message": "AI CRM API is running"
    }

@app.get("/db-test")
def database_test():
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))
        return {
            "database": "connected",
            "result": result.scalar(),
        }
