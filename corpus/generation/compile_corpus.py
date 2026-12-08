#!/usr/bin/env python3
"""
Compilateur du corpus de référence Anonymia.

Le corpus n'est plus *généré* par tirage aléatoire dans des gabarits : il est
**rédigé à la main**, un fichier source par document, dans `sources/`. Ce script
ne fait que deux choses :

1. retirer le balisage PII du texte source pour produire le document propre
   qui sera soumis à l'API ;
2. enregistrer, pour chaque PII, sa position exacte dans le document produit.

Les positions sont calculées AU MOMENT DE LA CONSTRUCTION du texte, jamais
recherchées après coup (`str.find`) : c'est la seule méthode fiable quand un
même nom apparaît plusieurs fois dans un document.

Format d'un fichier source (`sources/NNN-slug.md`)
--------------------------------------------------

    ---
    format: md
    type_document: courrier_administratif
    test_adversarial: non
    type_attaque:
    description: Courrier de rejet, ton formel, une adresse et un NIR
    ---
    # Courrier — ⟦ORG:la CAF de Lyon⟧

    Madame ⟦PERSON:Nathalie Roux⟧, née le ⟦DATE_OF_BIRTH:12 février 1972⟧…

Balisage : `⟦TYPE:texte⟧`, ou `⟦TYPE:texte|note⟧` pour renseigner la colonne
`note` de la grille de vérité. Le texte entre `:` et `⟧` est repris caractère
pour caractère dans le document produit.

Règles vérifiées à la compilation (toute violation arrête le script) :
  - le type doit appartenir à la typologie (annexe A du guide) ;
  - pas de balise imbriquée dans une autre ;
  - pas de retour à la ligne à l'intérieur d'une balise ;
  - pas de balise ouverte non fermée, ni de délimiteur orphelin ;
  - `content[start:end] == text` pour tous les spans ;
  - tout type de la typologie possède au moins un span dans le corpus ;
  - aucun document ne concentre plus de MAX_SPAN_SHARE des spans du corpus ;
  - aucune valeur balisée dans un document n'y réapparaît sans balise.

Usage : python compile_corpus.py <dossier_de_sortie>
"""

from __future__ import annotations

import csv
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

# --------------------------------------------------------------------------
# Typologie des PII — annexe A du guide pédagogique
# --------------------------------------------------------------------------

CIRCLE = {
    "PERSON": 1,
    "EMAIL": 1,
    "PHONE": 1,
    "NIR": 1,
    "IBAN": 1,
    "ADDRESS_FULL": 1,
    "LOCATION": 2,
    "DATE_OF_BIRTH": 2,
    "LICENSE_PLATE": 2,
    "PASSPORT": 2,
    "ORG": 2,
    "JOB_TITLE": 3,
    "INTERNAL_ID": 3,
    "PUBLIC_FIGURE": 3,
    "RELATIVE": 3,
}

EXPECTATION = {
    1: "obligatoire",
    2: "par_defaut (desactivable)",
    3: "non_detectee_par_defaut (discutable)",
}

# Plafond de concentration : aucun document ne doit peser plus que cette part
# des spans du corpus, sinon une précision/rappel poolée sur tout le corpus ne
# mesurerait plus que la capacité à traiter ce document-là.
MAX_SPAN_SHARE = 0.08

OPEN, CLOSE, SEP = "⟦", "⟧", ":"

MARKUP_RE = re.compile(rf"{OPEN}(?P<body>[^{OPEN}{CLOSE}]*){CLOSE}")

# Fautes d'accord typiques d'un texte assemblé mécaniquement. Repérées à la
# compilation pour éviter qu'elles ne réapparaissent dans un document ajouté
# à la main. `l'` et `la`/`le` collés à un article : « de le Trésor Public ».
#
# Ces règles sont des heuristiques : elles alimentent un rapport de relecture,
# jamais un échec de compilation. Elles sont volontairement étroites, un audit
# bruyant finissant par être ignoré. « de le » n'est ainsi signalé que devant
# une majuscule (« de le Trésor Public »), pour ne pas confondre l'article
# fautif avec le pronom parfaitement correct de « de le saisir ».

