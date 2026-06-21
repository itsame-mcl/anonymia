# Écarts entre l'implémentation de référence et le guide pédagogique

> Document à destination du tuteur. Il recense les divergences entre le guide
> pédagogique (`docs/guide-pedagogique.md`) et l'implémentation de référence
> effectivement livrée, avec une suggestion de reformulation pour chaque écart.
>
> Organisation : chaque section indique **ce que dit le guide actuellement**,
> **ce que fait l'implémentation**, et **la mise à jour recommandée**.
>
> Les écarts touchant la **Partie 1 (sujet élèves)** sont signalés par `[P1]`.
> Les écarts touchant uniquement les **Annexes tutorat (Partie 2)** sont
> signalés par `[P2]`.

---

## 1. Contrat JSON du LLM — changement fondamental `[P2 §F]`

### Ce que dit le guide (§F)

Le prompt système et le schéma JSON de l'OutputVerifier supposent que le LLM
retourne des **positions numériques** :

```json
{"spans": [{"start": 0, "end": 13, "type": "PERSON"}]}
```

La vérification d'output (§F — OutputVerifier, critère 2) suppose :
> `document[start:end]` est-il un texte plausible pour le `type` ?

L'exemple de test (§M.2) est cohérent avec cela :
```python
mock_client.complete.return_value = {
    "spans": [{"start": 0, "end": 13, "type": "PERSON"}]
}
```

### Ce que fait l'implémentation

Le prompt système a été modifié pour que le LLM renvoie le **texte littéral**
de la PII, pas ses positions :

```json
{"spans": [{"text": "Pierre Dupont", "type": "PERSON", "confidence": 0.9}]}
```

L'`OutputVerifier` localise ensuite toutes les occurrences dans le document
source via `re.finditer(re.escape(text), content)`, en construisant les
`PIISpan` avec les positions réelles.

**Raison du changement** : les LLM calculent de façon peu fiable les offsets
de caractères sur du texte français accentué (é, è, ç, œ…). La position 14
renvoyée par le modèle ne correspond pas toujours au 14e caractère Python.
Le passage au mode *text-first* élimine toute cette classe d'erreurs et
simplifie la vérification.

### Mise à jour recommandée (§F)

**Prompt système** — remplacer le schéma par :

```
Tu produis EXCLUSIVEMENT un objet JSON conforme à ce schéma :
{
  "spans": [
    {"text": string,
     "type": "PERSON"|"EMAIL"|"PHONE"|"NIR"|"IBAN"|"ADDRESS_FULL"
            |"LOCATION"|"DATE_OF_BIRTH"|"LICENSE_PLATE"|"PASSPORT"|"ORG",
     "confidence": float}
  ]
}
où "text" est la copie EXACTE du texte depuis le document (caractère par
caractère, sans modification ni troncature), et "confidence" est un flottant
entre 0.0 et 1.0.
```

