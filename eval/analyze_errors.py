"""Analyse des erreurs d'un run d'évaluation BIRD (fichier JSONL produit par run_bird.py).

Classe automatiquement chaque question ratée :
  * échecs techniques (SQL refusé ou erreur PostgreSQL), par cause, d'après le message d'erreur ;
  * erreurs de sens (SQL exécuté, résultat différent de la référence), par « forme » du
    résultat : résultat vide, colonnes en trop ou manquantes, nombre de lignes différent,
    valeurs différentes.

Calcule aussi deux indicateurs transverses (nombre de tables, valeurs littérales) et un
plafond : combien de réponses deviendraient justes si le modèle ne renvoyait que les
colonnes demandées.

Usage :
  uv run python eval/analyze_errors.py eval/results/<run>.jsonl
  uv run python eval/analyze_errors.py eval/results/<run>.jsonl --sample 30 --seed 0
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

EXEC_CAUSES: list[tuple[str, str]] = [
    (r"column .* does not exist", "Colonne inexistante"),
    (r"function .* does not exist|operator does not exist: .*\(",
     "Fonction inexistante / mauvais type d'argument"),
    (r"must appear in the GROUP BY|aggregate function", "GROUP BY / agrégat mal formé"),
    (r"operator does not exist|cannot be matched|invalid input syntax", "Types incompatibles"),
    (r"division by zero", "Division par zéro"),
    (r"is ambiguous", "Colonne ambiguë"),
    (r"relation .* does not exist|missing FROM-clause", "Table inexistante / alias manquant"),
    (r"syntax error|Syntaxe|Expected|Unexpected|Invalid expression", "Syntaxe"),
]

SHAPE_LABELS = {
    "pred_vide": "Résultat vide alors que la référence en a un",
    "gold_vide": "Référence vide, prédiction non vide",
    "cols_en_trop_contient_reponse": "Colonnes en trop (la bonne réponse est dedans)",
    "cols_en_trop": "Colonnes en trop (et réponse fausse)",
    "cols_manquantes": "Colonnes manquantes",
    "nb_lignes_diff": "Bonnes colonnes, nombre de lignes différent",
    "valeurs_diff": "Bonnes colonnes, même nombre de lignes, valeurs différentes",
}


def load(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def exec_cause(error: str | None) -> str:
    msg = error or ""
    for pattern, label in EXEC_CAUSES:
        if re.search(pattern, msg, re.IGNORECASE):
            return label
    return "Autre"


def _ncols(preview: list[list]) -> int | None:
    return len(preview[0]) if preview else None


def _first_row_values(preview: list[list]) -> set[str]:
    return {str(v) for v in preview[0]} if preview else set()


def result_shape(r: dict) -> str:
    """Forme de l'écart entre résultat prédit et résultat de référence."""
    if r["pred_rows"] == 0 and r["gold_rows"] > 0:
        return "pred_vide"
    if r["gold_rows"] == 0:
        return "gold_vide"
    gc, pc = _ncols(r["gold_preview"]), _ncols(r["pred_preview"])
    if gc != pc:
        if pc is not None and gc is not None and pc > gc:
            gold_vals = _first_row_values(r["gold_preview"])
            pred_vals = _first_row_values(r["pred_preview"])
            return "cols_en_trop_contient_reponse" if gold_vals <= pred_vals else "cols_en_trop"
        return "cols_manquantes"
    if r["gold_rows"] != r["pred_rows"]:
        return "nb_lignes_diff"
    return "valeurs_diff"


def n_tables(sql: str | None) -> int:
    return len(re.findall(r"\b(?:from|join)\s+(?!\()", sql or "", re.IGNORECASE))


def literals(sql: str | None) -> set[str]:
    return {x.lower() for x in re.findall(r"'([^']*)'", sql or "")}


