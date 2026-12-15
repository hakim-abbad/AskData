"""Tests de la réponse complète (graphique et explication), sans LLM ni base."""

import datetime as dt
from decimal import Decimal

from askdata.agent.answer import FALLBACK, build_answer, chart_data, explain, suggest_chart
from askdata.agent.llm import LLMError, LLMResponse
from askdata.agent.models import AgentResult


def test_valeur_unique_kpi():
    assert suggest_chart(["total"], [(Decimal("123.5"),)]).kind == "kpi"


def test_categories_barres_et_troncature():
    rows = [(f"p{i}", i) for i in range(40)]
    spec = suggest_chart(["produit", "qte"], rows)
    assert spec.kind == "bar" and spec.x == "produit" and spec.truncated_to == 25
    pts = chart_data(spec, ["produit", "qte"], rows)
    assert len(pts) == 25 and pts[0] == {"x": "p39", "y": 39.0}


def test_annee_numerique_courbe():
    spec = suggest_chart(["annee", "total"], [(2024, Decimal("10")), (2023, Decimal("5"))])
    assert spec.kind == "line" and spec.x == "annee"
    assert [p["x"] for p in chart_data(spec, ["annee", "total"],
                                       [(2024, 10), (2023, 5)])] == [2023, 2024]


def test_dates_courbe():
    rows = [(dt.date(2024, 1, 1), 3), (dt.date(2024, 2, 1), 4)]
    assert suggest_chart(["mois", "n"], rows).kind == "line"


def test_pas_de_graphique():
    assert suggest_chart(["nom", "prenom"], [("a", "b"), ("c", "d")]).kind == "none"
    assert suggest_chart([], []).kind == "none"
    assert suggest_chart(["nom", "n"], [("a", 1)]).kind == "none"


class FakeLLM:
    def __init__(self, text=None):
        self.text, self.calls = text, []

    def __call__(self, messages, settings=None, model=None):
        self.calls.append(messages)
        if self.text is None:
            raise LLMError("hors ligne")
        return LLMResponse(text=self.text, model="fake", latency_s=0.5)


def test_explication_par_le_llm_dans_la_langue():
    fake = FakeLLM("En 2024, 1 234 commandes ont été passées.")
    text, source, lat = explain("Combien de commandes en 2024 ?", "SELECT COUNT(*)",
                                ["count"], [(1234,)], "fr", llm_fn=fake)
    assert source == "llm" and "1 234" in text and lat == 0.5
    user = fake.calls[0][-1]["content"]
    assert "Answer language: French" in user and "1234" in user


def test_explication_de_repli_si_llm_indisponible():
    text, source, _ = explain("ch7al?", "SELECT 1", ["n"], [(1,), (2,)], "darija_latn",
                              llm_fn=FakeLLM(None))
    assert source == "fallback" and text == FALLBACK["darija_latn"].format(n=2)


def test_reponse_avec_code_refusee():
    text, source, _ = explain("q", "SELECT 1", ["n"], [(1,)], "en",
                              llm_fn=FakeLLM("```sql\nSELECT 1\n```"))
    assert source == "fallback"


def test_build_answer():
    res = AgentResult(question="Ventes par catégorie ?", sql="SELECT ...", status="ok",
                      columns=["categorie", "ca"], rows=[("Bikes", 10), ("Clothing", 2)],
                      row_count=2, language="fr", model="fake")
    ans = build_answer(res, llm_fn=FakeLLM("Les vélos dominent."))
    assert ans.chart.kind == "bar" and ans.explanation_source == "llm"
    assert build_answer(res, with_explanation=False).explanation_source == "none"
