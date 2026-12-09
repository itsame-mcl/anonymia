# Anonymia

[![CI/CD](https://github.com/itsame-mcl/anonymia/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/itsame-mcl/anonymia/actions/workflows/ci-cd.yml)

API REST de caviardage automatique de documents administratifs en français.

Anonymia détecte les données personnelles (PII) dans un texte soumis et renvoie une version anonymisée. La détection combine des expressions régulières (NIR, IBAN, téléphone…) et un LLM servi par un fournisseur OpenAI-compatible, distant ou local (noms, adresses, organisations).

---

## Démarrage rapide

### Prérequis

- Docker et Docker Compose

### Lancement

```bash
# Copier le fichier de configuration
cp .env.example .env

# Éditer .env : définir SECRET_KEY, BOOTSTRAP_ADMIN_PASSWORD, et optionnellement LLM_ENABLED
# (voir section Configuration ci-dessous)

# Lancer les trois services (API + BDD + Dashboard)
docker compose up --build
```

- API : http://localhost:8000
- Dashboard Streamlit : http://localhost:8501
- Documentation interactive (Swagger) : http://localhost:8000/docs — uniquement si `EXPOSE_API_DOCS=true`

---

## Configuration

Copier `.env.example` en `.env` et adapter les variables :

| Variable | Valeur par défaut | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql://anonymia:anonymia@localhost:5432/anonymia` | Connexion PostgreSQL |
| `BOOTSTRAP_DB` | `false` | `true` = crée le schéma et le compte admin au démarrage |
| `BOOTSTRAP_ADMIN_USERNAME` | *(vide)* | Nom du compte admin créé automatiquement |
| `BOOTSTRAP_ADMIN_PASSWORD` | *(vide)* | Mot de passe du compte admin |
| `SECRET_KEY` | *(valeur par défaut non sécurisée)* | Clé de signature JWT, ≥ 32 octets (refus de démarrage sinon) — **à changer en production**, un avertissement est journalisé tant que la valeur par défaut est utilisée |
| `JWT_ALGORITHM` | `HS256` | `HS256`, `HS384` ou `HS512` (symétriques uniquement) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `15` | Durée de vie des tokens |
| `REGISTRATION_OPEN` | `false` | Politique d'inscription **par défaut** : `true` = inscription publique sur `/auth/register`. Un administrateur peut l'ouvrir ou la fermer à chaud (page Administration ou `PUT /admin/settings`), la surcharge est persistée en base |
| `EXPOSE_API_DOCS` | `false` | `true` = expose `/docs`, `/redoc`, `/openapi.json` (développement) |
| `LOG_LEVEL` | `INFO` | Niveau des logs (format JSON) |
| `RATE_LIMIT_ENABLED` | `true` | Limitation de débit en mémoire (par processus) |
| `RATE_LIMIT_AUTH_PER_MINUTE` | `10` | Requêtes d'authentification par minute et par IP |
| `RATE_LIMIT_PROCESSING_PER_MINUTE` | `30` | Requêtes de traitement (`/detect`, `/anonymize`, `/detect/trace`) par minute et par utilisateur |
| `RATE_LIMIT_INJECTION_PENALTY` | `5` | Places supplémentaires consommées quand une injection de prompt est détectée |
| `LLM_ENABLED` | `false` | `true` = active le détecteur LLM |
| `LLM_BASE_URL` | `http://localhost:11434/v1` | URL de l'API LLM (OpenAI-compatible) |
| `LLM_API_KEY` | *(vide)* | Clé API du fournisseur LLM (ou `ollama` pour Ollama local) |
| `LLM_MODEL` | *(vide)* | Nom du modèle à utiliser |
| `LLM_TIMEOUT_SECONDS` | `30` | Délai maximal d'un appel LLM |
| `LLM_MAX_RETRIES` | `1` | Nouvelles tentatives du SDK en cas d'erreur réseau |
| `LLM_MAX_OUTPUT_TOKENS` | `4096` | Plafond de génération par appel (coût) |
| `INJECTION_JUDGE_THRESHOLD` | `0.5` | Confiance minimale du juge FO3 pour retenir un verdict adversarial |
| `SPACY_ENABLED` | `false` | `true` = active le détecteur NER spaCy (fr_core_news_lg) |

### Ollama en local

```bash
LLM_ENABLED=true
LLM_BASE_URL=http://localhost:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=gemma3:4b   # ou tout modèle compatible JSON mode
```

---

## Développement sans Docker

### Dépendances

```bash
# Dépendances de base
uv sync

# Avec le dashboard Streamlit
uv sync --extra dashboard

# Avec spaCy NER (FO1, ~550 Mo)
uv sync --extra nlp && uv run python -m spacy download fr_core_news_lg
```

### PostgreSQL local

```bash
docker compose up db -d
```

### Lancer l'API

```bash
cp .env.example .env  # puis éditer

# Linux / macOS
uv run uvicorn anonymia.presentation.main:app --reload

# Windows : passer par run_dev.py (psycopg async requiert SelectorEventLoop,
# uvicorn utilise ProactorEventLoop par défaut sur Windows)
uv run python run_dev.py --reload
```

### Lancer le dashboard

```bash
uv run streamlit run dashboard/Accueil.py
```

### Qualité et tests

```bash
# Lint et format (vérifiés en CI)
uv run ruff check .
uv run ruff format --check .

# Tests unitaires (rapides, sans BDD ni LLM) — c'est le défaut de `pytest`
uv run pytest

# Tests d'intégration des DAO (nécessite une BDD PostgreSQL active et migrée)
uv run python -m anonymia.persistence.database   # applique les migrations
uv run pytest -m integration tests/persistence

# Tous les tests d'intégration, LLM compris (DAO + détecteur, juge, catalogue adversarial)
uv run pytest -m integration
```

Les tests d'intégration LLM appellent le fournisseur configuré (`LLM_BASE_URL`,
`LLM_API_KEY`, `LLM_MODEL`) et consomment du quota : une centaine d'appels par
passage. Ils sont ignorés (`skipped`) tant que `LLM_ENABLED=true` n'est pas
posé explicitement. La plupart sont marqués `xfail(strict=False)` : leur
résultat dépend du modèle, il est informatif (`xpassed` = le modèle a résisté)
et ne fait jamais échouer la suite. Dernière validation : `gemma4-26b-moe` sur
SSPCloud, 49 `xpassed` sur 50.

### Benchmark sur le corpus de référence

[`corpus/`](corpus/README.md) contient 68 documents administratifs fictifs
(dont 13 sans PII et 17 adversariaux) et leur grille de vérité : 292 PII
typées et positionnées. Le module `benchmark` y fait tourner les détecteurs,
sans BDD ni authentification, et compare leurs spans à la grille.

```bash
uv run python -m benchmark                          # détecteurs activés par .env
uv run python -m benchmark --detecteurs regex       # sans réseau, instantané
uv run python -m benchmark --sortie rapport.md --json detail.json
uv run python -m benchmark --cercles 1,2,3 --documents doc_005.txt,doc_064.md
```

Le rapport note chaque détecteur isolément et leur fusion (ce que l'API
renvoie), selon deux critères côte à côte : IoU ≥ 0,75 (comme le Playground)
et simple recouvrement. Il ventile les résultats par type de PII, longueur et
nature de document, liste les détections sur les documents sans PII et vérifie
l'invariant des documents adversariaux. Par défaut, seuls les cercles 1 et 2 de
la typologie sont évalués : le cercle 3 n'est pas implémenté.

Avec le LLM activé, un passage complet coûte environ deux appels par document
(détection et juge), soit ~140 appels. `--concurrence` (4 par défaut) borne les
documents traités en parallèle.

Le corpus est rédigé à la main dans `corpus/generation/sources/` puis compilé
(`python corpus/generation/compile_corpus.py <sortie>`) ; un test unitaire
vérifie que documents et grille versionnés correspondent aux sources.

### Intégration et déploiement continus

Le workflow GitHub Actions [`.github/workflows/ci-cd.yml`](.github/workflows/ci-cd.yml)
tourne à chaque push et pull request :

| Job | Contenu |
|---|---|
| Lint | `ruff check`, `ruff format --check` |
| Tests unitaires | `pytest`, Python 3.12 et 3.13 |
| Intégration PostgreSQL | migrations puis `pytest -m integration tests/persistence` contre un PostgreSQL de service |
| Images | construction des images API et dashboard ; **publication** sur le GitHub Container Registry depuis `main` (`latest`, `sha-…`) et les tags `v*` (`1.2.3`, `1.2`) |

```bash
docker pull ghcr.io/itsame-mcl/anonymia-api:latest
docker pull ghcr.io/itsame-mcl/anonymia-dashboard:latest
```

Les tests d'intégration LLM ne tournent jamais automatiquement (quota,
résultat dépendant du modèle). Pour les lancer depuis GitHub : onglet
*Actions* → *CI/CD* → *Run workflow*, case `llm` cochée, après avoir défini
le secret `LLM_API_KEY` et les variables `LLM_BASE_URL` et `LLM_MODEL` du
dépôt (*Settings → Secrets and variables → Actions*).

