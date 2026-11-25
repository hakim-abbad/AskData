"""Tests de l'extraction du SQL dans la réponse du LLM."""

from askdata.agent.sql_extract import extract_sql


def test_bloc_sql():
    assert extract_sql("Voici :\n```sql\nSELECT 1;\n```\nVoilà.") == "SELECT 1"


def test_bloc_sans_langage():
    assert extract_sql("```\nSELECT a FROM t\n```") == "SELECT a FROM t"


def test_bloc_non_ferme():
    assert extract_sql("```sql\nSELECT a FROM t") == "SELECT a FROM t"


def test_sql_nu_avec_explication():
    out = extract_sql("The query is: SELECT a FROM t; This returns all a.")
    assert out == "SELECT a FROM t"


def test_with():
    assert extract_sql("```sql\nWITH x AS (SELECT 1) SELECT * FROM x\n```").startswith("WITH")


def test_rien():
    assert extract_sql("Je ne sais pas.") is None
    assert extract_sql("") is None
