# Architecture d'Anonymia — composition réelle

> Complément du guide pédagogique (annexe B) : le guide décrit l'architecture
> **cible** ; ce document montre comment l'implémentation de référence
> l'assemble concrètement. À lire avec le code sous les yeux.

## Les couches et la règle de dépendance

Flux d'appel : la présentation appelle les services, qui appellent la
persistance et l'infrastructure **à travers leurs interfaces**. Les flèches
d'import, elles, convergent toutes vers `service/` :

```
presentation/ ──importe──► service/ ◄──importe── persistence/
      │                   (entités,              infrastructure/
      │                    ports,                      ▲
      │                    services)                   │
      └────────── instancie (composition root) ────────┘
```

`service/` n'importe jamais `persistence/` ni `infrastructure/`. Seule la
composition root (`presentation/dependencies.py` et le cycle de vie de
`presentation/main.py`) nomme les classes concrètes.

- `service/` ne connaît que ses **interfaces** (`service/interfaces/*.py`,
  des `Protocol` Python) : `PIIDetector`, `AnonymizationStrategy`,
  `LLMClient`, `AuditRepository`, `UserRepository`,
  `UserPreferencesRepository`, `AppSettingsRepository`, `InjectionJudge`.
- `infrastructure/` fournit les implémentations concrètes (RegexDetector,
  LLMDetector, SpacyDetector, stratégies, client fournisseur LLM OpenAI-compatible).
- `persistence/` contient les DAO psycopg (sans ORM) et les migrations SQL.
- Exception assumée : `bcrypt` (`service/passwords.py`) et `pyjwt`
  (`service/auth_service.py`) sont importés directement dans la couche
  service — primitives cryptographiques pures, sans I/O (voir les docstrings
  de ces modules).

### Une route ne parle qu'à un service

La règle est appliquée sans exception, y compris pour les opérations qui se
réduisent à un aller-retour BDD : aucune route ne reçoit de repository.

| Service | Rôle | Port(s) utilisés |
|---|---|---|
| `AuthService` | connexion, émission des tokens, revalidation d'un compte (`verify_account`) | `UserRepository` |
| `UserService` | création, liste, modification, suppression des comptes ; règle « un admin ne modifie pas son propre compte » | `UserRepository` |
| `PreferencesService` | préférences de l'utilisateur, valeurs par défaut si rien n'est enregistré | `UserPreferencesRepository` |
| `AppSettingsService` | politique d'inscription modifiable à chaud (fail-closed) | `AppSettingsRepository` |
| `DetectionService` | détecteurs en parallèle, fusion des spans, signalement d'injection | `PIIDetector` |
| `AnonymizationService` | détection + stratégie + entrée d'audit (`anonymize`) ; même chaîne sans audit pour l'inspection (`trace`) | `AnonymizationStrategy`, `AuditRepository` |
| `AuditService` | consultation paginée du journal | `AuditRepository` |

Certains services sont minces (`AuditService` relaie une seule requête) :
c'est le prix assumé d'une règle uniforme, plus simple à appliquer et à
relire qu'une règle à exceptions. Le jour où une règle métier apparaît
(masquer certaines entrées selon le rôle, par exemple), sa place existe déjà.

### Les erreurs traversent les couches sous forme d'exceptions métier

`service/exceptions.py` en dresse la liste. Les DAO traduisent toute
`psycopg.Error` en `PersistenceError` (ou `UserAlreadyExistsError` pour une
violation d'unicité) ; les routes traduisent les exceptions métier en codes
HTTP (`UserNotFoundError` → 404, `SelfModificationError` → 422…). Une
`PersistenceError` non rattrapée est convertie en 500 à message fixe par un
handler unique dans `main.py` : le détail d'une erreur de base ne sort
jamais de l'API.

## Qui instancie quoi, et quand

Deux moments distincts :

**1. Au démarrage** — `presentation/main.py`, fonction `_lifespan` :

| Objet | Stocké dans | Durée de vie |
|---|---|---|
| Pool de connexions Postgres (`persistence.database.open_pool`) | `app.state.pool` | application |
| `LLMProviderClient` (si `LLM_ENABLED`) | `app.state.llm_client` | application |
| Modèle spaCy (si `SPACY_ENABLED`, `spacy_detector.load_spacy_model`) | `app.state.spacy_model` | application |

Les objets coûteux (pool, modèle NER ~550 Mo, client HTTP) sont créés une
seule fois. Si une dépendance optionnelle manque, l'attribut vaut `None` et
l'application démarre en **mode dégradé**. Les détails techniques restent
dans leur couche : `open_pool` traduit l'échec de connexion en
`PersistenceError`, `load_spacy_model` renvoie `None` si spaCy ou le modèle
manque ; `main.py` n'importe ni psycopg ni spaCy. À l'arrêt, `_lifespan`
ferme le client LLM (`aclose()`) puis le pool, dans la boucle qui les a
utilisés.

**2. À chaque requête** — `presentation/dependencies.py` (la *composition
root*) : les détecteurs, services et repositories sont instanciés par
requête à partir des objets partagés de `app.state`. Avec `_lifespan`, c'est
le seul endroit de la couche présentation autorisé à importer des classes
concrètes d'infrastructure ou de persistance. Les objets par requête sont légers (ils ne portent que
des références) et **sans état** : rien n'est mémorisé d'une requête à
l'autre. En particulier le `LLMDetector` ne garde pas en attribut ce qu'il
a observé sur l'injection — il le renvoie (`detect_with_report` →
`InjectionReport`), et `DetectionService` le reporte dans le
`DetectionResult` (`injection_detected`, `injection_threats`,
`judge_verdict`).

