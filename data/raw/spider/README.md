# Spider — téléchargement manuel

Spider (Yale, 2018) est distribué via Google Drive : il n'est **pas** téléchargé automatiquement.

1. Ouvrir la page officielle : https://yale-lily.github.io/spider et cliquer sur « Spider Dataset ».
2. Télécharger l'archive `spider_data.zip` (environ 200 Mo, lien Google Drive).
3. La décompresser **dans ce dossier**, pour obtenir :

```
data/raw/spider/
└── spider_data/
    ├── dev.json          # 1 034 questions de dev
    ├── dev_gold.sql
    ├── train_spider.json
    ├── tables.json       # schémas de toutes les bases
    └── database/         # une base SQLite par dossier
```

4. Vérifier : `uv run python scripts/check_manual_datasets.py`

Le contenu de ce dossier (sauf ce README) est ignoré par Git.
