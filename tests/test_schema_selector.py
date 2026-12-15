"""Tests de la sélection du schéma (phase 2e), sans base ni modèle d'embeddings."""

import numpy as np
from test_graph_agent import FakeLLM, fake_executor

from askdata.agent.graph import GraphAgent
from askdata.db.schema import Column, DatabaseSchema, ForeignKey, Table
from askdata.rag.schema_selector import SchemaSelector, table_text


class WordEmbedder:
    """Encodeur factice : sac de mots normalisé (assez pour tester la logique)."""

    model_name = "fake"

    def encode(self, texts, batch_size=64, kind="query"):
        out = []
        for t in texts:
            v = np.zeros(64)
            for w in t.lower().replace(".", " ").replace(",", " ").split():
                v[sum(map(ord, w)) % 64] += 1
            out.append(v / (np.linalg.norm(v) or 1))
        return np.array(out)


def fk(col, table, ref="id"):
    return ForeignKey(columns=[col], ref_schema="s", ref_table=table, ref_columns=[ref])


def big_schema(n_filler=16):
    tables = [
        Table(schema_name="s", name="orders", description="customer orders",
              columns=[Column(name="id", type="int"), Column(name="customer_id", type="int")],
              foreign_keys=[fk("customer_id", "customers")]),
        Table(schema_name="s", name="customers", columns=[Column(name="id", type="int"),
              Column(name="person_id", type="int")], foreign_keys=[fk("person_id", "people")]),
        Table(schema_name="s", name="people", description="names of people",
              columns=[Column(name="id", type="int"), Column(name="lastname", type="text")]),
    ]
    tables += [Table(schema_name="s", name=f"filler{i}", columns=[Column(name=f"x{i}", type="int")])
               for i in range(n_filler)]
    return DatabaseSchema(database="t", tables=tables)


def test_table_text():
    txt = table_text(big_schema().tables[0])
    assert txt.startswith("Table s.orders. customer orders Columns: id, customer_id")


def test_petite_base_pas_de_selection():
    sel = SchemaSelector(big_schema(n_filler=2), WordEmbedder(), top_k=2)
    assert not sel.active and len(sel.select("orders").tables) == 5


def test_table_pont_ajoutee_et_fk_filtrees():
    sel = SchemaSelector(big_schema(), WordEmbedder(), top_k=2, min_tables=5)
    # « orders » et « people » sont proches de la question ; « customers » les relie
    scores = np.zeros(len(sel.names))
    scores[sel.names.index("s.orders")] = 1.0
    scores[sel.names.index("s.people")] = 0.9
    kept = {sel.names[i] for i in sel.select_indices("q", scores)}
    assert kept == {"s.orders", "s.customers", "s.people"}


def test_plafond_respecte():
    sel = SchemaSelector(big_schema(), WordEmbedder(), top_k=10, max_tables=4, min_tables=5)
    assert len(sel.select_indices("orders people")) <= 4


def test_sous_schema_sans_fk_vers_tables_absentes():
    sel = SchemaSelector(big_schema(), WordEmbedder(), top_k=1, min_tables=5)
    scores = np.zeros(len(sel.names))
    scores[sel.names.index("s.orders")] = 1.0
    sel.select_indices = lambda q, s=None, _f=sel.select_indices: _f(q, scores)
    sub = sel.select("q")
    assert [t.full_name for t in sub.tables] == ["s.orders"]
    assert sub.tables[0].foreign_keys == []
    assert len(sel.schema.tables[0].foreign_keys) == 1  # le schéma complet n'est pas modifié


def test_agent_avec_selection():
    fake = FakeLLM("```sql\nSELECT COUNT(*) FROM customers\n```")
    agent = GraphAgent(schema=big_schema(), qualify=True, llm_fn=fake, executor=fake_executor,
                       model="fake", select_tables=2, embedder=WordEmbedder())
    agent.selector.active = True
    res = agent.run("how many customer orders")
    assert res.status == "ok" and 1 <= len(res.tables) <= 14
    prompt = fake.calls[0][-1]["content"]
    assert all(t in prompt for t in res.tables)
    assert "s.filler15" not in prompt or "s.filler15" in res.tables
