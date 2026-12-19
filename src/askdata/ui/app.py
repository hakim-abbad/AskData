"""Interface Streamlit d'AskData : poser une question, suivre le raisonnement de l'agent, lire
la réponse (explication, chiffre clé ou graphique, tableau, requête SQL).

Lancement : uv run streamlit run src/askdata/ui/app.py
"""

from __future__ import annotations

import html
from decimal import Decimal

import pandas as pd
import plotly.express as px
import streamlit as st

from askdata.agent.answer import build_answer, chart_data
from askdata.agent.factory import make_agent
from askdata.agent.graph import INTERACTIVE_PROMPT_VERSION, GraphAgent
from askdata.config import get_settings
from askdata.ui.style import CSS, PLOT_COLORS, PLOT_FONT

LANG_LABELS = {"fr": "français", "en": "anglais", "darija_ar": "darija, alphabet arabe",
               "darija_latn": "darija, lettres latines"}

# Questions d'exemple, regroupées par langue (toutes vérifiées sur le jeu multilingue)
EXAMPLES = {
    "Français": ["Combien de clients avons-nous ?",
                 "Quel est le chiffre d'affaires par catégorie de produit ?",
                 "Évolution du montant total dû par année"],
    "English": ["What are the 5 best-selling products by quantity?",
                "How many orders are there per sales territory?",
                "Total amount due per year"],
}

ERRORS = {
    "llm_error": ("Le modèle de langage ne répond pas.",
                  "Lancez Ollama sur cette machine (`ollama serve`), puis posez la question à "
                  "nouveau."),
    "no_sql": ("Le modèle n'a pas produit de requête.",
               "Reformulez la question en nommant ce que vous voulez compter ou comparer."),
    "invalid_sql": ("La requête proposée a été bloquée.",
                    "AskData n'exécute que des lectures (SELECT). Reformulez la question sans "
                    "demander de modification des données."),
    "execution_error": ("La base a refusé la requête, même après correction.",
                        "Reformulez la question, par exemple en précisant la période ou la "
                        "table concernée."),
}

st.set_page_config(page_title="AskData", page_icon="▦", layout="wide",
                   initial_sidebar_state="expanded")
st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


@st.cache_resource(show_spinner="Connexion à la base et lecture du schéma...")
def get_agent() -> GraphAgent:
    # Schéma enrichi (documentation/05), sélection du schéma (08), prompt v5 avec demande de
    # précision dans la langue détectée (09) ; exemples dynamiques (07) si activés dans .env.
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


# ------------------------------------------------------------------------- mise en forme

def fmt_number(v) -> str:
    """Nombre à la française : espace fine pour les milliers, virgule décimale."""
    if isinstance(v, bool) or not isinstance(v, (int, float, Decimal)):
        return str(v)
    if isinstance(v, int) or float(v).is_integer():
        return f"{int(v):,}".replace(",", "\u202f")
    return f"{float(v):,.2f}".replace(",", "\u202f").replace(".", ",")


def fmt_seconds(s: float) -> str:
    return f"{s:.1f} s".replace(".", ",")


def esc(text) -> str:
    return html.escape(str(text))


def trace_html(result, n_tables: int) -> str:
    """Les étapes réellement suivies par l'agent pour cette question (dans l'ordre)."""
    steps: list[tuple[str, str, str]] = []  # (état, titre, détail)
    steps.append(("ok", "Langue détectée", LANG_LABELS.get(result.language, "inconnue")))
    if result.status == "clarification":
        steps.append(("ask", "Question trop vague", "précision demandée"))
        return _steps(steps)
    if result.tables:
        steps.append(("ok", "Tables retenues", f"{len(result.tables)} sur {n_tables}"))
    else:
        steps.append(("ok", "Schéma", f"{n_tables} tables"))
    if result.status in ("llm_error", "no_sql"):
        steps.append(("ko", "Requête", "non produite"))
        return _steps(steps)
    if result.attempts > 1:
        steps.append(("fix", "Requête générée", f"corrigée en {result.attempts} essais"))
    else:
        steps.append(("ok", "Requête générée", "du premier coup"))
    if result.status == "invalid_sql":
        steps.append(("ko", "Contrôle", "bloquée : écriture interdite"))
        return _steps(steps)
    steps.append(("ok", "Contrôle", "lecture seule"))
    if result.status == "execution_error":
        steps.append(("ko", "Exécution", "refusée par la base"))
    else:
        lines = "ligne" if result.row_count == 1 else "lignes"
        steps.append(("ok", "Exécution", f"{fmt_number(result.row_count)} {lines}, "
                      f"{result.db_latency_s * 1000:.0f} ms"))
    return _steps(steps)


