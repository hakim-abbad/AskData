"""Vérifie le jeu d'évaluation multilingue sur la base adventureworks.

Pour chaque question : les 4 versions (fr, en, darija_ar, darija_latn) sont présentes,
la requête de référence passe le validateur, s'exécute avec le rôle askdata_reader et
renvoie le nombre de lignes attendu (`expected_rows`, mesuré à la création du jeu).
Un écart signale soit une erreur dans le jeu, soit une base différente.

Usage :
  uv run python eval/check_eval_set.py
  uv run python eval/check_eval_set.py --file data/eval/askdata_multilingue_v1.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from askdata.config import ROOT
from askdata.db import connect, execute_query
from askdata.tools.sql_validator import validate_sql

DEFAULT_FILE = ROOT / "data" / "eval" / "askdata_multilingue_v1.json"


def check(data: dict, conn) -> list[str]:
    problems: list[str] = []
    langs = data["languages"]
    ids = Counter(it["id"] for it in data["items"])
    problems += [f"identifiant en double : {i}" for i, n in ids.items() if n > 1]
    for it in data["items"]:
        missing = [lg for lg in langs if not it["question"].get(lg, "").strip()]
        if missing:
            problems.append(f"{it['id']} : version(s) manquante(s) {missing}")
        v = validate_sql(it["sql"], row_limit=None)
        if not v.ok:
            problems.append(f"{it['id']} : refusée par le validateur : {v.error}")
            continue
        res = execute_query(conn, it["sql"], row_limit=100_000)
        if not res.ok:
            problems.append(f"{it['id']} : erreur PostgreSQL : {res.error}")
        elif len(res.rows) != it["expected_rows"]:
            problems.append(f"{it['id']} : {len(res.rows)} lignes au lieu de "
                            f"{it['expected_rows']}")
    return problems


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file", type=Path, default=DEFAULT_FILE)
    args = p.parse_args()
    data = json.loads(args.file.read_text(encoding="utf-8"))
    items = data["items"]
    print(f"{data['name']} : {len(items)} questions × {len(data['languages'])} langues")
    print("Difficulté :", dict(Counter(it["difficulty"] for it in items)))
    print("Domaine    :", dict(Counter(it["domain"] for it in items).most_common()))
    with connect(data["database"]) as conn:
        problems = check(data, conn)
    for pb in problems:
        print("[KO]", pb)
    print(f"{'[ok] aucun problème' if not problems else f'{len(problems)} problème(s)'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