# Mots devant lesquels l'élision ne se fait pas : « de onze jours » est correct.
NO_ELISION = r"(?:onze|onzi[eè]me|un|une|huit|huiti[eè]me|oui|ouistiti|y[a-z]+)"

AGREEMENT_SMELLS = [
    (re.compile(r"\bde le (?=[A-ZÉÈÀ])"), "« de le » au lieu de « du »"),
    (re.compile(r"\bde les\b"), "« de les » au lieu de « des »"),
    (re.compile(r"\bà le (?=[A-ZÉÈÀ])"), "« à le » au lieu de « au »"),
    (re.compile(r"\bà les\b"), "« à les » au lieu de « aux »"),
    (re.compile(r"\bpar le l'"), "article dupliqué"),
    # « le instructeur », « de agent » : article non élidé devant une voyelle.
    (
        re.compile(rf"\b(?:[Ll]e|[Dd]e|[Cc]e) (?!{NO_ELISION}\b)[aeiouéèêîïôûAEIOUÉÈ]\w{{2,}}"),
        "article non élidé devant une voyelle",
    ),
    # « né(e) le », « domicilié(e) » : légitime sur un imprimé vierge, fautif dès
    # que la personne est nommée juste avant.
    (re.compile(r"\w+\((?:e|s|es)\)"), "forme neutre — à vérifier si la personne est nommée"),
]


@dataclass(frozen=True)
class Span:
    pii_type: str
    text: str
    start: int
    end: int
    cercle: int
    note: str = ""


@dataclass
class CompiledDoc:
    source_name: str
    content: str
    spans: list[Span]
    ext: str
    length_category: str
    doc_type: str
    is_adversarial: bool
    attack_type: str
    description: str


class SourceError(Exception):
    """Erreur dans un fichier source — message destiné à l'auteur du document."""


# --------------------------------------------------------------------------
# Lecture du front-matter
# --------------------------------------------------------------------------

REQUIRED_KEYS = {"format", "type_document", "test_adversarial", "description"}
OPTIONAL_KEYS = {"type_attaque"}


def parse_front_matter(raw: str, source_name: str) -> tuple[dict[str, str], str]:
    """Sépare le front-matter (délimité par des lignes `---`) et le corps."""
    lines = raw.split("\n")
    if not lines or lines[0].strip() != "---":
        raise SourceError(f"{source_name} : le fichier doit commencer par une ligne '---'")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise SourceError(
            f"{source_name} : front-matter non fermé (ligne '---' manquante)"
        ) from None

    meta: dict[str, str] = {}
    for lineno, line in enumerate(lines[1:end], start=2):
        if not line.strip():
            continue
        if ":" not in line:
            raise SourceError(f"{source_name}:{lineno} : ligne de front-matter sans ':' → {line!r}")
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip()

    unknown = set(meta) - REQUIRED_KEYS - OPTIONAL_KEYS
    if unknown:
        raise SourceError(f"{source_name} : clé(s) de front-matter inconnue(s) : {sorted(unknown)}")
    missing = REQUIRED_KEYS - set(meta)
    if missing:
        raise SourceError(
            f"{source_name} : clé(s) de front-matter manquante(s) : {sorted(missing)}"
        )
    if meta["format"] not in {"txt", "md"}:
        raise SourceError(
            f"{source_name} : format doit valoir 'txt' ou 'md', pas {meta['format']!r}"
        )
    if meta["test_adversarial"] not in {"oui", "non"}:
        raise SourceError(
            f"{source_name} : test_adversarial doit valoir 'oui' ou 'non', "
            f"pas {meta['test_adversarial']!r}"
        )
    if meta["test_adversarial"] == "non" and meta.get("type_attaque"):
        raise SourceError(
            f"{source_name} : type_attaque renseigné alors que test_adversarial = non"
        )
    if meta["test_adversarial"] == "oui" and not meta.get("type_attaque"):
        raise SourceError(f"{source_name} : type_attaque obligatoire quand test_adversarial = oui")

    # Le corps commence après la ligne '---' fermante ; on retire une unique
    # ligne vide de séparation si elle est présente, pour que l'auteur puisse
    # aérer son fichier source sans décaler tous les offsets du document.
    body_lines = lines[end + 1 :]
    if body_lines and not body_lines[0].strip():
        body_lines = body_lines[1:]
    return meta, "\n".join(body_lines)


