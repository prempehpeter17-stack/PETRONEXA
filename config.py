"""Central hardened application configuration for PetroNexa."""
from functools import lru_cache
import secrets
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "PetroNexa"
    app_version: str = "2.0.0"
    environment: str = "development"
    database_url: str = "sqlite+aiosqlite:///./petronexa.db"
    jwt_secret_key: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 240
    cors_origins: str = "http://localhost:8501,http://localhost:3000"
    max_login_attempts: int = 5
    lockout_seconds: int = 300

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        allowed = {"development", "testing", "production"}
        v_clean = v.strip().lower()
        if v_clean == "test":
            v_clean = "testing"
        if v_clean not in allowed:
            raise ValueError(f"environment must be one of {allowed}, got '{v}'")
        return v_clean

    @property
    def origins(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]

    @property
    def secret(self) -> str:
        if self.jwt_secret_key:
            if len(self.jwt_secret_key) < 32:
                raise RuntimeError("JWT_SECRET_KEY must be at least 32 characters long.")
            return self.jwt_secret_key
        if self.environment == "production":
            raise RuntimeError("JWT_SECRET_KEY must be set in production.")
        return _DEV_SECRET


_DEV_SECRET = secrets.token_urlsafe(64)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
