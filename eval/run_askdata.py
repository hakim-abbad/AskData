"""Évaluation de l'agent sur le jeu multilingue AskData (adventureworks, FR / EN / darija).

Chaque question existe en 4 versions (fr, en, darija_ar, darija_latn) qui partagent la même
requête de référence. On mesure donc l'execution accuracy langue par langue, sur exactement
les mêmes questions : l'écart entre deux langues ne vient que de la langue.

Comparaison des résultats identique à eval/run_bird.py (ensembles de lignes, arrondi à
4 décimales). Prédictions en JSONL dans eval/results/, run enregistré dans MLflow
(expérience « askdata-multilingue »).

Usage :
  uv run python eval/run_askdata.py --agent graph --langs fr en
  uv run python eval/run_askdata.py --agent graph --langs darija_ar darija_latn
  uv run python eval/run_askdata.py --agent graph --limit 10          # essai rapide
  uv run python eval/run_askdata.py --resume eval/results/<fichier>.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_bird as rb  # noqa: E402  (fonctions de comparaison et de métriques communes)

from askdata.agent.factory import AGENTS, make_agent  # noqa: E402
from askdata.agent.graph import ENRICHED_PROMPT_VERSION, EXAMPLES_PROMPT_VERSION  # noqa: E402
from askdata.agent.graph import PROMPT_VERSION as GRAPH_PROMPT_VERSION  # noqa: E402
from askdata.config import ROOT, get_settings  # noqa: E402
from askdata.db import connect, execute_query  # noqa: E402

EVAL_FILE = ROOT / "data" / "eval" / "askdata_multilingue_v1.json"
EXPERIMENT = "askdata-multilingue"
LANGS = ("fr", "en", "darija_ar", "darija_latn")


def evaluate(item: dict, lang: str, agent, gold, row_limit: int) -> dict:
    res = agent.run(item["question"][lang])
    correct = bool(res.status == "ok" and gold.ok and rb.results_match(res.rows, gold.rows))
    return {
        "id": item["id"], "lang": lang, "difficulty": item["difficulty"],
        "domain": item["domain"], "question": item["question"][lang],
        "gold_sql": item["sql"], "pred_sql": res.sql, "status": res.status,
        "error": res.error, "correct": correct, "gold_error": gold.error,
        "gold_rows": len(gold.rows), "pred_rows": res.row_count,
        "gold_preview": rb._preview(gold.rows), "pred_preview": rb._preview(res.rows),
        "latency_s": res.latency_s, "llm_latency_s": res.llm_latency_s,
        "prompt_tokens": res.prompt_tokens, "completion_tokens": res.completion_tokens,
        "attempts": res.attempts, "trace": res.trace, "raw_llm_output": res.raw_llm_output,
        "examples": res.examples, "tables": res.tables,
        "translated_question": res.translated_question,
    }


def metrics_by_lang(records: list[dict]) -> dict[str, dict]:
    out = {}
    by_lang: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_lang[r["lang"]].append(r)
    for lang, recs in by_lang.items():
        m = rb.compute_metrics(recs)
        out[lang] = m
    return out


def print_table(per_lang: dict[str, dict]) -> None:
    print("\n================ Résultats jeu multilingue ================")
    print(f"{'langue':<12} {'n':>4} {'EX':>7} {'simple':>7} {'moderate':>9} {'challenging':>12} "
          f"{'SQL valide':>11} {'lat. méd.':>10}")
    for lang in LANGS:
        if lang not in per_lang:
            continue
        m = per_lang[lang]

        def pct(key: str, m=m) -> str:
            return f"{m[key]:.1%}" if key in m else "-"

        print(f"{lang:<12} {int(m['n_questions']):>4} {pct('execution_accuracy'):>7} "
              f"{pct('ex_simple'):>7} {pct('ex_moderate'):>9} {pct('ex_challenging'):>12} "
              f"{pct('valid_sql_rate'):>11} {m['latency_median_s']:>9.1f}s")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--agent", choices=AGENTS, default="graph")
    p.add_argument("--max-attempts", type=int, default=3)
    p.add_argument("--enrich", action="store_true",
                   help="schéma enrichi (commentaires PostgreSQL + valeurs réelles), prompt v3")
    p.add_argument("--examples", type=int, default=0,
                   help="N exemples dynamiques par question (banque pgvector, prompt v4)")
    p.add_argument("--select-tables", type=int, default=0,
                   help="sélection du schéma : N tables gardées par question (0 = toutes)")
    p.add_argument("--prompt-version", default=None)
    p.add_argument("--translate", action="store_true",
                   help="traduire d'abord la darija vers l'anglais (langue pivot)")
    p.add_argument("--langs", nargs="*", default=list(LANGS), choices=LANGS)
    p.add_argument("--limit", type=int, default=None, help="n'évaluer que les N premières")
    p.add_argument("--model", default=None)
    p.add_argument("--row-limit", type=int, default=100_000)
    p.add_argument("--resume", type=Path, default=None)
    p.add_argument("--no-mlflow", action="store_true")
    args = p.parse_args()
    if (args.enrich or args.examples or args.select_tables or args.translate) \
            and args.agent != "graph":
        p.error("--enrich, --examples et --select-tables demandent --agent graph")
    if args.prompt_version is None:
        args.prompt_version = ("baseline_v1" if args.agent == "baseline" else
                               EXAMPLES_PROMPT_VERSION if args.examples else
                               ENRICHED_PROMPT_VERSION if args.enrich else GRAPH_PROMPT_VERSION)

    settings = get_settings()
    model = args.model or settings.llm_model
    data = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    items = data["items"][: args.limit] if args.limit else data["items"]

    rb.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    started = datetime.now().strftime("%Y%m%d-%H%M%S")
    if args.resume:
        out = args.resume.resolve()
        done = {(json.loads(x)["id"], json.loads(x)["lang"])
                for x in out.read_text("utf-8").splitlines() if x.strip()}
    else:
        slug = model.split("/")[-1].replace(":", "-")
        tag = args.prompt_version + (f"-a{args.max_attempts}" if args.agent == "graph" else "")
        tag += "-enr" if args.enrich else ""
        tag += f"-ex{args.examples}" if args.examples else ""
        tag += f"-sel{args.select_tables}" if args.select_tables else ""
        tag += "-tr" if args.translate else ""
        name = (f"askdata_{slug}_{tag}_{'-'.join(args.langs)}_n{len(items)}_{started}.jsonl")
        out = rb.RESULTS_DIR / name
        done = set()
    todo = [(it, lg) for it in items for lg in args.langs if (it["id"], lg) not in done]
    print(f"Agent {args.agent} | modèle {model} | prompt {args.prompt_version} | langues "
          f"{', '.join(args.langs)} | {len(todo)} évaluations -> {out.relative_to(ROOT)}")

    conn = connect(data["database"], settings=settings)
    extra = {"enrich": True} if args.enrich else {}
    retriever = None
    if args.examples:
        from askdata.rag import ExampleRetriever

        retriever = ExampleRetriever(settings)
        extra |= {"examples": retriever, "n_examples": args.examples}
        print(f"Exemples dynamiques : {args.examples} par question, banque de "
              f"{retriever.size} exemples")
    if args.select_tables:
        extra |= {"select_tables": args.select_tables}
    if args.translate:
        extra |= {"translate": True}
    agent = make_agent(args.agent, max_attempts=args.max_attempts, conn=conn, settings=settings,
                       **extra,
                       model=model, prompt_version=args.prompt_version,
                       row_limit=args.row_limit)
    gold_cache: dict[str, object] = {}
    t0 = time.perf_counter()
    n = ok = 0
    try:
        with open(out, "a", encoding="utf-8") as f:
            for it, lg in todo:
                if it["id"] not in gold_cache:
                    gold_cache[it["id"]] = execute_query(conn, it["sql"], args.row_limit)
                rec = evaluate(it, lg, agent, gold_cache[it["id"]], args.row_limit)
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                f.flush()
                n += 1
                ok += rec["correct"]
                eta = (time.perf_counter() - t0) / n * (len(todo) - n)
                print(f"[{n:>3}/{len(todo)}] {it['id']} {lg:<11} {it['difficulty']:<11} "
                      f"{'OK ' if rec['correct'] else 'KO '} {rec['status']:<15} "
                      f"a{rec['attempts']} {rec['latency_s']:5.1f}s | EX {ok / n:.1%} "
                      f"| reste ~{eta / 60:.0f} min", flush=True)
    except KeyboardInterrupt:
        print(f"\nInterrompu : reprendre avec --resume {out.relative_to(ROOT)}")
        return 130
    finally:
        conn.close()
        if retriever is not None:
            retriever.close()

    wall = time.perf_counter() - t0
    records = [json.loads(x) for x in out.read_text("utf-8").splitlines() if x.strip()]
    per_lang = metrics_by_lang(records)
    overall = rb.compute_metrics(records)
    overall["wall_time_s"] = wall
    print_table(per_lang)
    print(f"Toutes langues : EX {overall['execution_accuracy']:.1%} sur "
          f"{int(overall['n_questions'])} évaluations | durée {wall / 60:.1f} min")
    summary_path = out.parent / (out.stem + ".summary.json")
    summary_path.write_text(json.dumps({
        "model": model, "agent": args.agent, "prompt_version": args.prompt_version,
        "max_attempts": args.max_attempts if args.agent == "graph" else 1,
        "enrich": args.enrich, "n_examples": args.examples,
        "select_tables": args.select_tables, "translate": args.translate,
        "langs": args.langs,
        "predictions": out.name, "overall": overall,
        "per_lang": per_lang}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Résumé : {summary_path.relative_to(ROOT)}")

    if not args.no_mlflow:
        os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
        import mlflow

        uri = settings.mlflow_tracking_uri
        if uri.startswith("sqlite:///") and not Path(uri[len("sqlite:///"):]).is_absolute():
            uri = "sqlite:///" + (ROOT / uri[len("sqlite:///"):]).resolve().as_posix()
        mlflow.set_tracking_uri(uri)
        if mlflow.get_experiment_by_name(EXPERIMENT) is None:
            mlflow.create_experiment(EXPERIMENT, artifact_location=(ROOT / "mlruns").as_uri())
        mlflow.set_experiment(EXPERIMENT)
        label = args.agent + ("-enr" if args.enrich else "") + (
            f"-ex{args.examples}" if args.examples else "") + (
            f"-sel{args.select_tables}" if args.select_tables else "") + (
            "-tr" if args.translate else "")
        with mlflow.start_run(run_name=f"{label}-{'-'.join(args.langs)}-n{len(items)}"):
            mlflow.set_tags({"dataset": "askdata-multilingue-v1", "git_commit": rb.git_commit()})
            mlflow.log_params({"model": model, "agent": args.agent,
                               "prompt_version": args.prompt_version,
                               "max_attempts": args.max_attempts, "enrich": args.enrich,
                               "n_examples": args.examples,
                               "select_tables": args.select_tables,
                               "translate": args.translate,
                               "langs": ",".join(args.langs),
                               "limit": args.limit})
            mlflow.log_metrics({f"{lg}_{k}": float(v) for lg, m in per_lang.items()
                                for k, v in m.items() if v is not None})
            mlflow.log_metric("execution_accuracy", overall["execution_accuracy"])
            mlflow.log_artifact(str(out), "predictions")
            mlflow.log_artifact(str(summary_path), "summary")
            print(f"MLflow : expérience « {EXPERIMENT} », run {mlflow.active_run().info.run_id}")
    _ = statistics  # (statistiques calculées par run_bird.compute_metrics)
    return 0


if __name__ == "__main__":
    sys.exit(main())
