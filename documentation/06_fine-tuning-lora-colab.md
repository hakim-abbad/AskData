# 06 — Fine-tuning LoRA sur Google Colab

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-10 (entraînement et évaluation : 2026-12-18/19) · Chapitres du rapport : Ch5.5, Ch6

---

## 1. Objectif de la partie

Les parties 03 à 05 améliorent l'agent **autour** du modèle (prompt, correction, schéma). Le fine-tuning améliore **le modèle lui-même** : on spécialise `qwen2.5-coder:7b` sur la tâche exacte de l'agent (schéma au format AskData + question → requête PostgreSQL). Le cahier des charges prévoit un fine-tuning **LoRA** fait **sur Colab ou Kaggle**, jamais sur la machine locale (GPU de 4 Go, insuffisant pour entraîner un modèle de 7 milliards de paramètres).

Place dans le pipeline : le modèle fine-tuné remplace le modèle de base dans l'étape « génération SQL », sans rien changer d'autre (`--model ollama_chat/askdata-sql`).

## 2. Ce qui a été réalisé

- `training/prepare_dataset.py` : construit le jeu d'entraînement **en local, sans GPU**, à partir de Spider train uniquement, dans le format exact des conversations de l'agent.
- `training/finetune_lora_colab.ipynb` : notebook Colab complet (QLoRA 4 bits avec Unsloth, perte sur la réponse seulement, test sur la validation, export GGUF Q4_K_M).
- `training/Modelfile` : création du modèle `askdata-sql` dans Ollama à partir du GGUF.
- **Entraînement exécuté sur Colab** (GPU T4 gratuit) et modèle `askdata-sql` créé dans Ollama ; **évalué** sur le jeu multilingue français + anglais (2026-12-19).
- **Résultat négatif** : le modèle affiné fait nettement moins bien que le modèle de base (46,3 % contre 70,3 %) ; le modèle de base est conservé. Cause identifiée : le modèle a appris le style des bases Spider (petites bases sans schéma, alias `t1`/`t2`), qui ne convient pas à AdventureWorks.
- `training/data/` et `training/outputs/` ajoutés au `.gitignore` (données régénérables, fichier GGUF de ~4,7 Go).

## 3. Fichiers créés ou modifiés

```
training/
├── prepare_dataset.py           (nouveau) Spider train -> conversations agent (train.jsonl, val.jsonl)
├── finetune_lora_colab.ipynb    (nouveau) entraînement QLoRA + export GGUF, à exécuter sur Colab
├── Modelfile                    (nouveau) import du GGUF dans Ollama (modèle askdata-sql)
├── data/                        (généré, non versionné) train.jsonl, val.jsonl
└── outputs/                     (non versionné) fichier .gguf téléchargé depuis Drive
.gitignore                       (modifié) training/data/, training/outputs/
```

## 4. Explication détaillée du fonctionnement

```mermaid
flowchart LR
    subgraph Local [Machine locale, sans GPU]
      S[Spider train<br/>8 659 questions] --> P[prepare_dataset.py<br/>SQLite -> PostgreSQL<br/>format agent_v2]
      P --> J[train.jsonl / val.jsonl]
      G[GGUF Q4_K_M] --> O[ollama create askdata-sql]
      O --> E[run_bird.py / run_askdata.py<br/>--model ollama_chat/askdata-sql]
    end
    subgraph Colab [Google Colab, GPU T4]
      J -->|Google Drive| T[QLoRA 4 bits<br/>Unsloth + TRL]
      T --> A[adaptateur LoRA]
      A --> F[fusion + quantification<br/>GGUF Q4_K_M]
    end
    F -->|Google Drive| G
```

### 4.1 Le jeu d'entraînement (`prepare_dataset.py`)

Pour chaque question de Spider train :