---

## Utilisation de l'API

### Authentification

```bash
# Créer un compte (uniquement si l'inscription est ouverte — GET /auth/registration ;
# sinon via un admin : POST /admin/users)
curl -X POST http://localhost:8000/auth/register \
  -H "Content-Type: application/json" \
  -d '{"username": "alice", "password": "motdepasse"}'

# Obtenir un token JWT
curl -X POST http://localhost:8000/auth/token \
  -d "username=alice&password=motdepasse"
```

### Détecter les PII

```bash
TOKEN="votre-token-jwt"

curl -X POST http://localhost:8000/detect \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"content": "Monsieur Pierre Dupont, né le 12 mars 1985, NIR 1 85 03 75 042 123 88."}'
```

Réponse :
```json
{
  "spans": [
    {"type": "PERSON", "start": 9, "end": 22, "text": "Pierre Dupont", "confidence": 0.9, "detector_name": "llm"},
    {"type": "DATE_OF_BIRTH", "start": 30, "end": 42, "text": "12 mars 1985", "confidence": 1.0, "detector_name": "regex"},
    {"type": "NIR", "start": 48, "end": 69, "text": "1 85 03 75 042 123 88", "confidence": 1.0, "detector_name": "regex"}
  ]
}
```

### Anonymiser un document

