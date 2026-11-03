from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "TerraTrack API"
    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://terratrack:terratrack@db:5432/terratrack"
    database_sync_url: str | None = None

    jwt_secret: str = "development-only-change-this-secret"
    jwt_expire_minutes: int = 720
    admin_email: str = "admin@example.com"
    admin_password: str = "change-me-before-deploy"
    device_registration_token: str = "change-me-before-deploy"

    cors_origins: str = "http://localhost:5173"
    api_base_url: str = "http://localhost:8000"

    report_timezone: str = "Asia/Kolkata"
    report_time: str = "23:55"
    report_storage_backend: Literal["local", "s3"] = "local"
    report_storage_path: str = "var/reports"
    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_region: str = "auto"
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None

    scheduler_enabled: bool = True
    simulation_mode_enabled: bool = False
    event_threshold_mps2: float = Field(default=2.5, ge=0)
    max_gps_accuracy_meters: float = Field(default=50, gt=0)
    cluster_radius_meters: float = Field(default=30, gt=0)
    min_unique_device_confirmations: int = Field(default=2, ge=1)
    event_cooldown_seconds: int = Field(default=30, ge=0)
    device_offline_seconds: int = Field(default=300, ge=30)
    data_retention_days: int = Field(default=365, ge=1)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def async_url(self) -> str:
        if self.database_url.startswith("postgres://"):
            return self.database_url.replace("postgres://", "postgresql+asyncpg://", 1)
        if self.database_url.startswith("postgresql://"):
            return self.database_url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return self.database_url

    @property
    def sync_url(self) -> str:
        if self.database_sync_url:
            if self.database_sync_url.startswith("postgres://"):
                return self.database_sync_url.replace("postgres://", "postgresql+psycopg://", 1)
            if self.database_sync_url.startswith("postgresql://"):
                return self.database_sync_url.replace("postgresql://", "postgresql+psycopg://", 1)
            return self.database_sync_url
        return self.async_url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)

    def assert_safe_for_production(self) -> None:
        if self.app_env.lower() not in {"production", "prod"}:
            return
        unsafe = {
            "jwt_secret": self.jwt_secret.startswith("development-only"),
            "admin_password": self.admin_password == "change-me-before-deploy",
            "device_registration_token": self.device_registration_token == "change-me-before-deploy",
        }
        if any(unsafe.values()):
            raise RuntimeError("Production secrets must be replaced in the environment")
        if self.report_storage_backend == "s3" and not self.s3_bucket:
            raise RuntimeError("S3 report storage requires S3_BUCKET")


@lru_cache
def get_settings() -> Settings:
    return Settings()
