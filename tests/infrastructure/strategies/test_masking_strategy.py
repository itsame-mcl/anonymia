"""Tests unitaires de MaskingStrategy.

Illustre la stratégie de remplacement de droite à gauche : chaque span est
remplacé par [TYPE_N] sans que les offsets des spans précédents soient altérés.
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

def test_masking_no_spans_returns_original_content() -> None:
    strategy = MaskingStrategy()
    content = "Aucune donnée personnelle ici."
    result = strategy.apply(content, [])
    assert result.content == content
    assert result.pii_count == {}
    assert result.strategy == "masking"


def test_masking_name() -> None:
    assert MaskingStrategy().name() == "masking"


# ── Remplacement ──────────────────────────────────────────────────────────────

def test_masking_single_email() -> None:
    strategy = MaskingStrategy()
    # "Contact : alice@example.fr svp."
    #  0123456789012345678901234567890
    #            ^         ^
    #  start=10, end=26, text="alice@example.fr" (16 chars)
    content = "Contact : alice@example.fr svp."
    span = _span(PIIType.EMAIL, 10, 26, "alice@example.fr")

    result = strategy.apply(content, [span])

    assert result.content == "Contact : [EMAIL_1] svp."
    assert result.pii_count == {PIIType.EMAIL: 1}


def test_masking_two_emails_numbered_sequentially() -> None:
    strategy = MaskingStrategy()
    # "a@b.fr et c@d.fr"
    #  0123456789012345
    content = "a@b.fr et c@d.fr"
    span1 = _span(PIIType.EMAIL, 0, 6, "a@b.fr")
    span2 = _span(PIIType.EMAIL, 10, 16, "c@d.fr")

    result = strategy.apply(content, [span1, span2])

    assert result.content == "[EMAIL_1] et [EMAIL_2]"
    assert result.pii_count == {PIIType.EMAIL: 2}


def test_masking_mixed_types_numbered_independently() -> None:
    """Chaque type a son propre compteur — EMAIL_1 et PHONE_1 coexistent."""
    strategy = MaskingStrategy()
    # "email@test.fr 0612345678"
    #  0             1
    #  0123456789012 3456789012345
    content = "email@test.fr 0612345678"
    email = _span(PIIType.EMAIL, 0, 13, "email@test.fr")
    phone = _span(PIIType.PHONE, 14, 24, "0612345678")

    result = strategy.apply(content, [email, phone])

    assert "[EMAIL_1]" in result.content
    assert "[PHONE_1]" in result.content
    assert result.pii_count == {PIIType.EMAIL: 1, PIIType.PHONE: 1}


def test_masking_preserves_text_outside_spans() -> None:
    strategy = MaskingStrategy()
    content = "Début a@b.fr fin."
    span = _span(PIIType.EMAIL, 6, 12, "a@b.fr")

    result = strategy.apply(content, [span])

    assert result.content.startswith("Début ")
    assert result.content.endswith(" fin.")


# ── source_id (SHA-256) ───────────────────────────────────────────────────────

def test_masking_source_id_is_sha256_of_original_content() -> None:
    """Le source_id est le hash du contenu *source*, pas du contenu masqué."""
    strategy = MaskingStrategy()
    content = "alice@example.fr texte"
    span = _span(PIIType.EMAIL, 0, 16, "alice@example.fr")
    expected = hashlib.sha256(content.encode()).hexdigest()

    result = strategy.apply(content, [span])

    assert result.source_id == expected


def test_masking_source_id_same_when_no_spans() -> None:
    strategy = MaskingStrategy()
    content = "Bonjour."
    expected = hashlib.sha256(content.encode()).hexdigest()
    assert strategy.apply(content, []).source_id == expected


# ── Cohérence des offsets (remplacement droite → gauche) ──────────────────────

def test_masking_unknown_span_not_anonymized() -> None:
    """UNKNOWN (ex : entité MISC spaCy) reste dans le texte source non modifié."""
    strategy = MaskingStrategy()
    content = "Pierre vit à Lyon."
    span = _span(PIIType.UNKNOWN, 0, 6, "Pierre")
    result = strategy.apply(content, [span])
    assert result.content == content
    assert result.pii_count == {}


def test_masking_unknown_mixed_with_known_only_known_anonymized() -> None:
    """Un span UNKNOWN au milieu de spans connus ne perturbe pas les autres."""
    strategy = MaskingStrategy()
    content = "Dupont alice@x.fr misc_entity"
    email = _span(PIIType.EMAIL, 7, 17, "alice@x.fr")
    unknown = _span(PIIType.UNKNOWN, 18, 29, "misc_entity")
    result = strategy.apply(content, [email, unknown])
    assert "[EMAIL_1]" in result.content
    assert "misc_entity" in result.content
    assert "UNKNOWN" not in result.content


def test_masking_right_to_left_replacement_preserves_earlier_offsets() -> None:
    """Vérifie que remplacer le span de droite en premier ne décale pas le span de gauche."""
    strategy = MaskingStrategy()
    # "a@b.fr XXXXX c@d.fr"
    #  0      7     13
    content = "a@b.fr XXXXX c@d.fr"
    span1 = _span(PIIType.EMAIL, 0, 6, "a@b.fr")
    span2 = _span(PIIType.EMAIL, 13, 19, "c@d.fr")

    result = strategy.apply(content, [span1, span2])

    assert "[EMAIL_1]" in result.content
    assert "[EMAIL_2]" in result.content
    # Les labels apparaissent dans l'ordre du document source
    assert result.content.index("[EMAIL_1]") < result.content.index("[EMAIL_2]")
