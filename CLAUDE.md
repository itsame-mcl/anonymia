# Anonymia — fichier de contexte Claude Code

> Ce fichier est lu automatiquement par Claude Code à l'ouverture du dépôt. Il fournit le contexte, les conventions et les contraintes du projet.

## Identité du projet

**Anonymia** est une API REST de **caviardage automatique** de documents administratifs en français. Elle détecte les données personnelles (**PII** — *Personally Identifiable Information* : noms, adresses, téléphones, NIR, IBAN…) dans un texte soumis et renvoie une version anonymisée.

Le projet est expérimental dans le cadre d'un test d'usage de Claude Code sur un sujet pédagogique de l'ENSAI. Il a vocation à servir de référence aux étudiants et à leur tuteur.

## Stack technique

- **Langage** : Python 3.12+
- **Framework web** : FastAPI (mode asynchrone, `async/await` systématique)
- **Base de données** : PostgreSQL, accédé via `psycopg` v3 avec une couche DAO maison. **Pas d'ORM (ni SQLAlchemy, ni autre)** — c'est une contrainte pédagogique non négociable.
- **NLP / détection** :
  - expressions régulières pour les PII à format fixe
  - LLM (API OpenAI-compatible de SSPCloud, fallback Ollama) pour les PII à format libre. Le modèle n'est jamais codé en dur : il vient de `LLM_MODEL`. Dernier modèle validé par les tests d'intégration : `gemma4-26b-moe`.
  - spaCy (`fr_core_news_lg`) en option (FO1)
- **Sécurité** : `bcrypt` pour les mots de passe
- **Tests** : `pytest`, `pytest-asyncio` pour les fonctions async, `unittest.mock.AsyncMock` pour les appels LLM
- **Qualité de code** : `ruff` (lint + format) avec une configuration stricte
- **Déploiement cible** : Kubernetes sur SSPCloud (containerisation Docker)

## Architecture cible

Architecture en couches avec interfaces définies aux endroits-clés :

```
anonymia/
├── presentation/    # FastAPI (routes, schémas Pydantic)
├── service/         # logique métier
│   ├── entities/    # dataclasses du domaine (PIISpan, DetectionResult, AuditEntry…)
│   └── interfaces/  # Protocols Python (PIIDetector, AnonymizationStrategy, LLMClient, repositories)
├── infrastructure/  # implémentations concrètes (detectors, llm, strategies)
└── persistence/     # DAO maison
```

Règle de dépendance simple : **présentation → service → persistance**, le service ne connaissant la persistance et l'infrastructure qu'à travers ses interfaces. Côté imports, tout converge vers `service/` : `persistence/` et `infrastructure/` importent les ports et entités qu'elles implémentent, `service/` n'importe jamais ni l'une ni l'autre. Les implémentations concrètes (RegexDetector, LLMDetector, repositories Postgres, etc.) sont injectées via le système d'injection de dépendance de FastAPI : seule la composition root (`presentation/dependencies.py`, et `_lifespan` dans `presentation/main.py` pour les objets partagés) les nomme. **Aucune importation directe d'une bibliothèque externe (psycopg, openai, spaCy…) ne doit apparaître dans `service/`.** Exception assumée : `bcrypt` (`service/passwords.py`) et `pyjwt` (`service/auth_service.py`) — primitives cryptographiques pures, sans I/O ; la règle vise les dépendances d'infrastructure. La règle de dépendance s'applique sans exception côté routes : une route ne reçoit que des services, jamais un repository.

Cette discipline rend le code testable (les services peuvent être testés avec des mocks) et permet le mode dégradé (le LLM peut tomber sans casser le pipeline).

## Conventions de code

- **Typage strict** : tous les paramètres et valeurs de retour sont annotés. Le code passe `ruff check` sans erreur.
- **Async par défaut** dans les couches `service`, `infrastructure/llm`, et `persistence`. Les détecteurs implémentent une méthode `async def detect(content: str) -> list[PIISpan]` même quand l'implémentation est synchrone (un wrapping trivial suffit, pour homogénéité).
- **Dataclasses ou Pydantic** pour les entités du domaine. Préférer `dataclasses` (kw_only=True, slots=True) pour les entités internes, Pydantic pour les schémas exposés par l'API.
- **Pas d'effets de bord cachés** : les services purs (DetectionService, AnonymizationService) ne touchent pas à la BDD ou au LLM directement, ils passent par leurs ports.
- **Logging structuré** via `logging` standard avec format JSON. Pas de `print`.
- **Erreurs métier** : créer des exceptions dédiées dans `service/exceptions.py`, jamais lever d'exceptions techniques (`psycopg.Error`) depuis les couches supérieures.
- **Naming** : modules en `snake_case`, classes en `PascalCase`, constantes en `UPPER_SNAKE_CASE`. Les interfaces sont nommées d'après leur rôle, sans préfixe `I` (`PIIDetector`, pas `IPIIDetector`).
- **Tests** : un fichier `test_*.py` par module testé, dans `tests/` mirroir de la structure de `anonymia/`. Tests rapides et indépendants, mocking des dépendances externes.

