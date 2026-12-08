"""Application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings. Safety flags default to disabled publish modes."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = Field(default="development", alias="APP_ENV")
    app_name: str = Field(default="grok-x", alias="APP_NAME")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    database_url: str = Field(
        default="postgresql+psycopg://grokx:grokx@localhost:5432/grokx",
        alias="DATABASE_URL",
    )
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")

    xai_api_key: str = Field(default="", alias="XAI_API_KEY")
    xai_model: str = Field(default="grok-3", alias="XAI_MODEL")
    xai_base_url: str = Field(default="https://api.x.ai/v1", alias="XAI_BASE_URL")
    xai_timeout_seconds: int = Field(default=60, alias="XAI_TIMEOUT_SECONDS")
    # Opt-in only — agents use local generators unless this is true AND a key exists.
    xai_live_calls: bool = Field(default=False, alias="XAI_LIVE_CALLS")

    duplicate_similarity_threshold: float = Field(
        default=0.92, alias="DUPLICATE_SIMILARITY_THRESHOLD"
    )

    x_client_id: str = Field(default="", alias="X_CLIENT_ID")
    x_client_secret: str = Field(default="", alias="X_CLIENT_SECRET")
    x_access_token: str = Field(default="", alias="X_ACCESS_TOKEN")
    x_refresh_token: str = Field(default="", alias="X_REFRESH_TOKEN")
    x_account_id: str = Field(default="", alias="X_ACCOUNT_ID")
    x_api_base_url: str = Field(default="https://api.x.com/2", alias="X_API_BASE_URL")
    x_timeout_seconds: int = Field(default=30, alias="X_TIMEOUT_SECONDS")

    daily_post_limit: int = Field(default=4, alias="DAILY_POST_LIMIT")
    daily_ai_budget_usd: float = Field(default=5.0, alias="DAILY_AI_BUDGET_USD")
    quality_score_min: int = Field(default=85, alias="QUALITY_SCORE_MIN")

    # Safety: publishing stays off until explicitly enabled later.
    auto_publish_enabled: bool = Field(default=False, alias="AUTO_PUBLISH_ENABLED")
    affiliate_enabled: bool = Field(default=False, alias="AFFILIATE_ENABLED")
    kill_switch: bool = Field(default=False, alias="KILL_SWITCH")

    # Offline scheduled research → draft (Celery beat). Never posts to X.
    draft_schedule_enabled: bool = Field(default=True, alias="DRAFT_SCHEDULE_ENABLED")
    draft_schedule_interval_seconds: int = Field(
        default=900, alias="DRAFT_SCHEDULE_INTERVAL_SECONDS"
    )
    # Deprecated: scheduled drafts now rotate curated AI/tech topics from
    # backend/seed/ai_tech_topics.json. Kept for env back-compat only.
    draft_schedule_topic_prefix: str = Field(
        default="",
        alias="DRAFT_SCHEDULE_TOPIC_PREFIX",
    )
    draft_default_language: str = Field(
        default="",
        alias="DRAFT_DEFAULT_LANGUAGE",
        description="Optional forced language for scheduled drafts (vi|en). Empty = rotate per topic.",
    )

    # Monetization eligibility — never invent; VN stays unverified until user confirms.
    # Values: unverified | unknown | eligible | ineligible
    monetization_eligibility_status: str = Field(
        default="unverified", alias="MONETIZATION_ELIGIBILITY_STATUS"
    )
    monetization_eligibility_region: str = Field(
        default="VN", alias="MONETIZATION_ELIGIBILITY_REGION"
    )
    x_monetization_eligibility: str = Field(
        default="unverified", alias="X_MONETIZATION_ELIGIBILITY"
    )

    # Affiliate network stubs (optional — offline modules work without these).
    affiliate_network_name: str = Field(default="", alias="AFFILIATE_NETWORK_NAME")
    affiliate_network_api_key: str = Field(default="", alias="AFFILIATE_NETWORK_API_KEY")
    affiliate_network_api_base_url: str = Field(
        default="", alias="AFFILIATE_NETWORK_API_BASE_URL"
    )
    affiliate_network_publisher_id: str = Field(
        default="", alias="AFFILIATE_NETWORK_PUBLISHER_ID"
    )

    # Digital product storefront stubs (Gumroad/Payhip evaluate later).
    digital_storefront_name: str = Field(default="", alias="DIGITAL_STOREFRONT_NAME")
    digital_storefront_api_key: str = Field(default="", alias="DIGITAL_STOREFRONT_API_KEY")
    digital_storefront_api_base_url: str = Field(
        default="", alias="DIGITAL_STOREFRONT_API_BASE_URL"
    )

    def publishing_allowed(self) -> bool:
        """Return True only when auto-publish is on and kill switch is off."""
        return self.auto_publish_enabled and not self.kill_switch

    def x_credentials_configured(self) -> bool:
        """True when a user-context access token is present (env only)."""
        return bool(self.x_access_token)

    def affiliate_network_configured(self) -> bool:
        """True only when a live affiliate network API key is present."""
        return bool(self.affiliate_network_api_key.strip())

    def digital_storefront_configured(self) -> bool:
        """True only when a live storefront API key is present."""
        return bool(self.digital_storefront_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton for FastAPI dependency injection."""
    return Settings()
