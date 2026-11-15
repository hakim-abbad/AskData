# Plan du rapport — AskData

Pour chaque chapitre : les éléments à produire **pendant** le projet (pas à la fin) et les fichiers de `documentation/` qui l'alimentent. Les captures vont dans `docs/rapport/captures/` (nom : `chX_description.png`).

---

## Introduction générale

- À produire : problématique (accès aux données sans SQL, en darija), objectifs, contributions, plan du rapport.
- Alimenté par : `documentation/README.md` (vue d'ensemble).

## Chapitre 1 — Contexte et cahier des charges

- À produire : contexte EMSI / PFA, besoins métier, utilisateurs cibles, périmètre (lecture seule, 3 langues), contraintes (matériel local, LLM local, délais), planning (diagramme de Gantt), répartition du binôme.
- Alimenté par : `00_initialisation.md` (contraintes matérielles et outils), `docs/rapport/JOURNAL.md` (chronologie réelle pour le Gantt).

## Chapitre 2 — État de l'art

- 2.1 Text-to-SQL : des approches à règles aux LLM ; schema linking, few-shot, auto-correction.
- 2.2 LLM : architecture Transformer, modèles ouverts (~7B) vs API, quantification.
- 2.3 Agents : boucles outil/raisonnement, LangGraph, graphes d'états.
- 2.4 Benchmarks : Spider, BIRD (execution accuracy, VES), limites.
- 2.5 Multilinguisme et darija : code-switching, arabizi (lettres latines + chiffres), rareté des ressources.
- À produire : tableau comparatif des approches, bibliographie (BibTeX) tenue au fil de l'eau.
- Alimenté par : sections « Concepts techniques » de chaque `documentation/NN_*.md`.

## Chapitre 3 — Analyse et conception

- À produire : exigences fonctionnelles et non fonctionnelles (sécurité, latence), diagramme de cas d'utilisation, diagrammes de séquence (question → réponse ; boucle d'auto-correction), architecture globale (composants + Docker), modèle de sécurité (rôles PostgreSQL).
- Alimenté par : `00_initialisation.md` (architecture technique, rôles), fichiers des parties agent / schema linking / API.

## Chapitre 4 — Données et jeu d'évaluation multilingue

- À produire : description de Spider, BIRD mini-dev, AdventureWorks (statistiques : tables, lignes) ; méthodologie de construction du jeu FR/EN/darija (même SQL de référence), règles de traduction, contrôle qualité, statistiques par langue et par difficulté.
- Alimenté par : `00_initialisation.md` (jeux de données), futur fichier « jeu d'évaluation multilingue ».

## Chapitre 5 — Réalisation

- 5.1 Environnement : uv, Docker Compose, PostgreSQL + pgvector, Ollama.
- 5.2 Implémentation : détection de langue, RAG sur le schéma, génération, validation sqlglot, exécution, auto-correction, réponse.
- 5.3 Interfaces : API FastAPI, interface Streamlit.
- 5.4 Observabilité : MLflow, Langfuse.
- À produire : extraits de code commentés, captures de l'interface, schémas du graphe LangGraph.
- Alimenté par : tous les `documentation/NN_*.md` d'implémentation, à commencer par `00_initialisation.md`.

## Chapitre 6 — Évaluation et résultats

- À produire : protocole (métriques : execution accuracy, exact match, latence, coût), résultats Spider / BIRD, résultats par langue (FR / EN / darija arabe / darija latin), ablations (sans RAG, sans exemples dynamiques, sans auto-correction), comparaison LLM local vs API, fine-tuning LoRA (avant/après), tests de sécurité (tentatives d'écriture, injections de prompt), analyse d'erreurs.
- Alimenté par : fichiers d'évaluation et de fine-tuning de `documentation/`, runs MLflow.

## Conclusion et perspectives

- À produire : bilan des objectifs, limites, perspectives (autres SGBD, voix, plus de dialectes).
- Alimenté par : sections « Limites connues et prochaines étapes » de chaque fichier de `documentation/`.

## Annexes

- Guide d'installation (repris de `00_initialisation.md`, section 7), extraits du jeu d'évaluation, prompts utilisés, configuration Docker, résultats détaillés.
