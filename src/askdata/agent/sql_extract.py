"""Extraction du SQL dans la réponse texte du LLM.

Les modèles ne respectent pas toujours le format demandé : bloc ```sql, bloc ``` sans
langage, ou SQL nu précédé d'une phrase. On essaie ces cas dans cet ordre.
"""

from __future__ import annotations

import re

_FENCE_SQL = re.compile(r"```\s*(?:sql|postgresql|postgres|pgsql)\s*\n(.*?)```", re.S | re.I)
_FENCE_ANY = re.compile(r"```[a-zA-Z]*\s*\n(.*?)```", re.S)
_FENCE_OPEN = re.compile(r"```\s*(?:sql|postgresql)?\s*\n(.*)$", re.S | re.I)  # bloc non fermé
_BARE = re.compile(r"\b(WITH|SELECT)\b.*", re.S | re.I)


def extract_sql(text: str) -> str | None:
    """Renvoie le SQL trouvé dans `text` (sans « ; » final), ou None s'il n'y en a pas."""
    if not text:
        return None
    for pattern in (_FENCE_SQL, _FENCE_ANY, _FENCE_OPEN):
        m = pattern.search(text)
        if m and m.group(1).strip():
            return _clean(m.group(1))
    m = _BARE.search(text)
    return _clean(m.group(0)) if m else None


def _clean(sql: str) -> str:
    sql = sql.strip()
    # Si le modèle a ajouté une explication après la requête, on coupe au premier « ; »
    if ";" in sql:
        head, _, tail = sql.partition(";")
        if tail.strip() == "" or not re.match(r"\s*(WITH|SELECT)\b", tail, re.I):
            sql = head
    return sql.strip()
