"""Tests unitaires du RegexDetector.

Invariant vérifié systématiquement pour chaque span retourné :
    content[span.start:span.end] == span.text
et les offsets sont 0-indexés, end exclu (convention Python / F5).

Les NIR utilisés dans ces tests ont une clé de contrôle calculée exactement
selon la méthode INSEE (modulo 97). Les exemples du guide pédagogique sont
synthétiques et ne passent pas cette validation — c'est délibéré.
"""

import pytest

from anonymia.infrastructure.detectors.regex_detector import RegexDetector, _validate_nir
from anonymia.service.entities.pii import PIIType

# ── Fixture ──────────────────────────────────────────────────────────────────


@pytest.fixture
def detector() -> RegexDetector:
    return RegexDetector()


# ── Utilitaire ────────────────────────────────────────────────────────────────


def assert_offsets_correct(content: str, spans) -> None:
    """Vérifie que content[start:end] == text pour chaque span."""
    for span in spans:
        assert content[span.start : span.end] == span.text, (
            f"Offset incorrect pour {span.type}: "
            f"content[{span.start}:{span.end}]={content[span.start : span.end]!r} "
            f"!= text={span.text!r}"
        )


# ── Cas de base ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_detect_returns_empty_on_empty_string(detector):
    assert await detector.detect("") == []


@pytest.mark.asyncio
async def test_detect_returns_empty_when_no_pii(detector):
    spans = await detector.detect("Le projet avance bien, la réunion est prévue mardi.")
    assert spans == []


@pytest.mark.asyncio
async def test_detect_name(detector):
    assert detector.name() == "regex"


# ── EMAIL ─────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_email_simple(detector):
    content = "Contactez alice@example.fr pour plus d'informations."
    spans = await detector.detect(content)

    assert len(spans) == 1
    assert spans[0].type == PIIType.EMAIL
    assert spans[0].text == "alice@example.fr"
    assert spans[0].confidence == 1.0
    assert spans[0].detector_name == "regex"
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_email_with_plus_and_dots(detector):
    content = "Adresse : pierre.dupont+pro@mail.example.co.uk"
    spans = await detector.detect(content)

    assert any(s.type == PIIType.EMAIL for s in spans)
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_email_multiple(detector):
    content = "De : alice@foo.fr\nÀ : bob@bar.com"
    spans = await detector.detect(content)

    emails = [s for s in spans if s.type == PIIType.EMAIL]
    assert len(emails) == 2
    assert_offsets_correct(content, spans)


# ── PHONE ─────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "phone",
    [
        "06 12 34 56 78",
        "01 23 45 67 89",
        "+33 6 12 34 56 78",
        "+33612345678",
        "0033 6 12 34 56 78",
    ],
)
async def test_phone_formats(detector, phone):
    content = f"Appelez-moi au {phone} si besoin."
    spans = await detector.detect(content)

    phone_spans = [s for s in spans if s.type == PIIType.PHONE]
    assert len(phone_spans) >= 1, f"Numéro non détecté : {phone!r}"
    assert_offsets_correct(content, spans)


# ── NIR ───────────────────────────────────────────────────────────────────────
#
# Numéros construits avec clé calculée par 97 - (N mod 97) :
#   NIR_VALID_STD  : sexe=1, né en 1985/06, dép.75, commune 056, ordre 001 → clé 32
#   NIR_VALID_2A   : sexe=1, né en 1990/03, dép.2A (→19), commune 004, ordre 001 → clé 95
#   NIR_VALID_2B   : sexe=2, née en 1965/12, dép.2B (→18), commune 789, ordre 456 → clé 37

NIR_VALID_STD = "1 85 06 75 056 001 32"
NIR_VALID_2A = "1 90 03 2A 004 001 95"
NIR_VALID_2B = "2 65 12 2B 789 456 37"
NIR_INVALID_KEY = "1 85 06 75 056 001 33"  # clé 33 au lieu de 32
NIR_VALID_NO_SPACES = "185067505600132"  # même NIR, sans séparateurs


