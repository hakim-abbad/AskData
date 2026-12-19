"""Identité visuelle de l'interface AskData (feuille de style injectée dans Streamlit).

Typographie IBM Plex : Plex Sans pour l'interface, Plex Sans Arabic pour la darija écrite en
alphabet arabe (même dessin, même graisse), Plex Mono uniquement pour le SQL.
Couleurs : un fond gris-vert froid, une encre bleu nuit, le vert de l'EMSI comme seule couleur
d'action, un ocre pour les corrections et un rouge brique pour les refus.
"""

PAPER = "#F3F5F4"
SURFACE = "#FFFFFF"
INK = "#17212B"
MUTED = "#56636B"
RULE = "#D3DAD7"
FOREST = "#1F5C3A"
FOREST_TINT = "#E3EEE7"
OCHRE = "#A87512"
OCHRE_TINT = "#F6EDD9"
BRICK = "#A2372A"
BRICK_TINT = "#F6E3DF"

PLOT_COLORS = {"bar": FOREST, "grid": RULE}
PLOT_FONT = {"family": "IBM Plex Sans, IBM Plex Sans Arabic, sans-serif", "size": 13,
             "color": INK}

CSS = f"""
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans+Arabic:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600&display=swap');

:root {{
  --paper: {PAPER}; --surface: {SURFACE}; --ink: {INK}; --muted: {MUTED}; --rule: {RULE};
  --forest: {FOREST}; --forest-tint: {FOREST_TINT}; --ochre: {OCHRE};
  --ochre-tint: {OCHRE_TINT}; --brick: {BRICK}; --brick-tint: {BRICK_TINT};
  --sans: 'IBM Plex Sans', 'IBM Plex Sans Arabic', system-ui, sans-serif;
  --mono: 'IBM Plex Mono', ui-monospace, monospace;
}}

/* ---- cadre général ---- */
.stApp, [data-testid="stAppViewContainer"] {{ background: var(--paper); }}
html, body, .stApp, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea,
.stApp button, [data-testid="stMarkdownContainer"] {{
  font-family: var(--sans); color: var(--ink);
}}
[data-testid="stHeader"] {{ background: transparent; }}
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] {{
  visibility: hidden; height: 0;
}}
[data-testid="stMainBlockContainer"] {{
  max-width: 920px; padding-top: 3.25rem; padding-bottom: 4rem;
}}

/* ---- barre latérale ---- */
[data-testid="stSidebar"] {{ background: var(--surface); border-right: 1px solid var(--rule); }}
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {{ padding-top: 1.5rem; }}
.brand {{ font-size: 1.35rem; font-weight: 600; letter-spacing: -0.01em; margin: 0 0 .9rem; }}
.side-text {{ color: var(--muted); font-size: .9rem; line-height: 1.5; margin: 0 0 .6rem; }}
.side-text b {{ color: var(--ink); font-weight: 500; }}
.side-head {{ font-size: .9rem; font-weight: 600; margin: 1.6rem 0 .35rem;
  padding-top: 1rem; border-top: 1px solid var(--rule); }}
[data-testid="stSidebar"] button[kind="tertiary"] {{
  justify-content: flex-start; text-align: left; color: var(--ink); font-size: .9rem;
  padding: .3rem 0; min-height: 0;
}}
[data-testid="stSidebar"] button[kind="tertiary"]:hover {{ color: var(--forest); }}

/* ---- en-tête ---- */
h1.hero {{
  font-family: var(--sans); font-weight: 600; font-size: 2.55rem; line-height: 1.12;
  letter-spacing: -0.025em; color: var(--ink); margin: 0 0 .9rem; padding: 0;
}}
.lede {{ font-size: 1.05rem; line-height: 1.6; color: var(--muted); max-width: 60ch;
  margin: 0 0 1.6rem; }}

/* ---- question ---- */
[data-testid="stForm"] {{ padding: 0; }}
[data-testid="stTextArea"] textarea {{
  font-size: 1.12rem; line-height: 1.5; background: var(--surface); color: var(--ink);
  border-radius: 6px; padding: .85rem 1rem; unicode-bidi: plaintext;
}}
[data-testid="stTextArea"] [data-baseweb="textarea"] {{
  border: 1.5px solid var(--rule); border-radius: 7px; background: var(--surface);
}}
[data-testid="stTextArea"] [data-baseweb="textarea"]:focus-within {{
  border-color: var(--forest); box-shadow: 0 0 0 3px var(--forest-tint);
}}
button[kind="primaryFormSubmit"], button[kind="primary"] {{
  background: var(--forest); border: 1px solid var(--forest); color: #fff;
  border-radius: 6px; font-weight: 500; padding: .5rem 1.15rem;
}}
button[kind="primaryFormSubmit"]:hover, button[kind="primary"]:hover {{
  background: #174a2e; border-color: #174a2e; color: #fff;
}}
button[kind="primaryFormSubmit"] p, button[kind="primary"] p {{ color: #fff; }}
button:focus-visible {{ outline: 2px solid var(--forest); outline-offset: 2px; }}

/* ---- exemples ---- */
.st-key-examples {{ margin-top: .4rem; padding-bottom: 1.4rem;
  border-bottom: 1px solid var(--rule); }}
.ex-lang {{ font-size: .85rem; color: var(--muted); margin: 0 0 .1rem; }}
.st-key-examples button[kind="tertiary"] {{
  justify-content: flex-start; text-align: start; padding: .2rem 0; min-height: 0;
  color: var(--ink); font-size: .93rem; line-height: 1.4;
}}
.st-key-examples button[kind="tertiary"] p {{ text-align: start; unicode-bidi: plaintext; }}
.st-key-examples button[kind="tertiary"]:hover p {{ color: var(--forest);
  text-decoration: underline; text-underline-offset: 3px; }}

/* ---- question posée ---- */
.asked {{ font-size: 1.3rem; font-weight: 500; line-height: 1.4; margin: 1.9rem 0 1rem;
  unicode-bidi: plaintext; }}

/* ---- trace du raisonnement : les étapes suivies, dans l'ordre ---- */
ol.trace {{ list-style: none; counter-reset: step; display: flex; flex-wrap: wrap;
  gap: 0; margin: 0 0 1.8rem; padding: 0; }}
ol.trace li.step {{ counter-increment: step; position: relative; flex: 1 1 0; min-width: 130px;
  padding: 0 .9rem 0 0; margin: 0 0 .6rem; display: flex; flex-direction: column; }}
ol.trace li.step::before {{
  content: counter(step); display: inline-flex; align-items: center; justify-content: center;
  width: 1.55rem; height: 1.55rem; border-radius: 50%; font-size: .8rem; font-weight: 600;
  background: var(--forest); color: #fff; margin-bottom: .45rem; position: relative; z-index: 1;
}}
ol.trace li.step::after {{
  content: ""; position: absolute; top: .77rem; left: 1.55rem; right: 0; height: 2px;
  background: var(--forest);
}}
ol.trace li.step:last-child::after {{ display: none; }}
ol.trace li.fix::before, ol.trace li.ask::before {{ background: var(--ochre); }}
ol.trace li.ko::before {{ background: var(--brick); }}
ol.trace li.fix::after, ol.trace li.ask::after {{ background: var(--ochre); }}
.step-title {{ font-size: .88rem; font-weight: 600; line-height: 1.3; }}
.step-detail {{ font-size: .85rem; color: var(--muted); line-height: 1.35; }}
ol.trace li.fix .step-detail, ol.trace li.ask .step-detail {{ color: var(--ochre); }}
ol.trace li.ko .step-detail {{ color: var(--brick); }}

/* ---- réponse ---- */
.answer {{ font-size: 1.22rem; line-height: 1.6; max-width: 66ch; margin: 0 0 1.4rem;
  unicode-bidi: plaintext; }}
.kpi {{ display: flex; flex-direction: column; margin: .2rem 0 1.6rem; }}
.kpi-value {{ font-size: 4rem; font-weight: 600; line-height: 1; letter-spacing: -0.03em;
  font-variant-numeric: tabular-nums; color: var(--forest); }}
.kpi-label {{ font-size: .95rem; color: var(--muted); margin-top: .5rem; }}
.table-head {{ font-size: .9rem; color: var(--muted); margin: 1rem 0 .4rem; }}
[data-testid="stDataFrame"] {{ border: 1px solid var(--rule); border-radius: 6px; }}

.clarify {{ background: var(--ochre-tint); border-left: 3px solid var(--ochre);
  padding: 1rem 1.2rem; border-radius: 0 6px 6px 0; margin: 0 0 1.4rem; }}
.clarify-q {{ font-size: 1.15rem; font-weight: 500; margin: 0 0 .35rem; unicode-bidi: plaintext; }}
.clarify-hint {{ color: var(--muted); font-size: .92rem; margin: 0; }}
.failure {{ background: var(--brick-tint); border-left: 3px solid var(--brick);
  padding: 1rem 1.2rem; border-radius: 0 6px 6px 0; margin: 0 0 1.4rem; }}
.failure p {{ margin: 0; color: var(--ink); }}
.failure-title {{ font-weight: 600; margin-bottom: .3rem !important; }}

/* ---- détails ---- */
[data-testid="stExpander"] details {{ border: none; border-top: 1px solid var(--rule);
  border-radius: 0; background: transparent; }}
[data-testid="stExpander"] summary {{ padding-left: 0; }}
[data-testid="stExpander"] summary p {{ font-size: .95rem; font-weight: 500; }}
[data-testid="stCode"] pre, .stCode pre, code {{ font-family: var(--mono) !important; }}
[data-testid="stCode"] pre {{ background: var(--surface); border: 1px solid var(--rule); }}
.timing {{ font-size: .85rem; color: var(--muted); margin-top: 1.2rem;
  padding-top: .9rem; border-top: 1px solid var(--rule); }}

@media (max-width: 640px) {{
  h1.hero {{ font-size: 1.9rem; }}
  ol.trace li.step {{ flex: 1 1 45%; }}
  ol.trace li.step::after {{ display: none; }}
  .kpi-value {{ font-size: 3rem; }}
}}
@media (prefers-reduced-motion: reduce) {{ * {{ transition: none !important; }} }}
"""
