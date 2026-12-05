"""Tests du diagnostic enrichi utilisé par l'auto-correction."""

from askdata.db.schema import Column, DatabaseSchema, Table
from askdata.tools.error_hints import repair_hints

SCHEMA = DatabaseSchema(database="test", tables=[
    Table(schema_name="s", name="customers",
          columns=[Column(name="customerid", type="integer"), Column(name="segment", type="text")]),
    Table(schema_name="s", name="yearmonth",
          columns=[Column(name="customerid", type="integer"),
                   Column(name="consumption", type="float8")]),
])


def test_colonne_dans_une_autre_table():
    hints = repair_hints('column t2.consumption does not exist', schema=SCHEMA)
    assert any("yearmonth.consumption" in h for h in hints)


def test_colonne_mal_orthographiee():
    hints = repair_hints('column "segmnt" does not exist', schema=SCHEMA)
    assert any("segment" in h for h in hints)


def test_table_inexistante():
    hints = repair_hints('relation "customer" does not exist', schema=SCHEMA)
    assert any("customers" in h for h in hints)


def test_fonction_sqlite():
    hints = repair_hints("function strftime(unknown, date) does not exist")
    assert any("EXTRACT" in h for h in hints)


def test_round_double():
    hints = repair_hints("function round(double precision, integer) does not exist")
    assert any("::numeric" in h for h in hints)


def test_division_par_zero_et_group_by():
    assert any("NULLIF" in h for h in repair_hints("division by zero"))
    msg = 'column "t.name" must appear in the GROUP BY clause or be used in an aggregate function'
    assert any("GROUP BY" in h for h in repair_hints(msg))


def test_limit_mysql():
    hints = repair_hints("syntax error at or near \",\"", sql="SELECT a FROM t LIMIT 0, 5")
    assert any("OFFSET" in h for h in hints)


def test_sans_schema_ni_message():
    assert repair_hints(None) == []
