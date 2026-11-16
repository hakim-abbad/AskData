# Journal de bord — AskData

Suivi chronologique court : **une entrée par tâche terminée**, la plus récente en bas.
L'explication technique complète de chaque partie est dans `documentation/`.

## Modèle d'entrée

```
## [AAAA-MM-JJ] Titre de l'étape
- Auteur : Hakim | Achraf
- Chapitre du rapport : ChX
- Documentation : documentation/NN_*.md
- Réalisé :
- Décisions et justification :
- Problèmes rencontrés et solutions :
- Résultats / chiffres :
- Captures à faire :
```

---

## [2026-11-15] Phase 0 — Initialisation du projet
- Auteur : Hakim
- Chapitre du rapport : Ch1, Ch3, Ch4, Ch5.1
- Documentation : documentation/00_initialisation.md
- Réalisé : structure du dépôt ; environnement uv Python 3.11.17 (principal + dev installés, groupe `train` verrouillé mais non installé) ; `scripts/check_env.py` ; Docker Compose PostgreSQL 16 + pgvector avec healthcheck ; rôles `askdata_admin` / `askdata_reader` ; chargement d'AdventureWorks ; téléchargement de BIRD mini-dev ; procédure manuelle Spider / BIRD dev ; CLAUDE.md, PLAN_RAPPORT.md, documentation ; premier commit Git.
- Décisions et justification : uv (lockfile universel, rapidité) ; image pgvector/pgvector:pg16 (pas de base vectorielle séparée) ; rôle lecteur avec double barrière (transaction read-only + absence de privilèges) car le SQL est écrit par un LLM ; Ruby exécuté dans un conteneur éphémère ; port PostgreSQL lié à 127.0.0.1.
- Problèmes rencontrés et solutions : Docker Desktop non démarré (lancé) ; `uv venv --python 3.11` échoue 2 fois sur un lien de version Windows (venv créé en pointant l'interpréteur 3.11.17 directement) ; BIRD mini-dev 801 Mo > 500 Mo (accord demandé) ; BOM UTF-8 dans `.env` (retiré, lecture `utf-8-sig`) ; mot de passe affiché dans les logs du script de chargement (masqué).
- Résultats / chiffres : 234 paquets verrouillés ; 19/19 imports OK ; conteneur `healthy` ; AdventureWorks 68 tables, 31 465 commandes, 121 317 lignes de commande, 110 MB ; SELECT OK et CREATE TABLE / UPDATE / DELETE refusés pour `askdata_reader`.
- Captures à faire : check_env ; docker compose ps (healthy) ; fin du chargement AdventureWorks ; tests du rôle lecteur (2 barrières) ; arborescence ; dossier BIRD mini-dev.

## [2026-11-16] Phase 0 — Jeux de données complétés et nettoyés
- Auteur : Hakim
- Chapitre du rapport : Ch4, Ch6
- Documentation : documentation/00_initialisation.md (sections 4.6, 4.7, 8, 9, 10)
- Réalisé : téléchargement manuel de Spider 1.0 et BIRD dev ; correction de la structure (bases BIRD dev remontées d'un niveau, `__MACOSX` / `.DS_Store` supprimés) ; retéléchargement de BIRD mini-dev (versions SQLite / MySQL / PostgreSQL) ; ménage (`minidev.zip`, `adventureworks/build/`, image `ruby:3.3-slim`) ; `check_manual_datasets.py` réécrit avec contrôles réels (nombre de questions, bases au bon niveau) ; reprise de téléchargement dans `_common.download()` ; dépôt déplacé de `AskData/askdata/` vers `AskData/`.
- Décisions et justification : jeu de test Spider conservé (seule évaluation sur bases jamais vues) ; bases SQLite de mini-dev supprimées seulement si identiques octet par octet à BIRD dev — elles ne l'étaient pas, donc conservées.
- Problèmes rencontrés et solutions : noms de fichiers Spider avec `:` refusés par Windows (ignorés) ; téléchargement interrompu à 672 Mo (reprise HTTP Range) ; collision de casse Windows `minidev/MINIDEV` vs `minidev/minidev` (renommage préalable) ; ancien contrôle « dossier non vide » n'avait pas vu le niveau en double.
- Résultats / chiffres : 13/13 contrôles OK ; Spider 7 000 train / 1 034 dev / 166 bases ; BIRD dev 1 534 questions / 11 bases ; mini-dev 500 questions × 3 dialectes + dumps PostgreSQL (1 001,9 Mo) et MySQL (1 042,5 Mo) ; 5 bases sur 11 différentes entre mini-dev et BIRD dev (ex. toxicology.atom 9 111 vs 12 333 lignes) ; `data/raw/` = 6,5 Go.
- Captures à faire : sortie de `check_manual_datasets.py` ; tableau mini-dev vs BIRD dev.