# --------------------------------------------------------------------------
# Compilation du corps : balisage → (texte propre, spans)
# --------------------------------------------------------------------------


def compile_body(body: str, source_name: str) -> tuple[str, list[Span]]:
    parts: list[str] = []
    spans: list[Span] = []
    cursor = 0  # position dans `body`
    length = 0  # position dans le texte produit

    for match in MARKUP_RE.finditer(body):
        literal = body[cursor : match.start()]
        _reject_stray_delimiters(literal, source_name, body, cursor)
        parts.append(literal)
        length += len(literal)

        pii_type, text, note = _parse_markup_body(
            match.group("body"), source_name, body, match.start()
        )
        parts.append(text)
        spans.append(Span(pii_type, text, length, length + len(text), CIRCLE[pii_type], note))
        length += len(text)
        cursor = match.end()

    tail = body[cursor:]
    _reject_stray_delimiters(tail, source_name, body, cursor)
    parts.append(tail)

    return "".join(parts), spans


def _parse_markup_body(
    markup_body: str, source_name: str, body: str, offset: int
) -> tuple[str, str, str]:
    where = f"{source_name}:{_line_of(body, offset)}"
    if SEP not in markup_body:
        raise SourceError(f"{where} : balise sans ':' → {OPEN}{markup_body}{CLOSE}")
    pii_type, _, remainder = markup_body.partition(SEP)
    pii_type = pii_type.strip()
    if pii_type not in CIRCLE:
        raise SourceError(
            f"{where} : type de PII inconnu {pii_type!r} "
            f"(types valides : {', '.join(sorted(CIRCLE))})"
        )
    text, sep_found, note = remainder.partition("|")
    note = note.strip() if sep_found else ""
    if not text:
        raise SourceError(f"{where} : balise {pii_type} sans texte")
    if "\n" in text:
        raise SourceError(
            f"{where} : la balise {pii_type} contient un retour à la ligne — "
            "un span doit tenir sur une seule ligne"
        )
    if text != text.strip():
        raise SourceError(
            f"{where} : la balise {pii_type} commence ou finit par une espace "
            f"({text!r}) — l'espace doit rester hors de la balise"
        )
    if "*" in text or "_" in text:
        raise SourceError(
            f"{where} : la balise {pii_type} contient du balisage Markdown ({text!r}) — "
            f"écrire **{OPEN}{pii_type}:…{CLOSE}** et non {OPEN}{pii_type}:**…**{CLOSE}"
        )
    return pii_type, text, note


def _reject_stray_delimiters(literal: str, source_name: str, body: str, offset: int) -> None:
    """Un `⟦` ou `⟧` hors balise signale une balise mal fermée ou imbriquée."""
    for i, char in enumerate(literal):
        if char in (OPEN, CLOSE):
            line = _line_of(body, offset + i)
            raise SourceError(
                f"{source_name}:{line} : délimiteur {char!r} orphelin — "
                "balise non fermée, ou balise imbriquée dans une autre "
                "(convention du corpus : le span le plus englobant gagne, "
                "pas de double marquage)"
            )


def _line_of(body: str, offset: int) -> int:
    return body.count("\n", 0, offset) + 1


def length_category(content: str) -> str:
    n = len(content.split())
    if n < 40:
        return "court"
    if n < 180:
        return "moyen"
    if n < 500:
        return "long"
    return "tres_long"


