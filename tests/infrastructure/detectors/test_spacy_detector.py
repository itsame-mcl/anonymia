"""Tests unitaires de SpacyDetector.

Le modèle spaCy est remplacé par un callable factice qui renvoie un
objet Doc minimal — les tests n'ont pas besoin que fr_core_news_lg
soit installé pour passer.

Convention de nommage des fixtures :
  _make_nlp(entities)  → callable simulant spacy.load().
  _ent(text, label, start_char, end_char) → entité nommée factice.
"""

import pytest

from anonymia.infrastructure.detectors.spacy_detector import (
    SPACY_DEFAULT_CONFIDENCE,
    SpacyDetector,
    load_spacy_model,
)
from anonymia.service.entities.pii import PIIType

# ── Helpers de mock ───────────────────────────────────────────────────────────


class _FakeEnt:
    """Imite spacy.tokens.Span (champs utilisés par SpacyDetector)."""

    def __init__(self, text: str, label_: str, start_char: int, end_char: int) -> None:
        self.text = text
        self.label_ = label_
        self.start_char = start_char
        self.end_char = end_char


class _FakeDoc:
    def __init__(self, ents: list[_FakeEnt]) -> None:
        self.ents = ents


def _make_nlp(*ents: _FakeEnt):
    """Retourne un callable imitant un modèle spaCy."""
    doc = _FakeDoc(list(ents))
    return lambda text: doc


# ── Tests de base ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_empty_content_returns_no_spans() -> None:
    detector = SpacyDetector(nlp=_make_nlp())
    assert await detector.detect("") == []


@pytest.mark.asyncio
async def test_name_is_spacy() -> None:
    detector = SpacyDetector(nlp=_make_nlp())
    assert detector.name() == "spacy"


# ── Mapping des labels ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_per_mapped_to_person() -> None:
    ent = _FakeEnt("Pierre Dupont", "PER", 0, 13)
    detector = SpacyDetector(nlp=_make_nlp(ent))
    spans = await detector.detect("Pierre Dupont habite Lyon.")
    assert len(spans) == 1
    assert spans[0].type == PIIType.PERSON
    assert spans[0].text == "Pierre Dupont"
    assert spans[0].start == 0
    assert spans[0].end == 13
    assert spans[0].detector_name == "spacy"


@pytest.mark.asyncio
async def test_loc_mapped_to_location() -> None:
    ent = _FakeEnt("Lyon", "LOC", 21, 25)
    detector = SpacyDetector(nlp=_make_nlp(ent))
    spans = await detector.detect("Pierre Dupont habite Lyon.")
    assert len(spans) == 1
    assert spans[0].type == PIIType.LOCATION


@pytest.mark.asyncio
async def test_org_mapped_to_org() -> None:
    ent = _FakeEnt("INSEE", "ORG", 3, 8)
    detector = SpacyDetector(nlp=_make_nlp(ent))
    spans = await detector.detect("L'INSEE publie des données.")
    assert len(spans) == 1
    assert spans[0].type == PIIType.ORG


@pytest.mark.asyncio
async def test_misc_mapped_to_unknown() -> None:
    """MISC est conservé comme UNKNOWN — visible dans la trace, non anonymisé."""
    ent = _FakeEnt("Noël", "MISC", 0, 4)
    detector = SpacyDetector(nlp=_make_nlp(ent))
    spans = await detector.detect("Noël approche.")
    assert len(spans) == 1
    assert spans[0].type == PIIType.UNKNOWN


@pytest.mark.asyncio
async def test_unknown_spacy_label_ignored() -> None:
    """Un label non référencé dans _LABEL_MAP est silencieusement ignoré."""
    ent = _FakeEnt("quelque chose", "CARDINAL", 0, 13)
    detector = SpacyDetector(nlp=_make_nlp(ent))
    spans = await detector.detect("quelque chose")
    assert spans == []


# ── Confiance ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_confidence_uses_default_constant() -> None:
    ent = _FakeEnt("Lyon", "LOC", 0, 4)
    detector = SpacyDetector(nlp=_make_nlp(ent))
    spans = await detector.detect("Lyon")
    assert spans[0].confidence == SPACY_DEFAULT_CONFIDENCE


@pytest.mark.asyncio
async def test_confidence_overridable_at_construction() -> None:
    ent = _FakeEnt("Lyon", "LOC", 0, 4)
    detector = SpacyDetector(nlp=_make_nlp(ent), confidence=0.60)
    spans = await detector.detect("Lyon")
    assert spans[0].confidence == 0.60


# ── Garantie d'offset ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_span_offsets_match_text_slice() -> None:
    """content[span.start:span.end] == span.text pour tout span retourné."""
    content = "Pierre Dupont habite à Lyon."
    ents = [
        _FakeEnt("Pierre Dupont", "PER", 0, 13),
        _FakeEnt("Lyon", "LOC", 23, 27),
    ]
    detector = SpacyDetector(nlp=_make_nlp(*ents))
    spans = await detector.detect(content)
    for span in spans:
        assert content[span.start : span.end] == span.text


# ── Tri et ordre ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_spans_sorted_by_start() -> None:
    """Les spans sont retournés triés par position croissante."""
    content = "Alice habite Paris et Bob aussi."
    ents = [
        _FakeEnt("Bob", "PER", 21, 24),
        _FakeEnt("Alice", "PER", 0, 5),
        _FakeEnt("Paris", "LOC", 13, 18),
    ]
    detector = SpacyDetector(nlp=_make_nlp(*ents))
    spans = await detector.detect(content)
    starts = [s.start for s in spans]
    assert starts == sorted(starts)


# ── Chargement du modèle (mode dégradé) ──────────────────────────────────────


def test_load_spacy_model_returns_none_when_model_is_missing() -> None:
    """spaCy absent ou modèle non téléchargé : None, sans exception (mode dégradé)."""
    assert load_spacy_model("modele_inexistant_pour_test") is None
