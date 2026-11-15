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
