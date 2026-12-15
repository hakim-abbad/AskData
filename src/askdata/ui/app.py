"""Interface Streamlit d'AskData (base adventureworks), agent v2 avec auto-correction.

Lancement : uv run streamlit run src/askdata/ui/app.py
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from askdata.agent.answer import build_answer, chart_data
from askdata.agent.factory import make_agent
from askdata.agent.graph import INTERACTIVE_PROMPT_VERSION, GraphAgent
from askdata.config import get_settings

STATUS_MESSAGES = {
    "llm_error": "Le modèle de langage ne répond pas. Vérifiez qu'Ollama est lancé "
                 "(`ollama serve`) et que le modèle est installé.",
    "no_sql": "Le modèle n'a pas produit de requête SQL. Essayez de reformuler la question.",
    "invalid_sql": "La requête générée a été refusée par le validateur "
                   "(seules les lectures SELECT / WITH sont autorisées).",
    "execution_error": "La requête est valide mais PostgreSQL a renvoyé une erreur.",
}

EXAMPLES = [
    "Quels sont les 5 produits les plus vendus ?",
    "What is the total sales amount per year?",
    "Combien de clients avons-nous par pays ?",
]

st.set_page_config(page_title="AskData", page_icon="🗄️", layout="wide")


@st.cache_resource(show_spinner="Connexion à la base et lecture du schéma...")
def get_agent() -> GraphAgent:
    # Schéma enrichi (descriptions + valeurs réelles) : aide le modèle à choisir les bonnes
    # colonnes et les bonnes valeurs de filtre (documentation/05).
    # Exemples dynamiques (documentation/07) si la banque pgvector est construite.
    # Sélection du schéma (documentation/08) si SELECT_TABLES > 0 dans .env.
    # Prompt agent_v5 : l'agent peut demander une précision si la question est trop vague
    # (documentation/09), dans la langue détectée.
    settings = get_settings()
    extra = {"select_tables": settings.select_tables} if settings.select_tables > 0 else {}
    if settings.n_examples > 0:
        try:
            from askdata.rag import ExampleRetriever

            extra |= {"examples": ExampleRetriever(settings), "n_examples": settings.n_examples}
        except Exception:  # banque absente : agent sans exemples
            pass
    return make_agent("graph", enrich=True, prompt_version=INTERACTIVE_PROMPT_VERSION,
                      clarify=True, **extra)


settings = get_settings()
st.title("AskData")
st.caption(f"Agent Text-to-SQL avec auto-correction · base **{settings.pg_db}** "
           f"(lecture seule) · modèle **{settings.llm_model}**")

try:
    agent = get_agent()
except Exception as exc:  # base arrêtée, mot de passe faux...
    st.error(f"Impossible de se connecter à PostgreSQL : {exc}")
    st.info("Lancer le conteneur : `docker compose up -d`")
    st.stop()

with st.sidebar:
    st.subheader("Schéma")
    st.write(f"{len(agent.schema.tables)} tables, "
             f"{sum(len(t.columns) for t in agent.schema.tables)} colonnes")
    with st.expander("Voir le schéma envoyé au LLM"):
        st.code(agent.schema_text, language="text")
    st.subheader("Exemples")
    for ex in EXAMPLES:
        if st.button(ex, width="stretch"):
            st.session_state["question"] = ex

with st.form("ask"):
    question = st.text_area("Votre question (français, anglais ou darija)",
                            key="question", height=80,
                            placeholder="Quels sont les 5 produits les plus vendus ?")
    submitted = st.form_submit_button("Demander", type="primary")

if submitted and question.strip():
    with st.spinner("Génération du SQL et exécution..."):
        result = agent.run(question)

    LANG_LABELS = {"fr": "français", "en": "anglais", "darija_ar": "darija (alphabet arabe)",
                   "darija_latn": "darija (lettres latines)"}
    st.caption(f"Langue détectée : {LANG_LABELS.get(result.language, result.language)}")
    if result.status == "clarification":
        st.info(f"**Précision demandée** : {result.clarification}")
        st.caption("Reformulez la question en ajoutant cette précision.")
        st.stop()

    st.subheader("SQL généré")
    st.code(result.sql or "(aucune requête)", language="sql")

    if result.status == "ok":
        # Réponse complète (documentation/10) : explication + graphique automatique
        with st.spinner("Rédaction de l'explication..."):
            answer = build_answer(result, settings=settings,
                                  with_explanation=settings.explain)
        if answer.explanation:
            st.success(answer.explanation)
        spec = answer.chart
        if spec.kind == "kpi":
            v = result.rows[0][0]
            st.metric(spec.y, f"{float(v):,.2f}".replace(",", " ")
                      if not isinstance(v, int) else f"{v:,}".replace(",", " "))
        elif spec.kind in ("bar", "line"):
            pts = pd.DataFrame(chart_data(spec, result.columns, result.rows))
            fig = (px.bar if spec.kind == "bar" else px.line)(
                pts, x="x", y="y", labels={"x": spec.x, "y": spec.y},
                title=spec.title + (f" (top {spec.truncated_to})" if spec.truncated_to else ""),
                **({"markers": True} if spec.kind == "line" else {}))
            fig.update_traces(marker_color="#1F5C3A", line_color="#1F5C3A")
            st.plotly_chart(fig, width="stretch")
        df = pd.DataFrame(result.rows, columns=result.columns)
        st.subheader(f"Résultat — {result.row_count} ligne(s)"
                     + (" (tronqué)" if result.truncated else ""))
        st.dataframe(df, width="stretch", hide_index=True)
    else:
        st.error(STATUS_MESSAGES.get(result.status, "Erreur."))
        if result.error:
            st.caption(f"Détail technique : {result.error}")

    st.caption(f"Latence totale {result.latency_s:.1f} s (LLM {result.llm_latency_s:.1f} s, "
               f"base {result.db_latency_s * 1000:.0f} ms) · prompt {result.prompt_version} · "
               f"{result.attempts} tentative(s)")
    if result.attempts > 1:
        with st.expander(f"Auto-correction : {result.attempts} tentatives"):
            for step in result.trace:
                st.markdown(f"**Tentative {step['attempt']}** — `{step['status']}`")
                st.code(step["sql"] or "(aucune requête)", language="sql")
                if step["error"]:
                    st.caption(step["error"])
    if result.tables:
        with st.expander(f"Tables envoyées au LLM ({len(result.tables)} sur "
                         f"{len(agent.schema.tables)})"):
            st.write(", ".join(result.tables))
    if result.examples:
        with st.expander(f"Exemples similaires ajoutés au prompt ({len(result.examples)})"):
            for ex in result.examples:
                st.markdown(f"**{ex['question']}** · base Spider `{ex['db_id']}` · "
                            f"distance {ex['distance']:.3f}")
                st.code(ex["sql"], language="sql")
    with st.expander("Réponse brute du LLM"):
        st.text(result.raw_llm_output or "")
