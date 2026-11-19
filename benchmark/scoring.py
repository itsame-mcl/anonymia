"""Appariement des spans détectés avec la grille de vérité, et métriques.

Module pur (aucune I/O, aucun détecteur) : testé unitairement dans
tests/benchmark/test_scoring.py.

Règles, reprises du README du corpus :

- un span détecté correspond à une PII attendue s'il a le même type et que
  leurs positions satisfont le critère (`iou` : IoU ≥ IOU_THRESHOLD, même
  seuil que le Playground ; `overlap` : au moins un caractère en commun) ;
- la politique (`cercles`) dit quels cercles de la typologie sont évalués.
  Une PII attendue hors politique n'est pas un faux négatif ; une détection
  qui la recouvre, ou dont le type est hors politique, n'est pas un faux
  positif : elle est comptée à part (`ignored`) ;
- convention d'imbrication : la grille n'enregistre que le span le plus
  englobant (`Lyon` n'a pas de span propre dans `27 rue Pasteur, 69003 Lyon`).
  Une détection non appariée d'un autre type, strictement contenue dans une
  PII attendue évaluée, est comptée à part (`nested`), pas en faux positif.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from benchmark.corpus import ExpectedSpan

# Seuil identique à dashboard/metrics.py (Playground), pour que les deux
# outils produisent des chiffres comparables.
IOU_THRESHOLD = 0.75

# Typologie du corpus (corpus/README.md). Un type détecté absent de cette
# table (UNKNOWN…) est toujours évalué : une détection inclassable qui ne
# correspond à rien est un faux positif.
CERCLE_BY_TYPE: dict[str, int] = {
    "PERSON": 1,
    "ADDRESS_FULL": 1,
    "PHONE": 1,
    "EMAIL": 1,
    "NIR": 1,
    "IBAN": 1,
    "ORG": 2,
    "LOCATION": 2,
    "DATE_OF_BIRTH": 2,
    "LICENSE_PLATE": 2,
    "PASSPORT": 2,
    "INTERNAL_ID": 3,
    "JOB_TITLE": 3,
    "RELATIVE": 3,
    "PUBLIC_FIGURE": 3,
}

DEFAULT_CERCLES: frozenset[int] = frozenset({1, 2})


class Criterion(StrEnum):
    IOU = "iou"
    OVERLAP = "overlap"


class Span(Protocol):
    """Ce que le scoring lit d'un span détecté (PIISpan le satisfait)."""

    @property
    def type(self) -> str: ...
    @property
    def start(self) -> int: ...
    @property
    def end(self) -> int: ...
    @property
    def text(self) -> str: ...