1. le schéma de sa base (`tables.json`) est converti en `DatabaseSchema` et rendu avec **la même fonction** `render_schema` que l'agent (tables, colonnes, PK, FK) ;
2. la requête de référence est **convertie de SQLite vers PostgreSQL** avec sqlglot, et les identifiants sont mis en minuscules, comme dans nos bases PostgreSQL ;
3. la conversation est construite avec le prompt `agent_v2` : `system` (règles) + `user` (schéma + question) + `assistant` (la requête dans un bloc ```sql).

Le modèle apprend donc la tâche **dans le format exact** où il sera utilisé : pas d'écart entre entraînement et inférence.

Spider dev, Spider test et BIRD ne sont **jamais** utilisés : ce sont les jeux d'évaluation. Les mettre dans l'entraînement reviendrait à donner les réponses de l'examen.

### 4.2 L'entraînement (notebook)

| Réglage | Valeur | Pourquoi |
|---|---|---|
| Modèle de base | `unsloth/Qwen2.5-Coder-7B-Instruct-bnb-4bit` | même modèle que `qwen2.5-coder:7b` utilisé par l'agent : la comparaison avant / après est directe |
| Méthode | QLoRA : modèle gelé en 4 bits + adaptateurs LoRA rang 16 sur les 7 projections | tient dans les 15 Go d'un T4 |
| Perte | sur la réponse SQL uniquement (`train_on_responses_only`) | le modèle n'apprend pas à recopier les schémas |
| Longueur max | 4 096 tokens | couvre les schémas Spider ; les exemples plus longs sont écartés |
| Optimisation | 1 époque, lr 2e-4 cosinus, lot effectif 8, AdamW 8 bits | réglages standard pour un premier LoRA |
| Export | fusion + GGUF Q4_K_M | même format et même quantification que le modèle de base dans Ollama |

Le paramètre `MAX_STEPS` fixe le nombre de pas (1 pas = 8 exemples). Mise à jour du 2026-12-18 : une époque complète (≈ 1 030 pas) est trop longue pour une session Colab gratuite avant le gel du code ; la valeur par défaut est donc `400` pas (≈ 3 200 exemples, environ 40 % d'une époque), `20` pour un essai rapide. Les points de sauvegarde sont écrits **sur Google Drive** (`askdata_finetune/checkpoints/`) tous les 50 pas, et l'entraînement **reprend automatiquement** au dernier point si Colab se déconnecte (`resume_from_checkpoint`). La perte de validation est suivie sur 100 exemples (`EVAL_SAMPLES`) tous les 100 pas, pour ne pas ralentir l'entraînement.

## 5. Concepts techniques expliqués

**Fine-tuning.** Continuer l'entraînement d'un modèle déjà entraîné, sur des exemples de la tâche visée.

**LoRA (Low-Rank Adaptation).** Au lieu de modifier les 7 milliards de poids, on ajoute à certaines couches deux petites matrices dont le produit représente la modification. Seuls ces adaptateurs (quelques dizaines de millions de paramètres) sont entraînés.

**QLoRA.** LoRA appliqué sur un modèle de base chargé en 4 bits : la mémoire nécessaire est divisée par 4 environ, ce qui permet d'entraîner un modèle 7B sur un GPU gratuit.

**GGUF et quantification Q4_K_M.** GGUF est le format de fichier qu'utilise Ollama (llama.cpp). Q4_K_M stocke les poids sur environ 4 bits : le modèle fusionné passe de ~15 Go à ~4,7 Go et tourne sur la machine locale.

**Fuite de données (data leakage).** Entraîner sur des données qui servent ensuite à l'évaluation : le score mesuré devient faux. D'où le choix de Spider train uniquement.

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternatives écartées |
|---|---|---|
| Spider train | 8 659 exemples variés, aucun lien avec les jeux d'évaluation BIRD et AdventureWorks | BIRD train : téléchargement de plusieurs Go de bases ; BIRD dev : utilisé pour l'évaluation (mini-dev en est extrait) |
| Conversion SQLite -> PostgreSQL par sqlglot | Le modèle doit écrire du PostgreSQL, pas du SQLite | Garder le SQL de Spider tel quel : le modèle apprendrait des fonctions SQLite (erreurs mesurées dans la partie 02) |
| Unsloth | Optimisé pour QLoRA sur petits GPU, export GGUF intégré | `transformers` + `peft` seuls : plus de mémoire, export GGUF à faire à la main avec llama.cpp |
| Colab plutôt que la machine locale | GPU de 4 Go insuffisant | Entraîner en local : impossible |
| Prompt `agent_v2` dans les exemples | Le modèle fine-tuné s'utilise avec l'agent v2 sans changement | Prompt minimal : écart entre entraînement et utilisation |

## 7. Comment lancer et tester

En local :

```bash
uv run python training/prepare_dataset.py            # -> training/data/train.jsonl, val.jsonl
```

Sur Colab :

1. Créer le dossier `askdata_finetune` dans Google Drive et y déposer `train.jsonl` et `val.jsonl`.
2. Ouvrir `training/finetune_lora_colab.ipynb` dans Colab (Fichier > Importer le notebook), choisir un GPU T4.
3. Lancer une première fois avec `MAX_STEPS = 20` (essai), puis avec `MAX_STEPS = 400`. En cas de déconnexion, relancer toutes les cellules : l'entraînement reprend au dernier point de sauvegarde sur Drive.
4. Récupérer `askdata-qwen2.5-coder-7b-lora.Q4_K_M.gguf` dans Drive.

De retour en local :

```bash
# placer le .gguf dans training/outputs/
cd training && ollama create askdata-sql -f Modelfile && cd ..
uv run python eval/run_bird.py --agent graph --max-attempts 3 --model ollama_chat/askdata-sql
uv run python eval/run_askdata.py --agent graph --model ollama_chat/askdata-sql --langs fr en
```

## 8. Résultats obtenus

Préparation des données, exécutée en local le 2026-12-05 (`uv run python training/prepare_dataset.py`) :

| Mesure | Valeur |
|---|---|
| Questions Spider train lues (`train_spider.json` + `train_others.json`) | 8 659 |
| Exemples gardés / écartés (conversion SQL impossible, base inconnue) | 8 659 / 0 |
| `train.jsonl` / `val.jsonl` (5 %, graine 42) | 8 227 / 432 |
| Taille d'une conversation (system + user + assistant) | moyenne 2 781 caractères, médiane 2 597, maximum 8 201 |

Avec environ 4 caractères par token, l'exemple le plus long fait environ 2 000 tokens : `MAX_SEQ_LEN = 4096` n'écarte donc aucun exemple.

Exemple réel de fin de conversation (base `college_2`) :

```
Question: Find the name of the department that offers the highest total credits?

SQL:
```
réponse attendue (rôle `assistant`) :
```sql
SELECT dept_name FROM course GROUP BY dept_name ORDER BY SUM(credits) DESC NULLS LAST LIMIT 1
```

La conversion sqlglot ajoute `NULLS LAST` : en SQLite, les valeurs NULL sont considérées comme les plus petites, alors qu'en PostgreSQL elles passent en tête d'un tri décroissant. sqlglot conserve donc le comportement de la requête d'origine. Autre exemple vérifié : `strftime('%Y', year)` devient `TO_CHAR(CAST(year AS TIMESTAMP), 'YYYY')`.

### Entraînement sur Colab (2026-12-18)

Essai de 20 pas (GPU T4) : **4 min 31 s**, soit environ 14 s par pas ; perte d'entraînement 0,239 en moyenne, perte de validation **0,156** au pas 20 (100 exemples de validation) ; 40 370 176 paramètres entraînables sur 7 655 986 688 (**0,53 %**). Le run complet a été lancé avec `MAX_STEPS = 400` (≈ 3 200 exemples), puis le GGUF Q4_K_M a été exporté et chargé dans Ollama (`askdata-sql`).

Run complet (fichier `log_history.json` de Drive, recopié dans `training/log_history_400.json`) : **400 pas en 4 440 s (74 min)** sur le GPU T4, perte d'entraînement moyenne 0,079.

| Pas | Perte d'entraînement (moyenne des 10 derniers pas) | Perte de validation (100 exemples) |
|---|---|---|
| 10 | 0,417 | |
| 100 | 0,100 | 0,083 |
| 200 | 0,067 | 0,060 |
| 300 | 0,056 | 0,051 |
| 400 | 0,051 | **0,048** |

La perte de validation baisse régulièrement sans remonter : le modèle apprend bien la tâche **telle qu'elle est posée dans Spider**, sans sur-apprentissage visible. Le contraste avec l'évaluation ci-dessous (score en baisse sur AdventureWorks) montre que ce progrès ne se transfère pas à notre base.

### Évaluation sur le jeu multilingue (2026-12-19)

Même configuration que le modèle de base (agent v3, 3 essais, schéma enrichi, sélection du schéma k = 8), seul le modèle change (`--model ollama_chat/askdata-sql`) ; MLflow `6a8c4b8c2da94207a1a15085b34b4c3e`, résumé `eval/results/askdata_askdata-sql_agent_v3-a3-enr-sel8_fr-en_n150_20261219-102549.summary.json`, durée 51,7 min.

| Modèle | Langue | EX | Simples | Moyennes | Difficiles | SQL exécutable |
|---|---|---|---|---|---|---|
| qwen2.5-coder:7b (base) | fr | **70,7 %** | 87,2 % | 67,7 % | 55,3 % | 92,0 % |
| askdata-sql (affiné) | fr | 45,3 % | 63,8 % | 43,1 % | 26,3 % | 79,3 % |
| qwen2.5-coder:7b (base) | en | **70,0 %** | 97,9 % | 69,2 % | 36,8 % | 90,0 % |
| askdata-sql (affiné) | en | 47,3 % | 68,1 % | 43,1 % | 28,9 % | 76,7 % |

Comparaison question par question avec le modèle de base : français 9 gagnées / **47 perdues** (test du signe p ≈ 2,6 × 10⁻⁷) ; anglais 7 gagnées / **41 perdues** (p ≈ 6,2 × 10⁻⁷). La dégradation est donc certaine, pas due au hasard.

Analyse des 300 réponses du modèle affiné :

- **66 erreurs d'exécution** contre 27 pour le modèle de base, dont 32 « relation does not exist » : **29 requêtes sur 300 n'écrivent plus le schéma** devant la table (`FROM salesorderheader` au lieu de `FROM sales.salesorderheader`). Les bases Spider n'ont qu'un schéma : le modèle a appris à ne jamais en écrire.
- **Style Spider** : 124 requêtes sur 300 utilisent les alias `t1`, `t2` (présents dans 44 % des exemples d'entraînement) et des jointures plus simples, parfois sur la mauvaise table. Exemple réel : « Combien de commandes y a-t-il par territoire de vente ? » → jointure sur `sales.customer` au lieu de `sales.salesorderheader` (compte les clients, pas les commandes).
- **Fonctions d'autres dialectes** : `DATEPART(year, orderdate)` (SQL Server) au lieu de `EXTRACT(YEAR FROM orderdate)`, comparaison d'un type `Flag` avec un entier sans conversion.
- **Décalage de prompt** : l'entraînement utilise le prompt `agent_v2` et le schéma simple ; l'agent actuel utilise `agent_v3`, le schéma enrichi et la sélection du schéma.

**Conclusion** : un fine-tuning sur un jeu générique (Spider) **spécialise le modèle vers ce jeu** et lui fait perdre des comportements utiles sur la base cible (schémas multiples, fonctions PostgreSQL). Le modèle de base est conservé dans AskData. Le score sur BIRD n'a pas été mesuré (gel du code).

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| Noms de paramètres de TRL qui changent selon les versions (`max_seq_length` / `max_length`, `tokenizer` / `processing_class`) | Signalé en commentaire dans la cellule d'entraînement |
| Nom du fichier GGUF produit par l'export variable | Le notebook cherche le fichier Q4_K_M et le copie sous un nom fixe attendu par le `Modelfile` |
| Découvert le 11 décembre (partie 07) : un tiers des requêtes Spider (2 848) écrivent leurs chaînes entre guillemets doubles (`state = "AZ"`), que la conversion gardait telles quelles, ce qui en PostgreSQL désigne une colonne | Conversion corrigée dans `src/askdata/rag/spider.py` (partagée avec la banque d'exemples) ; `train.jsonl` et `val.jsonl` **regénérés le 11 décembre** (mêmes effectifs : 8 227 / 432). Utiliser uniquement ces fichiers sur Colab. |

## 10. Limites connues et prochaines étapes

- **Le modèle affiné n'est pas retenu** (46,3 % contre 70,3 % sur le jeu multilingue). Pour qu'un fine-tuning aide, il faudrait des exemples **proches de la base cible** : bases PostgreSQL à plusieurs schémas, noms qualifiés, mêmes prompt et format de schéma que l'agent (v3 enrichi, sélection), par exemple des questions générées sur AdventureWorks et vérifiées par exécution, ou BIRD train converti en PostgreSQL. Entraîner sur l'époque complète et comparer aussi sur BIRD.

- Les exemples d'entraînement sont en **anglais** : le fine-tuning n'apprend rien de spécifique au français ni à la darija. Une piste : ajouter des traductions françaises et darija d'une partie des questions Spider.
- Colab gratuit peut couper une session longue : l'adaptateur est sauvegardé sur Drive dès la fin de l'entraînement, et des points de contrôle sont écrits sur Drive tous les 50 pas, avec reprise automatique.
- Comparer aussi le modèle fine-tuné **sans** l'auto-correction, pour séparer les deux effets.

## 11. Lien avec le rapport

- **Ch5.5 Fine-tuning** : schéma 4, tableau 4.2 des réglages, choix de la section 6.
- **Ch6 Évaluation** : ligne « modèle fine-tuné » du tableau d'ablations, courbe de perte.

- **Rapport Ch5 (Fine-tuning et comparaison)** : tableau base / affiné, test du signe, analyse des erreurs (résultat négatif expliqué).

Captures d'écran à faire : `ch5_colab_entrainement.png` (cellule d'entraînement avec la perte), `ch5_colab_export.png` (fichier GGUF dans Drive), `ch6_bird_finetune.png`.
