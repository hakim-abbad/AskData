"""Encodage des questions en vecteurs (embeddings) avec sentence-transformers.

Modèle par défaut : intfloat/multilingual-e5-small (118 M de paramètres, 384 dimensions,
environ 470 Mo). Il est multilingue : une question en français ou en darija et sa
traduction anglaise ont des vecteurs proches, ce qui permet de retrouver des exemples
anglais (Spider) à partir d'une question posée dans n'importe quelle langue du projet.

Les modèles E5 attendent un préfixe : « query: » pour une recherche symétrique
(question contre question), le cas ici.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

DEFAULT_EMBEDDING_MODEL = "intfloat/multilingual-e5-small"


class Embedder:
    """Charge le modèle à la première utilisation (quelques secondes), puis le garde."""

    def __init__(self, model_name: str = DEFAULT_EMBEDDING_MODEL, device: str | None = None):
        self.model_name = model_name
        self.device = device
        self._model = None

    @property
    def prefix(self) -> str:
        return "query: " if "e5" in self.model_name.lower() else ""

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # import lourd : différé

            self._model = SentenceTransformer(self.model_name, device=self.device)
        return self._model

    @property
    def dimension(self) -> int:
        return int(self._load().get_sentence_embedding_dimension())

    def encode(self, texts: Sequence[str], batch_size: int = 64) -> np.ndarray:
        """Vecteurs normalisés (norme 1) : la distance cosinus devient un simple produit."""
        model = self._load()
        return model.encode([self.prefix + t.strip() for t in texts], batch_size=batch_size,
                            normalize_embeddings=True, convert_to_numpy=True,
                            show_progress_bar=len(texts) > 200)