## Stratégie de test

Trois niveaux distincts :

1. **Tests unitaires** sur le domaine et les services, avec mocking complet des dépendances externes (BDD, LLM, spaCy). Doivent tourner en quelques secondes au total.
2. **Tests d'intégration** sur les adaptateurs (DAO contre une vraie BDD Postgres ; LLMDetector, juge et catalogue adversarial contre le fournisseur LLM configuré — SSPCloud ou Ollama local). Plus lents, séparés via marker `@pytest.mark.integration` et exclus du `pytest` par défaut. Les tests LLM ne partent que si `LLM_ENABLED=true` est posé explicitement (sinon `skipped`) ; la plupart sont en `xfail(strict=False)` car leur résultat dépend du modèle.
3. **Tests adversariaux** : un fichier `tests/adversarial/test_injection_resistance.py` contient un catalogue de prompts piégés. Le détecteur LLM doit continuer à détecter les PII même face à ces tentatives de manipulation (cf. annexe G du guide pédagogique).

Pour mocker un appel LLM async :

```python
from unittest.mock import AsyncMock

mock_client = AsyncMock()
mock_client.complete.return_value = {"spans": [...]}
detector = LLMDetector(client=mock_client, ...)
```

Commandes :

```bash
uv run ruff check . && uv run ruff format --check .  # lint + format
uv run pytest                                   # unitaires seulement (défaut)
uv run pytest -m integration tests/persistence  # DAO, nécessite Postgres
uv run pytest -m integration                    # tout : DAO + LLM réel (consomme du quota)
```

### Sessions cloud Claude Code : environnement `anonymia`

Un environnement cloud nommé `anonymia` est prévu pour ce dépôt ; une session lancée dessus peut exécuter **toute** la suite, intégration comprise :

