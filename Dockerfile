# Python 3.13 : requis pour spaCy (pas de wheel Python 3.14+).
FROM python:3.13-slim

# Copie uniquement le binaire uv depuis l'image officielle
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Couche dépendances (invalidée seulement si pyproject.toml ou uv.lock changent)
# --extra nlp inclus ici pour que spaCy soit installé avant le téléchargement du modèle.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra nlp --no-install-project

# Couche modèle NER (~545 Mo, invalidée seulement si la version spaCy change)
# Doit venir avant COPY du code pour rester en cache lors des rebuilds applicatifs.
RUN uv run python -m spacy download fr_core_news_lg

# Couche code applicatif (invalidée à chaque changement de code)
COPY anonymia/ anonymia/
RUN uv sync --frozen --no-dev --extra nlp

EXPOSE 8000

# Sur Linux, uvicorn utilise SelectorEventLoop par défaut : pas de workaround nécessaire
CMD ["uv", "run", "uvicorn", "anonymia.presentation.main:app", \
     "--host", "0.0.0.0", "--port", "8000"]
