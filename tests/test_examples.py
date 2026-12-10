"""Tests des exemples dynamiques (phase 2d), sans LLM, sans base et sans modèle d'embeddings."""

from test_graph_agent import SCHEMA, FakeLLM, fake_executor

from askdata.agent.graph import EXAMPLES_PROMPT_VERSION, GraphAgent
from askdata.rag.examples import Example, format_examples
from askdata.rag.spider import to_postgres

EXAMPLES = [
    Example("How many singers are there?", "SELECT COUNT(*) FROM singer", "concert_singer",
            "spider_train", 0.08),
    Example("Show the name of each department and its number of employees.",
            "SELECT d.name, COUNT(*) FROM department AS d JOIN employee AS e "
            "ON d.id = e.dept_id GROUP BY d.name", "company", "spider_train", 0.12),
]


class FakeRetriever:
    def __init__(self, examples=EXAMPLES, fail=False):
        self.examples, self.fail, self.queries = examples, fail, []

    def search(self, question, k=3):
        self.queries.append((question, k))
        if self.fail:
            raise ConnectionError("banque indisponible")
        return self.examples[:k]


def make(fake, retriever, k=2):
    return GraphAgent(schema=SCHEMA, qualify=False, llm_fn=fake, executor=fake_executor,
                      model="fake", prompt_version=EXAMPLES_PROMPT_VERSION,
                      examples=retriever, n_examples=k)


def test_format_examples():
    assert format_examples([]) == ""
    block = format_examples(EXAMPLES)
    assert "OTHER databases" in block and "do not exist here" in block
    assert "Example 1\nQuestion: How many singers are there?\nSQL: SELECT COUNT(*)" in block
    assert "Example 2" in block


def test_exemples_ajoutes_au_prompt_et_au_resultat():
    fake = FakeLLM("```sql\nSELECT COUNT(*) FROM customers\n```")
    retriever = FakeRetriever()
    res = make(fake, retriever, k=2).run("Combien de clients ?")
    assert retriever.queries == [("Combien de clients ?", 2)]
    user_msg = fake.calls[0][-1]["content"]
    assert "Question: How many singers are there?" in user_msg
    assert user_msg.index("Example 1") < user_msg.index("Question: Combien de clients ?")
    assert res.status == "ok" and res.prompt_version == "agent_v4"
    assert [e["db_id"] for e in res.examples] == ["concert_singer", "company"]


def test_banque_indisponible_agent_continue_sans_exemples():
    fake = FakeLLM("```sql\nSELECT COUNT(*) FROM customers\n```")
    res = make(fake, FakeRetriever(fail=True)).run("Combien de clients ?")
    assert res.status == "ok" and res.examples == []
    assert "Example 1" not in fake.calls[0][-1]["content"]


def test_sans_recuperateur_aucun_exemple():
    fake = FakeLLM("```sql\nSELECT COUNT(*) FROM customers\n```")
    agent = GraphAgent(schema=SCHEMA, qualify=False, llm_fn=fake, executor=fake_executor,
                       model="fake")
    res = agent.run("Combien de clients ?")
    assert agent.n_examples == 0 and res.examples == []


def test_exemples_gardes_pendant_la_correction():
    fake = FakeLLM("```sql\nSELECT segmnt FROM customers\n```",
                   "```sql\nSELECT segment FROM customers\n```")
    res = make(fake, FakeRetriever()).run("Quels segments ?")
    assert res.attempts == 2 and len(res.examples) == 2
    assert "Example 1" in fake.calls[1][1]["content"]  # prompt initial gardé


def test_conversion_spider_vers_postgres():
    assert to_postgres("SELECT count(*) FROM head WHERE age  >  56") == \
        "SELECT COUNT(*) FROM head WHERE age > 56"
    pg = to_postgres("SELECT T1.Name FROM Singer AS T1 WHERE strftime('%Y', T1.Birth) = '1990'")
    assert "TO_CHAR" in pg and "strftime" not in pg and "t1.name" in pg
    # chaînes entre guillemets doubles (usage SQLite de Spider) -> chaînes PostgreSQL
    pg = to_postgres('SELECT cname FROM College WHERE state = "AZ" AND name IN ("O\'Neil", "b")')
    assert pg == "SELECT cname FROM college WHERE state = 'AZ' AND name IN ('O''Neil', 'b')"
