import logging
from functools import lru_cache

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_logger = logging.getLogger(__name__)
_INSECURE_DEFAULT_KEY = "changeme-generate-a-strong-key-in-production"


class Settings(BaseSettings):
    database_url: str = "postgresql://anonymia:anonymia@localhost:5432/anonymia"
    secret_key: SecretStr = SecretStr(_INSECURE_DEFAULT_KEY)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    bootstrap_db: bool = False
    bootstrap_admin_username: str = ""
    bootstrap_admin_password: SecretStr = SecretStr("")

    # ── NLP local (FO1) ──────────────────────────────────────────────────────
    # Mettre spacy_enabled=true et lancer `python -m spacy download fr_core_news_lg`
    # pour activer le détecteur NER. Sans ces prérequis, l'application démarre
    # en mode dégradé (sans SpacyDetector).
    spacy_enabled: bool = False

    # ── LLM (SSPCloud ou Ollama local) ────────────────────────────────────────
    # Mettre llm_enabled=true et renseigner sspcloud_api_key + llm_model dans
    # .env pour activer la détection LLM. Sans ces variables, l'application
    # tourne en mode dégradé (regex seules).
    llm_enabled: bool = False
    llm_base_url: str = "https://llm.lab.sspcloud.fr/api"
    sspcloud_api_key: SecretStr = SecretStr("")
    llm_model: str = ""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def _warn_insecure_defaults(self) -> "Settings":
        if self.secret_key.get_secret_value() == _INSECURE_DEFAULT_KEY:
            _logger.critical(
                "SECRET_KEY utilise la valeur par défaut non sécurisée — "
                "définissez SECRET_KEY dans votre .env avant tout déploiement."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Renvoie une instance Settings mise en cache (lue une seule fois au démarrage).

    En test, court-circuiter via app.dependency_overrides[get_settings].
    """
    return Settings()
