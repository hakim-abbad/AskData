"""Tests de l'API FastAPI (partie 11), sans LLM ni base (agent et réponse factices)."""

import datetime as dt
from decimal import Decimal

from fastapi.testclient import TestClient

from askdata.agent.answer import build_answer
from askdata.agent.models import AgentResult
from askdata.api.main import create_app


class FakeConn:
    def execute(self, sql):
        return None


class FakeSchema:
    tables = [object()] * 68


class FakeAgent:
    conn = FakeConn()
    schema = FakeSchema()

    def __init__(self, result):
        self.result, self.questions = result, []

    def run(self, question):
        self.questions.append(question)
        return self.result.model_copy(update={"question": question})


def ok_result():
    return AgentResult(question="", sql="SELECT name, n FROM t LIMIT 1000", status="ok",
                       columns=["name", "n"],
                       rows=[("Canada", Decimal("12.5")), ("France", Decimal("3")),
                             ("Maroc", Decimal("7"))],
                       row_count=3, language="fr", model="fake", attempts=2)


def no_llm_answer(result, with_explanation=True):
    return build_answer(result, with_explanation=False)


def client(result, ping=True):
    agent = FakeAgent(result)
    app = create_app(agent_factory=lambda: agent, answer_fn=no_llm_answer,
                     llm_ping=lambda: ping)
    return TestClient(app), agent


def test_health():
    c, _ = client(ok_result())
    r = c.get("/health")
    assert r.status_code == 200
    assert r.json() | {"model": None} == {"status": "ok", "database": True, "llm": True,
                                          "model": None, "tables": 68}
    c2, _ = client(ok_result(), ping=False)
    assert c2.get("/health").json()["status"] == "degraded"


def test_ask_ok_json_serialisable_et_graphique():
    c, agent = client(ok_result())
    r = c.post("/ask", json={"question": "  Clients par pays ?  ", "max_rows": 2})
    body = r.json()
    assert r.status_code == 200 and agent.questions == ["Clients par pays ?"]
    assert body["status"] == "ok" and body["rows"] == [["Canada", 12.5], ["France", 3.0]]
    assert body["row_count"] == 3 and body["rows_returned"] == 2 and body["truncated"] is True
    assert body["chart"]["kind"] == "bar" and len(body["chart"]["data"]) == 3
    assert body["attempts"] == 2 and body["language"] == "fr"


def test_ask_clarification():
    res = AgentResult(question="", status="clarification", language="en",
                      clarification="Which numbers: sales, customers or products?")
    body = client(res)[0].post("/ask", json={"question": "Show me the numbers."}).json()
    assert body["status"] == "clarification" and body["sql"] is None
    assert body["clarification"].startswith("Which") and body["chart"] is None


def test_ask_erreur_lisible():
    res = AgentResult(question="", status="execution_error", sql="SELECT x FROM t",
                      error='column "x" does not exist', attempts=3)
    body = client(res)[0].post("/ask", json={"question": "q"}).json()
    assert body["status"] == "execution_error" and "does not exist" in body["error"]


def test_validation_des_entrees():
    c, _ = client(ok_result())
    assert c.post("/ask", json={"question": ""}).status_code == 422
    assert c.post("/ask", json={"question": "x" * 1001}).status_code == 422
    assert c.post("/ask", json={"question": "q", "max_rows": 0}).status_code == 422
    assert c.post("/ask", json={"question": "   "}).status_code == 422


def test_dates_converties():
    res = ok_result().model_copy(update={"columns": ["jour", "n"],
                                         "rows": [(dt.date(2024, 1, 2), 3)], "row_count": 1})
    body = client(res)[0].post("/ask", json={"question": "q"}).json()
    assert body["rows"] == [["2024-01-02", 3]]


def test_agent_indisponible_503():
    def boom():
        raise RuntimeError("connexion refusée")
    c = TestClient(create_app(agent_factory=boom, llm_ping=lambda: True))
    r = c.post("/ask", json={"question": "q"})
    assert r.status_code == 503 and "connexion refusée" in r.json()["detail"]
