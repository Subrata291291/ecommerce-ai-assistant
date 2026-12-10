
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import router as chat_router
from app.product_api import router as product_router
from app.catalog_api import router as catalog_router
from app.webhook_api import router as webhook_router

# Initialize FastAPI application
app = FastAPI(
    title="E-commerce AI Assistant",
    description="AI Shopping Assistant API",
    version="0.1.0"
)


# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Register API routers
app.include_router(chat_router)
app.include_router(product_router)
app.include_router(catalog_router)
app.include_router(webhook_router)

@app.get("/")
def home():
    return {
        "message": "E-commerce AI Assistant API is running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "ecommerce-ai-assistant"
    }
    