@pytest.mark.asyncio
async def test_nir_valid_standard(detector):
    content = f"N° sécu : {NIR_VALID_STD}."
    spans = await detector.detect(content)

    nir_spans = [s for s in spans if s.type == PIIType.NIR]
    assert len(nir_spans) == 1
    assert nir_spans[0].text == NIR_VALID_STD
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_nir_valid_corse_2a(detector):
    content = f"Assuré : {NIR_VALID_2A}."
    spans = await detector.detect(content)

    nir_spans = [s for s in spans if s.type == PIIType.NIR]
    assert len(nir_spans) == 1
    assert nir_spans[0].text == NIR_VALID_2A
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_nir_valid_corse_2b(detector):
    content = f"Référence : {NIR_VALID_2B}."
    spans = await detector.detect(content)

    nir_spans = [s for s in spans if s.type == PIIType.NIR]
    assert len(nir_spans) == 1
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_nir_invalid_key_not_detected(detector):
    """Un NIR dont la clé de contrôle est incorrecte ne doit pas être retenu."""
    content = f"N° sécu : {NIR_INVALID_KEY}."
    spans = await detector.detect(content)

    nir_spans = [s for s in spans if s.type == PIIType.NIR]
    assert nir_spans == []


@pytest.mark.asyncio
async def test_nir_without_spaces(detector):
    content = f"NIR={NIR_VALID_NO_SPACES} dans le dossier."
    spans = await detector.detect(content)

    nir_spans = [s for s in spans if s.type == PIIType.NIR]
    assert len(nir_spans) == 1
    assert_offsets_correct(content, spans)


# ── Validation NIR (tests unitaires purs, sans async) ──────────────────────


def test_validate_nir_standard():
    assert _validate_nir(NIR_VALID_STD) is True


def test_validate_nir_corse_2a():
    assert _validate_nir(NIR_VALID_2A) is True


def test_validate_nir_corse_2b():
    assert _validate_nir(NIR_VALID_2B) is True


def test_validate_nir_wrong_key():
    assert _validate_nir(NIR_INVALID_KEY) is False


def test_validate_nir_too_short():
    assert _validate_nir("1 85 06 75 056") is False


def test_validate_nir_no_spaces():
    assert _validate_nir(NIR_VALID_NO_SPACES) is True


# ── IBAN ──────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_iban_with_spaces(detector):
    content = "IBAN : FR76 3000 6000 0112 3456 7890 189."
    spans = await detector.detect(content)

    iban_spans = [s for s in spans if s.type == PIIType.IBAN]
    assert len(iban_spans) == 1
    assert "FR76" in iban_spans[0].text
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_iban_without_spaces(detector):
    content = "IBAN=FR7630006000011234567890189 en pièce jointe."
    spans = await detector.detect(content)

    iban_spans = [s for s in spans if s.type == PIIType.IBAN]
    assert len(iban_spans) == 1
    assert_offsets_correct(content, spans)


# ── DATE_OF_BIRTH ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_date_of_birth_detected(detector):
    content = "L'intéressé, né le 12 mars 1985, réside à Rennes."
    spans = await detector.detect(content)

    dob_spans = [s for s in spans if s.type == PIIType.DATE_OF_BIRTH]
    assert len(dob_spans) == 1
    # Convention du corpus : le span couvre la date seule, pas « né le »
    assert dob_spans[0].text == "12 mars 1985"
    assert content[dob_spans[0].start : dob_spans[0].end] == "12 mars 1985"
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_date_of_birth_feminine(detector):
    content = "Mme Martin, née le 1er janvier 1990, a déposé sa demande."
    spans = await detector.detect(content)

    dob_spans = [s for s in spans if s.type == PIIType.DATE_OF_BIRTH]
    assert len(dob_spans) == 1
    assert dob_spans[0].text == "1er janvier 1990"
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_date_of_birth_span_excludes_trigger_across_line_break(detector):
    """Le déclencheur peut être séparé de la date par un saut de ligne : seul
    le texte de la date est retenu, offsets compris."""
    content = "Née le\n3 mars 1960 à Lyon."
    spans = await detector.detect(content)

    dob_spans = [s for s in spans if s.type == PIIType.DATE_OF_BIRTH]
    assert len(dob_spans) == 1
    assert dob_spans[0].text == "3 mars 1960"
    assert dob_spans[0].start == content.index("3 mars")
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_calendar_date_not_detected(detector):
    """Une date calendaire seule (sans 'né le') ne doit pas être détectée."""
    content = "La réunion aura lieu le 15 juin 2025 à 14h."
    spans = await detector.detect(content)

    dob_spans = [s for s in spans if s.type == PIIType.DATE_OF_BIRTH]
    assert dob_spans == []


