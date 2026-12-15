"""Mesure la sélection du schéma SANS LLM : les bonnes tables sont-elles gardées ?

Pour chaque question du jeu multilingue (AdventureWorks) et chaque langue :
  * tables de la requête de référence (lues par sqlglot) ;
  * tables gardées par le sélecteur pour plusieurs valeurs de k ;
  * rappel « complet » = toutes les tables de la référence sont gardées (sinon le LLM ne
    peut pas écrire la bonne requête) ; rappel moyen par table ; taille du schéma envoyé.

Rapide (≈ 1 min, encodeur seul) : sert à choisir k avant de lancer une évaluation complète.

Usage :
  uv run python eval/eval_schema_selection.py
  uv run python eval/eval_schema_selection.py --ks 4 6 8 --langs fr en
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime

import sqlglot
from sqlglot import exp

from askdata.config import ROOT, get_settings
from askdata.db import connect, extract_schema, render_schema
from askdata.db.enrichment import add_table_comments, enrich_schema
from askdata.db.schema import DatabaseSchema
from askdata.rag.embeddings import Embedder
from askdata.rag.schema_selector import SchemaSelector

EVAL_FILE = ROOT / "data" / "eval" / "askdata_multilingue_v1.json"
OUT_DIR = ROOT / "eval" / "results"


def gold_tables(sql: str) -> set[str]:
    """Tables (schéma.table) lues par la requête de référence, sans les CTE."""
    tree = sqlglot.parse_one(sql, read="postgres")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    out = set()
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if name in ctes and not t.db:
            continue
        out.add(f"{t.db.lower()}.{name}" if t.db else name)
    return out


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ks", nargs="*", type=int, default=[3, 4, 5, 6, 8, 10])
    p.add_argument("--langs", nargs="*", default=["fr", "en", "darija_ar", "darija_latn"])
    args = p.parse_args()

    settings = get_settings()
    data = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    conn = connect(data["database"], settings=settings)
    schema = extract_schema(conn)
    enrich_schema(conn, schema)
    n_comments = add_table_comments(conn, schema)
    conn.close()
    full_chars = len(render_schema(schema, qualify=True, annotate=True))
    print(f"Schéma : {len(schema.tables)} tables ({n_comments} avec commentaire), "
          f"{full_chars:,} caractères enrichi complet")

    embedder = Embedder(settings.embedding_model, device=settings.embedding_device)
    selector = SchemaSelector(schema, embedder, top_k=max(args.ks))
    known = set(selector.names)
    items = data["items"]
    golds = [gold_tables(it["sql"]) for it in items]
    unknown = {t for g in golds for t in g} - known
    if unknown:
        print(f"[attention] tables de référence absentes du schéma : {sorted(unknown)}")

    results: dict[str, dict] = {}
    for lang in args.langs:
        qs = [it["question"][lang] for it in items]
        scores = [selector.scores(q) for q in qs]
        for k in args.ks:
            selector.top_k = k
            full_ok, recalls, n_tab, chars = 0, [], [], []
            for q, sc, g in zip(qs, scores, golds, strict=True):
                idx = selector.select_indices(q, sc)
                kept = {selector.names[i] for i in idx}
                full_ok += g <= kept
                recalls.append(len(g & kept) / len(g))
                n_tab.append(len(kept))
                sub = DatabaseSchema(database=schema.database,
                                     tables=[schema.tables[i] for i in idx])
                chars.append(len(render_schema(sub, qualify=True, annotate=True)))
            results[f"{lang}_k{k}"] = {
                "lang": lang, "k": k, "n": len(qs),
                "full_recall": full_ok / len(qs),
                "table_recall": statistics.fmean(recalls),
                "tables_mean": statistics.fmean(n_tab),
                "chars_mean": statistics.fmean(chars),
                "size_ratio": statistics.fmean(chars) / full_chars,
            }

    print(f"\n{'langue':<12} {'k':>3} {'toutes les tables':>18} {'rappel moyen':>13} "
          f"{'tables':>7} {'taille':>8}")
    for r in results.values():
        print(f"{r['lang']:<12} {r['k']:>3} {r['full_recall']:>17.1%} {r['table_recall']:>13.1%} "
              f"{r['tables_mean']:>7.1f} {r['size_ratio']:>7.0%}")
    out = OUT_DIR / f"schema_selection_{datetime.now():%Y%m%d-%H%M%S}.summary.json"
    out.write_text(json.dumps({"embedding_model": settings.embedding_model,
                               "full_schema_chars": full_chars, "n_tables": len(schema.tables),
                               "results": results}, indent=2, ensure_ascii=False),
                   encoding="utf-8")
    print(f"\nRésumé : {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