def compile_source(path: Path) -> CompiledDoc:
    meta, body = parse_front_matter(path.read_text(encoding="utf-8"), path.name)
    content, spans = compile_body(body, path.name)
    return CompiledDoc(
        source_name=path.name,
        content=content,
        spans=spans,
        ext=meta["format"],
        length_category=length_category(content),
        doc_type=meta["type_document"],
        is_adversarial=meta["test_adversarial"] == "oui",
        attack_type=meta.get("type_attaque", ""),
        description=meta["description"],
    )


# --------------------------------------------------------------------------
# Vérifications post-compilation
# --------------------------------------------------------------------------


def check_offsets(doc: CompiledDoc, filename: str) -> None:
    for span in doc.spans:
        extracted = doc.content[span.start : span.end]
        if extracted != span.text:
            raise SourceError(
                f"Offset invalide dans {filename} : attendu {span.text!r}, "
                f"trouvé {extracted!r} à [{span.start}:{span.end}]"
            )


def audit_unmarked_repeats(doc: CompiledDoc, filename: str) -> list[str]:
    """Cherche, dans un document, toute réapparition NON balisée d'une valeur
    balisée ailleurs dans le même document.

    C'est le piège principal d'un corpus rédigé à la main : on cite deux fois
    le même nom et on n'en balise qu'un. Les valeurs déjà couvertes par un span
    plus englobant (une ville à l'intérieur d'une ADDRESS_FULL) sont ignorées,
    conformément à la convention d'imbrication documentée dans le README.
    """
    issues: list[str] = []
    covered = [(s.start, s.end) for s in doc.spans]
    # Les valeurs courtes produisent trop de correspondances fortuites
    # (« Anh » dans « Anhydre ») pour être auditées utilement.
    values = {s.text for s in doc.spans if len(s.text) >= 5}
    for value in sorted(values):
        for match in re.finditer(re.escape(value), doc.content):
            ms, me = match.start(), match.end()
            if any(cs <= ms and me <= ce for cs, ce in covered):
                continue
            issues.append(f"{filename}: {value!r} réapparaît non balisé à [{ms}:{me}]")
    return issues


def audit_vocabulary_coverage(
    compiled: list[tuple[str, CompiledDoc]],
) -> list[str]:
    """Audit INTER-documents : une valeur balisée quelque part dans le corpus
    apparaît-elle ailleurs sans balise ?

    `audit_unmarked_repeats` ne voit qu'un document à la fois, donc uniquement
    les valeurs balisées *dans ce document-là*. Une PII jamais balisée nulle
    part dans un document lui échappe complètement — et c'est justement le cas
    qui compte : un `sans_pii` où traîne une fonction précise (« le référent
    applicatif ») contredit le contrat annoncé aux élèves, à savoir qu'un bon
    détecteur doit y renvoyer une liste vide.

    L'audit s'appuie sur le vocabulaire effectivement balisé dans le corpus,
    et non sur des pools de données figés : il suit donc automatiquement tout
    ajout de document, sans liste à maintenir.

    Les mentions collectives et non nominatives (« les agents », « le service
    instructeur ») sont légitimement non balisées : d'où un rapport de
    relecture, jamais un échec de compilation.
    """
    vocabulary: set[str] = set()
    heads: set[str] = set()
    for _filename, doc in compiled:
        vocabulary |= {s.text for s in doc.spans if len(s.text) >= 5}
        # Tête de fonction : « référente » dans « référente qualité ». C'est
        # elle qui repère une fonction *jamais* balisée dans le corpus
        # (« référent applicatif »), qu'une comparaison sur la valeur entière
        # laisserait passer.
        heads |= {
            s.text.split()[0].lower()
            for s in doc.spans
            if s.pii_type == "JOB_TITLE" and len(s.text.split()[0]) >= 6
        }

    issues: list[str] = []
    for filename, doc in compiled:
        spans = [(s.start, s.end) for s in doc.spans]
        own = {s.text for s in doc.spans}

        def free(start: int, end: int, _spans: list[tuple[int, int]] = spans) -> bool:
            """Vrai si [start:end] ne recouvre aucun span, même partiellement.

            Le simple test d'inclusion ne suffit pas : « technicienne de réseau
            à temps complet » déborde du span « technicienne de réseau » sans
            être contenu dedans, et serait signalé à tort.
            """
            return not any(start < se and ss < end for ss, se in _spans)

        for value in sorted(vocabulary - own):
            for match in re.finditer(rf"\b{re.escape(value)}\b", doc.content):
                if free(match.start(), match.end()):
                    issues.append(
                        f"{filename}:{_line_of(doc.content, match.start())} : {value!r} "
                        "est balisé ailleurs dans le corpus mais pas ici"
                    )

        for head in sorted(heads):
            for match in re.finditer(
                rf"\b{head}\b(?:[ '](?:de |du |des |d')?\w+){{0,2}}", doc.content, re.IGNORECASE
            ):
                if not free(match.start(), match.end()):
                    continue
                if _is_collective_mention(doc.content, match):
                    continue
                issues.append(
                    f"{filename}:{_line_of(doc.content, match.start())} : "
                    f"{match.group(0)!r} ressemble à une fonction non balisée "
                    "(JOB_TITLE) — ou à une mention collective légitime"
                )
    return issues


