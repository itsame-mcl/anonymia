# Python 3.13 : requis pour spaCy (pas de wheel Python 3.14+).
FROM python:3.13-slim

# Copie uniquement le binaire uv depuis l'image officielle
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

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

EXPOSE 8000

# Sur Linux, uvicorn utilise SelectorEventLoop par défaut : pas de workaround nécessaire
CMD ["uv", "run", "uvicorn", "anonymia.presentation.main:app", \
     "--host", "0.0.0.0", "--port", "8000"]
