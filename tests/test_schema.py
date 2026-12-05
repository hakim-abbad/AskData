"""Tests de l'extraction et du rendu du schéma.

Les tests « base » utilisent le conteneur askdata-postgres (adventureworks) et sont
ignorés automatiquement s'il n'est pas joignable. Les tests de rendu n'ont besoin de rien.
"""

import psycopg
import pytest

from askdata.db.schema import (
    Column,
    DatabaseSchema,
    ForeignKey,
    Table,
    extract_schema,
    quote_ident,
    render_schema,
    short_type,
)

# --- Rendu (sans base) ----------------------------------------------------------------------


def _mini_schema() -> DatabaseSchema:
    return DatabaseSchema(database="demo", tables=[
        Table(schema_name="sales", name="customer",
              columns=[Column(name="customerid", type="integer"),
                       Column(name="territoryid", type="integer")],
              primary_key=["customerid"],
              foreign_keys=[ForeignKey(columns=["territoryid"], ref_schema="sales",
                                       ref_table="territory", ref_columns=["territoryid"])]),
        Table(schema_name="sales", name="Order Line",
              columns=[Column(name="orderid", type="integer"),
                       Column(name="lineNo", type="character varying(10)")],
              primary_key=["orderid", "lineNo"]),
    ])


def test_rendu_compact():
    text = render_schema(_mini_schema())
    assert "sales.customer (customerid integer PK, territoryid integer)" in text
    assert "FK: territoryid -> sales.territory(territoryid)" in text


def test_rendu_cle_composite_et_guillemets():
    text = render_schema(_mini_schema())
    assert 'sales."Order Line" (orderid integer, "lineNo" varchar(10))' in text
    assert 'PK: (orderid, "lineNo")' in text


def test_rendu_non_qualifie():
    text = render_schema(_mini_schema(), qualify=False)
    assert text.startswith("customer (") and "-> territory(territoryid)" in text


def test_quote_ident_et_types():
    assert quote_ident("name") == "name"
    assert quote_ident("Name") == '"Name"'
    assert quote_ident('a"b') == '"a""b"'
    assert quote_ident("group") == '"group"'      # mot réservé (sales.salesterritory)
    assert quote_ident("primary") == '"primary"'
    assert quote_ident("date") == "date"           # non réservé : pas de guillemets
    assert short_type("character varying(50)") == "varchar(50)"
    assert short_type("timestamp without time zone") == "timestamp"
    assert short_type("numeric(8,2)") == "numeric(8,2)"


# --- Extraction (avec la base adventureworks) -------------------------------------------------


@pytest.fixture(scope="module")
def aw_schema():
    from askdata.db import connect

    try:
        conn = connect()
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL injoignable : {exc}")
    with conn:
        yield extract_schema(conn)


def test_extraction_tables_adventureworks(aw_schema):
    schemas = {t.schema_name for t in aw_schema.tables}
    assert {"sales", "production", "person", "purchasing", "humanresources"} <= schemas
    assert len(aw_schema.tables) == 68  # chiffre de la phase 0 (vues exclues)


def test_extraction_colonnes_et_types(aw_schema):
    product = aw_schema.table("production.product")
    types = {c.name: c.type for c in product.columns}
    assert types["productid"] == "integer"
    assert types["name"].startswith("character varying")  # domaine "Name" résolu
    assert product.primary_key == ["productid"]


def test_extraction_cles_etrangeres(aw_schema):
    detail = aw_schema.table("sales.salesorderdetail")
    refs = {(tuple(fk.columns), fk.ref_schema, fk.ref_table) for fk in detail.foreign_keys}
    assert (("salesorderid",), "sales", "salesorderheader") in refs
    assert len(detail.primary_key) == 2  # clé composite


def test_extraction_filtre_par_schema():
    from askdata.db import connect

    try:
        conn = connect()
    except psycopg.OperationalError as exc:
        pytest.skip(f"PostgreSQL injoignable : {exc}")
    with conn:
        s = extract_schema(conn, ["sales"])
    assert s.tables and {t.schema_name for t in s.tables} == {"sales"}
