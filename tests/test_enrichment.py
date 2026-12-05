"""Tests de l'enrichissement du schéma (descriptions BIRD, rendu annoté), sans base."""

from askdata.db.enrichment import add_bird_descriptions
from askdata.db.schema import Column, DatabaseSchema, Table, render_schema


def make_schema() -> DatabaseSchema:
    return DatabaseSchema(database="d", tables=[
        Table(schema_name="d", name="customers",
              columns=[Column(name="customerid", type="integer"),
                       Column(name="segment", type="text")]),
    ])


def test_descriptions_bird(tmp_path):
    (tmp_path / "customers.csv").write_text(
        "﻿original_column_name,column_name,column_description,data_format,value_description\n"
        "CustomerID,,CustomerID,integer,\n"
        "Segment,client segment,client segment,text,\"SME, LAM, KAM\"\n", encoding="utf-8")
    s = make_schema()
    assert add_bird_descriptions(s, tmp_path) == 1          # CustomerID : rien de plus que le nom
    seg = s.tables[0].columns[1]
    assert "client segment" in seg.description and "SME" in seg.description


def test_rendu_annote():
    s = make_schema()
    seg = s.tables[0].columns[1]
    seg.description = "client segment"
    seg.examples, seg.examples_complete = ["KAM", "LAM", "SME"], True
    txt = render_schema(s, qualify=False, annotate=True)
    assert "-- segment: client segment ; values: 'KAM', 'LAM', 'SME'" in txt
    assert "--" not in render_schema(s, qualify=False)    # sans annotate : rendu inchangé


def test_exemples_partiels_et_apostrophe():
    s = make_schema()
    seg = s.tables[0].columns[1]
    seg.examples, seg.examples_complete = ["O'Brien"], False
    assert "e.g. 'O''Brien'" in render_schema(s, qualify=False, annotate=True)