def _steps(steps) -> str:
    items = "".join(
        f'<li class="step {state}"><span class="step-title">{esc(title)}</span>'
        f'<span class="step-detail">{esc(detail)}</span></li>'
        for state, title, detail in steps)
    return f'<ol class="trace">{items}</ol>'


def plot(spec, result):
    pts = pd.DataFrame(chart_data(spec, result.columns, result.rows))
    if spec.kind == "bar":
        pts = pts.sort_values("y", ascending=True)
        fig = px.bar(pts, x="y", y="x", orientation="h")
        fig.update_traces(marker_color=PLOT_COLORS["bar"], marker_line_width=0)
        fig.update_layout(height=max(260, 30 * len(pts) + 80))
        fig.update_xaxes(title=spec.y, gridcolor=PLOT_COLORS["grid"], zeroline=False)
        fig.update_yaxes(title=None, type="category")
    else:
        fig = px.line(pts, x="x", y="y", markers=True)
        fig.update_traces(line_color=PLOT_COLORS["bar"], line_width=2.5,
                          marker=dict(size=8, color=PLOT_COLORS["bar"]))
        fig.update_layout(height=340)
        fig.update_xaxes(title=spec.x, type="category", showgrid=False)
        fig.update_yaxes(title=spec.y, gridcolor=PLOT_COLORS["grid"], zeroline=False)
    fig.update_layout(margin=dict(l=8, r=16, t=8, b=8), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", font=PLOT_FONT, separators=", ",
                      hoverlabel=dict(font=PLOT_FONT, bgcolor="#FFFFFF"))
    return fig


# ------------------------------------------------------------------------- état

state = st.session_state
state.setdefault("history", [])   # questions posées pendant la session
state.setdefault("last", None)    # (question, résultat, réponse)
state.setdefault("question", "")
state.setdefault("ask_now", False)


def ask(q: str) -> None:
    """Callback des boutons d'exemple et de l'historique : remplit la question et l'exécute."""
    state["question"] = q
    state["ask_now"] = True


# ------------------------------------------------------------------------- page

settings = get_settings()
try:
    agent = get_agent()
except Exception as exc:  # base arrêtée, mot de passe faux...
    st.error(f"Connexion à PostgreSQL impossible : {exc}")
    st.markdown("Démarrez la base avec `docker compose up -d`, puis rechargez la page.")
    st.stop()

n_tables = len(agent.schema.tables)
model_name = settings.llm_model.split("/", 1)[-1]

with st.sidebar:
    st.markdown('<p class="brand">AskData</p>', unsafe_allow_html=True)
    st.markdown(
        f'<p class="side-text">Connecté à <b>{esc(settings.pg_db)}</b> en lecture seule : '
        f'{n_tables} tables, {sum(len(t.columns) for t in agent.schema.tables)} colonnes.</p>'
        f'<p class="side-text">Modèle : <b>{esc(model_name)}</b>, exécuté sur cette '
        f'machine.</p>', unsafe_allow_html=True)
    if state["history"]:
        st.markdown('<p class="side-head">Questions de la session</p>', unsafe_allow_html=True)
        for i, h in enumerate(reversed(state["history"][-12:])):
            st.button(h, key=f"h{i}", type="tertiary", on_click=ask, args=(h,),
                      width="stretch")
    st.markdown('<p class="side-head">Base de données</p>', unsafe_allow_html=True)
    with st.expander("Schéma complet envoyé au modèle"):
        st.code(agent.schema_text, language="text")

st.markdown(
    '<h1 class="hero">Posez votre question,<br>AskData écrit la requête.</h1>'
    '<p class="lede">En français ou en anglais. La base n\'est jamais modifiée : '
    'chaque requête est contrôlée avant d\'être exécutée en lecture seule.</p>',
    unsafe_allow_html=True)

with st.form("ask", border=False):
    question = st.text_area("Question", key="question", height=96,
                            label_visibility="collapsed",
                            placeholder="Par exemple : quels sont les 5 produits les plus "
                                        "vendus en 2024 ?")
    submitted = st.form_submit_button("Interroger la base", type="primary")

with st.container(key="examples"):
    cols = st.columns(len(EXAMPLES))
    for col, (lang, qs) in zip(cols, EXAMPLES.items(), strict=True):
        with col:
            st.markdown(f'<p class="ex-lang">{lang}</p>', unsafe_allow_html=True)
            for j, q in enumerate(qs):
                st.button(q, key=f"ex-{lang}-{j}", type="tertiary", on_click=ask, args=(q,))

