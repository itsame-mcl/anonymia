from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql://anonymia:anonymia@localhost:5432/anonymia"
    secret_key: str = "changeme-generate-a-strong-key-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    bootstrap_db: bool = False

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    """Renvoie une instance Settings mise en cache (lue une seule fois au démarrage).

    En test, court-circuiter via app.dependency_overrides[get_settings].
    """
    return Settings()