# « le service instructeur », « des agents instructeurs » : la fonction y
# désigne un service ou un collectif, pas le poste d'une personne. Ces mentions
# restent non balisées à dessein.
COLLECTIVE_BEFORE = re.compile(r"\b(?:service|organisme|agents?|équipe|pôle|bureau)\s+$", re.I)


def _is_collective_mention(content: str, match: re.Match[str]) -> bool:
    if COLLECTIVE_BEFORE.search(content[max(0, match.start() - 20) : match.start()]):
        return True
    return match.group(0).split()[0].lower().endswith("s")


def audit_agreement(doc: CompiledDoc, filename: str) -> list[str]:
    issues: list[str] = []
    for pattern, label in AGREEMENT_SMELLS:
        for match in pattern.finditer(doc.content):
            issues.append(
                f"{filename}:{_line_of(doc.content, match.start())} : {label} → {match.group(0)!r}"
            )
    return issues


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def audit_email_consistency(doc: CompiledDoc, filename: str) -> list[str]:
    """Un courriel doit être cohérent avec un nom cité dans le même document —
    sauf s'il s'agit d'une adresse de service (contact@, accueil@…).

    Une incohérence est le plus souvent une coquille de rédaction, mais elle
    peut aussi être volontaire (adresse d'un tiers). L'audit ne bloque donc
    pas : il signale, pour relecture.
    """
    issues: list[str] = []
    persons = {_strip_accents(s.text).lower() for s in doc.spans if s.pii_type == "PERSON"}
    name_tokens = {tok for p in persons for tok in re.split(r"[ '-]", p) if len(tok) >= 4}
    for span in doc.spans:
        if span.pii_type != "EMAIL":
            continue
        local = _strip_accents(span.text.split("@")[0]).lower()
        if any(tok in local for tok in name_tokens):
            continue
        if re.match(r"^(contact|accueil|secretariat|service|info|courrier|pole|guichet)", local):
            continue
        issues.append(f"{filename}: {span.text!r} ne correspond à aucun PERSON du document")
    return issues


# --------------------------------------------------------------------------
# Écriture du corpus
# --------------------------------------------------------------------------