- **Réseau** : accès limité ; seul `llm.lab.sspcloud.fr` est autorisé en plus des registres de paquets.
- **Clé LLM** : enregistrée comme secret réseau de l'environnement et injectée par le proxy dans les requêtes vers cet hôte. `LLM_API_KEY` ne contient qu'une valeur factice (le code exige une clé non vide) — ne jamais chercher à la remplacer par une vraie clé ni à l'afficher.
- **Variables** : `LLM_ENABLED=true`, `LLM_BASE_URL`, `LLM_MODEL` sont déjà posées. Conséquence : `pytest -m integration` appelle réellement le LLM (une centaine d'appels) ; ne le lancer que lorsque le changement touche la détection, le juge, les prompts ou les stratégies LLM.
- **PostgreSQL** : le script de démarrage installe les dépendances (`uv sync`), démarre le PostgreSQL de l'image, crée le rôle et la base `anonymia` et applique les migrations. Si la base ne répond pas (`pg_isready -h 127.0.0.1`), la relancer avec `service postgresql start`, puis `uv run python -m anonymia.persistence.database`.

Hors de cet environnement (session sur l'environnement Default, poste local sans `.env`), les tests LLM sont ignorés et les tests DAO échouent faute de base : le dire explicitement plutôt que de les présenter comme passés.

## Sécurité — règles non négociables

- **Aucun appel à une API LLM commerciale** (OpenAI, Anthropic via API directe, etc.) avec du contenu sensible. Uniquement SSPCloud (API OpenAI-compatible mise à disposition par l'école) ou Ollama local.
- **Aucun stockage de contenu brut soumis par l'utilisateur** en BDD. On stocke un hash SHA-256, jamais le texte.
- **Tous les inputs utilisateur passent par l'`InjectionFilter`** avant d'être envoyés au LLM. Toute détection est journalisée.
- **L'`OutputVerifier`** vérifie que la sortie du LLM est cohérente avec le document source avant d'être consommée par le pipeline.
- **Secrets via variables d'environnement** uniquement. Jamais de clé en clair dans le code ni dans le dépôt.

## Fonctionnalités à implémenter

Le projet est structuré en cinq fonctionnalités de base (F1 à F5) et quatre optionnelles (FO1 à FO4). Détails complets dans le guide pédagogique (`docs/guide-pedagogique.md`).

Synthèse :
- F1 : Authentification (utilisateur, superviseur)
- F2 : Détection multi-détecteurs (regex + LLM, en parallèle)
- F3 : Anonymisation (masquage, pseudonymisation cohérente)
- F4 : Journalisation et consultation
- F5 : Sécurisation du détecteur LLM (prompt système, anti-injection, vérification d'output)
- FO1 : Détecteur spaCy NER
- FO2 : Anonymisation directe par LLM
- FO3 : Juge d'injection LLM
- FO4 : Console d'exploration (Streamlit), inclut les métriques par détecteur (TP/FP/FN) dans le Playground

## Discipline de développement

- **Commits petits et fréquents**, messages en français, format conventionnel : `feat: …`, `fix: …`, `test: …`, `refactor: …`, `docs: …`.
- **Branches feature** : `feature/F1-auth`, `feature/F2-detection`, etc. pendant le développement des fonctionnalités. Les commits directs sur `main` sont tolérés pour la maintenance (docs, corrections mineures) une fois la fonctionnalité livrée.
- **Avant tout commit** : `ruff check`, `ruff format --check` et `pytest` passent localement.
- **CI/CD** : `.github/workflows/ci-cd.yml` rejoue lint, tests unitaires (Python 3.12 et 3.13) et intégration PostgreSQL à chaque push et PR, construit les images Docker et les publie sur ghcr.io depuis `main` et les tags `v*`. Les tests LLM n'y tournent qu'en lancement manuel (`workflow_dispatch`, case `llm`). Toute modification du pipeline se vérifie avec `actionlint`.
- **TDD encouragé** : pour chaque fonctionnalité, écrire le test avant l'implémentation quand c'est possible (notamment pour les détecteurs où on dispose de cas types connus).

## Documents de référence dans le dépôt

- `docs/guide-pedagogique.md` : guide complet du projet — sujet (partie 1), puis annexes A à N : typologie des PII, architecture cible, UML, séquences, détecteur regex, détecteur LLM et sa sécurisation (dont le contrat text-first : le LLM renvoie le texte, Python trouve les positions), SSPCloud, BDD, tests, CI/CD et Kubernetes, retour d'expérience. À lire en intégralité avant de commencer.
- `docs/architecture.md` : composition réelle de l'implémentation (qui instancie quoi, endpoints, garde-fous, modes dégradés). À tenir à jour à chaque changement de câblage, d'endpoint ou de garde-fou.
- `docs/adversarial-prompts.md` : catalogue des prompts adversariaux pour les tests de F5 — catalogue standard (cas 1 à 12, donné aux groupes) et catalogue complémentaire d'évaluation (N01 à N11, familles inédites, données dans `docs/adversarial-prompts-complementaires.json`).
- `docs/encadrement.md` : méthode de travail, attendus des livrables (dossier, rapport, soutenance) donnés en séance.
- `corpus/` : corpus de référence (68 documents fictifs, grille de vérité de 292 PII). Ne jamais modifier `documents/` ou `grille_verite/` à la main : éditer `generation/sources/` puis recompiler (un test vérifie la concordance). Octets figés par `.gitattributes` (les positions sont des indices de caractères).
- `benchmark/` : évaluation des détecteurs sur ce corpus (`uv run python -m benchmark`, voir README). Outil hors application, comme `dashboard/`. Avec le LLM activé, ~140 appels par passage : ne le lancer que lorsque le changement touche la détection.

## Ce que tu peux faire sans demander

- Créer la structure du projet selon l'arborescence ci-dessus.
- Initialiser `pyproject.toml`, `ruff.toml`, `.gitignore`, `README.md`.
- Implémenter les fonctionnalités dans l'ordre F1 → F2 → F3 → F4 → F5.
- Écrire les tests au fur et à mesure.
- Containeriser l'app (`Dockerfile`).

## Ce sur quoi tu dois demander confirmation

- Tout choix qui s'écarte de l'architecture cible décrite ci-dessus.
- Toute proposition d'utiliser un ORM ou un framework supplémentaire (Django, SQLAlchemy, etc.).
- Toute proposition d'envoyer du contenu utilisateur à une API LLM commerciale.
- Toute décision sur le format des PII détectées ou la typologie (à confirmer avec le tuteur).
- Les choix sensibles côté F5 (le prompt système exact, le seuil de l'OutputVerifier).
