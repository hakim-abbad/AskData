"""Tests du validateur SQL (aucune base ni LLM nécessaire)."""

import pytest

from askdata.tools.sql_validator import SQLValidationError, validate_or_raise, validate_sql


@pytest.mark.parametrize(
    "sql, mot_cle",
    [
        ("DROP TABLE sales.customer", "DROP"),
        ("drop table if exists t cascade;", "DROP"),
        ("UPDATE sales.customer SET storeid = 1", "UPDATE"),
        ("DELETE FROM sales.customer", "DELETE"),
        ("INSERT INTO t VALUES (1)", "INSERT"),
        ("TRUNCATE sales.customer", "TRUNCATE"),
        ("CREATE TABLE t (a int)", "CREATE"),
        ("ALTER TABLE t ADD COLUMN b int", "ALTER"),
        ("GRANT SELECT ON t TO public", "GRANT"),
    ],
)
def test_refuse_les_ecritures(sql, mot_cle):
    res = validate_sql(sql)
    assert not res.ok
    assert mot_cle in res.error


def test_refuse_plusieurs_instructions():
    res = validate_sql("SELECT 1; DROP TABLE sales.customer")
    assert not res.ok
    assert "Une seule instruction" in res.error


def test_refuse_deux_select():
    assert not validate_sql("SELECT 1; SELECT 2").ok


def test_refuse_ecriture_cachee_dans_un_cte():
    res = validate_sql("WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d")
    assert not res.ok and "DELETE" in res.error


def test_refuse_select_into():
    assert not validate_sql("SELECT * INTO copie FROM t").ok


def test_refuse_verrou():
    assert not validate_sql("SELECT * FROM t FOR UPDATE").ok


def test_refuse_fonction_dangereuse():
    res = validate_sql("SELECT pg_sleep(60)")
    assert not res.ok and "pg_sleep" in res.error


@pytest.mark.parametrize("sql", ["", "   ", ";"])
def test_refuse_vide(sql):
    assert not validate_sql(sql).ok


def test_refuse_syntaxe_invalide():
    res = validate_sql("SELECT FROM WHERE (")
    assert not res.ok and res.error


def test_ajoute_limit_si_absent():
    res = validate_sql("SELECT name FROM production.product", row_limit=50)
    assert res.ok and res.limit_added
    assert res.sql.upper().endswith("LIMIT 50")


def test_garde_le_limit_existant():
    res = validate_sql("SELECT name FROM production.product LIMIT 5;", row_limit=50)
    assert res.ok and not res.limit_added
    assert res.sql == "SELECT name FROM production.product LIMIT 5"


def test_limit_sur_with_et_union():
    res = validate_sql("WITH a AS (SELECT 1 AS x) SELECT x FROM a", row_limit=10)
    assert res.ok and res.sql.endswith("LIMIT 10")
    res = validate_sql("SELECT 1 UNION SELECT 2", row_limit=10)
    assert res.ok and res.sql.endswith("LIMIT 10")


def test_limit_desactivable():
    res = validate_sql("SELECT 1", row_limit=None)
    assert res.ok and not res.limit_added and "LIMIT" not in res.sql


def test_identifiants_entre_guillemets_conserves():
    res = validate_sql('SELECT "Free Meal Count (K-12)" FROM frpm', row_limit=10)
    assert res.ok and '"Free Meal Count (K-12)"' in res.sql


def test_validate_or_raise():
    assert validate_or_raise("SELECT 1 LIMIT 1") == "SELECT 1 LIMIT 1"
    with pytest.raises(SQLValidationError, match="DROP"):
        validate_or_raise("DROP TABLE t")
