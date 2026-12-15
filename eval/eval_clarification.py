"""Mesure la clarification sur AdventureWorks (agent de l'interface, prompt agent_v5).

Deux séries :
  * 14 questions volontairement vagues (fr, en, darija) : l'agent DOIT demander une
    précision (statut « clarification ») ;
  * 24 questions claires du jeu multilingue (6 par langue, tirage fixe) : l'agent ne doit
    PAS en demander.

Mesures : taux de clarification sur les vagues (plus haut = mieux), taux de clarification
inutile sur les claires (plus bas = mieux), langue détectée, et exactitude sur les claires.

Usage :
  uv run python eval/eval_clarification.py
"""

from __future__ import annotations

import json
import random
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_bird as rb  # noqa: E402

from askdata.agent.factory import make_agent  # noqa: E402
from askdata.agent.graph import INTERACTIVE_PROMPT_VERSION  # noqa: E402
from askdata.config import ROOT, get_settings  # noqa: E402
from askdata.db import connect, execute_query  # noqa: E402

EVAL_FILE = ROOT / "data" / "eval" / "askdata_multilingue_v1.json"
VAGUE = [
    ("fr", "Donne-moi les chiffres."), ("fr", "Combien ?"), ("fr", "Et les ventes ?"),
    ("fr", "Montre-moi les meilleurs."), ("fr", "C'est quoi le total ?"),
    ("fr", "Les résultats de l'année dernière"),
    ("en", "Show me the numbers."), ("en", "How many?"), ("en", "What about sales?"),
    ("en", "Which ones are the best?"),
    ("darija_latn", "3tini l2arqam."), ("darija_latn", "ch7al?"),
    ("darija_ar", "عطيني الأرقام"), ("darija_ar", "شحال؟"),
]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    print("Chargement : connexion à la base, schéma enrichi, puis premier appel au modèle "
          "(1 à 2 minutes avant la première ligne)...", flush=True)
    settings = get_settings()
    data = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    rng = random.Random(42)
    clear = []
    for lang in ("fr", "en", "darija_ar", "darija_latn"):
        for it in rng.sample(data["items"], 6):
            clear.append((lang, it))
    conn = connect(data["database"], settings=settings)
    agent = make_agent("graph", conn=conn, settings=settings, enrich=True, clarify=True,
                       prompt_version=INTERACTIVE_PROMPT_VERSION, row_limit=100_000)
    print(f"Agent prêt ({len(agent.schema.tables)} tables) · modèle {settings.llm_model} · "
          f"{len(VAGUE)} questions vagues puis {len(clear)} claires", flush=True)
    records = []
    for lang, q in VAGUE:
        r = agent.run(q)
        records.append({"kind": "vague", "lang": lang, "question": q, "status": r.status,
                        "language": r.language, "clarification": r.clarification,
                        "sql": r.sql, "latency_s": r.latency_s})
        print(f"[vague ] {lang:<11} {r.status:<15} {q} -> {r.clarification or r.sql}", flush=True)
    for lang, it in clear:
        q = it["question"][lang]
        r = agent.run(q)
        gold = execute_query(conn, it["sql"], 100_000)
        ok = bool(r.status == "ok" and gold.ok and rb.results_match(r.rows, gold.rows))
        records.append({"kind": "clear", "lang": lang, "id": it["id"], "question": q,
                        "status": r.status, "language": r.language, "correct": ok,
                        "clarification": r.clarification, "latency_s": r.latency_s})
        print(f"[claire] {lang:<11} {r.status:<15} {'OK' if ok else 'KO'} {q}", flush=True)
    conn.close()

    vague = [r for r in records if r["kind"] == "vague"]
    clr = [r for r in records if r["kind"] == "clear"]
    summary = {
        "prompt_version": INTERACTIVE_PROMPT_VERSION, "model": settings.llm_model,
        "vague_n": len(vague),
        "vague_clarified": sum(r["status"] == "clarification" for r in vague) / len(vague),
        "clear_n": len(clr),
        "clear_clarified": sum(r["status"] == "clarification" for r in clr) / len(clr),
        "clear_correct": sum(r["correct"] for r in clr) / len(clr),
        "language_ok": sum(r["language"] == r["lang"] for r in records) / len(records),
    }
    print(f"\nQuestions vagues : précision demandée {summary['vague_clarified']:.0%} "
          f"({len(vague)})")
    print(f"Questions claires : précision demandée à tort {summary['clear_clarified']:.0%}, "
          f"justes {summary['clear_correct']:.0%} ({len(clr)})")
    print(f"Langue détectée correctement : {summary['language_ok']:.0%}")
    out = ROOT / "eval" / "results" / f"clarification_{datetime.now():%Y%m%d-%H%M%S}"
    out.with_suffix(".jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False, default=str) for r in records),
        encoding="utf-8")
    out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Résumé : {out.with_suffix('.summary.json').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
