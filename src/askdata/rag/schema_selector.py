"""Sélection du schéma : n'envoyer au LLM que les tables utiles à la question.

Sur AdventureWorks (68 tables), le schéma enrichi complet fait ≈ 7 000 tokens à chaque appel.
Le sélecteur :
  1. décrit chaque table par une phrase (nom, commentaire, colonnes) et l'encode une fois,
     au démarrage, avec le même modèle multilingue que la banque d'exemples ;
  2. pour chaque question, garde les `top_k` tables les plus proches (similarité cosinus) ;
  3. ajoute les tables « ponts » qui relient ces tables par clés étrangères (chemin le plus
     court dans le graphe des FK), sinon le LLM ne pourrait pas écrire les jointures ;
  4. ne garde que les FK entre tables gardées, puis rend ce sous-schéma.

Les vecteurs des tables sont gardés en mémoire (une base de 68 tables s'encode en moins
d'une seconde et reste ainsi toujours à jour), contrairement à la banque d'exemples
(8 604 lignes, stockées et indexées dans pgvector).
"""

from __future__ import annotations

from collections import deque

import numpy as np

from askdata.db.schema import DatabaseSchema, Table

MAX_COLS_IN_TEXT = 40


def table_text(t: Table) -> str:
    """Phrase qui décrit une table pour l'encodeur (« passage »)."""
    cols = []
    for c in t.columns[:MAX_COLS_IN_TEXT]:
        cols.append(f"{c.name} ({c.description})" if c.description else c.name)
    head = f"{t.schema_name}.{t.name}".replace("_", " ")
    desc = f" {t.description}" if t.description else ""
    return f"Table {head}.{desc} Columns: {', '.join(cols)}."


class SchemaSelector:
    """Choisit un sous-ensemble de tables pour une question.

    Args:
        schema: schéma complet (déjà enrichi si on veut des descriptions de colonnes).
        embedder: objet avec `encode(texts, kind=...)` (askdata.rag.embeddings.Embedder).
        top_k: nombre de tables gardées par similarité, avant ajout des ponts.
        max_tables: plafond après ajout des ponts.
        min_tables: en dessous de ce nombre de tables, pas de sélection (schéma déjà court,
            le cas des bases BIRD).
    """

    def __init__(self, schema: DatabaseSchema, embedder, top_k: int = 6, max_tables: int = 14,
                 min_tables: int = 15):
        self.schema = schema
        self.embedder = embedder
        self.top_k = top_k
        self.max_tables = max_tables
        self.active = len(schema.tables) >= min_tables and top_k > 0
        self.names = [t.full_name for t in schema.tables]
        self._index = {n: i for i, n in enumerate(self.names)}
        self._graph: list[set[int]] = [set() for _ in schema.tables]
        for i, t in enumerate(schema.tables):
            for fk in t.foreign_keys:
                j = self._index.get(f"{fk.ref_schema}.{fk.ref_table}")
                if j is not None and j != i:
                    self._graph[i].add(j)
                    self._graph[j].add(i)
        self._vecs = (np.asarray(embedder.encode([table_text(t) for t in schema.tables],
                                                 kind="passage"))
                      if self.active else None)

    def scores(self, question: str) -> np.ndarray:
        q = np.asarray(self.embedder.encode([question], kind="query"))[0]
        return self._vecs @ q

    def _path(self, src: int, targets: set[int]) -> list[int]:
        """Plus court chemin (en tables) de src vers l'une des cibles, dans le graphe des FK."""
        prev = {src: None}
        todo = deque([src])
        while todo:
            u = todo.popleft()
            if u in targets and u != src:
                path = []
                while u is not None:
                    path.append(u)
                    u = prev[u]
                return path
            for v in self._graph[u]:
                if v not in prev:
                    prev[v] = u
                    todo.append(v)
        return []

    def select_indices(self, question: str, scores: np.ndarray | None = None) -> list[int]:
        """Indices des tables gardées ; `scores` déjà calculés (évaluation) ou None."""
        if not self.active:
            return list(range(len(self.names)))
        order = np.argsort(-(self.scores(question) if scores is None else scores))
        chosen = [int(i) for i in order[: self.top_k]]
        kept = {chosen[0]}
        for i in chosen[1:]:  # relier chaque table au groupe déjà gardé
            if i in kept:
                continue
            path = self._path(i, kept)
            add = set(path) if path else {i}   # pas de chemin : la table seule
            if len(kept | add) <= self.max_tables:
                kept |= add
            elif len(kept) < self.max_tables:
                kept.add(i)                    # plafond atteint : la table sans ses ponts
        return sorted(kept)

    def select(self, question: str) -> DatabaseSchema:
        """Sous-schéma pour la question (FK vers des tables absentes retirées)."""
        idx = self.select_indices(question)
        keep = {self.names[i] for i in idx}
        tables = []
        for i in idx:
            t = self.schema.tables[i]
            fks = [fk for fk in t.foreign_keys if f"{fk.ref_schema}.{fk.ref_table}" in keep]
            tables.append(t.model_copy(update={"foreign_keys": fks}))
        return DatabaseSchema(database=self.schema.database, tables=tables)
