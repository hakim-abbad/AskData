"""Vérifie la présence des jeux de données à télécharger manuellement (Google Drive).

Usage : uv run python scripts/check_manual_datasets.py
Code de sortie 0 si tout est présent, 1 sinon (utile en CI ou avant une évaluation).
"""

from __future__ import annotations

import sys

from _common import RAW

# (jeu, chemin attendu relatif à data/raw/, description)
EXPECTED = [
    ("Spider", "spider/spider_data/dev.json", "questions de dev (1 034)"),
    ("Spider", "spider/spider_data/tables.json", "schémas des bases"),
    ("Spider", "spider/spider_data/database", "dossier des bases SQLite"),
    ("BIRD dev", "bird/dev/dev.json", "questions de dev (1 534)"),
    ("BIRD dev", "bird/dev/dev_tables.json", "schémas des bases"),
    ("BIRD dev", "bird/dev/dev_databases", "dossier des bases SQLite"),
    ("BIRD mini-dev", "bird/minidev/minidev/MINIDEV/mini_dev_postgresql.json",
     "500 questions, téléchargé par download_bird_minidev.py"),
    ("BIRD mini-dev", "bird/minidev/minidev/MINIDEV/dev_databases", "11 bases SQLite"),
    ("AdventureWorks", "adventureworks/AdventureWorks-oltp-install-script.zip",
     "téléchargé par setup_adventureworks.py"),
]


def main() -> None:
    missing = 0
    print(f"{'Jeu':<15} {'État':<9} Chemin")
    for name, rel, desc in EXPECTED:
        path = RAW / rel
        ok = path.exists() and (path.is_file() or any(path.iterdir()))
        missing += not ok
        print(f"{name:<15} {'présent' if ok else 'ABSENT':<9} data/raw/{rel}  ({desc})")
    if missing:
        print(f"\n{missing} élément(s) manquant(s) : voir data/raw/spider/README.md "
              "et data/raw/bird/README.md")
        sys.exit(1)
    print("\nTous les jeux de données sont présents.")


if __name__ == "__main__":
    main()