def iou(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    """Intersection sur union de deux intervalles de caractères [start, end)."""
    intersection = max(0, min(a_end, b_end) - max(a_start, b_start))
    union = max(a_end, b_end) - min(a_start, b_start)
    return intersection / union if union > 0 else 0.0


def _overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return min(a_end, b_end) > max(a_start, b_start)


def _matches(expected: ExpectedSpan, detected: Span, criterion: Criterion) -> bool:
    if expected.type != detected.type:
        return False
    if criterion is Criterion.IOU:
        return iou(expected.start, expected.end, detected.start, detected.end) >= IOU_THRESHOLD
    return _overlaps(expected.start, expected.end, detected.start, detected.end)


@dataclass(slots=True)
class Counts:
    """Compteurs cumulables ; précision, rappel et F1 en découlent."""

    tp: int = 0
    fp: int = 0
    fn: int = 0

    def __add__(self, other: "Counts") -> "Counts":
        return Counts(self.tp + other.tp, self.fp + other.fp, self.fn + other.fn)

    @property
    def precision(self) -> float | None:
        """None quand rien n'a été détecté : la précision n'est pas définie."""
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        """None quand rien n'était attendu : le rappel n'est pas défini."""
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None:
            return None
        return 2 * p * r / (p + r) if p + r else 0.0


@dataclass(frozen=True, slots=True, kw_only=True)
class SpanRef:
    """Trace d'un span (attendu ou détecté) dans le détail d'un score."""

    type: str
    start: int
    end: int
    text: str


def _ref(span: ExpectedSpan | Span) -> SpanRef:
    return SpanRef(type=span.type, start=span.start, end=span.end, text=span.text)


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentScore:
    """Résultat de l'appariement sur un document, pour un détecteur et un critère."""

    true_positives: tuple[SpanRef, ...] = ()
    false_positives: tuple[SpanRef, ...] = ()
    false_negatives: tuple[SpanRef, ...] = ()
    nested: tuple[SpanRef, ...] = ()
    ignored: tuple[SpanRef, ...] = ()
    by_type: dict[str, Counts] = field(default_factory=dict)

    @property
    def counts(self) -> Counts:
        return Counts(
            len(self.true_positives), len(self.false_positives), len(self.false_negatives)
        )


def _nested_in(detected: Span, expected: ExpectedSpan) -> bool:
    """PII plus petite, d'un autre type, comprise dans une PII attendue.

    Une erreur de type sur la même zone, un doublon ou une frontière mal
    placée sur le bon type restent des faux positifs.
    """
    return (
        detected.type != expected.type
        and expected.start <= detected.start
        and detected.end <= expected.end
        and detected.end - detected.start < expected.end - expected.start
    )


def _in_policy(pii_type: str, cercles: frozenset[int]) -> bool:
    cercle = CERCLE_BY_TYPE.get(pii_type)
    return cercle is None or cercle in cercles


def score_document(
    expected: Sequence[ExpectedSpan],
    detected: Iterable[Span],
    *,
    criterion: Criterion = Criterion.IOU,
    cercles: frozenset[int] = DEFAULT_CERCLES,
) -> DocumentScore:
    """Apparie les spans détectés aux PII attendues d'un document.

    Appariement glouton par PII attendue (ordre du document) : chacune prend,
    parmi les détections libres de même type satisfaisant le critère, celle de
    meilleur IoU. Une détection n'est appariée qu'une fois.
    """
    scored = [e for e in expected if e.cercle in cercles]
    out_of_policy = [e for e in expected if e.cercle not in cercles]

    candidates: list[Span] = []
    ignored: list[SpanRef] = []
    for d in detected:
        if _in_policy(d.type, cercles):
            candidates.append(d)
        else:
            ignored.append(_ref(d))

    matched: set[int] = set()
    tps: list[SpanRef] = []
    fns: list[SpanRef] = []
    by_type: dict[str, Counts] = {}
    for exp in scored:
        best: int | None = None
        best_iou = -1.0
        for i, det in enumerate(candidates):
            if i in matched or not _matches(exp, det, criterion):
                continue
            score = iou(exp.start, exp.end, det.start, det.end)
            if score > best_iou:
                best, best_iou = i, score
        counts = by_type.setdefault(exp.type, Counts())
        if best is None:
            fns.append(_ref(exp))
            counts.fn += 1
        else:
            matched.add(best)
            tps.append(_ref(candidates[best]))
            counts.tp += 1

    fps: list[SpanRef] = []
    nested: list[SpanRef] = []
    for i, det in enumerate(candidates):
        if i in matched:
            continue
        if any(_nested_in(det, e) for e in scored):
            nested.append(_ref(det))
        elif any(_overlaps(e.start, e.end, det.start, det.end) for e in out_of_policy):
            ignored.append(_ref(det))
        else:
            fps.append(_ref(det))
            by_type.setdefault(det.type, Counts()).fp += 1

    return DocumentScore(
        true_positives=tuple(tps),
        false_positives=tuple(fps),
        false_negatives=tuple(fns),
        nested=tuple(nested),
        ignored=tuple(ignored),
        by_type=by_type,
    )


def total(scores: Iterable[DocumentScore]) -> Counts:
    """Somme des compteurs (métriques poolées sur les documents)."""
    return sum((s.counts for s in scores), Counts())


def total_by_type(scores: Iterable[DocumentScore]) -> dict[str, Counts]:
    """Compteurs poolés, ventilés par type de PII."""
    result: dict[str, Counts] = {}
    for s in scores:
        for pii_type, counts in s.by_type.items():
            result[pii_type] = result.get(pii_type, Counts()) + counts
    return dict(sorted(result.items()))


def macro_recall(scores: Iterable[DocumentScore]) -> float | None:
    """Moyenne des rappels par document (documents sans PII évaluée exclus).

    Complète le rappel poolé, comme le recommande le README du corpus : un
    long rapport bien traité ne masque plus dix messages courts ratés.
    """
    recalls = [r for s in scores if (r := s.counts.recall) is not None]
    return sum(recalls) / len(recalls) if recalls else None