Convention d'ordre dans les signatures de routes : **la dépendance
d'authentification en premier** — FastAPI résout les dépendances dans
l'ordre de déclaration, et on ne veut pas solliciter le pool BDD avant
d'avoir rendu le 401/403.

## Tableau des endpoints

| Méthode | Route | Accès | Rôle |
|---|---|---|---|
| GET | `/health` | public | Sonde de vie (Docker/K8s) |
| GET | `/auth/registration` | public | Indique si l'inscription publique est ouverte (le dashboard masque le formulaire sinon) |
| POST | `/auth/register` | public | Créer un compte (rôle `user`) — seulement si l'inscription est ouverte, sinon 403 |
| POST | `/auth/token` | public | Obtenir un JWT (OAuth2 password) |
| GET | `/auth/me` | authentifié | Identité du token courant |
| GET | `/detect/detectors` | authentifié | Détecteurs disponibles sur l'instance |
| POST | `/detect` | authentifié | Détection seule (sans anonymisation ni audit) |
| POST | `/detect/trace` | superviseur | Pipeline complet avec trace de sécurité (F5/FO3) |
| POST | `/anonymize` | authentifié | Détection + anonymisation + entrée d'audit (F3/F4) |
| GET | `/audit` | superviseur | Journal d'audit paginé (`limit` ≤ 500, `offset`), filtres `username`/`date_from`/`date_to` |
| GET | `/users/preferences` | authentifié | Préférences de l'utilisateur connecté |
| PUT | `/users/preferences` | authentifié | Sauvegarder les préférences |
| GET | `/admin/users` | admin | Lister les comptes |
| POST | `/admin/users` | admin | Créer un compte avec rôle choisi |
| PATCH | `/admin/users/{id}` | admin | Modifier rôle / activation |
| DELETE | `/admin/users/{id}` | admin | Supprimer le compte + audit en cascade (RGPD) |
| GET | `/admin/settings` | admin | Politique d'inscription en vigueur |
| PUT | `/admin/settings` | admin | Ouvrir / fermer l'inscription publique à chaud (persisté dans `app_settings`, `REGISTRATION_OPEN` n'est que le défaut ; fail-closed si la BDD est indisponible) |

« superviseur » inclut le rôle `admin` (`require_supervisor` accepte les
deux) ; la documentation interactive complète est sur `/docs` (Swagger).

## L'endpoint pédagogique : `POST /detect/trace`

Réservé aux superviseurs, il exécute la même chaîne que `/anonymize` mais
sans écrire d'audit — littéralement : `AnonymizationService.anonymize()`
appelle `trace()`, puis écrit l'entrée d'audit. Il expose l'intérieur du
pipeline (`AnonymizationTrace` : le `DetectionResult` et le document) :

- `injection_threats` : patterns détectés par l'`InjectionFilter` (F5) ;
- `llm_judge_verdict` : verdict du juge LLM (FO3), s'il est configuré ;
- `raw_spans` : tous les spans de tous les détecteurs **avant** résolution
  des chevauchements — on voit quels détecteurs ont « voté » pour une même
  entité et lequel a gagné ;
- `spans` : le résultat fusionné effectivement utilisé pour anonymiser ;
- `llm_anon_fallback` / `llm_anon_leaks` : trace du fallback FO2.

C'est cet endpoint qu'utilise le Playground du dashboard (FO4) pour la vue
superviseur et les métriques par détecteur.

## Compromis assumés

Deux limites connues, choisies et non accidentelles — à présenter comme
sujets de discussion plutôt qu'à « corriger » silencieusement :

