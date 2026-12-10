"""Prépare le jeu d'entraînement du fine-tuning LoRA (à lancer EN LOCAL, sans GPU).

Source : Spider 1.0, parties **train** uniquement (train_spider.json + train_others.json,
8 659 questions sur 146 bases). Spider dev / test et BIRD ne sont PAS utilisés : ils servent
à l'évaluation, les mettre dans l'entraînement fausserait les scores.

Pour chaque question, on construit exactement la conversation que l'agent envoie au LLM :
  * system = règles du prompt agent_v2 ;
  * user   = schéma rendu au même format compact que render_schema() + question ;
  * assistant = la requête de référence, convertie du dialecte SQLite de Spider vers
    PostgreSQL par sqlglot, identifiants en minuscules (comme dans nos bases), dans un
    bloc ```sql.
Le modèle apprend ainsi la tâche dans le format exact où il sera utilisé.

Sortie : training/data/train.jsonl et training/data/val.jsonl (5 %), une conversation par
ligne au format {"messages": [...]}, à envoyer sur Google Drive pour le notebook Colab.

Usage :
  uv run python training/prepare_dataset.py
  uv run python training/prepare_dataset.py --max-examples 3000   # sous-ensemble
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter

import sqlglot
from sqlglot import exp

from askdata.agent.prompts import load_prompt
from askdata.config import ROOT
from askdata.db.schema import Column, DatabaseSchema, ForeignKey, Table, render_schema

SPIDER = ROOT / "data" / "raw" / "spider" / "spider_data"
OUT_DIR = ROOT / "training" / "data"
PROMPT_VERSION = "agent_v2"
TYPES = {"number": "numeric", "text": "text", "time": "timestamp", "boolean": "bool",
         "others": "text"}


def spider_schema(db: dict) -> DatabaseSchema:
    """Convertit la description d'une base Spider (tables.json) en DatabaseSchema."""
    tnames = [t.lower() for t in db["table_names_original"]]
    tables = [Table(schema_name=db["db_id"], name=t) for t in tnames]
    cols = db["column_names_original"]
    for (ti, cname), ctype in zip(cols, db["column_types"], strict=True):
        if ti >= 0:
            tables[ti].columns.append(Column(name=cname.lower(), type=TYPES.get(ctype, "text")))
    for pk in db["primary_keys"]:
        pks = pk if isinstance(pk, list) else [pk]
        for idx in pks:
            ti, cname = cols[idx]
            tables[ti].primary_key.append(cname.lower())
    for src, dst in db["foreign_keys"]:
        (ts, cs), (td, cd) = cols[src], cols[dst]
        tables[ts].foreign_keys.append(ForeignKey(columns=[cs.lower()], ref_schema=db["db_id"],
                                                  ref_table=tnames[td], ref_columns=[cd.lower()]))
    return DatabaseSchema(database=db["db_id"], tables=tables)


def to_postgres(sql: str) -> str | None:
    """SQLite (Spider) -> PostgreSQL, identifiants non quotés mis en minuscules."""
    try:
        tree = sqlglot.parse_one(sql, read="sqlite")
    except sqlglot.errors.ParseError:
        return None

    def lower(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Identifier) and not node.quoted:
            node.set("this", node.this.lower())
        return node

    try:
        return tree.transform(lower).sql(dialect="postgres")
    except Exception:  # fonction sans équivalent : on écarte l'exemple
        return None


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--max-examples", type=int, default=None)
    p.add_argument("--val-ratio", type=float, default=0.05)
    p.add_argument("--seed", type=int, default=42)
    args = p.parse_args()

    dbs = {d["db_id"]: d for d in json.loads((SPIDER / "tables.json").read_text("utf-8"))}
    items = []
    for name in ("train_spider.json", "train_others.json"):
        items += json.loads((SPIDER / name).read_text("utf-8"))
    prompt = load_prompt(PROMPT_VERSION)
    rendered = {db: render_schema(spider_schema(d), qualify=False) for db, d in dbs.items()}

    examples, skipped = [], Counter()
    for it in items:
        if it["db_id"] not in rendered:
            skipped["base inconnue"] += 1
            continue
        sql = to_postgres(it["query"])
        if not sql:
            skipped["conversion SQL impossible"] += 1
            continue
        messages = prompt.messages(schema=rendered[it["db_id"]], question=it["question"].strip(),
                                   evidence_block="")
        messages.append({"role": "assistant", "content": f"```sql\n{sql}\n```"})
        examples.append({"db_id": it["db_id"], "messages": messages})

    rng = random.Random(args.seed)
    rng.shuffle(examples)
    if args.max_examples:
        examples = examples[: args.max_examples]
    n_val = max(1, int(len(examples) * args.val_ratio))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, part in (("val.jsonl", examples[:n_val]), ("train.jsonl", examples[n_val:])):
        with (OUT_DIR / name).open("w", encoding="utf-8") as f:
            for ex in part:
                f.write(json.dumps({"messages": ex["messages"]}, ensure_ascii=False) + "\n")
    chars = [sum(len(m["content"]) for m in ex["messages"]) for ex in examples]
    print(f"Questions Spider train : {len(items)} | exemples gardés : {len(examples)} "
          f"(train {len(examples) - n_val}, val {n_val}) | écartés : {dict(skipped)}")
    print(f"Taille d'une conversation : moyenne {sum(chars) / len(chars):,.0f} caractères, "
          f"max {max(chars):,} (≈ /4 tokens)")
    print(f"Fichiers : {OUT_DIR.relative_to(ROOT)}/train.jsonl, val.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
