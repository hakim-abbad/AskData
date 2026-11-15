"""Importe chaque dépendance principale et affiche sa version.

Usage : uv run python scripts/check_env.py
Code de sortie 0 si tout s'importe, 1 sinon.
"""

from __future__ import annotations

import importlib
import platform
import sys
import time
from importlib.metadata import version

# (nom de la distribution sur PyPI, nom du module à importer)
PACKAGES = [
    ("langgraph", "langgraph"),
    ("langchain-core", "langchain_core"),
    ("langchain-ollama", "langchain_ollama"),
    ("litellm", "litellm"),
    ("sqlglot", "sqlglot"),
    ("sqlalchemy", "sqlalchemy"),
    ("psycopg", "psycopg"),
    ("pgvector", "pgvector"),
    ("sentence-transformers", "sentence_transformers"),
    ("fastapi", "fastapi"),
    ("uvicorn", "uvicorn"),
    ("streamlit", "streamlit"),
    ("pandas", "pandas"),
    ("plotly", "plotly"),
    ("pydantic", "pydantic"),
    ("python-dotenv", "dotenv"),
    ("mlflow", "mlflow"),
    ("langfuse", "langfuse"),
    ("langdetect", "langdetect"),
]


def main() -> None:
    print(f"Python {platform.python_version()} ({sys.executable})\n")
    print(f"{'Paquet':<24} {'Version':<14} {'Import':<8} Temps")
    errors = 0
    for dist, module in PACKAGES:
        t0 = time.perf_counter()
        try:
            importlib.import_module(module)
            status = "OK"
        except Exception as exc:  # on veut voir toutes les erreurs, pas s'arrêter à la première
            status = f"ERREUR: {type(exc).__name__}: {exc}"
            errors += 1
        dt = time.perf_counter() - t0
        try:
            ver = version(dist)
        except Exception:
            ver = "?"
        print(f"{dist:<24} {ver:<14} {status:<8} {dt:5.2f}s")
    print()
    if errors:
        print(f"{errors} paquet(s) en erreur.")
        sys.exit(1)
    print(f"Les {len(PACKAGES)} paquets principaux s'importent sans erreur.")


if __name__ == "__main__":
    main()