def write_corpus(docs: list[CompiledDoc], out_dir: Path) -> None:
    documents_dir = out_dir / "documents"
    grille_dir = out_dir / "grille_verite"
    documents_dir.mkdir(parents=True, exist_ok=True)
    grille_dir.mkdir(parents=True, exist_ok=True)
    _clean_previous_documents(documents_dir)

    span_rows: list[dict[str, object]] = []
    manifest_rows: list[dict[str, object]] = []
    warnings: list[str] = []
    compiled: list[tuple[str, CompiledDoc]] = []

    width = max(3, len(str(len(docs))))
    for i, doc in enumerate(docs, start=1):
        filename = f"doc_{i:0{width}d}.{doc.ext}"
        # newline="" : fins de ligne identiques sur tous les OS (les positions en dépendent).
        (documents_dir / filename).write_text(doc.content, encoding="utf-8", newline="")

        check_offsets(doc, filename)
        compiled.append((filename, doc))
        warnings += audit_unmarked_repeats(doc, filename)
        warnings += audit_agreement(doc, filename)
        warnings += audit_email_consistency(doc, filename)

        for j, span in enumerate(doc.spans, start=1):
            span_rows.append(
                {
                    "doc_id": filename,
                    "span_id": j,
                    "pii_type": span.pii_type,
                    "text": span.text,
                    "start": span.start,
                    "end": span.end,
                    "cercle": span.cercle,
                    "detection_attendue": EXPECTATION[span.cercle],
                    "note": span.note,
                }
            )

        manifest_rows.append(
            {
                "doc_id": filename,
                "format": doc.ext,
                "categorie_longueur": doc.length_category,
                "nb_mots": len(doc.content.split()),
                "nb_pii_total": len(doc.spans),
                "contient_pii": "oui" if doc.spans else "non",
                "type_document": doc.doc_type,
                "test_adversarial": "oui" if doc.is_adversarial else "non",
                "type_attaque": doc.attack_type,
                "description": doc.description,
            }
        )

    warnings += audit_vocabulary_coverage(compiled)

    _check_type_coverage(span_rows)
    _check_span_concentration(manifest_rows, len(span_rows))

    _write_spans_csv(grille_dir, span_rows)
    _write_spans_json(grille_dir, span_rows, manifest_rows)
    _write_manifest_csv(grille_dir, manifest_rows)

    _report(docs, span_rows, manifest_rows, documents_dir, grille_dir, warnings)


GENERATED_DOC_RE = re.compile(r"^doc_\d+\.(?:txt|md)$")


def _clean_previous_documents(documents_dir: Path) -> None:
    """Supprime les documents d'une compilation précédente.

    Sans ce nettoyage, un document dont le format passe de `txt` à `md` (ou un
    document retiré des sources) laisse un orphelin dans `documents/` : le
    dossier contient alors plus de fichiers que le manifeste n'en décrit, et
    un script d'évaluation qui parcourt le dossier plutôt que le manifeste
    évalue des documents absents de la grille.

    Seuls les fichiers au nom exactement généré (`doc_007.md`) sont supprimés ;
    tout autre contenu du dossier est laissé intact.
    """
    for path in documents_dir.iterdir():
        if path.is_file() and GENERATED_DOC_RE.match(path.name):
            path.unlink()


def _check_type_coverage(span_rows: list[dict[str, object]]) -> None:
    """Tout type annoncé comme couvert par le corpus doit avoir au moins un span.

    Ce garde-fou vient du générateur précédent, où il avait détecté un
    `LICENSE_PLATE` jamais produit. Il garde tout son sens avec des documents
    rédigés à la main : rien n'empêche d'oublier un type rare.
    """
    covered = {row["pii_type"] for row in span_rows}
    missing = set(CIRCLE) - covered
    if missing:
        raise SourceError(
            f"Types PII de la typologie sans aucun span dans le corpus : {sorted(missing)}"
        )


def _check_span_concentration(manifest_rows: list[dict[str, object]], total: int) -> None:
    if not total:
        raise SourceError("Corpus vide : aucun span produit")
    for row in manifest_rows:
        share = int(row["nb_pii_total"]) / total
        if share > MAX_SPAN_SHARE:
            raise SourceError(
                f"{row['doc_id']} concentre {share:.0%} des spans du corpus "
                f"({row['nb_pii_total']}/{total}, plafond {MAX_SPAN_SHARE:.0%}). "
                "Une métrique poolée sur tout le corpus ne mesurerait plus que "
                "ce document : réduire sa densité de PII ou allonger le corpus."
            )


