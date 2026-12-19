"""Compare deux runs du jeu multilingue question par question (mêmes questions, mêmes langues).

Usage :
    uv run python eval/compare_runs.py <run_A.jsonl> <run_B.jsonl>

Seules les questions présentes dans les deux runs sont comparées (ex. les 50 premières par
langue d'un run --limit 50 contre un run complet de 150). Affiche, par langue : score de A et
de B, questions gagnées / perdues par B, valeur p du test du signe, scores par difficulté,
latences médianes, puis quelques exemples de différences.
"""

from __future__ import annotations

import json
import statistics
import sys
from math import comb
from pathlib import Path


def load(path: str) -> dict:
    rows = (json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip())
    return {(r["id"], r["lang"]): r for r in rows}


def sign_test(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 1
    a, b = load(sys.argv[1]), load(sys.argv[2])
    keys = sorted(set(a) & set(b))
    print(f"A = {Path(sys.argv[1]).name}\nB = {Path(sys.argv[2]).name}")
    print(f"{len(keys)} évaluations communes\n")
    for lang in sorted({k[1] for k in keys}):
        ks = [k for k in keys if k[1] == lang]
        ca = sum(a[k]["correct"] for k in ks)
        cb = sum(b[k]["correct"] for k in ks)
        won = sum(b[k]["correct"] and not a[k]["correct"] for k in ks)
        lost = sum(a[k]["correct"] and not b[k]["correct"] for k in ks)
        print(f"[{lang}] n={len(ks)} | A {ca}/{len(ks)} ({100 * ca / len(ks):.1f} %) | "
              f"B {cb}/{len(ks)} ({100 * cb / len(ks):.1f} %) | B gagne {won}, perd {lost}, "
              f"test du signe p = {sign_test(won, lost):.4g}")
        for d in ("simple", "moderate", "challenging"):
            kd = [k for k in ks if a[k]["difficulty"] == d]
            if kd:
                print(f"    {d:<12} n={len(kd):>3} | A {sum(a[k]['correct'] for k in kd):>3} | "
                      f"B {sum(b[k]['correct'] for k in kd):>3}")
        for name, run in (("A", a), ("B", b)):
            lat = statistics.median(run[k]["latency_s"] for k in ks)
            ok = sum(run[k]["status"] == "ok" for k in ks)
            print(f"    {name} : latence médiane {lat:.1f} s, SQL exécuté sans erreur {ok}/{len(ks)}")
    print("\nExemples : B juste, A faux")
    for k in [k for k in keys if b[k]["correct"] and not a[k]["correct"]][:5]:
        print(f"  {k[0]} {k[1]} | {a[k]['question'][:90]}")
        print(f"      A : {(a[k]['pred_sql'] or a[k].get('error') or '')[:160]}")
    print("\nExemples : A juste, B faux")
    for k in [k for k in keys if a[k]["correct"] and not b[k]["correct"]][:5]:
        print(f"  {k[0]} {k[1]} | {b[k]['question'][:90]}")
        print(f"      B : {(b[k]['pred_sql'] or b[k].get('error') or '')[:160]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
