# BIRD — mini-dev automatique, dev complet manuel

## BIRD mini-dev (automatique)

`uv run python scripts/download_bird_minidev.py --yes` télécharge `minidev.zip` (~801 Mo) depuis
bird-bench.oss-cn-beijing.aliyuncs.com et le décompresse dans `data/raw/bird/minidev/` (~3,5 Go) :

```
minidev/minidev/
├── MINIDEV/
│   ├── mini_dev_{sqlite,mysql,postgresql}.json      # 500 questions par dialecte
│   ├── mini_dev_{sqlite,mysql,postgresql}_gold.sql  # SQL de référence
│   ├── dev_tables.json                              # schémas des 11 bases
│   └── dev_databases/                               # 11 bases SQLite + descriptions CSV
├── MINIDEV_mysql/BIRD_dev.sql                       # dump MySQL des 11 bases
└── MINIDEV_postgresql/BIRD_dev.sql                  # dump PostgreSQL des 11 bases
```

Le fichier `minidev.zip` (801 Mo) peut être supprimé après extraction pour libérer de la place.

## BIRD dev complet (manuel, Google Drive)

1. Ouvrir https://bird-bench.github.io/ et suivre le lien « Dev set » (Google Drive).
2. Télécharger `dev.zip`, puis le décompresser **dans ce dossier**. Le zip contient lui-même
   `dev_databases.zip` : le décompresser aussi dans `dev/`. Résultat attendu :

```
data/raw/bird/
├── minidev/              # (automatique)
└── dev/
    ├── dev.json          # 1 534 questions
    ├── dev.sql
    ├── dev_tables.json
    └── dev_databases/    # une base SQLite par dossier
```

3. Vérifier : `uv run python scripts/check_manual_datasets.py`

Le contenu de ce dossier (sauf ce README) est ignoré par Git.
