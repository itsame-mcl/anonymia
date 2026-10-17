import logging
from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_logger = logging.getLogger(__name__)
_INSECURE_DEFAULT_KEY = "changeme-generate-a-strong-key-in-production"
# Valeurs de repli connues publiquement (dépôt, docker-compose.yml). Leur usage
# est toléré pour le développement mais signalé : la responsabilité du choix
# d'une clé robuste revient à l'exploitant.
_KNOWN_DEFAULT_KEYS: frozenset[str] = frozenset(
    {_INSECURE_DEFAULT_KEY, "changeme-not-for-production-32-bytes-min"}
)
# RFC 7518 §3.2 : une clé HMAC-SHA256 doit faire au moins 256 bits.
MIN_SECRET_KEY_BYTES: int = 32


class Settings(BaseSettings):
    database_url: str = "postgresql://anonymia:anonymia@localhost:5432/anonymia"
    secret_key: SecretStr = SecretStr(_INSECURE_DEFAULT_KEY)
    # Algorithmes symétriques uniquement : la clé est un secret partagé, jamais
    # une clé publique — évite toute confusion d'algorithme (cf. avis PyJWT).
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    # Durée courte : la révocation (désactivation, changement de rôle) n'est
    # effective qu'à l'expiration pour les routes sans vérification BDD.
    access_token_expire_minutes: int = 15
    bootstrap_db: bool = False
    bootstrap_admin_username: str = ""
    bootstrap_admin_password: SecretStr = SecretStr("")

    # ── Exposition de l'API ──────────────────────────────────────────────────
    # Inscription publique (POST /auth/register). Fermée par défaut : les
    # comptes sont créés par un administrateur (POST /admin/users).
    registration_open: bool = False
    # Documentation interactive (/docs, /redoc, /openapi.json). À n'activer
    # qu'en développement.
    expose_api_docs: bool = False
    log_level: str = "INFO"

    # ── Limitation de débit (en mémoire, par processus) ──────────────────────
    rate_limit_enabled: bool = True
    # Routes d'authentification : par adresse IP cliente.
    rate_limit_auth_per_minute: int = 10
    # Routes de traitement (détection / anonymisation) : par utilisateur.
    rate_limit_processing_per_minute: int = 30
    # Coût supplémentaire décompté quand une injection de prompt est détectée :
    # un compte qui multiplie les tentatives atteint sa limite plus vite.
    rate_limit_injection_penalty: int = 5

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
    # Garde-fous de coût et de disponibilité sur chaque appel LLM.
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 1
    llm_max_output_tokens: int = 4096
    # Seuil de confiance au-delà duquel le verdict du juge (FO3) est considéré
    # comme une injection avérée (audit, pénalité de débit, fallback FO2).
    injection_judge_threshold: float = 0.5

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def _check_secret_key(self) -> "Settings":
        key = self.secret_key.get_secret_value()
        if len(key.encode()) < MIN_SECRET_KEY_BYTES:
            raise ValueError(
                f"SECRET_KEY trop courte ({len(key.encode())} octets) : "
                f"au moins {MIN_SECRET_KEY_BYTES} octets sont requis pour {self.jwt_algorithm}."
            )
        if key in _KNOWN_DEFAULT_KEYS:
            _logger.warning(
                "SECRET_KEY utilise une valeur par défaut connue publiquement — "
                "tout détenteur du dépôt peut forger des tokens. Définissez "
                "SECRET_KEY dans votre .env avant tout déploiement."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Renvoie une instance Settings mise en cache (lue une seule fois au démarrage).

    En test, court-circuiter via app.dependency_overrides[get_settings].
    """
    return Settings()
