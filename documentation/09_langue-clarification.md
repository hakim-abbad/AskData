# 09 — Détection de langue, clarification et traduction pivot

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-15 (traduction pivot : statut mis à jour le 2026-12-18) · Chapitres du rapport : Ch3, Ch5.2, Ch6

---

## 1. Objectif de la partie

Le cahier des charges commence le pipeline par « détection de langue + clarification ». Deux besoins :

1. **Savoir dans quelle langue l'utilisateur écrit** (français, anglais, darija en alphabet arabe ou en lettres latines), pour lui répondre dans sa langue (explication du résultat, partie 10) et pour le rapport (scores par langue).
2. **Ne pas deviner quand la question est trop vague.** « Donne-moi les chiffres » n'a pas de réponse unique : l'agent doit demander une précision au lieu d'écrire une requête au hasard.
3. **Mieux comprendre la darija.** La partie 04 montre que l'agent répond à une autre question en darija (19,3 % en alphabet arabe, 6,7 % en lettres latines) alors que le SQL reste exécutable. Une piste : traduire d'abord la question en anglais (« langue pivot ») avant le reste du pipeline.

## 2. Ce qui a été réalisé

- `detect_language()` (`src/askdata/i18n/__init__.py`) : règles déterministes, sans modèle ni réseau.
- Prompt **agent_v5** = v4 + règle 11 (« si la question est trop vague, réponds par une ligne `CLARIFY:` suivie d'une question courte, dans la langue de l'utilisateur ») + ligne `User language: ...`.
- Agent : option `clarify` ; nouveau statut `clarification` ; `AgentResult.language` et `AgentResult.clarification`. Une demande de précision arrête le graphe tout de suite (pas de correction).
- La clarification est **désactivée en évaluation** (une question de benchmark a toujours une réponse) et **activée dans l'interface**, qui affiche la langue détectée et la question posée à l'utilisateur.
- `eval/eval_clarification.py` : 14 questions vagues + 24 questions claires.
- 10 tests (83 au total).
- **Traduction pivot** (`src/askdata/i18n/translate.py`, prompt `translate_v1`) : option `translate` de l'agent et `--translate` de `eval/run_askdata.py`. Une question détectée en darija est d'abord traduite en anglais par le même modèle, puis l'agent habituel (sélection du schéma, génération, validation, exécution) travaille sur la traduction. Le français et l'anglais ne sont jamais traduits. 4 tests.
- **Statut de la traduction pivot (2026-12-18)** : implémentée et testée avec un faux LLM, mais **non évaluée** sur le jeu multilingue (décision de ne pas lancer la mesure avant le gel du code du 19 décembre) ; **désactivée par défaut** (ni l'interface ni l'API ne l'activent).

## 3. Fichiers créés ou modifiés

```
src/askdata/i18n/__init__.py          (rempli) detect_language, LANG_NAMES
src/askdata/agent/prompts/agent_v5.md (nouveau) v4 + règle de clarification + langue
src/askdata/agent/graph.py            (modifié) clarify, statut clarification, langue détectée
src/askdata/agent/models.py           (modifié) statut clarification, champs language et clarification
src/askdata/ui/app.py                 (modifié) prompt v5, langue affichée, précision demandée
eval/eval_clarification.py            (nouveau) mesure sur 14 vagues + 24 claires
tests/test_i18n_clarification.py      (nouveau) 10 tests
src/askdata/i18n/translate.py         (nouveau) translate_to_pivot : darija → anglais
src/askdata/agent/prompts/translate_v1.md (nouveau) consignes + lexique de darija courante
src/askdata/agent/graph.py            (modifié) option translate, traduction avant la sélection du schéma
src/askdata/agent/models.py           (modifié) champ translated_question
eval/run_askdata.py                   (modifié) option --translate (suffixe -tr dans les noms de runs)
tests/test_translate.py               (nouveau) 4 tests
```

## 4. Explication détaillée du fonctionnement

### 4.1 Détection de langue

```mermaid
flowchart TD
    Q[question] --> A{≥ 30 % de lettres arabes ?}
    A -->|oui| DA[darija_ar]
    A -->|non| B{arabizi : chiffre dans un mot<br/>ch7al, 3la, l9adim<br/>+ mots darija : dyal, chno, bzzaf}
    B -->|oui| DL[darija_latn]
    B -->|non| C{mots-outils<br/>français contre anglais}
    C -->|plus de français| FR[fr]
    C -->|plus d'anglais| EN[en]
    C -->|égalité| LD[langdetect départage]
```

- **Arabizi** : en lettres latines, la darija utilise des chiffres pour les sons arabes (3 = ع, 7 = ح, 9 = ق, 2 = ء, 5 = خ). Un mot qui mélange lettres et chiffres (« ch7al ») est un signal très fort.
- **Mots-outils** : « le, des, combien, chaque » contre « the, of, how, each ».
- Ordre des règles : de la plus sûre à la moins sûre. `langdetect` (déjà dans les dépendances) ne sert qu'en cas d'égalité, avec une graine fixe pour rester reproductible.

### 4.2 Clarification

La demande de précision ne coûte **aucun appel supplémentaire** : c'est le même appel que la génération SQL. Le prompt v5 autorise le modèle à répondre `CLARIFY: <question>` au lieu d'une requête.

```python
if self.clarify and resp.text.strip().upper().startswith("CLARIFY:"):
    return {"status": "clarification", "clarification": <la question>, ...}   # fin du graphe
```

Dans l'interface, la question posée s'affiche (« Précision demandée : quels chiffres voulez-vous : ventes, clients ou produits ? ») et l'utilisateur reformule.

### 4.3 Traduction pivot (darija → anglais)

```mermaid
flowchart LR
    Q[Question] --> D{Langue détectée}
    D -- fr / en --> S[Sélection du schéma]
    D -- darija --> T[LLM : traduction anglaise<br/>prompt translate_v1]
    T -- traduction valide --> S
    T -- échec --> S
    S --> G[Génération SQL, validation, exécution]
```

`translate_to_pivot(question, language, settings, model, llm_fn)` :

- **entrées** : la question, la langue détectée, la configuration, le modèle, une fonction d'appel au LLM (injectable pour les tests) ;
- **sortie** : `(traduction, latence)`, ou `(None, latence)` si la langue n'est pas la darija ou si la traduction échoue.

```python
if language not in DARIJA:              # fr / en : jamais traduits
    return None, 0.0
msgs = load_prompt("translate_v1").messages(question=question.strip())
resp = llm.complete(msgs, settings, model)          # même modèle que la génération SQL
text = première ligne non vide de resp.text
if not text or "```" in resp.text or len(text) > 4 * len(question) + 50:
    return None, resp.latency_s         # réponse suspecte : on garde la question d'origine
return text, resp.latency_s
```

Dans `GraphAgent`, la traduction remplace la question **avant** la sélection du schéma (l'encodeur comprend mieux l'anglais que la darija) ; la latence de traduction est ajoutée à `llm_latency_s` et la traduction est conservée dans `AgentResult.translated_question` (enregistrée dans les fichiers JSONL d'évaluation).

Le prompt `translate_v1` rappelle la correspondance des chiffres de l'arabizi (3 = ع, 7 = ح, 9 = ق…), donne un lexique d'environ 40 mots courants (ch7al = how many, dyal = of, lmajmou3 = the total…) et impose une seule ligne en sortie, sans répondre à la question.

## 5. Concepts techniques expliqués

**Arabizi.** Écriture de l'arabe (ici la darija) en lettres latines, avec des chiffres pour les sons qui n'existent pas en français. Courante dans les messages au Maroc.

**Clarification.** Plutôt que de répondre à une question ambiguë par une requête au hasard (réponse fausse mais présentée comme juste), l'agent pose une question. C'est une exigence de fiabilité : mieux vaut une question qu'une réponse fausse.

**Langue pivot.** Langue intermédiaire vers laquelle on traduit avant de traiter. Ici l'anglais, parce que le modèle de génération et l'encodeur de phrases ont surtout été entraînés en anglais, et que les noms de tables et de colonnes d'AdventureWorks sont en anglais.

**Faux positif de clarification.** L'agent demande une précision alors que la question était claire : c'est gênant pour l'utilisateur. On mesure donc les deux taux : précision demandée sur les questions vagues (à maximiser) et sur les questions claires (à minimiser).

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternatives écartées |
|---|---|---|
| Règles déterministes pour la langue | aucune bibliothèque ne reconnaît la darija (surtout en lettres latines) ; reproductible ; instantané | langdetect seul : classe la darija latine en français, indonésien, etc. ; demander au LLM : un appel de plus |
| Clarification dans le même appel que le SQL | pas de temps en plus | un appel LLM séparé « la question est-elle claire ? » : +9 s par question |
| Désactivée en évaluation | une question de benchmark a toujours une réponse ; les scores restent comparables | l'activer partout : des questions BIRD auraient pu être « clarifiées » au lieu d'être répondues |
| Traduction pivot par le même modèle local | aucun service externe, rien à payer, même confidentialité | une API de traduction en ligne (payante ou limitée, données envoyées à l'extérieur) ; un modèle de traduction dédié (pas de modèle darija léger disponible) |
| Traduction avant la sélection du schéma | l'encodeur e5 comprend mal la darija (rappel 52 à 71 %, partie 08) | traduire seulement pour la génération |
| Nouveau prompt v5 (v4 inchangé) | les scores mesurés avec v3 / v4 restent reproductibles | modifier v4 |

## 7. Comment lancer et tester

```bash
uv run pytest -q tests/test_i18n_clarification.py
uv run python eval/eval_clarification.py          # 38 questions, ≈ 6 minutes avec Ollama
uv run streamlit run src/askdata/ui/app.py --server.port 8502   # essayer « Donne-moi les chiffres »
uv run pytest -q tests/test_translate.py           # traduction pivot (faux LLM, sans Ollama)
# Mesure non lancée (décision du 2026-12-18), commande prévue :
uv run python eval/run_askdata.py --agent graph --enrich --translate --langs darija_ar darija_latn --limit 50
```

## 8. Résultats obtenus

Mesuré le 2026-12-15, sur les 600 formulations du jeu multilingue (150 questions × 4 langues) :

| Langue | Bien détectées |
|---|---|
| français | 150 / 150 |
| anglais | 150 / 150 |
| darija (alphabet arabe) | 150 / 150 |
| darija (lettres latines) | 149 / 150 |
| **total** | **599 / 600 (99,8 %)** |

La seule erreur : « imta tdart awwel commande? » (« quand a été passée la première commande ? »), classée en français, car elle ne contient qu'un mot de la liste et aucun chiffre. Ce score est **optimiste** : la liste de mots darija a été écrite en connaissant ce jeu. Sur 10 phrases nouvelles, absentes du jeu, les 10 sont bien classées.

Tests : 83 réussis, 4 ignorés, ruff OK.

### Demande de précision mesurée (2026-12-15)

`eval/eval_clarification.py` sur le PC du projet (prompt `agent_v5`, qwen2.5-coder:7b) — résumé `eval/results/clarification_20261215-192326.summary.json` :

| Mesure | Résultat |
|---|---|
| Questions vagues pour lesquelles une précision est demandée | **7 / 14 (50 %)** |
| Questions claires pour lesquelles une précision est demandée **à tort** | **0 / 24 (0 %)** |
| Questions claires justes (fr 6/6, en 4/6, darija arabe 1/6, darija latine 0/6) | 11 / 24 (46 %) |
| Langue bien détectée (38 questions) | 37 / 38 (97 %) |

Lecture :

- **Aucune fausse alerte** : l'agent ne gêne jamais l'utilisateur sur une question claire. C'est le point le plus important pour l'usage.
- Il demande une précision pour les questions **très courtes** (« Combien ? », « How many? », « ch7al? », « شحال؟ », « Montre-moi les meilleurs », « C'est quoi le total ? », « Which ones are the best? »), mais pas pour des formulations vagues qui ressemblent à une demande précise : « Donne-moi les chiffres » produit une requête qui compte les lignes de 51 tables, « Les résultats de l'année dernière » une requête sur `saleslastyear`. Le modèle préfère répondre que demander : c'est un comportement prudent pour les fausses alertes, mais il laisse passer la moitié des questions vagues.
- Les questions de précision sont dans la langue de l'utilisateur en français et en anglais ; « ch7al? » a reçu une précision **en anglais** car la langue a été mal détectée (seule erreur de détection : un mot unique en arabizi, sans autre indice), et « شحال؟ » une précision en arabe standard plutôt qu'en darija.
- **Correction faite** après cette mesure : un mot en arabizi sans aucun mot-outil français ou anglais est désormais classé darija latine (« ch7al? » → `darija_latn`) ; le jeu multilingue reste à 599 / 600.
- Les 11 réponses justes sur 24 confirment la partie 04 : 100 % en français sur cet échantillon, mais 1 / 6 en darija arabe et 0 / 6 en darija latine.

### Traduction pivot

Non mesurée. Le 2026-12-18, il a été décidé de ne pas lancer cette évaluation avant le gel du code (19 décembre) et de donner la priorité au rapport et à la démonstration. Seuls les 4 tests unitaires ont été exécutés (traduction utilisée pour la génération, français jamais traduit, option désactivée, échec de traduction → question d'origine conservée). Points de comparaison si la mesure est faite plus tard : sans traduction, 10 / 50 en darija arabe et 4 / 50 en darija latine sur les 50 premières questions (39 / 50 en français et en anglais).

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| Une question darija avec seulement 2 mots typiques et aucun chiffre n'était pas reconnue | Seuil de 2 mots darija (au lieu de 3) quand ils sont plus nombreux que les mots-outils français et anglais |
| Le format `{language}` n'existe que dans le prompt v5 | Les autres prompts ignorent la valeur (aucun impact sur les évaluations précédentes) |

## 10. Limites connues et prochaines étapes

- La détection repose sur une liste de mots : une phrase darija sans chiffre ni mot de la liste peut être classée en français.
- L'arabe standard est classé `darija_ar` (même alphabet).
- La clarification dépend du jugement du modèle 7B : à mesurer sur les deux séries.
- Prochaine étape : la réponse complète (explication dans la langue détectée + graphique).
- **Traduction pivot non évaluée** : on ne sait pas si elle améliore le score en darija ; elle ajoute un appel au LLM par question en darija (latence supplémentaire non mesurée). Elle reste désactivée par défaut ; la mesurer est une perspective du projet (rapport, Ch5 et conclusion générale).

## 11. Lien avec le rapport

- **Ch3 Conception** : premier bloc du pipeline (langue + clarification), diagramme 4.1.
- **Ch5.2 Implémentation** : règles de détection, statut `clarification`.
- **Ch6 Évaluation** : tableau de détection par langue ; taux de clarification.
- **Rapport (Ch5, section Darija ; Limites ; Conclusion générale)** : la traduction pivot est présentée comme implémentée mais non évaluée, et sa mesure comme une perspective.

Captures d'écran à faire : `ch5_clarification_streamlit.png` (question vague → précision demandée), `ch5_langue_detectee.png`.
