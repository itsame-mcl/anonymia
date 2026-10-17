# Python 3.13 : requis pour spaCy (pas de wheel Python 3.14+).
FROM python:3.13-slim

# Copie uniquement le binaire uv depuis l'image officielle
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Utilisateur applicatif sans privilège : le processus ne tourne jamais en root.
RUN groupadd --system app && useradd --system --gid app --home-dir /app --shell /usr/sbin/nologin app

WORKDIR /app

# Couche dépendances (invalidée seulement si pyproject.toml ou uv.lock changent)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra nlp --no-install-project

# Couche code applicatif (invalidée à chaque changement de code)
COPY anonymia/ anonymia/
RUN uv sync --frozen --no-dev --extra nlp

# Couche modèle NER (~545 Mo). Doit venir APRÈS le dernier uv sync :
# uv sync réinstalle les packages du lockfile et supprimerait le modèle
# s'il était téléchargé avant (fr_core_news_lg n'est pas dans uv.lock).
# Cache invalidé uniquement si la version spaCy change dans uv.lock.
RUN uv run python -m spacy download fr_core_news_lg

RUN chown -R app:app /app
USER app

EXPOSE 8000

# Sur Linux, uvicorn utilise SelectorEventLoop par défaut : pas de workaround nécessaire.
# --proxy-headers : derrière un ingress, l'IP cliente (limitation de débit) est
# lue dans X-Forwarded-For ; restreindre --forwarded-allow-ips à l'ingress en prod.
CMD ["uv", "run", "--no-sync", "uvicorn", "anonymia.presentation.main:app", \
     "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
