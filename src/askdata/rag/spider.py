"""Lecture de Spider train et conversion de ses requêtes SQLite vers PostgreSQL.

Utilisé par la banque d'exemples (scripts/build_example_bank.py) et par le jeu
d'entraînement du fine-tuning (training/prepare_dataset.py). Seules les parties
**train** de Spider sont lues : BIRD et le jeu multilingue servent à l'évaluation.
"""

from __future__ import annotations

import json
from pathlib import Path

import sqlglot
from sqlglot import exp

from askdata.config import ROOT

SPIDER_DIR = ROOT / "data" / "raw" / "spider" / "spider_data"
TRAIN_FILES = ("train_spider.json", "train_others.json")


def to_postgres(sql: str) -> str | None:
    """SQLite (Spider) -> PostgreSQL, identifiants non quotés mis en minuscules.

    Piège traité : Spider écrit les chaînes entre guillemets doubles (`state = "AZ"`).
    SQLite l'accepte, mais en PostgreSQL `"AZ"` désigne une COLONNE. Un tiers des requêtes
    de Spider train (2 848 sur 8 659) sont concernées : chaque « colonne » entre guillemets
    doubles sans nom de table est donc remise en chaîne `'AZ'` (Spider ne met jamais ses
    vrais noms de colonnes entre guillemets).

    Renvoie None si sqlglot ne sait pas lire ou traduire la requête.
    """
    try:
        tree = sqlglot.parse_one(sql, read="sqlite")
    except sqlglot.errors.ParseError:
        return None

    def lower(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Column) and not node.table and node.this.quoted:
            return exp.Literal.string(node.name)          # "AZ" -> 'AZ'
        if isinstance(node, exp.Identifier) and not node.quoted:
            node.set("this", node.this.lower())
        return node

    try:
        return tree.transform(lower).sql(dialect="postgres")
    except Exception:  # fonction sans équivalent : on écarte l'exemple
        return None


def load_train(spider_dir: Path = SPIDER_DIR) -> list[dict]:
    """Toutes les questions de Spider train (champs db_id, question, query...)."""
    items: list[dict] = []
    for name in TRAIN_FILES:
        items += json.loads((spider_dir / name).read_text("utf-8"))
    return items
