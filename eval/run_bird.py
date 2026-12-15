"""Évaluation de l'agent baseline sur BIRD mini-dev (version PostgreSQL, 500 questions).

Pour chaque question :
  1. le LLM ne reçoit QUE le schéma de la base de la question (db_id = un schéma de la
     base bird_minidev), plus le champ `evidence` de BIRD (indice métier fourni avec la
     question, désactivable avec --no-evidence) ;
  2. on exécute le SQL prédit ET le SQL de référence (gold), avec askdata_reader ;
  3. la prédiction est juste si les deux résultats sont égaux comme ENSEMBLES de lignes
     (ordre et doublons ignorés), comme dans l'évaluation officielle de BIRD.

Métriques : execution accuracy (EX) globale et par difficulté, taux de SQL valide,
latence médiane et 95e centile. Prédictions détaillées en JSONL dans eval/results/,
exécution enregistrée dans MLflow (store local, MLFLOW_TRACKING_URI).

Usage :
  uv run python eval/run_bird.py --limit 20
  uv run python eval/run_bird.py                      # les 500 questions
  uv run python eval/run_bird.py --resume eval/results/<fichier>.jsonl   # reprendre un run
  uv run python eval/run_bird.py --agent graph --max-attempts 1   # prompt v2 sans correction
  uv run python eval/run_bird.py --agent graph --max-attempts 3   # agent v2 avec correction
  uv run python eval/run_bird.py --agent graph --enrich           # + schéma enrichi (v3)
  uv run python eval/run_bird.py --agent graph --enrich --examples 3   # + exemples (v4)
  uv run python eval/run_bird.py --agent graph --enrich --select-tables 6  # + sélection du schéma
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from askdata.agent.baseline import PROMPT_VERSION, BaselineAgent
from askdata.agent.factory import AGENTS, make_agent
from askdata.agent.graph import (
    ENRICHED_PROMPT_VERSION,
    EXAMPLES_PROMPT_VERSION,
    REPAIR_PROMPT_VERSION,
)
from askdata.agent.graph import PROMPT_VERSION as GRAPH_PROMPT_VERSION
from askdata.agent.prompts import load_prompt
from askdata.config import ROOT, get_settings
from askdata.db import connect, execute_query

QUESTIONS = ROOT / "data" / "raw" / "bird" / "minidev" / "MINIDEV" / "mini_dev_postgresql.json"
DESCRIPTIONS = QUESTIONS.parent / "dev_databases"  # <db_id>/database_description/*.csv
RESULTS_DIR = ROOT / "eval" / "results"
DIFFICULTIES = ("simple", "moderate", "challenging")
EXPERIMENT = "askdata-bird-minidev"
FLOAT_DECIMALS = 4  # tolérance d'arrondi des nombres décimaux à la comparaison


# --- Comparaison des résultats -------------------------------------------------------------

def _norm_value(v: Any) -> Any:
    """Rend comparables des valeurs égales mais de types différents (numeric vs float8...).

    PostgreSQL renvoie numeric (Decimal) pour un AVG ou une division de numeric, float pour
    real / double precision ; deux requêtes équivalentes peuvent donc donner 0.3333 et
    Decimal('0.33333333'). On arrondit à FLOAT_DECIMALS décimales.
    """
    if isinstance(v, bool):
        return v
    if isinstance(v, (float, Decimal)):
        f = float(v)
        if math.isnan(f):
            return "NaN"
        return round(f, FLOAT_DECIMALS)
    # Colonnes tableau (ARRAY_AGG, STRING_TO_ARRAY...) ou JSON : psycopg renvoie list / dict,
    # non hachables ; on les convertit pour pouvoir les mettre dans un ensemble.
    if isinstance(v, (list, tuple)):
        return tuple(_norm_value(x) for x in v)
    if isinstance(v, dict):
        return tuple(sorted((k, _norm_value(x)) for k, x in v.items()))
    return v


def rows_as_set(rows: list[tuple]) -> set[tuple]:
    return {tuple(_norm_value(v) for v in r) for r in rows}


def results_match(pred_rows: list[tuple], gold_rows: list[tuple]) -> bool:
    """Execution accuracy : même ensemble de lignes (ordre et doublons ignorés)."""
    return rows_as_set(pred_rows) == rows_as_set(gold_rows)


# --- Métriques ------------------------------------------------------------------------------

def percentile(values: list[float], q: float) -> float | None:
    """Percentile par interpolation linéaire (q entre 0 et 100)."""
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * q / 100
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def compute_metrics(records: list[dict]) -> dict[str, float]:
    n = len(records)
    m: dict[str, float] = {"n_questions": n}
    if not n:
        return m
    m["execution_accuracy"] = sum(r["correct"] for r in records) / n
    by_diff = defaultdict(list)
    for r in records:
        by_diff[r["difficulty"]].append(r["correct"])
    for d in DIFFICULTIES:
        if by_diff[d]:
            m[f"ex_{d}"] = sum(by_diff[d]) / len(by_diff[d])
            m[f"n_{d}"] = len(by_diff[d])
    status = Counter(r["status"] for r in records)
    # SQL valide = accepté par le validateur ET exécuté sans erreur par PostgreSQL
    m["valid_sql_rate"] = status["ok"] / n
    m["validator_pass_rate"] = (status["ok"] + status["execution_error"]) / n
    for s in ("llm_error", "no_sql", "invalid_sql", "execution_error"):
        m[f"n_{s}"] = status[s]
    m["n_gold_error"] = sum(r["gold_error"] is not None for r in records)
    gold_ok = [r for r in records if r["gold_error"] is None]
    if gold_ok:
        m["execution_accuracy_gold_ok"] = sum(r["correct"] for r in gold_ok) / len(gold_ok)
    lat = [r["latency_s"] for r in records]
    llm_lat = [r["llm_latency_s"] for r in records if r["llm_latency_s"]]
    m["latency_median_s"] = statistics.median(lat)
    m["latency_p95_s"] = percentile(lat, 95)
    m["latency_mean_s"] = statistics.fmean(lat)
    if llm_lat:
        m["llm_latency_median_s"] = statistics.median(llm_lat)
    attempts = [r.get("attempts", 1) for r in records]
    m["attempts_mean"] = statistics.fmean(attempts)
    m["n_repaired"] = sum(a > 1 for a in attempts)
    m["n_repaired_correct"] = sum(r.get("attempts", 1) > 1 and r["correct"] for r in records)
    if any("examples" in r for r in records):  # exemples dynamiques réellement ajoutés
        m["examples_mean"] = statistics.fmean(len(r.get("examples") or []) for r in records)
    toks = [r["prompt_tokens"] for r in records if r.get("prompt_tokens")]
    if toks:
        m["prompt_tokens_mean"] = statistics.fmean(toks)
        m["prompt_tokens_max"] = max(toks)
    return m


def print_metrics(m: dict) -> None:
    n = int(m["n_questions"])
    print("\n================ Résultats BIRD mini-dev ================")
    print(f"Questions évaluées        : {n}")
    print(f"Execution accuracy (EX)   : {m['execution_accuracy']:.1%}")
    for d in DIFFICULTIES:
        if f"ex_{d}" in m:
            print(f"  - {d:<12}            : {m[f'ex_{d}']:.1%}  (n={int(m[f'n_{d}'])})")
    print(f"SQL valide (exécuté)      : {m['valid_sql_rate']:.1%}")
    print(f"Accepté par le validateur : {m['validator_pass_rate']:.1%}")
    print(f"Échecs : llm={int(m['n_llm_error'])} no_sql={int(m['n_no_sql'])} "
          f"invalid={int(m['n_invalid_sql'])} exec={int(m['n_execution_error'])} "
          f"| gold en erreur={int(m['n_gold_error'])}")
    print(f"Latence médiane / p95     : {m['latency_median_s']:.1f} s / "
          f"{m['latency_p95_s']:.1f} s (moyenne {m['latency_mean_s']:.1f} s)")
    if m.get("n_repaired"):
        print(f"Auto-correction           : {int(m['n_repaired'])} questions corrigées au moins "
              f"une fois, dont {int(m['n_repaired_correct'])} justes à la fin "
              f"(tentatives moyennes {m['attempts_mean']:.2f})")
    if "prompt_tokens_mean" in m:
        print(f"Tokens de prompt          : moyenne {m['prompt_tokens_mean']:.0f}, "
              f"max {m['prompt_tokens_max']:.0f}")


# --- Boucle d'évaluation -------------------------------------------------------------------

def _preview(rows: list[tuple], k: int = 5) -> list[list]:
    return [[v if isinstance(v, (int, float, str, bool)) or v is None else str(v) for v in r]
            for r in rows[:k]]


def evaluate_question(item: dict, agent: BaselineAgent, conn, row_limit: int,
                      use_evidence: bool) -> dict:
    gold = execute_query(conn, item["SQL"], row_limit)
    res = agent.run(item["question"], item["evidence"] if use_evidence else None)
    correct = bool(res.status == "ok" and gold.ok and results_match(res.rows, gold.rows))
    return {
        "question_id": item["question_id"], "db_id": item["db_id"],
        "difficulty": item["difficulty"], "question": item["question"],
        "evidence": item["evidence"], "gold_sql": item["SQL"], "pred_sql": res.sql,
        "status": res.status, "error": res.error, "correct": correct,
        "gold_error": gold.error, "gold_rows": len(gold.rows), "pred_rows": res.row_count,
        "gold_truncated": gold.truncated, "pred_truncated": res.truncated,
        "gold_preview": _preview(gold.rows), "pred_preview": _preview(res.rows),
        "latency_s": res.latency_s, "llm_latency_s": res.llm_latency_s,
        "db_latency_s": res.db_latency_s, "gold_latency_s": gold.latency_s,
        "prompt_tokens": res.prompt_tokens, "completion_tokens": res.completion_tokens,
        "raw_llm_output": res.raw_llm_output,
        "attempts": res.attempts, "trace": res.trace, "examples": res.examples,
        "tables": res.tables,
    }


def git_commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True,
                              capture_output=True, check=True).stdout.strip()
    except Exception:
        return "unknown"


def log_mlflow(args, settings, metrics: dict, out: Path, summary_path: Path,
               model: str, started: str) -> str:
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    import mlflow

    # Store local : métadonnées dans une base SQLite (mlflow.db), fichiers dans mlruns/.
    # MLflow 3.x refuse le store « fichiers » (./mlruns) : il est en maintenance.
    uri = settings.mlflow_tracking_uri
    if uri.startswith("sqlite:///") and not Path(uri[len("sqlite:///"):]).is_absolute():
        uri = "sqlite:///" + (ROOT / uri[len("sqlite:///"):]).resolve().as_posix()
    mlflow.set_tracking_uri(uri)
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        mlflow.create_experiment(EXPERIMENT, artifact_location=(ROOT / "mlruns").as_uri())
    mlflow.set_experiment(EXPERIMENT)
    label = ("baseline" if args.agent == "baseline" else
             f"graph-a{args.max_attempts}" + ("-enr" if args.enrich else "")
             + (f"-ex{args.examples}" if args.examples else "")
             + (f"-sel{args.select_tables}" if args.select_tables else ""))
    n = int(metrics["n_questions"])
    run_name = f"{label}-{model.split('/')[-1]}-{args.prompt_version}-n{n}"
    phase = ("1-baseline" if args.agent == "baseline" else
             "2e-selection-schema" if args.select_tables else
             "2d-exemples-dynamiques" if args.examples else
             "2c-schema-enrichi" if args.enrich else "2b-auto-correction")
    with mlflow.start_run(run_name=run_name):
        mlflow.set_tags({"phase": phase, "dataset": "bird-minidev-postgresql",
                         "git_commit": git_commit(), "started_at": started})
        mlflow.log_params({
            "model": model, "prompt_version": args.prompt_version, "agent": args.agent,
            "max_attempts": args.max_attempts if args.agent == "graph" else 1,
            "enrich": args.enrich, "n_examples": args.examples,
            "select_tables": args.select_tables,
            "embedding_model": settings.embedding_model if args.examples else "",
            "use_evidence": not args.no_evidence, "schema": "full schema of db_id",
            "limit": args.limit, "db_ids": ",".join(args.db_ids or []) or "all",
            "row_limit": args.row_limit, "statement_timeout_s": settings.statement_timeout_s,
            "temperature": settings.llm_temperature, "num_ctx": settings.llm_num_ctx,
            "max_tokens": settings.llm_max_tokens, "float_decimals": FLOAT_DECIMALS,
            "comparison": "set of rows, order ignored",
        })
        mlflow.log_metrics({k: float(v) for k, v in metrics.items() if v is not None})
        mlflow.log_artifact(str(out), "predictions")
        mlflow.log_artifact(str(summary_path), "summary")
        mlflow.log_artifact(str(load_prompt(args.prompt_version).path), "prompt")
        if args.agent == "graph":
            mlflow.log_artifact(str(load_prompt(REPAIR_PROMPT_VERSION).path), "prompt")
        return mlflow.active_run().info.run_id


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--limit", type=int, default=None, help="n'évaluer que les N premières")
    p.add_argument("--db-ids", nargs="*", default=None, help="restreindre à ces bases")
    p.add_argument("--model", default=None, help="remplace LLM_MODEL (format litellm)")
    p.add_argument("--agent", choices=AGENTS, default="baseline",
                   help="baseline (phase 1) ou graph (agent v2 avec auto-correction)")
    p.add_argument("--max-attempts", type=int, default=3,
                   help="agent graph : générations maximales (1 = pas de correction)")
    p.add_argument("--prompt-version", default=None,
                   help="défaut : baseline_v1 (baseline), agent_v2 (graph), agent_v3 (--enrich)")
    p.add_argument("--enrich", action="store_true",
                   help="agent graph : descriptions BIRD + valeurs réelles des colonnes")
    p.add_argument("--examples", type=int, default=0,
                   help="agent graph : N exemples dynamiques (banque pgvector, prompt v4)")
    p.add_argument("--select-tables", type=int, default=0,
                   help="agent graph : sélection du schéma, N tables gardées (0 = toutes)")
    p.add_argument("--no-evidence", action="store_true", help="ne pas fournir le champ evidence")
    p.add_argument("--row-limit", type=int, default=100_000,
                   help="lignes max lues par requête (prédite et gold)")
    p.add_argument("--resume", type=Path, default=None, help="JSONL d'un run interrompu")
    p.add_argument("--no-mlflow", action="store_true")
    args = p.parse_args()

    if (args.enrich or args.examples or args.select_tables) and args.agent != "graph":
        p.error("--enrich, --examples et --select-tables demandent --agent graph")
    if args.prompt_version is None:
        args.prompt_version = (PROMPT_VERSION if args.agent == "baseline" else
                               EXAMPLES_PROMPT_VERSION if args.examples else
                               ENRICHED_PROMPT_VERSION if args.enrich else GRAPH_PROMPT_VERSION)
    settings = get_settings()
    model = args.model or settings.llm_model
    items = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    if args.db_ids:
        items = [it for it in items if it["db_id"] in args.db_ids]
    if args.limit:
        items = items[: args.limit]

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    started = datetime.now().strftime("%Y%m%d-%H%M%S")
    if args.resume:
        out = args.resume.resolve()
        done = {json.loads(line)["question_id"] for line in out.read_text("utf-8").splitlines()
                if line.strip()}
    else:
        slug = model.split("/")[-1].replace(":", "-")
        tag = args.prompt_version
        if args.agent == "graph":
            tag += f"-a{args.max_attempts}" + ("-enr" if args.enrich else "")
            tag += f"-ex{args.examples}" if args.examples else ""
            tag += f"-sel{args.select_tables}" if args.select_tables else ""
        name = f"bird_minidev_{slug}_{tag}_n{len(items)}_{started}.jsonl"
        out = RESULTS_DIR / name
        done = set()
    todo = [it for it in items if it["question_id"] not in done]
    print(f"Agent {args.agent} | modèle {model} | prompt {args.prompt_version} | evidence "
          f"{'non' if args.no_evidence else 'oui'} | {len(todo)} questions à évaluer "
          f"({len(done)} déjà faites) -> {out.relative_to(ROOT)}")

    # Une connexion + un agent par base BIRD (schéma extrait une seule fois)
    by_db: dict[str, list[dict]] = defaultdict(list)
    for it in todo:
        by_db[it["db_id"]].append(it)
    agents: dict[str, BaselineAgent] = {}
    conns = {}
    retriever = None
    if args.examples:  # une seule banque et un seul modèle d'embeddings pour toutes les bases
        from askdata.rag import ExampleRetriever

        retriever = ExampleRetriever(settings)
        print(f"Exemples dynamiques : {args.examples} par question, banque de "
              f"{retriever.size} exemples ({retriever.bank_model})")
    t_start = time.perf_counter()
    n_done = n_ok = 0
    try:
        with open(out, "a", encoding="utf-8") as f:
            for it in todo:  # ordre du fichier BIRD
                db = it["db_id"]
                if db not in agents:
                    conns[db] = connect(settings.bird_db, search_path=db, settings=settings)
                    extra = ({"enrich": True,
                              "descriptions_dir": DESCRIPTIONS / db / "database_description"}
                             if args.enrich else {})
                    if retriever is not None:
                        extra |= {"examples": retriever, "n_examples": args.examples}
                    if args.select_tables:
                        extra |= {"select_tables": args.select_tables}
                    agents[db] = make_agent(args.agent, max_attempts=args.max_attempts,
                                            schemas=[db], qualify=False, conn=conns[db], **extra,
                                            settings=settings, model=model,
                                            prompt_version=args.prompt_version,
                                            row_limit=args.row_limit)
                rec = evaluate_question(it, agents[db], conns[db], args.row_limit,
                                        not args.no_evidence)
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                f.flush()
                n_done += 1
                n_ok += rec["correct"]
                elapsed = time.perf_counter() - t_start
                eta = elapsed / n_done * (len(todo) - n_done)
                print(f"[{n_done:>3}/{len(todo)}] q{it['question_id']:<5} {db:<24} "
                      f"{it['difficulty']:<11} {'OK ' if rec['correct'] else 'KO '} "
                      f"{rec['status']:<15} a{rec['attempts']} {rec['latency_s']:5.1f}s "
                      f"| EX {n_ok / n_done:.1%} | reste ~{eta / 60:.0f} min", flush=True)
    except KeyboardInterrupt:
        print(f"\nInterrompu : reprendre avec --resume {out.relative_to(ROOT)}")
        return 130
    finally:
        for c in conns.values():
            c.close()
        if retriever is not None:
            retriever.close()

    wall = time.perf_counter() - t_start
    records = [json.loads(line) for line in out.read_text("utf-8").splitlines() if line.strip()]
    metrics = compute_metrics(records)
    summary_path = out.with_suffix(".summary.json")
    # Reprise (--resume) : la durée totale = durée des exécutions précédentes + celle-ci
    previous = 0.0
    if args.resume and summary_path.exists():
        previous = json.loads(summary_path.read_text("utf-8"))["metrics"].get("wall_time_s", 0.0)
    metrics["wall_time_s"] = previous + wall
    print_metrics(metrics)
    print(f"Durée totale              : {metrics['wall_time_s'] / 60:.1f} min "
          f"(dont cette exécution {wall / 60:.1f} min)")

    summary_path.write_text(json.dumps({
        "model": model, "prompt_version": args.prompt_version, "agent": args.agent,
        "max_attempts": args.max_attempts if args.agent == "graph" else 1,
        "enrich": args.enrich, "n_examples": args.examples,
        "select_tables": args.select_tables, "use_evidence": not args.no_evidence,
        "predictions": out.name,
        "metrics": metrics,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Prédictions : {out.relative_to(ROOT)}\nRésumé      : {summary_path.relative_to(ROOT)}")
    if not args.no_mlflow:
        run_id = log_mlflow(args, settings, metrics, out, summary_path, model, started)
        print(f"MLflow      : expérience « {EXPERIMENT} », run {run_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
