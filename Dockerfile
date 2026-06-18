# Python 3.13 : requis pour l'extra nlp (spaCy n'a pas de wheel Python 3.14+).
# La sync de base n'inclut pas --extra nlp : le modèle fr_core_news_lg (~545 Mo)
# n'est pas embarqué. Pour une image avec spaCy, dériver depuis cette image et
# ajouter : RUN uv sync --extra nlp && python -m spacy download fr_core_news_lg
FROM python:3.13-slim

# Copie uniquement le binaire uv depuis l'image officielle
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# Couche dépendances (invalidée seulement si pyproject.toml ou uv.lock changent)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Couche code applicatif
COPY anonymia/ anonymia/
RUN uv sync --frozen --no-dev

EXPOSE 8000

# Sur Linux, uvicorn utilise SelectorEventLoop par défaut : pas de workaround nécessaire
CMD ["uv", "run", "uvicorn", "anonymia.presentation.main:app", \
     "--host", "0.0.0.0", "--port", "8000"]
