"""Configuración del backend leída de variables de entorno (prefijo VISION_) o de backend/.env."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="VISION_", env_file=".env", extra="ignore")

    env: str = "development"
    database_url: str = "postgresql+asyncpg://vision:vision@localhost:5432/vision"

    # Clave para HMAC de claves de throttling y otros identificadores. Obligatoria fuera de dev.
    secret_key: str = Field(min_length=32)

    # Sesiones (D-12: valores por defecto pendientes de aprobación institucional)
    session_idle_minutes: int = 30
    session_absolute_hours: int = 12
    cookie_secure: bool = True

    # Límite de intentos (requisito: 3 fallos -> 30 s)
    login_max_failures: int = 3
    login_lock_seconds: int = 30
    # D-13: umbrales por IP y por cuenta, configurables
    ip_max_failures: int = 20
    ip_window_minutes: int = 10
    account_max_failures: int = 10
    account_window_minutes: int = 15

    password_reset_minutes: int = 30
    password_min_length: int = 12

    # Orígenes permitidos para peticiones que modifican datos (verificación de Origin)
    allowed_origins: list[str] = ["https://localhost:5173", "http://localhost:5173"]
    trust_proxy_headers: bool = False

    # Datos sensibles y archivos privados
    data_key: str = Field(min_length=40)  # base64 urlsafe de 32 bytes (AES-256-GCM)
    data_dir: str = "data"
    models_dir: str = "models"
    timezone: str = "America/La_Paz"

    # Servicio de visión (proceso aparte)
    worker_reload_seconds: int = 10

    # Despliegue sin proxy (p. ej. servidor Windows): la API sirve también el frontend compilado.
    web_dist: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
