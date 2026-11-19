"""Tests de l'exécution du benchmark (détecteurs factices et regex réelle)."""

import pytest

from anonymia.infrastructure.detectors.regex_detector import RegexDetector
from anonymia.service.entities.pii import PIISpan, PIIType
from anonymia.settings import Settings
from benchmark.corpus import CorpusDocument, load_corpus
from benchmark.report import FUSION, evaluate, render_markdown, to_json
from benchmark.runner import build_detectors, run_corpus, run_document
from benchmark.scoring import Criterion, total_by_type

DOCUMENT = CorpusDocument(
    doc_id="doc.txt",
    content="Pierre Dupont",
    categorie_longueur="court",
    type_document="note_courte",
    adversarial=False,
    type_attaque="",
    expected=(),
)


class _FixedDetector:
    def __init__(self, name: str, confidence: float) -> None:
        self._name = name
        self._confidence = confidence

    def name(self) -> str:
        return self._name

    async def detect(self, content: str) -> list[PIISpan]:
        return [
            PIISpan(
                type=PIIType.PERSON,
                start=0,
                end=13,
                text=content[:13],
                confidence=self._confidence,
                detector_name=self._name,
            )
        ]


class _BrokenDetector:
    def name(self) -> str:
        return "broken"

    async def detect(self, content: str) -> list[PIISpan]:
        raise ConnectionError("fournisseur injoignable")


async def test_failure_is_recorded_not_swallowed() -> None:
    run = await run_document(DOCUMENT, [_FixedDetector("a", 0.9), _BrokenDetector()])
    assert run.by_detector["broken"].error is not None
    assert len(run.by_detector["a"].spans) == 1
    assert len(run.fused) == 1


async def test_fusion_keeps_most_confident_overlapping_span() -> None:
    run = await run_document(DOCUMENT, [_FixedDetector("a", 0.5), _FixedDetector("b", 0.9)])
    assert [s.detector_name for s in run.fused] == ["b"]


def test_unknown_or_unconfigured_detector_is_rejected() -> None:
    with pytest.raises(ValueError, match="inconnu"):
        build_detectors(["oracle"], Settings(llm_enabled=False))
    with pytest.raises(ValueError, match="LLM_ENABLED"):
        build_detectors(["llm"], Settings(llm_enabled=False))


async def test_regex_baseline_on_corpus() -> None:
    """Non-régression de la regex sur le corpus complet (sans réseau).

    Les types à format fixe doivent être trouvés intégralement, sans faux
    positif, et aucun des 13 documents sans PII ne doit déclencher la regex.
    """
    runs = await run_corpus(load_corpus(), [RegexDetector()])
    result = evaluate(runs, frozenset({1, 2}))
    by_type = total_by_type(result.scores["regex"][Criterion.IOU])
    for pii_type in ("EMAIL", "PHONE", "NIR", "IBAN", "LICENSE_PLATE"):
        assert by_type[pii_type].recall == 1.0, pii_type
        assert by_type[pii_type].precision == 1.0, pii_type
    no_pii = [r for r in runs if not r.document.expected]
    assert len(no_pii) == 13
    assert all(not r.fused for r in no_pii)

    header = {"Détecteurs": "regex"}
    assert "## Documents adversariaux" in render_markdown(result, header)
    assert set(to_json(result, header)["summary"]) == {"regex", FUSION}
