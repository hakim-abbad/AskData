"""Vérifie la présence ET la structure des jeux de données dans data/raw/.

Contrôles réels : nombre de questions dans les fichiers JSON et nombre de bases .sqlite
au niveau attendu (<dossier>/<base>/<base>.sqlite), pour détecter les dossiers en double
ou les extractions incomplètes.

Usage : uv run python scripts/check_manual_datasets.py
Code de sortie 0 si tout est conforme, 1 sinon.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from _common import RAW


def n_questions(path: Path) -> int:
    return len(json.loads(path.read_text(encoding="utf-8")))


def n_sqlite(folder: Path) -> int:
    """Bases rangées au bon niveau : folder/<base>/<base>.sqlite."""
    return sum(1 for d in folder.iterdir() if (d / f"{d.name}.sqlite").is_file())


# (jeu, chemin relatif à data/raw/, type de contrôle, valeur attendue, description)
EXPECTED = [
    ("Spider", "spider/spider_data/dev.json", "questions", 1034, "questions de dev"),
    ("Spider", "spider/spider_data/train_spider.json", "questions", 7000,
     "questions d'entraînement"),
    ("Spider", "spider/spider_data/tables.json", "questions", 166, "schémas des bases"),
    ("Spider", "spider/spider_data/database", "sqlite", 166, "bases SQLite"),
    ("BIRD dev", "bird/dev/dev.json", "questions", 1534, "questions de dev"),
    ("BIRD dev", "bird/dev/dev_tables.json", "questions", 11, "schémas des bases"),
    ("BIRD dev", "bird/dev/dev_databases", "sqlite", 11, "bases SQLite"),
    ("BIRD mini-dev", "bird/minidev/MINIDEV/mini_dev_sqlite.json", "questions", 500,
     "questions, dialecte SQLite"),
    ("BIRD mini-dev", "bird/minidev/MINIDEV/mini_dev_postgresql.json", "questions", 500,
     "questions, dialecte PostgreSQL"),
    ("BIRD mini-dev", "bird/minidev/MINIDEV/mini_dev_mysql.json", "questions", 500,
     "questions, dialecte MySQL"),
    ("BIRD mini-dev", "bird/minidev/MINIDEV_postgresql/BIRD_dev.sql", "file", None,
     "dump PostgreSQL des 11 bases"),
    ("BIRD mini-dev", "bird/minidev/MINIDEV_mysql/BIRD_dev.sql", "file", None,
     "dump MySQL des 11 bases"),
    ("AdventureWorks", "adventureworks/AdventureWorks-oltp-install-script.zip", "file", None,
     "CSV Microsoft (setup_adventureworks.py)"),
]


def check(path: Path, kind: str, expected: int | None) -> tuple[bool, str]:
    if not path.exists():
        return False, "absent"
    try:
        if kind == "questions":
            n = n_questions(path)
            return n == expected, f"{n} (attendu {expected})"
        if kind == "sqlite":
            n = n_sqlite(path)
            return n == expected, f"{n} bases (attendu {expected})"
        return path.stat().st_size > 0, f"{path.stat().st_size / 1e6:.1f} Mo"
    except Exception as exc:
        return False, f"illisible : {exc}"


def main() -> None:
    problems = 0
    print(f"{'Jeu':<15} {'État':<9} {'Détail':<26} Chemin")
    for name, rel, kind, expected, desc in EXPECTED:
        ok, detail = check(RAW / rel, kind, expected)
        problems += not ok
        print(f"{name:<15} {'OK' if ok else 'PROBLÈME':<9} {detail:<26} data/raw/{rel}  ({desc})")
    if problems:
        print(f"\n{problems} problème(s) : voir data/raw/spider/README.md "
              "et data/raw/bird/README.md")
        sys.exit(1)
    print("\nTous les jeux de données sont présents et bien structurés.")


if __name__ == "__main__":
    main()