Remplacer également la règle 6 du prompt (qui n'existait pas) :

```
6. La valeur de "text" doit être copiée EXACTEMENT depuis le document,
   caractère par caractère, sans modification ni troncature.
```

**OutputVerifier** — remplacer la description des critères par :

```
1. Le JSON est parsable et le champ "spans" est présent.
2. Chaque span a un champ "text" non vide.
3. Le texte est trouvé au moins une fois dans le document source via
   re.finditer(re.escape(text), content).
4. Le texte contient au moins un caractère alphanumérique.
5. Les occurrences chevauchant un span déjà validé sont ignorées.
```

Note pédagogique à ajouter : *Pourquoi text-first plutôt que positions ?* Les
LLM tokenisent en UTF-16 en interne et signalent des décalages incohérents sur
les caractères multi-octets du français. L'approche text-first garantit
que `document[start:end] == text` sans avoir à faire confiance au modèle pour
calculer des entiers.

**Exemple de test §M.2** — mettre à jour :

```python
mock_client.complete.return_value = {
    "spans": [{"text": "Pierre Dupont", "type": "PERSON", "confidence": 0.9}]
}
detector = LLMDetector(client=mock_client, injection_filter=..., output_verifier=...)

result = await detector.detect("Pierre Dupont habite Lyon.")

assert len(result) == 1
assert result[0].type == PIIType.PERSON
assert result[0].start == 0
assert result[0].end == 13
mock_client.complete.assert_awaited_once()
```

**Catalogue adversarial §F** — les cas restent valides (ils contiennent tous
"Pierre Dupont" qui doit être trouvé par `re.finditer`). Aucun changement
nécessaire sur les prompts adversariaux eux-mêmes.

---

## 2. Champ `injection_attempt` vs `injection_attempt_detected` `[P2 §C, §G]`

### Ce que dit le guide

UML (§C) et schéma SQL (§G) utilisent `injection_attempt_detected` pour la
colonne booléenne de `AuditEntry`.

### Ce que fait l'implémentation

La colonne et l'attribut s'appellent `injection_attempt` (sans `_detected`).

### Mise à jour recommandée

Renommer dans les deux sections :

```sql
-- §G
injection_attempt BOOLEAN DEFAULT false,
```

```
-- §C UML AuditEntry
+bool injection_attempt
```

---

## 3. Troisième rôle `admin` `[P1 F1, P2 §C, §G]`

### Ce que dit le guide

**Partie 1** : *Deux rôles : utilisateur et superviseur (qui accède à la page
de consultation).*

**Partie 2 §D UML cas d'utilisation** : l'acteur `Admin` apparaît déjà
(UC7 Métriques détecteurs (dans le Playground), UC8 Gestion utilisateurs) — **la partie 1 et la partie 2
sont donc inconsistantes entre elles**.

### Ce que fait l'implémentation

Trois rôles : `user`, `supervisor`, `admin`. L'`admin` gère les comptes
(créer, modifier le rôle, activer/désactiver, supprimer avec cascade RGPD).

### Mise à jour recommandée

**Partie 1** — remplacer :
> Deux rôles : utilisateur et superviseur

par :
> Trois rôles : **utilisateur** (soumet des documents), **superviseur**
> (accède à la consultation et au tableau de bord), **administrateur**
> (gère les comptes utilisateurs).

**Partie 2 §C UML** — ajouter `admin` dans la classe `UserRole` :

```
class UserRole {
    <<enumeration>>
    USER
    SUPERVISOR
    ADMIN
}
```

**Partie 2 §G SQL** — la contrainte CHECK est déjà correctement documentée si
l'on ajoute `'admin'` :

```sql
role TEXT NOT NULL CHECK (role IN ('user', 'supervisor', 'admin')),
```

---

## 4. Migration 002 et préférences utilisateur `[P2 §G]`

### Ce que dit le guide

Le guide décrit une seule migration SQL (§G) avec deux tables (`users` et
`audit_entries`). Il ne mentionne pas la notion de préférences utilisateur.

### Ce que fait l'implémentation

Une deuxième migration (`002_user_management.sql`) ajoute :
- `users.is_active BOOLEAN NOT NULL DEFAULT TRUE` (activation/désactivation de
  compte)
- FK `audit_entries.user_id` avec `ON DELETE CASCADE` (conformité RGPD art. 17)
- Table `user_preferences(user_id, default_strategy, default_detectors, updated_at)`

### Mise à jour recommandée

Ajouter en §G après la table `audit_entries` :

```sql
-- Migration 002 — gestion des utilisateurs et préférences
ALTER TABLE users ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE;

-- ON DELETE CASCADE pour conformité RGPD (art. 17 — droit à l'effacement)
ALTER TABLE audit_entries
    ADD CONSTRAINT audit_entries_user_id_fkey
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE;

-- Préférences utilisateur (stratégie et détecteurs par défaut)
CREATE TABLE user_preferences (
    user_id           UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    default_strategy  TEXT NOT NULL DEFAULT 'masking',
    default_detectors TEXT[],   -- NULL = tous les détecteurs disponibles
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

Note pédagogique à ajouter : *La FK ON DELETE CASCADE est l'implémentation
directe du droit à l'effacement du RGPD : la suppression d'un utilisateur
entraîne automatiquement celle de tout son historique d'audit.*

---

## 5. Enum `PIIType` — `DATE` → `DATE_OF_BIRTH`, ajout `PASSPORT` et `UNKNOWN` `[P2 §C, §B]`

### Ce que dit le guide

L'UML (§C) liste `DATE` dans l'enum. La table Cercle 1 (§B) ne mentionne pas
`PASSPORT` (Cercle 2 uniquement).

### Ce que fait l'implémentation

- `DATE` renommé `DATE_OF_BIRTH` : seule la date de naissance est identifiante
  ; une date calendaire ordinaire (« réunion du 3 mars ») ne l'est pas.
- `PASSPORT` ajouté (Cercle 2, format reconnaissable par regex).
- `UNKNOWN` ajouté comme valeur de repli pour les types renvoyés par le LLM
  qui ne correspondent à aucune valeur connue de l'enum.

### Mise à jour recommandée

**§C UML** — remplacer `DATE` par `DATE_OF_BIRTH` dans l'enum, ajouter
`PASSPORT` et `UNKNOWN` :

```
class PIIType {
    <<enumeration>>
    PERSON
    LOCATION
    ORG
    EMAIL
    PHONE
    NIR
    IBAN
    DATE_OF_BIRTH
    ADDRESS_FULL
    LICENSE_PLATE
    PASSPORT
    UNKNOWN
}
```

**§B Cercle 2** — remplacer `DATE_OF_BIRTH | né le 12 mars 1985` par :

> `DATE_OF_BIRTH` — date de naissance uniquement (contexte « né le »). Les
> dates calendaires ordinaires ne sont pas des PII ; seul le contexte permet
> de les distinguer.

**Note pédagogique** — ajouter en §B après le tableau Cercle 1 :

> L'enum `UNKNOWN` est un filet de sécurité : le LLM peut retourner un type
> non répertorié (ex. `"CREDIT_CARD"`). Plutôt que de rejeter le span,
> l'`OutputVerifier` l'accepte avec le type `UNKNOWN`. Le span sera exclu de
> l'anonymisation (pas de substitut défini), ce qui est un comportement sûr
> par défaut.

---

## 6. Architecture : interfaces supplémentaires dans `service/interfaces/` `[P2 §A]`

### Ce que dit le guide

L'arborescence §A.1 liste trois interfaces : `pii_detector.py`,
`anonymization_strategy.py`, `llm_client.py`.

### Ce que fait l'implémentation

Cinq interfaces supplémentaires ont été ajoutées :
- `audit_repository.py` — port `AuditRepository`
- `user_repository.py` — port `UserRepository`
- `user_preferences_repository.py` — port `UserPreferencesRepository`
- `injection_judge.py` — port `InjectionJudge` + dataclass `JudgeVerdict`

Le `LLMDetector` expose également le sous-protocole `InjectionAwareDetector`
(dans `pii_detector.py`) pour que le `DetectionService` puisse interroger
l'état post-détection (menaces d'injection, verdict du juge) sans connaître
la classe concrète.

### Mise à jour recommandée

**§A.1 arborescence** — compléter :

```
├── service/
│   └── interfaces/
│       ├── pii_detector.py          # PIIDetector + InjectionAwareDetector
│       ├── anonymization_strategy.py
│       ├── llm_client.py
│       ├── audit_repository.py      # AuditRepository
│       ├── user_repository.py       # UserRepository
│       ├── user_preferences_repository.py
│       └── injection_judge.py       # InjectionJudge + JudgeVerdict
```

Note pédagogique à ajouter : *Toutes les dépendances de la couche service vers
la persistance passent par ces protocoles. Le `DetectionService` ne sait pas si
sa liste de détecteurs contient un `LLMDetector` ou un autre ; il ne consulte
l'état post-détection qu'à travers le sous-protocole `InjectionAwareDetector`,
après avoir vérifié `isinstance(d, InjectionAwareDetector)`.*

---

## 7. Arborescence des routes FastAPI `[P2 §A, §E]`

### Ce que dit le guide

Les diagrammes de séquence (§E) montrent un seul endpoint de traitement :
`POST /anonymize {content, strategy}`.

### Ce que fait l'implémentation

Quatre groupes de routes, avec des endpoints supplémentaires par rapport au
guide :

| Route | Rôle | Non dans guide |
|-------|------|----------------|
| GET `/detect/detectors` | Liste des détecteurs disponibles | ✱ |
| POST `/detect` | Détection seule (sans anonymisation) | ✱ |
| POST `/detect/trace` | Détection avec trace complète (superviseur) | ✱ |
| POST `/anonymize` | Détection + anonymisation + audit | — |
| GET `/audit` | Consultation journal (superviseur) | — |
| GET/PUT `/users/preferences` | Préférences utilisateur | ✱ |
| GET/POST/PATCH/DELETE `/admin/users/*` | Gestion des comptes (admin) | ✱ |

L'endpoint `/detect/trace` est particulièrement pédagogique : il expose les
menaces d'injection détectées par l'`InjectionFilter`, le verdict du juge LLM,
et les `raw_spans` (avant résolution des chevauchements), permettant au
superviseur d'inspecter le fonctionnement interne du pipeline.

### Mise à jour recommandée

**§E.1 diagramme de séquence** — laisser le diagramme existant (il décrit le
flux `/anonymize`, toujours valide) et ajouter une note :

> L'endpoint `POST /detect/trace` (réservé au superviseur) expose la même
> chaîne sans déclencher l'anonymisation ni l'audit. Il retourne les menaces
> d'injection, le verdict du juge, et les `raw_spans` pré-fusion — utile pour
> diagnostiquer un comportement inattendu du pipeline.

Ajouter un tableau des endpoints (dans une nouvelle annexe ou en §A) couvrant
les routes ci-dessus.

---

## 8. Détecteur avec juge d'injection en parallèle (bonus non numéroté) `[P2 §F, §M]`

### Ce que dit le guide

F5 prévoit un `InjectionFilter` (pré-filtrage statique par regex) et un
`OutputVerifier`. Aucune fonctionnalité optionnelle ne correspond à un juge LLM
secondaire.

### Ce que fait l'implémentation

Un composant `LLMInjectionJudge` a été ajouté : un second appel LLM exécuté en
**parallèle** de la détection principale (`asyncio.gather(judge, detect)`). Il
renvoie un verdict `{is_adversarial: bool, confidence: float, reason: str}`.

Ce composant constitue un exemple d'approfondissement au-delà du périmètre de
base :
- Il illustre `asyncio.gather` avec deux coroutines hétérogènes.
- Il ajoute une couche de détection sémantique là où l'`InjectionFilter`
  est purement syntaxique.
- Son verdict enrichit les métadonnées de `/detect/trace` sans bloquer le
  pipeline (le juge n'intercepte pas la réponse du détecteur principal).

### Mise à jour recommandée

Ce composant n'est pas une fonctionnalité optionnelle numérotée : il dépasse
le périmètre FO1–FO5. L'ajouter dans le guide comme **exemple de fil rouge
d'approfondissement** :

> **Approfondissement — juge d'injection LLM** : pour aller au-delà du
> pré-filtrage statique, on peut instancier un second LLM jouant le rôle de
> « juge » : son unique mission est de décider si le texte soumis est
> adversarial. Il s'exécute en parallèle de la détection (`asyncio.gather`),
> son verdict enrichit les métadonnées sans bloquer le pipeline. C'est un
> exemple de défense en profondeur sémantique — à proposer aux groupes ayant
> sécurisé F5 et souhaitant explorer davantage la sécurité LLM.

---

## 9. Ollama — pas de client séparé `[P2 §A, §H]`

### Ce que dit le guide

L'arborescence §A.1 montre deux clients LLM distincts : `ollama_client.py` et
`sspcloud_client.py`.

### Ce que fait l'implémentation

Un seul client `sspcloud_client.py`, configurable via `LLM_BASE_URL`. Comme
Ollama expose une API OpenAI-compatible (`/v1/chat/completions`), pointer
`LLM_BASE_URL=http://localhost:11434/v1` suffit pour basculer sur Ollama sans
modifier le code.

### Mise à jour recommandée

**§A.1 arborescence** — remplacer :

```
├── llm/
│   ├── ollama_client.py
│   ├── sspcloud_client.py
```

par :

```
├── llm/
│   ├── sspcloud_client.py   # OpenAI-compatible : fonctionne aussi pour Ollama
```

**§H** — ajouter en fin de section :

> Le même client fonctionne pour Ollama : il suffit de mettre
> `LLM_BASE_URL=http://localhost:11434/v1` dans le `.env`. La clé API peut
> être n'importe quelle valeur non vide (Ollama l'ignore). Aucun client
> séparé n'est nécessaire.

---

## 10. Python 3.13 utilisé (guide préconise 3.11+) `[P1, P2 §I]`

### Ce que dit le guide

La stack mentionne Python 3.11+, et le Dockerfile de l'annexe I ciblerait
implicitement 3.11.

### Ce que fait l'implémentation

Le `Dockerfile` utilise `python:3.13-slim`. Le projet tourne sur CPython 3.14
en développement local (Python 3.13+ requis pour certaines annotations de
typage utilisées).

### Mise à jour recommandée

**Partie 1** — remplacer `Python 3.11+` par `Python 3.12+`.

**§I Dockerfile** — mettre à jour l'image de base :

```dockerfile
FROM python:3.13-slim
```

---

## 11. FO5 non implémentée `[P1, P2 §K]`

### Ce que dit le guide

FO5 (pseudonymisation réversible chiffrée avec Fernet) est décrite en Partie 1
et dans le schéma SQL §G (`pseudonym_mappings`).

### Ce que fait l'implémentation

FO5 est absente. Ni la table `pseudonym_mappings`, ni les routes de
désanonymisation, ni l'usage de `cryptography.fernet` ne sont présents.

### Mise à jour recommandée

Aucune modification du contenu de la FO5 dans le guide — elle reste une
fonctionnalité optionnelle valide. Simplement noter dans les critères
d'évaluation §K :

> FO5 est intentionnellement absente de l'implémentation de référence. Elle
> constitue l'extension la plus exigeante et reste proposée aux groupes
> confirmés.

---

## 12. Nombre de patterns dans l'`InjectionFilter` `[P2 §K F5]`

### Ce que dit le guide

Critère F5 : *InjectionFilter sur ≥ 10 patterns d'injection connus.*

### Ce que fait l'implémentation

15 patterns implémentés (dépasse l'exigence minimale).

### Mise à jour recommandée

Mettre à jour le critère :

> InjectionFilter couvrant au moins 10 patterns d'injection connus. La liste
> de référence en §F en recense 15 ; les groupes peuvent la compléter.

---

## 13. Inconsistance interne : rôle Admin dans le guide `[P2 §D]`

### Ce que dit le guide

La **Partie 1** dit « deux rôles : utilisateur et superviseur ».
Le **§D UML cas d'utilisation** (Partie 2) fait déjà apparaître un acteur
`Admin` (UC7 Métriques détecteurs (dans le Playground), UC8 Gestion utilisateurs).

### Ce que fait l'implémentation

Trois rôles conformes au §D (voir point 3 ci-dessus).

### Mise à jour recommandée

Corriger la Partie 1 (voir point 3) pour aligner les deux parties.

---

## 14. `conftest.py` Windows — workaround asyncio à documenter `[P2 §M]`

### Ce que dit le guide

§M explique `pytest-asyncio` mais ne mentionne pas les particularités
Windows.

### Ce que fait l'implémentation

Le `conftest.py` à la racine contient :

```python
import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
```

Sans cette ligne, `pytest-asyncio` échoue sur Windows avec un
`NotImplementedError` (`ProactorEventLoop` ne supporte pas certaines
opérations attendues par les tests async).

### Mise à jour recommandée

Ajouter en §M.2 une note :

> **Windows uniquement** — `pytest-asyncio` nécessite `SelectorEventLoop`
> sur Windows (le `ProactorEventLoop` par défaut n'implémente pas toutes
> les primitives async utilisées). Ajouter en racine du projet :
>
> ```python
> # conftest.py
> import asyncio, sys
> if sys.platform == "win32":
>     asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
> ```

---

## Récapitulatif des mises à jour recommandées

| Section guide | Nature de l'écart | Priorité |
|---|---|---|
| P1 — Présentation rôles | Ajouter rôle admin | Haute |
| P1 — Stack Python | 3.11+ → 3.12+ | Faible |
| P2 §A — Arborescence | Nouvelles interfaces, routes, client unique | Haute |
| P2 §B — PIIType | DATE → DATE_OF_BIRTH, PASSPORT, UNKNOWN | Haute |
| P2 §C — UML AuditEntry | `injection_attempt_detected` → `injection_attempt` | Moyenne |
| P2 §C — UML UserRole | Ajouter ADMIN, UserPreferences | Haute |
| P2 §E — Séquences | Ajouter `/detect/trace` | Moyenne |
| P2 §F — Contrat JSON | text-first au lieu de positions | Haute |
| P2 §F — OutputVerifier | Critères mis à jour | Haute |
| P2 §F — Juge LLM | Documenter comme approfondissement | Faible |
| P2 §G — Schéma SQL | `injection_attempt`, migration 002, `user_preferences` | Haute |
| P2 §H — Ollama | Client unique configurable par URL | Moyenne |
| P2 §I — Dockerfile | Python 3.13-slim | Faible |
| P2 §K — Critères F5 | ≥10 patterns → ≥10 (15 dans référence) | Faible |
| P2 §K — FO5 | Note absence dans référence | Faible |
| P2 §M — Tests Windows | Ajouter note conftest.py | Moyenne |
| P2 §M.2 — Exemple test | Mettre à jour pour contrat text-first | Haute |
