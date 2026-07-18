# Anonymia

API REST de caviardage automatique de documents administratifs en français.

Anonymia détecte les données personnelles (PII) dans un texte soumis et renvoie une version anonymisée. La détection combine des expressions régulières (NIR, IBAN, téléphone…) et un LLM local ou SSPCloud (noms, adresses, organisations).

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
- Documentation interactive (Swagger) : http://localhost:8000/docs

---

## Configuration

Copier `.env.example` en `.env` et adapter les variables :

| Variable | Valeur par défaut | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql://anonymia:anonymia@localhost:5432/anonymia` | Connexion PostgreSQL |
| `BOOTSTRAP_DB` | `false` | `true` = crée le schéma et le compte admin au démarrage |
| `BOOTSTRAP_ADMIN_USERNAME` | *(vide)* | Nom du compte admin créé automatiquement |
| `BOOTSTRAP_ADMIN_PASSWORD` | *(vide)* | Mot de passe du compte admin |
| `SECRET_KEY` | *(valeur par défaut non sécurisée)* | Clé de signature JWT — **à changer en production** |
| `LLM_ENABLED` | `false` | `true` = active le détecteur LLM |
| `LLM_BASE_URL` | `https://llm.lab.sspcloud.fr/api` | URL de l'API LLM (OpenAI-compatible) |
| `SSPCLOUD_API_KEY` | *(vide)* | Clé API SSPCloud (ou `ollama` pour Ollama local) |
| `LLM_MODEL` | *(vide)* | Nom du modèle à utiliser |
| `SPACY_ENABLED` | `false` | `true` = active le détecteur NER spaCy (fr_core_news_lg) |

### Ollama en local

```bash
LLM_ENABLED=true
LLM_BASE_URL=http://localhost:11434/v1
SSPCLOUD_API_KEY=ollama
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

### Tests

```bash
# Tests unitaires (rapides, sans BDD ni LLM)
uv run pytest -m "not integration"

# Tous les tests (nécessite une BDD PostgreSQL active)
uv run pytest
```

---

## Utilisation de l'API

### Authentification

```bash
# Créer un compte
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
  -d '{"content": "Monsieur Pierre Dupont, né le 12 mars 1985, NIR 1 85 03 75 042 123 56."}'
```

Réponse :
```json
{
  "spans": [
    {"type": "PERSON", "start": 10, "end": 23, "text": "Pierre Dupont", "confidence": 0.9, "detector_name": "llm"},
    {"type": "DATE_OF_BIRTH", "start": 29, "end": 46, "text": "12 mars 1985", "confidence": 1.0, "detector_name": "regex"},
    {"type": "NIR", "start": 53, "end": 72, "text": "1 85 03 75 042 123 56", "confidence": 1.0, "detector_name": "regex"}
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
  -d '{"content": "Pierre Dupont, NIR 1 85 03 75 042 123 56.", "strategy": "masking"}'
```

---

## Rôles et accès

| Rôle | Droits |
|---|---|
| `user` | Détecter, anonymiser, gérer ses préférences |
| `supervisor` | + Consulter le journal d'audit, accéder à `/detect/trace`, tableau de bord |
| `admin` | + Gérer les comptes utilisateurs (créer, modifier, supprimer) |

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
├── presentation/    # Routes FastAPI, schémas Pydantic
├── service/         # Logique métier + interfaces (Protocols)
├── infrastructure/  # Détecteurs, stratégies, client LLM
└── persistence/     # DAO PostgreSQL (sans ORM)
```

Règle de dépendance : présentation → service → persistance. Les implémentations
concrètes (RegexDetector, LLMDetector, SpacyDetector…) sont injectées au
démarrage via FastAPI.

Détails (composition réelle, tableau des endpoints, modes dégradés) :
[`docs/architecture.md`](docs/architecture.md).

---

## Sécurité

- Aucun contenu brut stocké en base de données : uniquement un hash SHA-256.
- Tous les appels LLM passent par un filtre anti-injection et un vérificateur de sortie.
- LLM souverain uniquement : SSPCloud ou Ollama local, jamais d'API LLM commerciale.
- Mots de passe hashés avec bcrypt (avec égalisation du temps de réponse
  contre l'énumération de comptes).
- Authentification stateless par JWT.

---

## Licence

Ce projet est distribué sous **Licence publique de l'Union européenne
(EUPL) v. 1.2** — voir [`LICENSE`](LICENSE). Les versions de l'EUPL dans
les autres langues officielles de l'UE font également foi.