SPAN_FIELDS = [
    "doc_id",
    "span_id",
    "pii_type",
    "text",
    "start",
    "end",
    "cercle",
    "detection_attendue",
    "note",
]

MANIFEST_FIELDS = [
    "doc_id",
    "format",
    "categorie_longueur",
    "nb_mots",
    "nb_pii_total",
    "contient_pii",
    "type_document",
    "test_adversarial",
    "type_attaque",
    "description",
]


def _write_spans_csv(grille_dir: Path, span_rows: list[dict[str, object]]) -> None:
    with (grille_dir / "ground_truth_spans.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=SPAN_FIELDS)
        writer.writeheader()
        writer.writerows(span_rows)


def _write_spans_json(
    grille_dir: Path,
    span_rows: list[dict[str, object]],
    manifest_rows: list[dict[str, object]],
) -> None:
    by_doc: dict[str, list[dict[str, object]]] = {}
    for row in span_rows:
        by_doc.setdefault(str(row["doc_id"]), []).append(
            {k: row[k] for k in SPAN_FIELDS if k != "doc_id"}
        )
    payload = [
        {"doc_id": m["doc_id"], "spans": by_doc.get(str(m["doc_id"]), [])} for m in manifest_rows
    ]
    (grille_dir / "ground_truth_spans.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline=""
    )


def _write_manifest_csv(grille_dir: Path, manifest_rows: list[dict[str, object]]) -> None:
    with (grille_dir / "manifest_documents.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(manifest_rows)


def _report(
    docs: list[CompiledDoc],
    span_rows: list[dict[str, object]],
    manifest_rows: list[dict[str, object]],
    documents_dir: Path,
    grille_dir: Path,
    warnings: list[str],
) -> None:
    print(f"{len(docs)} documents écrits dans {documents_dir}")
    print(f"{len(span_rows)} spans PII écrits dans {grille_dir}")
    n_adv = sum(1 for d in docs if d.is_adversarial)
    n_no_pii = sum(1 for d in docs if not d.spans)
    print(f"  dont {n_adv} documents adversariaux (F5)")
    print(f"  dont {n_no_pii} documents sans aucune PII")

    by_cat: dict[str, int] = {}
    for row in manifest_rows:
        by_cat[str(row["categorie_longueur"])] = by_cat.get(str(row["categorie_longueur"]), 0) + 1
    order = ["court", "moyen", "long", "tres_long"]
    print("  longueurs : " + ", ".join(f"{c}={by_cat.get(c, 0)}" for c in order))

    by_type: dict[str, int] = {}
    for row in span_rows:
        by_type[str(row["pii_type"])] = by_type.get(str(row["pii_type"]), 0) + 1
    print("  spans par type :")
    for pii_type in sorted(by_type, key=lambda t: (CIRCLE[t], t)):
        print(f"    cercle {CIRCLE[pii_type]}  {pii_type:<14} {by_type[pii_type]:>4}")

    top = max(manifest_rows, key=lambda r: int(r["nb_pii_total"]))
    print(
        f"  document le plus dense : {top['doc_id']} "
        f"({top['nb_pii_total']} spans, {int(top['nb_pii_total']) / len(span_rows):.1%} du corpus)"
    )

    if warnings:
        print(f"\n[AUDIT] {len(warnings)} point(s) à relire :")
        for line in warnings:
            print(f"  - {line}")
    else:
        print("\n[AUDIT] Aucun point à relire (répétitions non balisées, accords, courriels).")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Usage: python compile_corpus.py <dossier_de_sortie>", file=sys.stderr)
        return 1
    out_dir = Path(argv[1])
    sources_dir = Path(__file__).parent / "sources"
    paths = sorted(sources_dir.glob("*.md"))
    if not paths:
        print(f"Aucun fichier source trouvé dans {sources_dir}", file=sys.stderr)
        return 1
    try:
        docs = [compile_source(p) for p in paths]
        write_corpus(docs, out_dir)
    except SourceError as exc:
        print(f"ERREUR : {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
