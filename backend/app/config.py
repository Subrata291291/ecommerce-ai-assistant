
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Centralized application configuration.

    Values are loaded from environment variables or backend/.env.
    Environment variables take precedence over .env values.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    environment: Literal["development", "production"] = "development"
    frontend_origins: str = ""

    # Groq
    groq_api_key: str | None = None
    groq_model: str | None = None

    # Google Gemini Embeddings
    gemini_api_key: str | None = None
    gemini_embedding_model: str = "gemini-embedding-001"

    #Pinecode
    pinecone_api_key: str | None = None
    pinecone_index_name: str = "zyraluxe-policy-rag"

    #Reranker
    cohere_api_key: str | None = None
    cohere_rerank_model: str = "rerank-v5.0-pro"

    # WooCommerce
    woocommerce_store_url: str = ""
    woocommerce_consumer_key: str | None = None
    woocommerce_consumer_secret: str | None = None

    # Database
    database_url: str | None = None
    db_ssl_ca_path: str | None = None

    # WooCommerce Webhooks
    woocommerce_webhook_secret: str | None = None
    woocommerce_webhook_product_created_id: str | None = None
    woocommerce_webhook_product_updated_id: str | None = None
    woocommerce_webhook_product_deleted_id: str | None = None

    @property
    def frontend_origin_list(self) -> list[str]:
        return [
            origin.strip().rstrip("/")
            for origin in self.frontend_origins.split(",")
            if origin.strip()
        ]

    @property
    def woocommerce_base_url(self) -> str:
        return self.woocommerce_store_url.rstrip("/")


settings = Settings()
