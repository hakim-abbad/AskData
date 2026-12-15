"""Détection de la langue d'une question : fr, en, darija_ar (alphabet arabe) ou darija_latn.

Règles simples et déterministes, dans cet ordre :
  1. au moins 30 % de lettres arabes → darija_ar (l'arabe standard est rare dans une
     question métier au Maroc ; il est traité comme la darija écrite en arabe) ;
  2. en lettres latines, marqueurs de darija (« arabizi ») : chiffres utilisés comme lettres
     dans un mot (3 = ع, 7 = ح, 9 = ق, 2 = ء, 5 = خ : « ch7al », « 3la », « l9adim ») et mots
     fréquents (« dyal », « chno », « bzzaf ») → darija_latn ;
  3. sinon, mots-outils français contre anglais (« le, des, combien » / « the, of, how ») ;
     en cas d'égalité, la bibliothèque langdetect départage.
"""

from __future__ import annotations

import re

LANGS = ("fr", "en", "darija_ar", "darija_latn")
LANG_NAMES = {"fr": "French", "en": "English", "darija_ar": "Moroccan Darija (Arabic script)",
              "darija_latn": "Moroccan Darija (Latin script)"}

_ARABIC = re.compile(r"[؀-ۿݐ-ݿ]")
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)
_WORD = re.compile(r"[\w']+", re.UNICODE)
# un chiffre au milieu de lettres, ou collé à une lettre : ch7al, 3la, l9adim, wa7da, l2a9al
_ARABIZI = re.compile(r"(?=\w*[a-z])(?=\w*[235679])\w+", re.IGNORECASE)

DARIJA_WORDS = set("""
dyal dial dyali dyalna chno chnou chnu achno ach chmen chmn chkoun chkon kifach kifash kif
wach wash fin fyn mnin imta emta 3lach 3lash 3lach bach bash bghit bghina bghit kayn kayna
kaynin kayen makayn hna hnaya had hadi hadou hadok hadik bzzaf bzaf chwiya chi chwia ktar
kter kolla kolchi kol koll ga3 gaa3 3tini 3tina 3tih wla wela walakin daba ghadi gha
mzyan mezyan khdam khdma flous lflous nhar lyoum shhar chhar l3am lmajmou3 smiya smiyat
li lli mn men f fl fi b bl w o howa hiya homa ana nta nti 3ndna 3andna 3ndi 3ndhom
""".split())

FR_WORDS = set("""
le la les des du de un une est sont combien quel quelle quels quelles qui que quoi dans
pour par sur avec et ou au aux ce cette ces son sa ses leur leurs plus moins chaque donne
nombre total moyen moyenne année mois liste montre affiche été ont il elle y a pas
""".split())

EN_WORDS = set("""
the of a an is are how many much what which who whom in for by on with and or to this
that these each per give number total average year month list show were was have has
did does do most least top
""".split())


def detect_language(text: str) -> str:
    """Renvoie "fr", "en", "darija_ar" ou "darija_latn" (défaut : "fr")."""
    letters = _LETTER.findall(text)
    if not letters:
        return "fr"
    if sum(bool(_ARABIC.match(c)) for c in letters) / len(letters) >= 0.3:
        return "darija_ar"
    words = [w.lower() for w in _WORD.findall(text)]
    arabizi = sum(bool(_ARABIZI.fullmatch(w)) and not w.isdigit() for w in words)
    darija = sum(w in DARIJA_WORDS for w in words)
    fr = sum(w in FR_WORDS for w in words)
    en = sum(w in EN_WORDS for w in words)
    if arabizi >= 1 and darija >= 1 or darija >= 2 and darija > max(fr, en):
        return "darija_latn"
    # mot en arabizi (« ch7al? ») sans aucun mot-outil français ni anglais : darija
    if arabizi >= 1 and fr == 0 and en == 0:
        return "darija_latn"
    if fr != en:
        return "fr" if fr > en else "en"
    try:  # égalité : langdetect départage (graine fixe = résultat reproductible)
        from langdetect import DetectorFactory, detect

        DetectorFactory.seed = 0
        guess = detect(text)
    except Exception:
        return "fr"
    return "en" if guess == "en" else "fr"
