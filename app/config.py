from functools import lru_cache

from pydantic import AnyHttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "autonomous-procurement-agent"
    environment: str = "dev"
    host: str = "0.0.0.0"
    port: int = 8000

    openai_api_key: SecretStr
    openai_model: str = "openai:gpt-5-mini"

    tavily_api_key: SecretStr | None = None
    browserbase_api_key: SecretStr | None = None

    resend_api_key: SecretStr | None = None
    resend_from_email: str = "quotes@procurepath.ai"

    sendgrid_api_key: SecretStr | None = None
    sendgrid_from_email: str = "quotes@procurepath.ai"

    supabase_url: AnyHttpUrl
    supabase_service_role_key: SecretStr
    supabase_db_url: str

    hitl_frontend_webhook: AnyHttpUrl | None = None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
