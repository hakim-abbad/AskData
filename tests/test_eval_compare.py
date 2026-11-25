"""Tests de la comparaison des résultats utilisée par eval/run_bird.py (execution accuracy)."""

import importlib.util
from decimal import Decimal
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "run_bird", Path(__file__).resolve().parents[1] / "eval" / "run_bird.py")
run_bird = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_bird)


def test_ordre_des_lignes_ignore():
    assert run_bird.results_match([(1, "a"), (2, "b")], [(2, "b"), (1, "a")])


def test_doublons_ignores_comme_bird():
    assert run_bird.results_match([(1,), (1,)], [(1,)])


def test_ordre_des_colonnes_compte():
    assert not run_bird.results_match([("a", 1)], [(1, "a")])


def test_numeric_et_float_equivalents():
    assert run_bird.results_match([(Decimal("0.33333333"),)], [(1 / 3,)])
    assert run_bird.results_match([(Decimal("3"),)], [(3,)])


def test_valeurs_differentes():
    assert not run_bird.results_match([(0.5,)], [(0.6,)])
    assert not run_bird.results_match([], [(1,)])


def test_percentile():
    assert run_bird.percentile([1, 2, 3, 4, 5], 50) == 3
    assert run_bird.percentile([10, 20], 95) == 19.5
    assert run_bird.percentile([], 95) is None


def test_metriques_par_difficulte():
    recs = [
        {"correct": True, "difficulty": "simple", "status": "ok", "gold_error": None,
         "latency_s": 1.0, "llm_latency_s": 0.9},
        {"correct": False, "difficulty": "simple", "status": "execution_error",
         "gold_error": None, "latency_s": 3.0, "llm_latency_s": 2.9},
        {"correct": False, "difficulty": "challenging", "status": "invalid_sql",
         "gold_error": None, "latency_s": 2.0, "llm_latency_s": 1.9},
    ]
    m = run_bird.compute_metrics(recs)
    assert m["execution_accuracy"] == 1 / 3
    assert m["ex_simple"] == 0.5 and m["ex_challenging"] == 0.0
    assert m["valid_sql_rate"] == 1 / 3
    assert m["validator_pass_rate"] == 2 / 3
    assert m["latency_median_s"] == 2.0