- **Désactivation de compte vs JWT stateless.** `get_current_user` valide le
  token sans requête BDD (c'est tout l'intérêt du JWT). Le compromis retenu
  est hybride : les routes bon marché (`/auth/me`, préférences, liste des
  détecteurs) restent stateless, tandis que les routes coûteuses ou sensibles
  (`/detect`, `/anonymize`, `/detect/trace`, `/audit`, `/admin/*`) passent
  par `get_verified_user`, qui relit le compte en BDD : un compte désactivé
  est rejeté (401) et un changement de rôle s'applique immédiatement, même si
  le token est encore valide. La durée de vie des tokens est courte
  (15 min par défaut) pour borner la fenêtre des routes stateless.

- **`user_preferences.default_detectors` n'est pas appliqué par l'API.**
  La préférence est stockée et exposée par `/users/preferences`, mais
  `/anonymize` lance toujours tous les détecteurs actifs : seul le
  Playground (FO4) l'utilise, pour pré-remplir son formulaire. Câbler la
  préférence côté serveur (la lire dans `/anonymize` et la passer à
  `detect_all(enabled_detectors=…)`) est un bon exercice d'extension —
  attention alors à l'aller-retour BDD supplémentaire par requête.

## Durcissement — où sont les garde-fous

| Risque | Mécanisme | Où |
|---|---|---|
| Détournement de `llm_direct` en générateur de texte | Fallback masquage forcé sur suspicion d'injection (filtre ou juge) ; vérification de similarité source/sortie (texte hors PII conservé, génération bornée) | `LLMAnonymizationStrategy`, `LLMAnonymizationVerifier` |
| Consommation du quota LLM | Inscription fermée par défaut et pilotable à chaud par un admin (table `app_settings`, fail-closed), limitation de débit par utilisateur avec pénalité sur injection, `timeout`/`max_retries`/`max_tokens` par appel, journal `llm_usage` (tokens, finalité, utilisateur) | `settings.py`, `presentation/rate_limit.py`, `LLMProviderClient` |
| Déni de service CPU | `content` borné à 50 000 caractères, regex EMAIL linéaire, détecteur regex et bcrypt exécutés hors event loop | `schemas/detection.py`, `RegexDetector`, `service/passwords.py` |
| Forge de token | Clé < 32 octets refusée au démarrage, algorithmes symétriques seuls, avertissement sur clé par défaut | `settings.py` |
| Fuite dans les logs | Formateur JSON ; hashes, longueurs, compteurs et types seulement — jamais le contenu, les PII, la DSN de la base ni le texte libre du juge | `observability.py`, modules `infrastructure/llm` |
| Révocation différée | `get_verified_user` sur les routes de traitement et d'administration | `presentation/dependencies.py` |
| PII recopiée par un span chevauchant | Fusion des chevauchements en amont ; les stratégies ignorent en plus tout span qui chevauche le précédent | `DetectionService`, `MaskingStrategy`, `PseudonymizationStrategy` |
| Régression | Lint, tests unitaires (Python 3.12 et 3.13) et intégration PostgreSQL à chaque push ; images construites à chaque PR, publiées sur ghcr.io depuis `main` et les tags | `.github/workflows/ci-cd.yml` (guide, annexe K) |
| Exposition | `/docs` désactivé hors développement, `Cache-Control: no-store`, conteneurs non-root, port BDD publié sur la boucle locale seulement | `main.py`, `Dockerfile*`, `docker-compose.yml` |

Le limiteur de débit est en mémoire et local au processus : derrière
plusieurs réplicas, la limite effective est multipliée par leur nombre. Un
store partagé (Redis) serait la suite logique, hors périmètre pédagogique.

## Mode dégradé — récapitulatif

| Défaillance | Comportement |
|---|---|
| LLM indisponible (timeout, 503, non-JSON) | `LLMUnavailableError` capté par `DetectionService` (`asyncio.gather(..., return_exceptions=True)`) — les regex continuent |
| spaCy non installé | Démarrage sans `SpacyDetector` (warning) |
| Juge LLM indisponible | Verdict par défaut non bloquant (`is_adversarial=False`, confiance 0) |
| Injection suspectée en FO2 (filtre ou juge) | Le LLM n'est pas sollicité : fallback masquage regex, `used_fallback=True` |
| Vérification FO2 échouée (PII oracle présente, texte non conservé, génération parasite) | Fallback masquage regex, `used_fallback=True` visible dans l'audit |
| Écriture d'audit échouée | Le document anonymisé est quand même retourné (erreur journalisée) |
| BDD inaccessible au démarrage | Échec franc et explicite (`PersistenceError`, log critique sans la DSN) — pas de mode dégradé sur la persistance |
