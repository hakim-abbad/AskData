# AskData

Agent Text-to-SQL à base de LLM qui répond à des questions métier posées en **français**, **anglais** ou **darija** (alphabet arabe ou latin) en interrogeant une base PostgreSQL en **lecture seule**.

Projet de fin d'année (PFA) EMSI — Hakim Abbad El Andaloussi & Achraf El Khadrissi — remise fin décembre 2026.

## Démarrage rapide

```bash
cp .env.example .env            # puis changer les mots de passe
uv sync                         # environnement Python 3.11 + dépendances principal + dev
uv run python scripts/check_env.py
docker compose up -d            # PostgreSQL 16 + pgvector
uv run python scripts/download_bird_minidev.py
uv run python scripts/setup_adventureworks.py
uv run python scripts/check_manual_datasets.py
```

## Documentation

- Documentation technique complète, partie par partie : [documentation/README.md](documentation/README.md)
- Journal de bord du rapport : [docs/rapport/JOURNAL.md](docs/rapport/JOURNAL.md)
- Plan du rapport : [docs/rapport/PLAN_RAPPORT.md](docs/rapport/PLAN_RAPPORT.md)