# ── LICENSE_PLATE ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_license_plate_detected(detector):
    content = "Le véhicule immatriculé AB-123-CD était stationné devant l'immeuble."
    spans = await detector.detect(content)

    lp_spans = [s for s in spans if s.type == PIIType.LICENSE_PLATE]
    assert len(lp_spans) == 1
    assert lp_spans[0].text == "AB-123-CD"
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_license_plate_case_sensitive(detector):
    """Le format SIV est tout en majuscules."""
    content = "plaque ab-123-cd en minuscule."
    spans = await detector.detect(content)

    lp_spans = [s for s in spans if s.type == PIIType.LICENSE_PLATE]
    assert lp_spans == []


# ── Multi-PII ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_multiple_pii_types_in_one_document(detector):
    content = (
        "Dossier de M. Dupont.\n"
        "Email : dupont@mairie.fr\n"
        "Tél. : 06 98 76 54 32\n"
        f"Sécu : {NIR_VALID_STD}\n"
        "Né le 3 octobre 1960 à Lyon."
    )
    spans = await detector.detect(content)

    types_detected = {s.type for s in spans}
    assert PIIType.EMAIL in types_detected
    assert PIIType.PHONE in types_detected
    assert PIIType.NIR in types_detected
    assert PIIType.DATE_OF_BIRTH in types_detected
    assert_offsets_correct(content, spans)


@pytest.mark.asyncio
async def test_spans_sorted_by_start(detector):
    """Les spans sont renvoyés dans l'ordre croissant des positions."""
    content = f"Email: a@b.fr | Tél: 06 12 34 56 78 | Sécu: {NIR_VALID_STD}"
    spans = await detector.detect(content)

    for i in range(len(spans) - 1):
        assert spans[i].start <= spans[i + 1].start


@pytest.mark.asyncio
async def test_detector_name_in_spans(detector):
    """Le champ detector_name de chaque span correspond au nom du détecteur."""
    content = "Contact : z@z.fr"
    spans = await detector.detect(content)
    assert all(s.detector_name == detector.name() for s in spans)


# ── Robustesse (C3 : pas de backtracking quadratique) ────────────────────────


async def test_email_regex_is_linear_on_long_runs(detector: RegexDetector) -> None:
    """100 000 caractères sans « @ » : < 1 s (12 s avant correction)."""
    import time

    content = "a" * 100_000
    started = time.perf_counter()
    spans = await detector.detect(content)
    assert time.perf_counter() - started < 1.0
    assert spans == []


@pytest.mark.parametrize(
    "content",
    [
        "Contact : alice@example.fr.",
        "(alice@example.fr)",
        "<alice@example.fr>",
        "mail:alice@example.fr",
        "alice.dupont+pro@sous.domaine.org",
    ],
)
async def test_email_still_detected_in_context(detector: RegexDetector, content: str) -> None:
    spans = await detector.detect(content)
    assert [s.type for s in spans] == [PIIType.EMAIL]
    s = spans[0]
    assert content[s.start : s.end] == s.text
    assert "@" in s.text