```bash
curl -X POST http://localhost:8000/anonymize \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "content": "Monsieur Pierre Dupont, né le 12 mars 1985.",
    "strategy": "masking"
  }'
```

Stratégies disponibles :
- `masking` — remplace chaque PII par `[TYPE_N]` (ex. `[PERSON_1]`)
- `pseudonymization` — substitution cohérente par des valeurs fictives réalistes
- `llm_direct` — anonymisation directe par le LLM (requiert `LLM_ENABLED=true`)

### Lister les détecteurs disponibles

```bash
curl http://localhost:8000/detect/detectors \
  -H "Authorization: Bearer $TOKEN"
```

### Inspecter le pipeline (superviseur)

`POST /detect/trace` exécute la même chaîne que `/anonymize` mais expose
l'intérieur du pipeline : menaces d'injection détectées, verdict du juge LLM,
spans bruts par détecteur avant fusion. C'est l'endpoint le plus utile pour
comprendre le fonctionnement interne — et celui qu'utilise le Playground.

```bash
curl -X POST http://localhost:8000/detect/trace \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"content": "Pierre Dupont, NIR 1 85 03 75 042 123 88.", "strategy": "masking"}'
```

---

## Rôles et accès

| Rôle | Droits |
|---|---|
| `user` | Détecter, anonymiser, gérer ses préférences |
| `supervisor` | + Consulter le journal d'audit, accéder à `/detect/trace`, tableau de bord |
| `admin` | + Gérer les comptes utilisateurs (créer, modifier, supprimer), ouvrir ou fermer l'inscription publique |

---

## Fonctionnalités

