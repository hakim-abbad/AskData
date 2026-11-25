"""Gabarits de prompts versionnés.

Chaque prompt est un fichier `<nom>_v<N>.md` contenant deux sections, `=== system ===` et
`=== user ===`. Le nom du fichier (ex. "baseline_v1") sert de « version du prompt » :
il est enregistré dans MLflow avec chaque évaluation. Modifier un prompt = créer un
nouveau fichier v2, pour que les anciens résultats restent comparables.
"""

from __future__ import annotations

import re
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent
_SECTION = re.compile(r"^=== (system|user) ===\s*$", re.MULTILINE)


class PromptTemplate:
    def __init__(self, version: str):
        self.version = version
        self.path = PROMPTS_DIR / f"{version}.md"
        text = self.path.read_text(encoding="utf-8")
        parts = _SECTION.split(text)
        # parts = ["", "system", "<texte>", "user", "<texte>"]
        sections = dict(zip(parts[1::2], parts[2::2], strict=True))
        self.system = sections["system"].strip()
        self.user = sections["user"].strip()

    def messages(self, **values: str) -> list[dict]:
        """Remplit le gabarit utilisateur ({schema}, {question}...) et renvoie les messages."""
        return [{"role": "system", "content": self.system},
                {"role": "user", "content": self.user.format(**values)}]


def load_prompt(version: str) -> PromptTemplate:
    return PromptTemplate(version)
