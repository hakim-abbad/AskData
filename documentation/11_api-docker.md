# 11 — API FastAPI et Docker Compose de l'application

> Auteurs : Hakim Abbad El Andaloussi, Achraf El Khadrissi · Date : 2026-12-15 · Chapitres du rapport : Ch3, Ch4

---

## 1. Objectif de la partie

Jusqu'ici, AskData s'utilisait par l'interface Streamlit ou la ligne de commande. Une **API REST** permet à n'importe quelle autre application (un tableau de bord, un chatbot interne, un outil de l'entreprise) d'envoyer une question et de recevoir la réponse en JSON. Le **Docker Compose de l'application** permet de lancer l'API et l'interface avec une seule commande, à côté de la base.

Place dans le pipeline : c'est la couche de présentation « machine » ; elle appelle exactement le même agent que l'interface.

## 2. Ce qui a été réalisé

- `src/askdata/api/main.py` : application FastAPI avec deux routes, `GET /health` et `POST /ask`, documentation interactive automatique (`/docs`).
- Validation des entrées par Pydantic : question de 1 à 1 000 caractères, `max_rows` de 1 à 1 000.
- Conversion des valeurs PostgreSQL en JSON (Decimal → nombre, dates → texte ISO).
- Réponse complète (partie 10) : explication, graphique proposé et ses données.
- Accès concurrent protégé par un verrou (une connexion PostgreSQL ne se partage pas entre threads).
- Erreurs : 422 si l'entrée est invalide, 503 si l'agent ne peut pas démarrer (base arrêtée…) ; sinon 200 avec un `status` explicite (`ok`, `clarification`, `execution_error`…).
- `Dockerfile` (Python 3.11 + uv, dépendances figées par `uv.lock`) et `.dockerignore` (jamais `.env` ni les données dans l'image).
- `docker-compose.yml` : services `api` (port 8000) et `ui` (port 8502) dans un **profil** `app`, pour que `docker compose up -d` continue de ne lancer que PostgreSQL.
- 7 tests de l'API (99 au total).

## 3. Fichiers créés ou modifiés

```
src/askdata/api/main.py   (nouveau) application FastAPI (create_app, /health, /ask)
tests/test_api.py         (nouveau) 7 tests avec un agent factice
Dockerfile                (nouveau) image de l'application
.dockerignore             (nouveau) fichiers exclus de l'image (.env, data, résultats...)
docker-compose.yml        (modifié) services api et ui (profil app)
```

## 4. Explication détaillée du fonctionnement

```mermaid
sequenceDiagram
    participant C as Client (navigateur, script, autre appli)
    participant A as API FastAPI
    participant G as GraphAgent
    participant R as Réponse complète (partie 10)
    C->>A: POST /ask {"question": "..."}
    A->>A: validation Pydantic (422 si invalide)
    A->>G: run(question) sous verrou
    G-->>A: AgentResult (statut, SQL, lignes...)
    alt statut ok
        A->>R: build_answer(result)
        R-->>A: graphique + explication
    end
    A-->>C: JSON (status, sql, columns, rows, chart, explanation...)
```

Exemple de réponse réelle (obtenue avec un faux LLM qui renvoie une requête fixe, sur une copie d'AdventureWorks) :

```json
{"status": "ok", "language": "fr",
 "sql": "SELECT st.name, COUNT(*) AS nb FROM sales.salesorderheader AS h JOIN sales.salesterritory AS st ON st.territoryid = h.territoryid GROUP BY st.name ORDER BY nb DESC LIMIT 1000",
 "rows": [["Australia", 6843], ["Southwest", 6224], ["Northwest", 4594]],
 "row_count": 10, "rows_returned": 3, "truncated": true,
 "chart": {"kind": "bar", "x": "name", "y": "nb", "data": [{"x": "Australia", "y": 6843.0}, ...]},
 "explanation": "..."}
```

`create_app(agent_factory, answer_fn, llm_ping)` est une **fabrique** : en production elle crée le vrai agent au premier appel ; dans les tests on lui passe un agent factice, ce qui permet de tester l'API sans base ni LLM.

`GET /health` exécute `SELECT 1` sur la connexion de l'agent et interroge `/api/tags` d'Ollama (2 s maximum) : `status` vaut `ok` si les deux répondent, `degraded` sinon.

## 5. Concepts techniques expliqués

**API REST.** Un programme expose des adresses (routes) ; on lui envoie une requête HTTP (GET pour lire, POST pour envoyer des données) et il répond en JSON. Toute application, quel que soit son langage, peut ainsi utiliser AskData.

**FastAPI et Pydantic.** FastAPI décrit chaque route avec des types Python ; Pydantic vérifie automatiquement les données reçues (une question vide est refusée avec le code 422) et FastAPI génère la documentation `/docs`.

**Codes HTTP.** 200 = la requête a été traitée (même si la question n'a pas abouti : le détail est dans `status`) ; 422 = entrée invalide ; 503 = service indisponible.

**Image et conteneur Docker.** Une image contient le système, Python, les dépendances et le code ; un conteneur est une image en cours d'exécution. **Docker Compose** décrit plusieurs conteneurs et leurs liens dans un seul fichier. Un **profil** permet de ne démarrer certains services que sur demande.

## 6. Choix techniques et alternatives écartées

| Choix | Pourquoi | Alternative écartée |
|---|---|---|
| FastAPI | déjà dans la stack, validation et documentation automatiques | Flask : validation et documentation à écrire à la main |
| Statut métier dans un code 200 | une question vague ou une requête en échec n'est pas une panne du service | un code HTTP par cas : plus difficile à exploiter côté client |
| Verrou autour de l'agent | sûr avec une seule connexion ; suffisant pour une démonstration | pool de connexions et plusieurs agents : plus complexe, inutile ici |
| Ollama hors Docker | il utilise la carte graphique de la machine hôte | Ollama en conteneur : configuration GPU sous Windows plus délicate |
| Profil `app` | ne change pas la commande habituelle `docker compose up -d` | services toujours démarrés : construction d'une image lourde à chaque fois |

## 7. Comment lancer et tester

```bash
uv run pytest -q tests/test_api.py
uv run uvicorn askdata.api.main:app --port 8000
# autre terminal :
curl http://localhost:8000/health
curl -X POST http://localhost:8000/ask -H "Content-Type: application/json" \
     -d "{\"question\": \"Combien de commandes par territoire ?\"}"
# documentation interactive : http://localhost:8000/docs

# Tout en conteneurs (PostgreSQL + API + interface) :
docker compose --profile app up -d --build
```

Attention : l'image contient PyTorch (dépendance de sentence-transformers) et pèse plusieurs gigaoctets ; la première construction télécharge plus de 500 Mo. Si l'API en conteneur ne joint pas Ollama, démarrer Ollama avec `OLLAMA_HOST=0.0.0.0` ou définir `OLLAMA_BASE_URL_DOCKER` dans `.env`.

## 8. Résultats obtenus

- 7 tests de l'API réussis (99 au total, 4 ignorés), ruff OK.
- Essai d'intégration réel sur une copie d'AdventureWorks (vrai agent, vrai PostgreSQL, faux LLM) : `/health` → `{"status": "ok", "database": true, "llm": true, "tables": 68}` ; `/ask` → statut `ok`, 10 lignes dont 3 renvoyées (`max_rows=3`), graphique en barres, valeurs converties en JSON.
- Routes publiées dans la documentation OpenAPI : `/ask`, `/health`.

Construction de l'image sur le PC du projet (2026-12-19, `docker compose --profile app build`) : **réussie**. L'étape `uv sync` télécharge 189 paquets en 27 min 35 s (dont PyTorch et ses bibliothèques NVIDIA, tirés par `sentence-transformers`), pour environ 30 min au total la première fois ; une reconstruction après une modification du code ne refait que la dernière couche.

Démarrage du profil `app` (`docker compose --profile app up -d --build`, 2026-12-19) : services `postgres`, `api` et `ui` démarrés ; Ollama (sur la machine hôte) est joignable depuis les conteneurs par `host.docker.internal` sans réglage supplémentaire. Réponse réelle de `GET /health` :

```json
{"status":"ok","database":true,"llm":true,"model":"ollama_chat/qwen2.5-coder:7b","tables":68}
```

Le premier appel a pris plusieurs dizaines de secondes : l'API construit l'agent à la demande, et le conteneur télécharge alors le modèle d'embeddings `multilingual-e5-small` depuis Hugging Face (message « unauthenticated requests to the HF Hub » dans les journaux). Correction : un volume `askdata_hfcache` monté sur `/root/.cache/huggingface` pour `api` et `ui`, afin que le modèle ne soit téléchargé qu'une fois.

**RESULTATS_A_COMPLETER** : latence de `POST /ask` depuis le conteneur.

## 9. Problèmes rencontrés et solutions

| Problème | Solution |
|---|---|
| `Decimal` et dates non sérialisables en JSON | Conversion explicite `_json_value` |
| Une connexion psycopg ne doit pas être utilisée par deux threads à la fois | Verrou `threading.Lock` autour de l'agent |
| Le service `ui` n'a pas d'image à télécharger | `build: .` sur les deux services, même nom d'image |

## 10. Limites connues et prochaines étapes

- Pas d'authentification : l'API n'écoute que sur `127.0.0.1` ; une clé d'API serait nécessaire avant toute exposition sur un réseau.
- Une question à la fois (verrou).
- Prochaine étape : tests de sécurité de bout en bout (partie 12).

## 11. Lien avec le rapport

- **Ch3 Conception** : composant « API FastAPI » du diagramme de composants, diagramme de déploiement.
- **Ch4 Réalisation** : section « Composants de la version finale ».

Captures d'écran à faire : `ch4_api_docs.png` (page `/docs`), `ch4_api_reponse.png` (réponse JSON de `/ask`).
