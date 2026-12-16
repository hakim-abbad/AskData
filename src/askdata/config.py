"""Configuration d'AskData, lue depuis le fichier .env à la racine du dépôt.

Toute la configuration passe par ici : aucun identifiant, nom de modèle ou URL n'est
écrit en dur dans le code. Changer de LLM = changer LLM_MODEL dans .env.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseModel):
    # --- PostgreSQL : l'agent n'utilise QUE le rôle lecteur ---
    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_reader_user: str = "askdata_reader"
    pg_reader_password: str = ""
    pg_db: str = "adventureworks"
    bird_db: str = "bird_minidev"
    rag_db: str = "askdata_rag"          # banque d'exemples (pgvector), lecture seule aussi
    statement_timeout_s: int = 30
    row_limit: int = 1000

    # --- LLM (via litellm : "fournisseur/modèle") ---
    llm_model: str = "ollama_chat/qwen2.5-coder:7b"
    ollama_base_url: str = "http://localhost:11434"
    llm_api_key: str = ""
    llm_temperature: float = 0.0
    llm_num_ctx: int = 16384
    llm_max_tokens: int = 1024
    llm_timeout_s: int = 600

    # --- Exemples dynamiques (RAG) ---
    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_device: str = "cpu"        # la carte graphique (4 Go) est occupée par le LLM
    # exemples ajoutés au prompt (0 = désactivé ; BIRD 49,0 % avec 3 contre 50,6 % sans, doc 07)
    n_examples: int = 0
    # sélection du schéma (0 = toutes) ; 8 : fr 60,0 → 70,7 %, en 66,0 → 70,0 % (doc 08)
    select_tables: int = 8

    # --- Réponse complète (partie 10) ---
    explain: bool = True                 # explication du résultat par le LLM (interface, API)

    # --- Suivi d'expériences ---
    mlflow_tracking_uri: str = "sqlite:///mlflow.db"


@lru_cache
def get_settings() -> Settings:
    """Lit .env une seule fois (les variables déjà définies dans l'environnement priment)."""
    load_dotenv(ROOT / ".env", encoding="utf-8-sig")
    e = os.environ.get
    s = Settings()
    return Settings(
        pg_host=e("POSTGRES_HOST", s.pg_host),
        pg_port=int(e("POSTGRES_PORT", s.pg_port)),
        pg_reader_user=e("ASKDATA_READER_USER", s.pg_reader_user),
        pg_reader_password=e("ASKDATA_READER_PASSWORD", s.pg_reader_password),
        pg_db=e("ASKDATA_DB", s.pg_db),
        bird_db=e("BIRD_DB", s.bird_db),
        rag_db=e("RAG_DB", s.rag_db),
        embedding_model=e("EMBEDDING_MODEL", s.embedding_model),
        embedding_device=e("EMBEDDING_DEVICE", s.embedding_device),
        n_examples=int(e("N_EXAMPLES", s.n_examples)),
        select_tables=int(e("SELECT_TABLES", s.select_tables)),
        explain=e("EXPLAIN", str(s.explain)).strip().lower() in ("1", "true", "yes", "oui"),
        statement_timeout_s=int(e("SQL_STATEMENT_TIMEOUT_S", s.statement_timeout_s)),
        row_limit=int(e("SQL_ROW_LIMIT", s.row_limit)),
        llm_model=e("LLM_MODEL", s.llm_model),
        ollama_base_url=e("OLLAMA_BASE_URL", s.ollama_base_url),
        llm_api_key=e("LLM_API_KEY", s.llm_api_key),
        llm_temperature=float(e("LLM_TEMPERATURE", s.llm_temperature)),
        llm_num_ctx=int(e("LLM_NUM_CTX", s.llm_num_ctx)),
        llm_max_tokens=int(e("LLM_MAX_TOKENS", s.llm_max_tokens)),
        llm_timeout_s=int(e("LLM_TIMEOUT_S", s.llm_timeout_s)),
        mlflow_tracking_uri=e("MLFLOW_TRACKING_URI", s.mlflow_tracking_uri),
    )
