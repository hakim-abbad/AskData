"""CLI : uv run python -m askdata.agent "Quels sont les 5 produits les plus vendus ?"

Options :
  --show-prompt   affiche le prompt envoyé au LLM (et sa taille)
  --json          sortie JSON brute (AgentResult) au lieu du tableau
  --max-rows N    nombre de lignes affichées (défaut 20)
  --agent NOM     baseline (phase 1) ou graph (agent v2 avec auto-correction, défaut)
  --max-attempts  générations maximales de l'agent graph (défaut 3)
  --enrich        agent graph : schéma enrichi (descriptions, valeurs) + prompt agent_v3
"""

from __future__ import annotations

import argparse
import json
import sys

from askdata.agent.factory import AGENTS, DEFAULT_AGENT, make_agent
from askdata.agent.graph import (
    DEFAULT_MAX_ATTEMPTS,
    ENRICHED_PROMPT_VERSION,
    EXAMPLES_PROMPT_VERSION,
)


def _fmt(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, float):
        return f"{v:,.2f}"
    return str(v)


def print_table(columns: list[str], rows: list[tuple], max_rows: int) -> None:
    shown = [[_fmt(v) for v in r] for r in rows[:max_rows]]
    widths = [min(40, max([len(c)] + [len(r[i]) for r in shown])) for i, c in enumerate(columns)]
    line = " | ".join(c.ljust(w)[:w] for c, w in zip(columns, widths, strict=True))
    print(line)
    print("-+-".join("-" * w for w in widths))
    for r in shown:
        print(" | ".join(v.ljust(w)[:w] for v, w in zip(r, widths, strict=True)))
    if len(rows) > max_rows:
        print(f"... ({len(rows) - max_rows} lignes de plus)")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # console Windows : accents et darija
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="python -m askdata.agent",
                                description="AskData : question -> SQL -> résultat")
    p.add_argument("question")
    p.add_argument("--show-prompt", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--max-rows", type=int, default=20)
    p.add_argument("--agent", choices=AGENTS, default=DEFAULT_AGENT)
    p.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS)
    p.add_argument("--enrich", action="store_true")
    p.add_argument("--examples", type=int, default=0,
                   help="N exemples dynamiques (banque pgvector, prompt v4)")
    p.add_argument("--explain", action="store_true",
                   help="explication du résultat dans la langue de la question (partie 10)")
    p.add_argument("--select-tables", type=int, default=0,
                   help="sélection du schéma : N tables gardées par similarité (0 = toutes)")
    args = p.parse_args(argv)

    extra = {"enrich": True, "prompt_version": ENRICHED_PROMPT_VERSION} if args.enrich else {}
    retriever = None
    if args.examples:
        from askdata.rag import ExampleRetriever

        retriever = ExampleRetriever()
        extra |= {"examples": retriever, "n_examples": args.examples,
                  "prompt_version": EXAMPLES_PROMPT_VERSION}
    if args.select_tables:
        extra["select_tables"] = args.select_tables
    with make_agent(args.agent, max_attempts=args.max_attempts, **extra) as agent:
        if args.show_prompt:
            for m in agent.build_messages(args.question):
                print(f"===== {m['role']} =====\n{m['content']}\n")
            print(f"[schéma : {len(agent.schema.tables)} tables, "
                  f"{len(agent.schema_text):,} caractères]\n")
        result = agent.run(args.question)
    if retriever is not None:
        retriever.close()

    if args.json:
        print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2,
                         default=str))
        return 0 if result.status == "ok" else 1

    print(f"Question : {result.question}")
    print(f"Modèle   : {result.model} (prompt {result.prompt_version})")
    print(f"\nSQL :\n{result.sql or '(aucun)'}\n")
    if result.status == "ok":
        print_table(result.columns, result.rows, args.max_rows)
        print(f"\n{result.row_count} ligne(s){' (tronqué)' if result.truncated else ''}")
        if args.explain:
            from askdata.agent.answer import build_answer

            ans = build_answer(result)
            print(f"Graphique proposé : {ans.chart.kind} ({ans.chart.reason})")
            print(f"Explication ({ans.explanation_source}) : {ans.explanation}")
    else:
        print(f"[{result.status}] {result.error}")
    if result.attempts > 1:
        print(f"Auto-correction : {result.attempts} tentatives")
        for step in result.trace[:-1]:
            print(f"  - tentative {step['attempt']} : {step['status']} : {step['error']}")
    print(f"Latence : {result.latency_s:.1f} s (LLM {result.llm_latency_s:.1f} s, "
          f"base {result.db_latency_s * 1000:.0f} ms) ; tokens prompt={result.prompt_tokens}, "
          f"réponse={result.completion_tokens}")
    return 0 if result.status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
