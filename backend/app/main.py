
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings

from app.api import router as chat_router
from app.catalog_api import router as catalog_router
from app.webhook_api import router as webhook_router
from app.policy_api import router as policy_router

ENVIRONMENT = settings.environment

FRONTEND_ORIGINS = settings.frontend_origin_list

if "*" in FRONTEND_ORIGINS:
    raise RuntimeError("Wildcard CORS origins are not allowed.")

if ENVIRONMENT == "production":
    if not FRONTEND_ORIGINS:
        raise RuntimeError(
            "FRONTEND_ORIGINS must be configured in production."
        )

    ALLOWED_ORIGINS = FRONTEND_ORIGINS

else:
    LOCAL_ORIGINS = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    ALLOWED_ORIGINS = list(
        dict.fromkeys(LOCAL_ORIGINS + FRONTEND_ORIGINS)
    )


app = FastAPI(
    title="E-commerce AI Assistant",
    description="AI Shopping Assistant API",
    version="0.2.0",
    docs_url="/docs" if ENVIRONMENT == "development" else None,
    redoc_url="/redoc" if ENVIRONMENT == "development" else None,
    openapi_url="/openapi.json" if ENVIRONMENT == "development" else None,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "X-WC-Webhook-Signature",
        "X-WC-Webhook-Topic",
    ],
)


app.include_router(chat_router)
app.include_router(catalog_router)
app.include_router(webhook_router)
app.include_router(policy_router)


@app.get("/")
def home():
    return {
        "message": "E-commerce AI Assistant API is running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "ecommerce-ai-assistant",
    }
