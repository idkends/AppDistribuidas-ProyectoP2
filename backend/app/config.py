"""Configuración leída de variables de entorno (docker-compose.yml)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Configuracion(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", case_sensitive=False)

    database_url: str = "postgresql+psycopg://biblioteca:biblioteca@db:5432/biblioteca"

    # [AUTH] Clave con la que se firman los JWT (HS256). En producción debe ser
    # larga, aleatoria y venir de un gestor de secretos, nunca del repositorio.
    jwt_secreto: str = "cambia-este-secreto-de-desarrollo-por-uno-largo-y-aleatorio"
    jwt_minutos_validez: int = 60
    jwt_emisor: str = "biblioteca-api"

    # [OBS]
    servicio_nombre: str = "biblioteca-backend"
    otel_exporter_otlp_endpoint: str = "http://observabilidad:4317"
    entorno: str = "docker-compose"

    # Permite las cabeceras de demostración ACID (X-Demo-*). Desactivar en producción.
    demos_habilitadas: bool = True
    cargar_datos_iniciales: bool = True


@lru_cache
def configuracion() -> Configuracion:
    return Configuracion()
