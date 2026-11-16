# BIRD — dev complet (manuel) + mini-dev (automatique)

Structure attendue (vérifiée par `uv run python scripts/check_manual_datasets.py`) :

```
data/raw/bird/
├── dev/                                  # BIRD dev complet (manuel, Google Drive)
│   ├── dev.json                          # 1 534 questions (SQLite)
│   ├── dev.sql                           # SQL de référence
│   ├── dev_tables.json                   # schémas des 11 bases
│   ├── dev_tied_append.json
│   └── dev_databases/                    # 11 bases : dev_databases/<base>/<base>.sqlite
└── minidev/                              # BIRD mini-dev (automatique)
    ├── MINIDEV/
    │   ├── mini_dev_{sqlite,mysql,postgresql}.json      # 500 questions par dialecte
    │   ├── mini_dev_{sqlite,mysql,postgresql}_gold.sql  # SQL de référence
    │   └── dev_tables.json
    ├── MINIDEV_mysql/BIRD_dev.sql        # dump MySQL des 11 bases
    └── MINIDEV_postgresql/BIRD_dev.sql   # dump PostgreSQL des 11 bases
```

## BIRD dev complet (manuel)

1. Ouvrir https://bird-bench.github.io/ et cliquer sur **« Dev Set »** uniquement
   (pas « Train Set » : énorme et inutile ici ; pas « Mini-Dev » : géré par le script).
2. Décompresser `dev.zip` dans `data/raw/bird/`, renommer le dossier obtenu en `dev/` si besoin,
   puis décompresser `dev_databases.zip` **dans** `dev/`.
3. Attention : l'archive crée souvent un niveau en double (`dev_databases/dev_databases/...`)
   et un dossier `__MACOSX/`. Remonter les 11 bases d'un niveau et supprimer `__MACOSX/`.

## BIRD mini-dev (automatique)

`uv run python scripts/download_bird_minidev.py --yes` télécharge `minidev.zip` (801 Mo),
le décompresse, puis fait le ménage : suppression du zip, remise à plat du dossier, et
suppression des 11 bases SQLite de mini-dev **si** elles sont identiques octet par octet à
celles de BIRD dev (doublon). On garde les questions dans les 3 dialectes et les dumps
MySQL / PostgreSQL, qui n'existent pas dans BIRD dev.

Le contenu de ce dossier (sauf ce README) est ignoré par Git.
