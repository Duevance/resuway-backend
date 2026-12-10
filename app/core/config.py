from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='ignore')
    app_name: str = 'Career Development API'
    app_env: str = 'development'
    debug: bool = False
    api_prefix: str = '/api/v1'
    database_url: str = 'sqlite:///./career.db'
    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    supabase_service_role_key: str | None = None
    supabase_jwt_secret: str | None = None
    supabase_jwks_url: str | None = None
    supabase_jwt_issuer: str | None = None
    supabase_jwt_audience: str = 'authenticated'
    storage_bucket: str = Field(default='career-private', validation_alias='SUPABASE_STORAGE_BUCKET')
    frontend_origins: str = 'http://localhost:3000,http://localhost:5173'
    max_upload_bytes: int = 10 * 1024 * 1024
    allowed_upload_extensions: str = '.pdf,.docx,.png,.jpg,.jpeg,.webp'
    log_level: str = 'INFO'
    redis_url: str | None = None
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None
    razorpay_key_id: str | None = None
    razorpay_key_secret: str | None = None
    razorpay_webhook_secret: str | None = None
    razorpay_international_recurring_enabled: bool = False
    resend_api_key: str | None = None
    resend_from_email: str = 'Career SaaS <notifications@example.com>'
    ai_provider: str | None = None
    ai_api_key: str | None = None
    ai_base_url: str | None = None
    ai_model: str | None = None
    rate_limit_per_minute: int = 120
    admin_bootstrap_ids: str = ''
    error_tracking_dsn: str | None = None
    @property
    def admin_ids(self) -> set[str]: return {x.strip() for x in self.admin_bootstrap_ids.split(',') if x.strip()}
    @property
    def cors_origins(self) -> list[str]: return [x.strip() for x in self.frontend_origins.split(',') if x.strip()]
    @property
    def upload_extensions(self) -> set[str]: return {x.strip().lower() for x in self.allowed_upload_extensions.split(',')}

@lru_cache
def get_settings(): return Settings()
settings = get_settings()