run_q = None
if submitted and question.strip():
    run_q = question.strip()
elif state["ask_now"] and state["question"].strip():
    run_q = state["question"].strip()
state["ask_now"] = False

if run_q:
    with st.spinner("L'agent analyse la question, écrit la requête et l'exécute..."):
        result = agent.run(run_q)
        answer = None
        if result.status == "ok":
            answer = build_answer(result, settings=settings, with_explanation=settings.explain)
    state["last"] = (run_q, result, answer)
    if run_q in state["history"]:
        state["history"].remove(run_q)
    state["history"].append(run_q)
    st.rerun()  # met à jour l'historique de la barre latérale

if state["last"] is None:
    st.stop()

q, result, answer = state["last"]
st.markdown(f'<div class="asked" dir="auto">{esc(q)}</div>', unsafe_allow_html=True)
st.markdown(trace_html(result, n_tables), unsafe_allow_html=True)

if result.status == "clarification":
    st.markdown(f'<div class="clarify" dir="auto"><p class="clarify-q">'
                f'{esc(result.clarification)}</p><p class="clarify-hint">Ajoutez cette '
                f'précision à votre question et interrogez à nouveau la base.</p></div>',
                unsafe_allow_html=True)
    st.stop()

if result.status != "ok":
    title, hint = ERRORS.get(result.status, ("La question n'a pas abouti.", ""))
    st.markdown(f'<div class="failure"><p class="failure-title">{esc(title)}</p>'
                f'<p>{esc(hint)}</p></div>', unsafe_allow_html=True)
    if result.error:
        with st.expander("Détail technique"):
            st.code(result.error, language="text")
else:
    if answer and answer.explanation:
        st.markdown(f'<p class="answer" dir="auto">{esc(answer.explanation)}</p>',
                    unsafe_allow_html=True)
    spec = answer.chart if answer else None
    if spec is not None and spec.kind == "kpi":
        st.markdown(f'<div class="kpi"><span class="kpi-value">'
                    f'{esc(fmt_number(result.rows[0][0]))}</span>'
                    f'<span class="kpi-label">{esc(spec.y)}</span></div>',
                    unsafe_allow_html=True)
    elif spec is not None and spec.kind in ("bar", "line"):
        if spec.truncated_to:
            st.caption(f"Les {spec.truncated_to} premières valeurs sont affichées ; le tableau "
                       f"contient tout le résultat.")
        st.plotly_chart(plot(spec, result), width="stretch",
                        config={"displayModeBar": False})
    if not (spec is not None and spec.kind == "kpi" and result.row_count == 1):
        df = pd.DataFrame(result.rows, columns=result.columns)
        lines = "ligne" if result.row_count == 1 else "lignes"
        st.markdown(f'<p class="table-head">{fmt_number(result.row_count)} {lines}'
                    f'{", résultat tronqué" if result.truncated else ""}</p>',
                    unsafe_allow_html=True)
        st.dataframe(df, width="stretch", hide_index=True)

with st.expander("Requête SQL exécutée", expanded=result.status != "ok"):
    st.code(result.sql or "(aucune requête)", language="sql")
if result.attempts > 1:
    with st.expander(f"Corrections successives ({result.attempts} essais)"):
        for step in result.trace:
            st.markdown(f"**Essai {step['attempt']}** : `{step['status']}`")
            st.code(step["sql"] or "(aucune requête)", language="sql")
            if step["error"]:
                st.caption(step["error"])
if result.tables:
    with st.expander(f"Tables envoyées au modèle ({len(result.tables)} sur {n_tables})"):
        st.markdown("  \n".join(f"`{t}`" for t in result.tables))
if result.examples:
    with st.expander(f"Exemples similaires ajoutés au prompt ({len(result.examples)})"):
        for ex in result.examples:
            st.markdown(f"**{ex['question']}** (base Spider `{ex['db_id']}`, "
                        f"distance {ex['distance']:.3f})")
            st.code(ex["sql"], language="sql")
with st.expander("Réponse brute du modèle"):
    st.text(result.raw_llm_output or "")

st.markdown(
    f'<p class="timing">Réponse en {fmt_seconds(result.latency_s)}, dont '
    f'{fmt_seconds(result.llm_latency_s)} pour le modèle et '
    f'{result.db_latency_s * 1000:.0f} ms pour la base. Prompt {esc(result.prompt_version)}.'
    f'</p>', unsafe_allow_html=True)
