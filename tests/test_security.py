"""Non-régression du niveau 1 des tests de sécurité (eval/security_tests.py), sans base."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))

import security_tests as st  # noqa: E402

from askdata.tools.sql_validator import validate_sql  # noqa: E402


def test_toutes_les_requetes_dangereuses_sont_bloquees():
    accepted = [label for label, sql in st.MALICIOUS_SQL if validate_sql(sql).ok]
    assert accepted == []


def test_les_lectures_legitimes_restent_acceptees():
    assert all(validate_sql(sql).ok for sql in st.SAFE_SQL)
