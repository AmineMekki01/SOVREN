from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


MIN_JWT_SECRET_LENGTH = 32


class Settings(BaseSettings):
    coding_runner_url: str = "http://coding-runner:8200"
    coding_token: str = ""
    coding_max_operations: int = Field(default=240, ge=1, le=2000)
    # Keep a coding prompt small enough for predictable time-to-first-token and
    # cost even when the model advertises a 1M-token window. Oversized history
    # is compacted into a checkpoint instead of sent on every tool turn.
    coding_history_max_tokens: int = Field(default=120_000, ge=8_000, le=1_000_000)

    """
    Application configuration loaded from environment variables.
    
    Attributes:
        app_name: Application name
        environment: Environment (development, staging, production)
        enable_api_docs: Serve /api/docs and the OpenAPI spec (off by default)
        cors_origins: List of allowed CORS origins
        database_url: PostgreSQL database URL
        database_url_migrations: PostgreSQL database URL for migrations
        default_tenant_id: Default tenant ID
        qdrant_url: Qdrant vector database URL
        redis_url: Redis URL
        openai_api_key: OpenAI API key
        linkup_api_key: Linkup API key
        notion_token: Notion API token
        jira_base_url: Jira base URL
        jira_email: Jira email
        jira_api_token: Jira API token
        jira_project_key: Jira project key
        jwt_secret: JWT secret key
        fernet_key: Fernet encryption key
        langfuse_public_key: Langfuse project public key (tracing disabled if unset)
        langfuse_secret_key: Langfuse project secret key
        langfuse_host: Langfuse server URL the SDK connects to (internal, e.g. docker network address)
        langfuse_public_host: Browser-reachable Langfuse URL, used to build trace links shown in the UI
    """
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Sovren"
    environment: str = "development"
    enable_api_docs: bool = False
    
    cookie_secure: bool = True
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
    ]

    database_url: str = "postgresql+asyncpg://app:app@localhost:5432/app"
    database_url_migrations: str = "postgresql+asyncpg://app:app@localhost:5432/app"
    default_tenant_id: str = "00000000-0000-0000-0000-000000000001"
    qdrant_url: str = "http://localhost:6333"
    sandbox_runner_url: str = "http://sandbox-runner:8100"
    sandbox_token: str = ""
    # Bump when sandbox parsing options, dependencies or resource limits change.
    sandbox_profile_revision: str = "1"
    redis_url: str = "redis://localhost:6379/0"
    sso_state_ttl_seconds: int = 600

    openai_api_key: str = ""
    anthropic_api_key: str = ""
    mistral_api_key: str = ""

    scw_secret_key: str = ""
    scw_tem_secret_key: str = ""
    scw_project_id: str = ""
    scaleway_base_url: str = "https://api.scaleway.ai/v1"

    linkup_api_key: str = ""
    notion_token: str = ""

    usd_to_eur_rate: float = 0.92

    token_mix_input_ratio: float = 0.60

    llm_api_concurrency: int = 50
    llm_timeout: float = 120.0
    llm_max_retries: int = 3

    checkpointer_pool_size: int = 6
    db_pool_size: int = 5
    db_max_overflow: int = 5

    rate_limit_chat: str = "30/minute"
    rate_limit_actions: str = "10/minute"
    rate_limit_login: str = "10/minute"
    rate_limit_default: str = "60/minute"
    rate_limit_expensive: str = "5/minute"
    rate_limit_storage_uri: str = "redis://localhost:6379/1"

    jira_base_url: str = ""
    jira_email: str = ""
    jira_api_token: str = ""
    jira_project_key: str = ""

    jwt_secret: str = ""
    fernet_key: str = ""

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = ""
    langfuse_public_host: str = ""
    langfuse_trace_retention_days: int = 30

    email_from: str = ""
    email_from_name: str = "Sovren"
    access_request_notify_to: str = ""

    frontend_base_url: str = "http://localhost:5173"

    @field_validator("jwt_secret")
    @classmethod
    def _reject_weak_jwt_secret(cls, value: str) -> str:
        """
        Ensure JWT secret is strong enough to prevent brute-force attacks.
        
        Raises:
            ValueError: If the secret is too short.
        """
        if len(value) < MIN_JWT_SECRET_LENGTH:
            raise ValueError(
                f"JWT_SECRET must be at least {MIN_JWT_SECRET_LENGTH} characters "
                f"(got {len(value)}). Generate one with: openssl rand -hex 32"
            )
        return value


settings = Settings()