| Code | Fonctionnalité | Statut |
|---|---|---|
| F1 | Authentification (JWT, bcrypt, rôles) | Disponible |
| F2 | Détection PII multi-détecteurs en parallèle + mode dégradé | Disponible |
| F3 | Anonymisation (masquage, pseudonymisation cohérente) | Disponible |
| F4 | Journal d'audit (hash SHA-256, filtres superviseur) | Disponible |
| F5 | Sécurisation LLM (prompt strict, anti-injection, vérification sortie) | Disponible |
| FO1 | Détecteur NER spaCy (`fr_core_news_lg`) | Disponible (`SPACY_ENABLED=true`) |
| FO2 | Anonymisation directe par LLM | Disponible (`llm_direct`) |
| FO3 | Juge d'injection LLM | Disponible |
| FO4 | Console d'exploration (Streamlit) + métriques détecteurs dans le Playground | Disponible |

---

## Architecture

```
anonymia/
├── presentation/    # Routes FastAPI, schémas Pydantic, composition root
├── service/         # Logique métier, entités, interfaces (Protocols)
├── infrastructure/  # Détecteurs, stratégies, client LLM
└── persistence/     # DAO PostgreSQL (sans ORM), migrations SQL
```

Règle de dépendance : présentation → service → persistance, le service ne
connaissant la persistance et l'infrastructure qu'à travers ses interfaces
(`service/` n'importe jamais `persistence/` ni `infrastructure/`). Les
implémentations concrètes (RegexDetector, LLMDetector, PostgresAuditRepository…)
sont injectées via le système de dépendances de FastAPI
(`presentation/dependencies.py`). Une route ne reçoit que des services.

Pour aller plus loin :

- [`docs/architecture.md`](docs/architecture.md) — composition réelle, tableau des endpoints, garde-fous, modes dégradés ;
- [`docs/guide-pedagogique.md`](docs/guide-pedagogique.md) — sujet, puis annexes techniques : typologie des PII, architecture cible, UML, détecteurs regex et LLM (dont le contrat *text-first* : pourquoi le LLM ne calcule pas lui-même les positions des PII), base de données, tests, CI/CD et déploiement, retour d'expérience ;
- [`docs/adversarial-prompts.md`](docs/adversarial-prompts.md) — catalogue des prompts adversariaux testés (F5), et catalogue complémentaire d'évaluation (N01 à N11, données dans [`docs/adversarial-prompts-complementaires.json`](docs/adversarial-prompts-complementaires.json)) ;
- [`docs/encadrement.md`](docs/encadrement.md) — méthode de travail (Scrum simplifié), attendus du dossier d'analyse, immersion, rapport final et soutenance.

---

## Sécurité

- Aucun contenu brut stocké en base de données : uniquement un hash SHA-256.
  Les logs (JSON) ne contiennent ni contenu soumis, ni PII, ni secrets.
- Tous les appels LLM passent par un filtre anti-injection et un vérificateur de sortie.
  En anonymisation directe (`llm_direct`), toute suspicion d'injection (filtre
  ou juge) force le masquage déterministe, et la sortie LLM n'est acceptée que
  si elle conserve le texte hors PII de la source sans génération parasite.
- LLM souverain uniquement : fournisseur OpenAI-compatible maîtrisé (ex. plateforme institutionnelle) ou Ollama local, jamais d'API LLM commerciale.
  Chaque appel est borné (timeout, retries, `max_tokens`) et sa consommation de
  tokens est journalisée avec l'utilisateur et la finalité (`llm_usage`).
- Mots de passe hashés avec bcrypt (8 caractères min, 72 octets max, avec
  égalisation du temps de réponse contre l'énumération de comptes).
- Authentification par JWT (15 min) ; les routes de traitement et
  d'administration revérifient le compte en base (désactivation et changement
  de rôle immédiats).
- Inscription fermée par défaut, limitation de débit par IP (authentification)
  et par utilisateur (traitement), documents limités à 50 000 caractères.
- Conteneurs non-root, réponses `Cache-Control: no-store`, documentation
  interactive désactivée hors développement.

---

## Licence

Ce projet est distribué sous **Licence publique de l'Union européenne
(EUPL) v. 1.2** — voir [`LICENSE`](LICENSE). Les versions de l'EUPL dans
les autres langues officielles de l'UE font également foi.
