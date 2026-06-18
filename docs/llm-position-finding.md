# Pourquoi le LLM ne doit pas calculer les positions des PII

> **Statut :** Décision validée en usage réel (juin 2026).  
> Ce document complète et corrige l'approche décrite dans le guide pédagogique
> pour la fonctionnalité F2 (détection multi-détecteurs).

---

## Le problème initial

La conception originale du `LLMDetector` demandait au modèle de retourner des
positions de caractères pour chaque PII détectée :

```json
{
  "spans": [
    {"start": 3, "end": 20, "type": "PERSON"},
    {"start": 120, "end": 129, "type": "LICENSE_PLATE"}
  ]
}
```

Cette approche semblait naturelle : le modèle voit le texte, identifie les PII,
et indique où elles se trouvent.

---

## Ce qui se passe réellement

Sur le texte suivant :

```
M. Gontrand Théodule, né le 12/05/1987 à Cherbourg (50) nous déclare avoir été
victime du vol d'un véhicule immatriculé CD-416-TR survenu le lundi 15 juin 2026
à 17h20 au 52 Rue de l'Eglise, sur la commune de Cahors.
```

Le LLM (Gemma 4) retournait :

| PII | Position retournée | Texte extrait | Position correcte |
|-----|-------------------|---------------|-------------------|
| PERSON | [3:22] | `'Gontrand Théodule, '` | [3:20] |
| DATE_OF_BIRTH | [32:42] | `'5/1987 à C'` | [28:38] |
| LOCATION | [46:54] | `'ourg (50'` | [41:50] |
| LICENSE_PLATE | [103:114] | `'cule immatri'` | [120:129] |

Le résultat anonymisé était :

```
M. [PERSON_1]é le 12/05[DATE_OF_BIRTH_1]erbo[LOCATION_1]... véhi[LICENSE_PLATE_1]culé ...
```

---

## Pourquoi les positions sont fausses

### Les LLMs traitent des tokens, pas des caractères

Les modèles de langage découpent le texte en **sous-mots** (algorithme BPE ou
SentencePiece) avant de le traiter. Par exemple, Gemma 4 peut tokeniser
`"Théodule"` comme `["Th", "é", "od", "ule"]` ou `["T", "héodule"]` selon le
contexte. Le modèle opère entièrement dans cet espace de tokens.

Quand on lui demande des positions de **caractères**, il doit convertir des
positions de tokens en caractères — une tâche de comptage mécanique qu'il n'a
jamais appris à faire et pour laquelle il n'a aucun mécanisme interne fiable.

### Les caractères accentués aggravent le problème

En UTF-8, `é` et `à` occupent **2 octets** mais comptent pour **1 caractère**
Python. Selon comment le modèle a internalisé l'encodage lors de son
entraînement, il peut confondre octets et caractères, ou voir les accents comme
des entités séparées. L'erreur s'accumule à chaque caractère accentué, mais pas
de façon prévisible ni uniforme.

Pour `CD-416-TR`, apparu au caractère 120 dans le texte, 8 caractères accentués
le précèdent. Le modèle a signalé la position 103, soit un décalage de −17 qui
ne correspond à aucune règle d'encodage simple.

### Ce n'est pas un bug du modèle — c'est une mauvaise question

Demander des positions précises à un LLM, c'est comme demander à un expert
en droit d'effectuer une soustraction de grandes matrices. Il peut éventuellement
y arriver, mais ce n'est pas là que réside sa valeur ajoutée, et il fera des
erreurs.

---

## La solution : séparer les responsabilités

Le nouveau schéma demande au LLM ce qu'il sait faire — **identifier le texte** :

```json
{
  "spans": [
    {"text": "Gontrand Théodule", "type": "PERSON"},
    {"text": "12/05/1987", "type": "DATE_OF_BIRTH"},
    {"text": "CD-416-TR", "type": "LICENSE_PLATE"}
  ]
}
```

L'`OutputVerifier` fait ce que Python sait faire — **trouver la position** :

```python
for match in re.finditer(re.escape(text_value), content):
    candidates.append((match.start(), match.end(), text_value, pii_type))
```

### Résultat avec la même phrase

```
M. [PERSON_1], né le [DATE_OF_BIRTH_1] à [LOCATION_1] (50) nous déclare avoir été
victime du vol d'un véhicule immatriculé [LICENSE_PLATE_1] survenu le lundi 15 juin
2026 à 17h20 au [ADDRESS_FULL_1], sur la commune de [LOCATION_2].
```

Toutes les positions sont exactes (✓ vérifié par `content[start:end] == text`).

---

## Bénéfices supplémentaires

**Rejet automatique des hallucinations.** Si le LLM invente un texte absent du
document, `re.finditer` ne trouve rien et le span est rejeté — sans aucune
vérification supplémentaire. L'`OutputVerifier` devient ainsi un garde-fou
contre l'invention de PII fictives.

**Détection de toutes les occurrences.** Si le même nom apparaît deux fois dans
le document, `re.finditer` trouve les deux occurrences à partir d'un seul span
retourné par le LLM.

**Robustesse multi-langue.** La solution fonctionne identiquement pour du
français, de l'arabe, du japonais ou tout autre script — le LLM retourne la
chaîne telle quelle, Python la retrouve exactement.

---

## Leçon de conception

> **Principe :** ne pas demander à un outil ce qu'il ne peut pas faire
> de façon fiable. Identifier QUOI est une PII → LLM. Trouver OÙ elle
> se trouve → Python.

Ce principe est applicable à toute intégration LLM qui nécessite des références
précises à des positions, des numéros de ligne, des indices ou des offsets dans
un texte source.

---

## Impact sur le guide pédagogique

La section F2 du guide pédagogique décrit le schéma `{"start", "end", "type"}`.
Ce schéma doit être remplacé par `{"text", "type"}` dans toute future version
du guide. Le reste de l'architecture (InjectionFilter, OutputVerifier,
DetectionService) est inchangé.

Les tests adversariaux (annexe F) restent valables : le test de rejet des
données invalides porte maintenant sur un texte absent du document plutôt que
sur un offset hors limites, ce qui est sémantiquement plus proche de ce qu'un
attaquant pourrait tenter (faire inventer des PII au modèle).
