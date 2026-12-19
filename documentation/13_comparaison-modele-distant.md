# 13 — Comparaison avec un modèle distant (Gemini)

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-19 · Chapitres du rapport : Ch5 (Fine-tuning et comparaison avec un modèle distant), Conclusion générale

---

## 1. Objectif de la partie

Le cahier des charges prévoit un « LLM local via Ollama, LLM par API pour comparaison ». Tous les scores précédents viennent du modèle local `qwen2.5-coder:7b` (7 milliards de paramètres, carte graphique de 4 Go). Cette partie répond à la question : **combien perd-on en restant en local ?** On pose les mêmes 300 questions (150 en français, 150 en anglais) à un grand modèle distant, avec exactement le même agent, et on compare question par question.

Place dans le pipeline : seule l'étape « génération SQL » change de modèle (`--model gemini/gemini-3.5-flash-lite`) ; sélection du schéma, validation, exécution en lecture seule et auto-correction restent identiques.

## 2. Ce qui a été réalisé

- Choix d'un modèle **gratuit** (offre sans frais de Google AI Studio, sans carte bancaire) : **Gemini 3.5 Flash-Lite**, le seul modèle récent de l'offre gratuite avec un quota suffisant (15 requêtes par minute, 500 par jour ; les autres modèles Flash sont limités à 20 requêtes par jour).
- `src/askdata/agent/llm.py` : **nouvel essai automatique** quand l'API répond « trop de requêtes » (attentes de 10, 20, 40 puis 60 s), sans compter ces attentes dans la latence ; envoi forcé de `temperature` (litellm ne connaît pas encore ce modèle et refusait ce paramètre), pour garder la température 0.
- `eval/compare_runs.py` (nouveau) : comparaison de deux runs question par question (scores, gagnées / perdues, test du signe, difficulté, latence, exemples).
- Run complet sur le jeu multilingue français + anglais (150 × 2) et comparaison avec le run du modèle local dans la même configuration.
- 4 tests (`tests/test_llm_rate_limit.py`).

## 3. Fichiers créés ou modifiés

```
src/askdata/agent/llm.py          (modifié) nouvel essai sur limite de requêtes, temperature envoyée aux API
tests/test_llm_rate_limit.py      (nouveau) 4 tests (nouvel essai, abandon, autre erreur, temperature)
eval/compare_runs.py              (nouveau) comparaison question par question de deux runs
eval/results/askdata_gemini-3.5-flash-lite_agent_v3-a3-enr-sel8_fr-en_n50_20261219-175059.summary.json
                                  (nouveau) résumé du run Gemini (300 évaluations malgré « n50 » dans le nom)
.env                              (local, non versionné) LLM_API_KEY = clé Gemini
```

## 4. Explication détaillée du fonctionnement

```mermaid
flowchart LR
    Q[Question] --> S[Sélection du schéma k = 8]
    S --> P[Prompt agent v3 + schéma enrichi]
    P --> M{Modèle}
    M -- local --> O[Ollama : qwen2.5-coder 7B]
    M -- API --> G[Google : gemini-3.5-flash-lite]
    O --> V[Validation sqlglot, exécution lecture seule, auto-correction]
    G --> V
```

`llm.complete()` passe par litellm, qui offre la même interface pour Ollama et pour les API : changer de modèle ne demande que l'option `--model`. Le nouvel essai sur limite de requêtes :

```python
waits = list(RATE_LIMIT_WAITS_S)          # (10, 20, 40, 60, 60, 60) secondes
while True:
    t0 = time.perf_counter()              # latence de l'essai qui aboutit, sans les attentes
    try:
        resp = litellm.completion(model=model, messages=messages, **kwargs)
        break
    except litellm.RateLimitError as exc: # HTTP 429 : quota par minute dépassé
        if not waits:
            raise LLMError(...) from exc  # quota du jour épuisé : on abandonne
        _sleep(waits.pop(0))
```

