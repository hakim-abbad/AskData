"""Exemples dynamiques : retrouver les paires question -> SQL les plus proches d'une question.

La banque d'exemples (base `askdata_rag`, table `examples`) est construite une fois par
scripts/build_example_bank.py à partir de Spider train. À chaque question, l'agent :
  1. encode la question en vecteur (askdata.rag.embeddings) ;
  2. demande à PostgreSQL les k exemples les plus proches (distance cosinus, opérateur
     `<=>` de pgvector, index HNSW) ;
  3. les ajoute au prompt (prompt agent_v4) comme modèles de requêtes.

Les exemples portent sur d'AUTRES bases que celle interrogée : ils montrent des formes
de requêtes (jointure, GROUP BY + HAVING, sous-requête...), pas des noms de tables.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import psycopg

from askdata.config import Settings, get_settings
from askdata.db import connect
from askdata.rag.embeddings import Embedder

RAG_TABLE = "examples"
INFO_TABLE = "bank_info"


@dataclass
class Example:
    question: str
    sql: str
    db_id: str
    source: str
    distance: float = 0.0

    def as_dict(self) -> dict:
        return asdict(self)


def format_examples(examples: list[Example]) -> str:
    """Bloc de texte inséré dans le prompt (vide s'il n'y a pas d'exemple)."""
    if not examples:
        return ""
    parts = ["Examples of questions and their SQL on OTHER databases (use them only as "
             "patterns for the query structure; their tables and columns do not exist here):"]
    for i, ex in enumerate(examples, 1):
        parts.append(f"Example {i}\nQuestion: {ex.question}\nSQL: {ex.sql}")
    return "\n\n".join(parts) + "\n"


class ExampleRetriever:
    """Recherche des k exemples les plus proches dans la banque pgvector.

    Connexion avec le rôle lecteur (askdata_reader), comme le reste de l'agent.

    Args:
        conn: connexion déjà ouverte (tests) ; sinon ouverte sur RAG_DB.
        embedder: encodeur déjà chargé (partagé entre plusieurs agents).
    """

    def __init__(self, settings: Settings | None = None, conn: psycopg.Connection | None = None,
                 embedder: Embedder | None = None):
        self.settings = settings or get_settings()
        self._own_conn = conn is None
        self.conn = conn or connect(self.settings.rag_db, settings=self.settings)
        from pgvector.psycopg import register_vector

        register_vector(self.conn)
        info = dict(self.conn.execute(f"SELECT key, value FROM {INFO_TABLE}").fetchall())
        self.bank_model = info.get("embedding_model", "")
        self.size = int(info.get("n_examples", 0))
        model = (embedder.model_name if embedder else self.settings.embedding_model)
        if self.bank_model and self.bank_model != model:
            raise ValueError(f"La banque a été encodée avec {self.bank_model}, pas {model} : "
                             "reconstruire la banque ou changer EMBEDDING_MODEL.")
        self.embedder = embedder or Embedder(self.bank_model or model,
                                             device=self.settings.embedding_device)

    def search(self, question: str, k: int = 3) -> list[Example]:
        if k <= 0:
            return []
        vec = self.embedder.encode([question])[0]
        rows = self.conn.execute(
            f"SELECT question, sql, db_id, source, embedding <=> %s AS d "
            f"FROM {RAG_TABLE} ORDER BY embedding <=> %s LIMIT %s",
            (vec, vec, k),
        ).fetchall()
        return [Example(q, s, db, src, float(d)) for q, s, db, src, d in rows]

    def close(self) -> None:
        if self._own_conn:
            self.conn.close()
