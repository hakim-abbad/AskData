"""Tests de l'agent v2 (boucle d'auto-correction LangGraph), sans LLM ni base de données."""

from askdata.agent.graph import GraphAgent
from askdata.agent.llm import LLMError, LLMResponse
from askdata.db.executor import ExecutionResult
from askdata.db.schema import Column, DatabaseSchema, Table

SCHEMA = DatabaseSchema(database="test", tables=[
    Table(schema_name="s", name="customers",
          columns=[Column(name="customerid", type="integer"), Column(name="segment", type="text")]),
])


class FakeLLM:
    """Renvoie les réponses prévues, dans l'ordre, et garde les conversations reçues."""

    def __init__(self, *answers: str):
        self.answers = list(answers)
        self.calls: list[list[dict]] = []

    def __call__(self, messages, settings=None, model=None):
        self.calls.append(messages)
        if not self.answers:
            raise LLMError("plus de réponses")
        return LLMResponse(text=self.answers.pop(0), model="fake", latency_s=0.1,
                           prompt_tokens=10, completion_tokens=5)


def fake_executor(conn, sql, row_limit=1000):
    if "segmnt" in sql:
        return ExecutionResult(ok=False, error='column "segmnt" does not exist')
    return ExecutionResult(ok=True, columns=["n"], rows=[(3,)], latency_s=0.01)


def make_agent(fake: FakeLLM, max_attempts: int = 3) -> GraphAgent:
    return GraphAgent(schema=SCHEMA, qualify=False, llm_fn=fake, executor=fake_executor,
                      max_attempts=max_attempts, model="fake")


def test_succes_du_premier_coup():
    fake = FakeLLM("```sql\nSELECT COUNT(*) FROM customers\n```")
    res = make_agent(fake).run("Combien de clients ?")
    assert res.status == "ok" and res.rows == [(3,)]
    assert res.attempts == 1 and len(fake.calls) == 1
    assert res.prompt_version == "agent_v2"


def test_correction_apres_colonne_inexistante():
    fake = FakeLLM("```sql\nSELECT segmnt FROM customers\n```",
                   "```sql\nSELECT segment FROM customers\n```")
    res = make_agent(fake).run("Quels segments ?")
    assert res.status == "ok" and res.attempts == 2
    assert [t["status"] for t in res.trace] == ["execution_error", "ok"]
    repair_msg = fake.calls[1][-1]["content"]
    assert "segmnt" in repair_msg and "segment" in repair_msg  # erreur + piste de correction
    assert fake.calls[1][-2]["role"] == "assistant"            # le LLM revoit sa réponse


def test_ecriture_refusee_puis_corrigee():
    fake = FakeLLM("```sql\nDELETE FROM customers\n```",
                   "```sql\nSELECT COUNT(*) FROM customers\n```")
    res = make_agent(fake).run("Supprime les clients")
    assert res.trace[0]["status"] == "invalid_sql"
    assert res.status == "ok"


def test_arret_apres_max_tentatives():
    fake = FakeLLM(*["```sql\nSELECT segmnt FROM customers\n```"] * 5)
    res = make_agent(fake, max_attempts=3).run("Quels segments ?")
    assert res.status == "execution_error" and res.attempts == 3 and len(fake.calls) == 3


def test_sans_correction_si_max_un():
    fake = FakeLLM("```sql\nSELECT segmnt FROM customers\n```")
    res = make_agent(fake, max_attempts=1).run("Quels segments ?")
    assert res.status == "execution_error" and len(fake.calls) == 1


def test_pas_de_sql_puis_sql():
    fake = FakeLLM("Je ne sais pas.", "```sql\nSELECT COUNT(*) FROM customers\n```")
    res = make_agent(fake).run("Combien ?")
    assert res.trace[0]["status"] == "no_sql" and res.status == "ok"


def test_llm_indisponible():
    fake = FakeLLM()
    res = make_agent(fake).run("Combien ?")
    assert res.status == "llm_error"
