# Image de l'application AskData (API FastAPI et interface Streamlit).
# La base PostgreSQL et le serveur Ollama restent séparés (service « postgres » et Ollama
# installé sur la machine hôte, qui utilise la carte graphique).
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /uvx /bin/

WORKDIR /app

# 1. Dépendances seules (couche mise en cache tant que uv.lock ne change pas)
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# 2. Code de l'application
COPY src ./src
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000 8502

# Par défaut : l'API. Le service « ui » de docker-compose.yml remplace cette commande.
CMD ["uvicorn", "askdata.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
