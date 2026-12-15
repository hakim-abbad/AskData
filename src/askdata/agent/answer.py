"""Réponse complète (partie 10) : graphique automatique et explication dans la langue.

Après l'exécution de la requête, l'agent dispose de colonnes et de lignes. Ce module :
  * choisit un graphique adapté par des règles simples et déterministes (`suggest_chart`) :
    chiffre clé, barres, courbe ou rien ;
  * écrit une courte explication du résultat dans la langue de la question (`explain`), par un
    second appel au LLM (prompt `answer_v1`) ; si le LLM échoue, une phrase de repli
    déterministe est renvoyée, pour que l'interface affiche toujours quelque chose.

Ce module ne touche ni au SQL ni à la base : il ne change pas l'exactitude mesurée.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel

from askdata.agent import llm
from askdata.agent.prompts import load_prompt
from askdata.config import Settings, get_settings
from askdata.i18n import LANG_NAMES

ANSWER_PROMPT_VERSION = "answer_v1"
MAX_BARS = 25          # au-delà, on garde les plus grandes valeurs
MAX_ROWS_IN_PROMPT = 10

ChartKind = Literal["kpi", "bar", "line", "none"]


class ChartSpec(BaseModel):
    kind: ChartKind
    x: str | None = None        # colonne des catégories / du temps
    y: str | None = None        # colonne numérique
    title: str = ""
    reason: str = ""            # pourquoi ce choix (affiché en infobulle, utile au débogage)
    truncated_to: int | None = None


class Answer(BaseModel):
    chart: ChartSpec
    explanation: str
    explanation_source: Literal["llm", "fallback", "none"]
    language: str | None = None
    llm_latency_s: float = 0.0


# --- Graphique ------------------------------------------------------------------------------

_YEARISH = re.compile(r"(year|annee|année|an|month|mois|date|day|jour|quarter|trimestre)",
                      re.IGNORECASE)


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float, Decimal)) and not isinstance(v, bool)


def _is_time(v: Any) -> bool:
    return isinstance(v, (dt.date, dt.datetime))


def _column_kinds(columns: Sequence[str], rows: Sequence[tuple]) -> list[str]:
    """'num', 'time' ou 'text' pour chaque colonne (d'après les valeurs non nulles)."""
    kinds = []
    for j, _ in enumerate(columns):
        vals = [r[j] for r in rows if r[j] is not None]
        if vals and all(_is_number(v) for v in vals):
            kinds.append("num")
        elif vals and all(_is_time(v) for v in vals):
            kinds.append("time")
        else:
            kinds.append("text")
    return kinds


def suggest_chart(columns: Sequence[str], rows: Sequence[tuple]) -> ChartSpec:
    """Choisit un graphique à partir de la forme du résultat (aucun appel au LLM).

    Règles, dans l'ordre :
      1. une seule valeur numérique → « chiffre clé » (kpi) ;
      2. au moins 2 lignes, une colonne de temps (ou une colonne numérique nommée année /
         mois / date) et une colonne numérique → courbe (line) ;
      3. au moins 2 lignes, une colonne texte et une colonne numérique → barres (bar),
         limitées aux MAX_BARS plus grandes valeurs ;
      4. sinon → pas de graphique (le tableau suffit).
    """
    if not rows or not columns:
        return ChartSpec(kind="none", reason="résultat vide")
    kinds = _column_kinds(columns, rows)
    if len(rows) == 1 and len(columns) == 1 and kinds[0] == "num":
        return ChartSpec(kind="kpi", y=columns[0], title=columns[0],
                         reason="une seule valeur numérique")
    if len(rows) < 2:
        return ChartSpec(kind="none", reason="une seule ligne")
    nums = [c for c, k in zip(columns, kinds, strict=True) if k == "num"]
    times = [c for c, k in zip(columns, kinds, strict=True) if k == "time"]
    texts = [c for c, k in zip(columns, kinds, strict=True) if k == "text"]
    # une colonne numérique nommée comme une période (année, mois...) sert d'axe des x
    period_nums = [c for c in nums if _YEARISH.search(c)]
    if times and nums:
        return ChartSpec(kind="line", x=times[0], y=nums[0], title=f"{nums[0]} par {times[0]}",
                         reason="une colonne de temps et une colonne numérique")
    if period_nums and len(nums) >= 2:
        y = next(c for c in nums if c != period_nums[0])
        return ChartSpec(kind="line", x=period_nums[0], y=y, title=f"{y} par {period_nums[0]}",
                         reason="une période numérique (année, mois...) et une valeur")
    if texts and nums:
        spec = ChartSpec(kind="bar", x=texts[0], y=nums[0], title=f"{nums[0]} par {texts[0]}",
                         reason="une colonne de catégories et une colonne numérique")
        if len(rows) > MAX_BARS:
            spec.truncated_to = MAX_BARS
        return spec
    return ChartSpec(kind="none", reason="pas de couple catégorie / valeur numérique")


def chart_data(spec: ChartSpec, columns: Sequence[str], rows: Sequence[tuple]
               ) -> list[dict[str, Any]]:
    """Données prêtes pour Plotly : liste de {x, y} (nombres convertis en float)."""
    if spec.kind in ("none", "kpi") or spec.x is None or spec.y is None:
        return []
    ix, iy = list(columns).index(spec.x), list(columns).index(spec.y)
    pts = [{"x": r[ix], "y": float(r[iy])} for r in rows if r[iy] is not None]
    if spec.kind == "bar" and spec.truncated_to:
        pts = sorted(pts, key=lambda p: p["y"], reverse=True)[: spec.truncated_to]
    if spec.kind == "line":
        pts = sorted(pts, key=lambda p: p["x"])
    return pts


# --- Explication ----------------------------------------------------------------------------

FALLBACK = {
    "fr": "La requête a renvoyé {n} ligne(s).",
    "en": "The query returned {n} row(s).",
    "darija_ar": "الطلب رجع {n} سطر.",
    "darija_latn": "Ttalab rje3 {n} ster.",
}


def _fmt(v: Any) -> str:
    if isinstance(v, Decimal | float):
        return f"{float(v):.4g}" if abs(float(v)) < 1e6 else f"{float(v):,.0f}"
    return str(v)


def _rows_text(columns: Sequence[str], rows: Sequence[tuple]) -> str:
    head = " | ".join(columns)
    body = "\n".join(" | ".join(_fmt(v) for v in r) for r in rows[:MAX_ROWS_IN_PROMPT])
    extra = len(rows) - MAX_ROWS_IN_PROMPT
    more = f"\n... ({extra} more rows)" if extra > 0 else ""
    return f"{head}\n{body}{more}"


def explain(question: str, sql: str, columns: Sequence[str], rows: Sequence[tuple],
            language: str | None, settings: Settings | None = None, model: str | None = None,
            llm_fn: Callable[..., llm.LLMResponse] | None = None) -> tuple[str, str, float]:
    """Explication courte du résultat dans la langue de la question.

    Renvoie (texte, source, latence) avec source = "llm" ou "fallback".
    """
    lang = language or "fr"
    fallback = FALLBACK.get(lang, FALLBACK["fr"]).format(n=len(rows))
    prompt = load_prompt(ANSWER_PROMPT_VERSION)
    msgs = prompt.messages(question=question.strip(), sql=sql, n_rows=str(len(rows)),
                           rows=_rows_text(columns, rows),
                           language=LANG_NAMES.get(lang, "French"))
    try:
        resp = (llm_fn or llm.complete)(msgs, settings or get_settings(), model)
    except llm.LLMError:
        return fallback, "fallback", 0.0
    text = resp.text.strip().strip('"').strip()
    if not text or "```" in text or len(text) > 800:
        return fallback, "fallback", resp.latency_s
    return text, "llm", resp.latency_s


def build_answer(result, settings: Settings | None = None, model: str | None = None,
                 llm_fn: Callable[..., llm.LLMResponse] | None = None,
                 with_explanation: bool = True) -> Answer:
    """Réponse complète à partir d'un AgentResult au statut « ok »."""
    chart = suggest_chart(result.columns, result.rows)
    if not with_explanation:
        return Answer(chart=chart, explanation="", explanation_source="none",
                      language=result.language)
    text, source, lat = explain(result.question, result.sql or "", result.columns,
                                result.rows, result.language, settings,
                                model or result.model, llm_fn)
    return Answer(chart=chart, explanation=text, explanation_source=source,
                  language=result.language, llm_latency_s=lat)
