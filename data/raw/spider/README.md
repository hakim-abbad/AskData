# Spider — téléchargement manuel

Spider 1.0 (Yale, 2018) est distribué via Google Drive : il n'est **pas** téléchargé automatiquement.

1. Ouvrir https://yale-lily.github.io/spider et utiliser le lien de téléchargement du jeu
   Spider (section « Getting Started », en haut de la page). Ne pas prendre Spider 2.0,
   Spider2-V, SParC ni CoSQL : ce sont d'autres benchmarks.
2. Décompresser `spider_data.zip` **dans ce dossier**. Sous Windows, l'Explorateur refuse
   quelques fichiers `..._original.csv` dont le nom contient `:` (erreur 0x80070057) : cocher
   « Faire ceci pour tous » puis « Ignorer » (fichiers inutiles au projet), ou décompresser avec
   Python (`zipfile` remplace `:` par `_`).
3. Supprimer `__MACOSX/` et les `.DS_Store` éventuels (restes d'archive macOS).

Structure attendue :

```
data/raw/spider/spider_data/
├── dev.json            # 1 034 questions de dev  → évaluation
├── dev_gold.sql
├── train_spider.json   # 7 000 questions          → exemples few-shot / fine-tuning LoRA
├── train_others.json
├── tables.json         # schémas des 166 bases (train + dev)
├── database/           # 166 bases : database/<base>/<base>.sqlite
├── test.json, test_gold.sql, test_tables.json
└── test_database/      # bases du jeu de test → évaluation finale « jamais vue »
```

4. Vérifier : `uv run python scripts/check_manual_datasets.py`

Le contenu de ce dossier (sauf ce README) est ignoré par Git.
