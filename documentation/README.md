# Documentation technique — AskData

Un fichier par partie du projet, numéroté dans l'ordre de réalisation. Chaque fichier suit les 11 mêmes sections (objectif, réalisations, fichiers, fonctionnement, concepts, choix, lancement, résultats, problèmes, limites, lien avec le rapport) et doit se comprendre **sans lire le code**.

## Index

| N° | Fichier | Résumé |
|---|---|---|
| 00 | [00_initialisation.md](00_initialisation.md) | Socle du projet : structure du dépôt, environnement uv/Python 3.11 et dépendances, PostgreSQL 16 + pgvector en Docker avec rôle lecture seule, AdventureWorks chargé, Spider / BIRD dev / BIRD mini-dev téléchargés, nettoyés et vérifiés. |

## Vue d'ensemble du projet

**AskData** est un agent Text-to-SQL : l'utilisateur pose une question métier en français, en anglais ou en darija (écrite en alphabet arabe ou en lettres latines) ; l'agent la traduit en requête SQL, l'exécute sur une base PostgreSQL **en lecture seule**, et répond par un tableau, un graphique, une explication dans la langue de la question et le SQL utilisé.

Pipeline prévu (orchestré par LangGraph) :

```mermaid
flowchart LR
    Q[Question] --> L[Langue + clarification] --> R[Schéma pertinent RAG pgvector]
    R --> G[Génération SQL + exemples dynamiques] --> V[Validation sqlglot]
    V --> E[Exécution askdata_reader]
    E -->|erreur, 3 essais max| G
    E --> A[Réponse : tableau, graphique, explication, SQL]
```

État d'avancement :

| Partie | État | Ce qui existe |
|---|---|---|
| 00 Initialisation | terminée | Dépôt, environnement Python, PostgreSQL + pgvector, rôles, AdventureWorks chargé, BIRD mini-dev, scripts de vérification. |
| Agent, API, interface, évaluation, fine-tuning | à venir | Dossiers et paquets vides uniquement. |

Infrastructure actuelle : un conteneur `askdata-postgres` (PostgreSQL 16.16 + pgvector 0.8.7) contenant la base `adventureworks` (68 tables, 5 schémas métier), accessible à l'agent uniquement via le rôle `askdata_reader` (SELECT seul, double barrière vérifiée). Jeux d'évaluation, tous présents localement dans `data/raw/` (6,5 Go, non versionnés) : Spider 1.0 (7 000 questions train, 1 034 dev, jeu de test), BIRD dev (1 534 questions, 11 bases), BIRD mini-dev (500 questions en SQLite / MySQL / PostgreSQL ; 5 de ses bases diffèrent de BIRD dev, chaque jeu s'évalue sur ses propres bases). Jeu multilingue maison FR/EN/darija : à construire dans `data/eval/`.

Voir aussi : [journal du rapport](../docs/rapport/JOURNAL.md) · [plan du rapport](../docs/rapport/PLAN_RAPPORT.md).