Pour les modèles API, `kwargs["allowed_openai_params"] = ["temperature"]` force l'envoi de la température 0 : sans cela, litellm refusait l'appel (« gemini does not support parameters: ['temperature'] »), avant même d'interroger Google.

`eval/compare_runs.py A.jsonl B.jsonl` : ne garde que les évaluations présentes dans les deux fichiers (clé = identifiant de question + langue), compte par langue les questions justes de A et de B, celles que B gagne et perd, calcule la valeur p du test du signe (formule 3.9 du rapport) et affiche des exemples.

## 5. Concepts techniques expliqués

**Modèle local / modèle distant.** Un modèle local tourne sur notre machine (gratuit, données privées, mais limité par la carte graphique). Un modèle distant tourne chez un fournisseur ; on lui envoie la question et le schéma par Internet (plus puissant, mais les données sortent de l'entreprise).

**Limite de requêtes (rate limit).** Les offres gratuites limitent le nombre de requêtes par minute (RPM) et par jour (RPD). Au-delà, l'API répond par une erreur HTTP 429 ; il faut attendre avant de réessayer.

**Test du signe.** Voir la partie 08 et la formule (3.9) du rapport : on ne compte que les questions dont le verdict change entre les deux modèles.

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternatives écartées |
|---|---|---|
| Gemini, offre gratuite | aucun coût, pas de carte bancaire (contrainte du projet) | OpenAI, Anthropic : payants |
| Gemini 3.5 Flash-Lite | 500 requêtes par jour en gratuit, assez pour 300 questions | Gemini 3.8 / 3.6 / 3 Flash : 20 requêtes par jour ; Gemma 4 31B : 16 000 tokens par minute, soit environ 6 questions par minute |
| Même agent, même configuration (k = 8, schéma enrichi, 3 essais) | seule la variable « modèle » change | comparer avec la configuration la plus favorable à chaque modèle |
| Température 0 forcée | reproductibilité, comparaison équitable avec Qwen | laisser la valeur par défaut de Google |
| Jeu multilingue fr + en (pas la darija, pas BIRD) | le jeu métier est la cible du projet ; quota et temps limités avant le gel du code | BIRD (500 questions : quota insuffisant en un jour) |

## 7. Comment lancer et tester

```bash
uv run pytest -q tests/test_llm_rate_limit.py
# clé gratuite sur aistudio.google.com, à mettre dans .env : LLM_API_KEY=...
uv run python eval/run_askdata.py --agent graph --enrich --select-tables 8 --model gemini/gemini-3.5-flash-lite --langs fr en --limit 2 --no-mlflow   # test
uv run python eval/run_askdata.py --agent graph --enrich --select-tables 8 --model gemini/gemini-3.5-flash-lite --langs fr en                       # run complet
uv run python eval/compare_runs.py eval/results/<run_qwen>.jsonl eval/results/<run_gemini>.jsonl
```

## 8. Résultats obtenus

Run du 2026-12-19 (50 premières questions par langue, puis complété avec `--resume`) : 300 évaluations en 13,5 min, MLflow `75ca0dab0dc94f5db188f117cf5b2a9b` (run partiel des 50 premières : `82eb621313bc446985c61c5205741aed`). Modèle local de référence : run du 2026-12-15, même configuration.

| Modèle | Langue | EX | Simples | Moyennes | Difficiles | SQL exécuté sans erreur | Latence médiane |
|---|---|---|---|---|---|---|---|
| qwen2.5-coder 7B (local) | fr | 70,7 % | 87,2 % | 67,7 % | 55,3 % | 138 / 150 | 8,3 s |
| gemini-3.5-flash-lite (API) | fr | **88,0 %** | 95,7 % | 87,7 % | 78,9 % | 150 / 150 | 0,7 s |
| qwen2.5-coder 7B (local) | en | 70,0 % | 97,9 % | 69,2 % | 36,8 % | 135 / 150 | 8,2 s |
| gemini-3.5-flash-lite (API) | en | **90,0 %** | 93,6 % | 92,3 % | 81,6 % | 150 / 150 | 0,7 s |

Comparaison question par question (`eval/compare_runs.py`) :

- français : Gemini gagne 29 questions et en perd 3 (test du signe p ≈ 2,6 × 10⁻⁶) ;
- anglais : Gemini gagne 35 questions et en perd 5 (p ≈ 1,4 × 10⁻⁶) ;
- au total : 64 gagnées, 8 perdues sur 300 évaluations (p ≈ 5,8 × 10⁻¹²).

Lecture :

- L'écart vient surtout des questions **moyennes et difficiles** (difficiles : 55,3 → 78,9 % en français, 36,8 → 81,6 % en anglais) ; sur les questions simples, les deux modèles sont proches (Qwen fait même mieux en anglais : 46 contre 44).
- Gemini n'a **aucune erreur d'exécution** (300 / 300) et n'a eu besoin d'un deuxième essai que 27 fois (jamais d'un troisième).
- Exemple de question gagnée : « Which month of 2024 has the highest total amount due? » — Qwen extrait le mois d'un **montant** (`EXTRACT(MONTH FROM totaldue)`), Gemini de la date de commande.
- Erreur typique de Gemini : **11 de ses 33 erreurs** ajoutent les commandes d'achat aux fournisseurs (`purchasing.purchaseorderheader`) alors que la question porte sur les ventes (« How many orders were placed in 2024? » → 15 567 au lieu de 14 244). La sélection du schéma lui envoie les deux tables de commandes et il les combine.
- Le modèle distant est donc nettement meilleur (environ +18 points), et environ dix fois plus rapide par question. En contrepartie, la question et le schéma de la base partent chez Google, et l'offre gratuite autorise Google à utiliser ces données pour améliorer ses produits : acceptable ici (AdventureWorks est une base d'exemple publique), pas pour des données réelles d'entreprise.

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| litellm refuse `temperature` pour `gemini-3.5-flash-lite` (modèle absent de sa table locale) : 4 / 4 `llm_error` au premier test | `allowed_openai_params=["temperature"]` pour les modèles API ; Google accepte la température 0 |
| Quota gratuit limité (15 requêtes par minute) | nouvel essai automatique avec attentes croissantes ; latence mesurée sans les attentes |
| Script bloqué sans rien afficher sous Windows au deuxième essai | cause côté console Windows (mode sélection ou processus resté ouvert) ; relancé dans un nouveau terminal, sans changement du code |
| Le run a d'abord porté sur 50 questions par langue | complété avec `--resume` sur le même fichier (le nom garde « n50 » mais contient les 300 évaluations) |

## 10. Limites connues et prochaines étapes

- Comparaison sur le jeu multilingue français + anglais seulement : ni la darija ni BIRD (quota et gel du code). La darija serait le test le plus intéressant (19,3 % / 6,7 % avec Qwen).
- Un seul modèle distant ; Gemini Flash-Lite est le plus petit de sa gamme : les modèles plus grands (payants ou très limités en gratuit) feraient probablement mieux.
- Les questions ont été posées une seule fois (température 0) ; la variabilité n'est pas mesurée.
- Prochaines étapes : évaluer la darija avec Gemini ; proposer dans l'interface un choix « local (confidentiel) / distant (plus précis) ».

## 11. Lien avec le rapport

- **Ch5, section « Fine-tuning et comparaison avec un modèle distant »** : tableau local / distant, test du signe, erreurs typiques.
- **Conclusion générale** : arbitrage précision / confidentialité / coût.

Captures d'écran à faire : `ch5_gemini_rate_limit.png` (page des limites d'AI Studio), `ch5_mlflow_qwen_gemini.png` (comparaison des runs dans MLflow), `ch5_compare_runs.png` (sortie de `eval/compare_runs.py`).
