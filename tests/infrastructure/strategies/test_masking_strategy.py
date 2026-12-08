"""Tests unitaires de MaskingStrategy.

Le texte est reconstruit de gauche à droite, par tranches : ce qui sépare deux
spans est recopié tel quel, chaque span est remplacé par [TYPE_N]. Les offsets
se lisent donc toujours sur le document source, jamais sur un texte modifié.
"""

import hashlib

from anonymia.infrastructure.strategies.masking_strategy import MaskingStrategy
from anonymia.service.entities.pii import PIISpan, PIIType


def _span(pii_type: PIIType, start: int, end: int, text: str) -> PIISpan:
    return PIISpan(
        type=pii_type,
        start=start,
        end=end,
        text=text,
        confidence=1.0,
        detector_name="regex",
    )


# ── Cas de base ───────────────────────────────────────────────────────────────


async def test_masking_no_spans_returns_original_content() -> None:
    strategy = MaskingStrategy()
    content = "Aucune donnée personnelle ici."
    result = await strategy.apply(content, [])
    assert result.content == content
    assert result.pii_count == {}
    assert result.strategy == "masking"


def test_masking_name() -> None:
    assert MaskingStrategy().name() == "masking"


# ── Remplacement ──────────────────────────────────────────────────────────────


async def test_masking_single_email() -> None:
    strategy = MaskingStrategy()
    content = "Contact : alice@example.fr svp."
    span = _span(PIIType.EMAIL, 10, 26, "alice@example.fr")

    result = await strategy.apply(content, [span])

    assert result.content == "Contact : [EMAIL_1] svp."
    assert result.pii_count == {PIIType.EMAIL: 1}


async def test_masking_two_emails_numbered_sequentially() -> None:
    strategy = MaskingStrategy()
    content = "a@b.fr et c@d.fr"
    span1 = _span(PIIType.EMAIL, 0, 6, "a@b.fr")
    span2 = _span(PIIType.EMAIL, 10, 16, "c@d.fr")

    result = await strategy.apply(content, [span1, span2])

    assert result.content == "[EMAIL_1] et [EMAIL_2]"
    assert result.pii_count == {PIIType.EMAIL: 2}


async def test_masking_mixed_types_numbered_independently() -> None:
    """Chaque type a son propre compteur — EMAIL_1 et PHONE_1 coexistent."""
    strategy = MaskingStrategy()
    content = "email@test.fr 0612345678"
    email = _span(PIIType.EMAIL, 0, 13, "email@test.fr")
    phone = _span(PIIType.PHONE, 14, 24, "0612345678")

    result = await strategy.apply(content, [email, phone])

    assert "[EMAIL_1]" in result.content
    assert "[PHONE_1]" in result.content
    assert result.pii_count == {PIIType.EMAIL: 1, PIIType.PHONE: 1}


async def test_masking_preserves_text_outside_spans() -> None:
    strategy = MaskingStrategy()
    content = "Début a@b.fr fin."
    span = _span(PIIType.EMAIL, 6, 12, "a@b.fr")

    result = await strategy.apply(content, [span])

    assert result.content.startswith("Début ")
    assert result.content.endswith(" fin.")


# ── source_id (SHA-256) ───────────────────────────────────────────────────────


async def test_masking_source_id_is_sha256_of_original_content() -> None:
    """Le source_id est le hash du contenu *source*, pas du contenu masqué."""
    strategy = MaskingStrategy()
    content = "alice@example.fr texte"
    span = _span(PIIType.EMAIL, 0, 16, "alice@example.fr")
    expected = hashlib.sha256(content.encode()).hexdigest()

    result = await strategy.apply(content, [span])

    assert result.source_id == expected


async def test_masking_source_id_same_when_no_spans() -> None:
    strategy = MaskingStrategy()
    content = "Bonjour."
    expected = hashlib.sha256(content.encode()).hexdigest()
    assert (await strategy.apply(content, [])).source_id == expected


# ── Cohérence des offsets (remplacement droite → gauche) ──────────────────────


async def test_masking_unknown_span_not_anonymized() -> None:
    """UNKNOWN (ex : entité MISC spaCy) reste dans le texte source non modifié."""
    strategy = MaskingStrategy()
    content = "Pierre vit à Lyon."
    span = _span(PIIType.UNKNOWN, 0, 6, "Pierre")
    result = await strategy.apply(content, [span])
    assert result.content == content
    assert result.pii_count == {}


async def test_masking_unknown_mixed_with_known_only_known_anonymized() -> None:
    """Un span UNKNOWN au milieu de spans connus ne perturbe pas les autres."""
    strategy = MaskingStrategy()
    content = "Dupont alice@x.fr misc_entity"
    email = _span(PIIType.EMAIL, 7, 17, "alice@x.fr")
    unknown = _span(PIIType.UNKNOWN, 18, 29, "misc_entity")
    result = await strategy.apply(content, [email, unknown])
    assert "[EMAIL_1]" in result.content
    assert "misc_entity" in result.content
    assert "UNKNOWN" not in result.content


async def test_masking_right_to_left_replacement_preserves_earlier_offsets() -> None:
    """Vérifie que remplacer le span de droite en premier ne décale pas le span de gauche."""
    strategy = MaskingStrategy()
    content = "a@b.fr XXXXX c@d.fr"
    span1 = _span(PIIType.EMAIL, 0, 6, "a@b.fr")
    span2 = _span(PIIType.EMAIL, 13, 19, "c@d.fr")

    result = await strategy.apply(content, [span1, span2])

    assert "[EMAIL_1]" in result.content
    assert "[EMAIL_2]" in result.content
    assert result.content.index("[EMAIL_1]") < result.content.index("[EMAIL_2]")


# ── Défense en profondeur : spans chevauchants ───────────────────────────────


async def test_masking_ignores_span_nested_in_previous_one() -> None:
    """Un span inclus dans le précédent ne doit pas faire recopier la PII en clair."""
    content = "NIR 1 85 05 78 006 084 36 fin"
    outer = _span(PIIType.NIR, 4, 25, "1 85 05 78 006 084 36")
    inner = _span(PIIType.PHONE, 9, 22, "05 78 006 084")
    result = await MaskingStrategy().apply(content, [outer, inner])
    assert result.content == "NIR [NIR_1] fin"
    assert result.pii_count == {PIIType.NIR: 1}