def analyze(records: list[dict]) -> dict:
    n = len(records)
    correct = [r for r in records if r["correct"]]
    technical = [r for r in records if r["status"] in ("invalid_sql", "execution_error", "no_sql",
                                                       "llm_error")]
    semantic = [r for r in records if r["status"] == "ok" and not r["correct"]]

    causes = Counter(exec_cause(r["error"]) for r in technical)
    shapes = Counter(result_shape(r) for r in semantic)

    more_tables = sum(n_tables(r["pred_sql"]) > n_tables(r["gold_sql"]) for r in semantic)
    fewer_tables = sum(n_tables(r["pred_sql"]) < n_tables(r["gold_sql"]) for r in semantic)
    new_literals = sum(bool(literals(r["pred_sql"]) - literals(r["gold_sql"])) for r in semantic)

    by_db: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        key = "juste" if r["correct"] else ("technique" if r in technical else "sens")
        by_db[r["db_id"]][key] += 1

    return {
        "n": n,
        "correct": len(correct),
        "technical": len(technical),
        "semantic": len(semantic),
        "exec_causes": dict(causes.most_common()),
        "semantic_shapes": {k: shapes.get(k, 0) for k in SHAPE_LABELS},
        "semantic_more_tables": more_tables,
        "semantic_fewer_tables": fewer_tables,
        "semantic_new_literals": new_literals,
        "ceiling_only_asked_columns": shapes.get("cols_en_trop_contient_reponse", 0),
        "by_db": {db: dict(c) for db, c in sorted(by_db.items())},
    }


def print_report(a: dict) -> None:
    n = a["n"]

    def pct(x: int) -> str:
        return f"{100 * x / n:.1f} %"

    print(f"Questions : {n}  |  justes : {a['correct']} ({pct(a['correct'])})")
    print(f"Échecs techniques : {a['technical']} ({pct(a['technical'])})")
    for label, k in a["exec_causes"].items():
        print(f"  - {label:<50} {k}")
    print(f"Erreurs de sens : {a['semantic']} ({pct(a['semantic'])})")
    for key, k in a["semantic_shapes"].items():
        print(f"  - {SHAPE_LABELS[key]:<62} {k}")
    print("Indicateurs sur les erreurs de sens :")
    print(f"  - plus de tables que la référence  : {a['semantic_more_tables']}")
    print(f"  - moins de tables que la référence : {a['semantic_fewer_tables']}")
    print(f"  - valeur littérale absente de la référence : {a['semantic_new_literals']}")
    c = a["ceiling_only_asked_columns"]
    print(f"Plafond « seulement les colonnes demandées » : +{c} réponses (+{pct(c)})")


def write_sample(records: list[dict], k: int, seed: int, out: Path) -> None:
    """Échantillon d'erreurs de sens à annoter à la main (CSV, colonne `cause` vide)."""
    import csv

    semantic = [r for r in records if r["status"] == "ok" and not r["correct"]]
    rng = random.Random(seed)
    sample = rng.sample(semantic, min(k, len(semantic)))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["question_id", "db_id", "difficulty", "question", "evidence", "gold_sql",
                    "pred_sql", "forme", "cause"])
        for r in sample:
            w.writerow([r["question_id"], r["db_id"], r["difficulty"], r["question"],
                        r["evidence"], " ".join(r["gold_sql"].split()),
                        " ".join((r["pred_sql"] or "").split()), result_shape(r), ""])
    print(f"Échantillon écrit : {out}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("jsonl", type=Path)
    p.add_argument("--sample", type=int, default=0, help="écrire N erreurs de sens à annoter")
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args()

    records = load(args.jsonl)
    a = analyze(records)
    print_report(a)
    out = args.jsonl.parent / (args.jsonl.stem + ".errors.json")
    out.write_text(json.dumps(a, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Résumé écrit : {out}")
    if args.sample:
        name = args.jsonl.stem + f".sample{args.sample}.csv"
        write_sample(records, args.sample, args.seed, Path("eval/error_analysis") / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
