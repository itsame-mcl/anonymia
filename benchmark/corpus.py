"""Chargement du corpus de référence : documents, manifeste et grille de vérité."""

import csv
from dataclasses import dataclass
from pathlib import Path

CORPUS_DIR = Path(__file__).resolve().parents[1] / "corpus"


@dataclass(frozen=True, slots=True, kw_only=True)
class ExpectedSpan:
    """PII attendue, telle qu'enregistrée dans ground_truth_spans.csv."""

    type: str
    start: int
    end: int
    text: str
    cercle: int
    note: str = ""


@dataclass(frozen=True, slots=True, kw_only=True)
class CorpusDocument:
    """Un document du corpus, son contenu et ses PII attendues."""

    doc_id: str
    content: str
    categorie_longueur: str
    type_document: str
    adversarial: bool
    type_attaque: str
    expected: tuple[ExpectedSpan, ...]


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_corpus(corpus_dir: Path = CORPUS_DIR) -> list[CorpusDocument]:
    """Charge les documents dans l'ordre du manifeste.

    Les documents sont décodés depuis les octets bruts : une lecture en mode
    texte traduirait les fins de ligne et décalerait les positions. Chaque
    span de la grille est vérifié (`content[start:end] == text`) — une grille
    désynchronisée fausserait silencieusement toutes les métriques.

    Raises:
        ValueError: si un span de la grille ne correspond pas au document.
    """
    grid = corpus_dir / "grille_verite"
    expected_by_doc: dict[str, list[ExpectedSpan]] = {}
    for row in _read_csv(grid / "ground_truth_spans.csv"):
        expected_by_doc.setdefault(row["doc_id"], []).append(
            ExpectedSpan(
                type=row["pii_type"],
                start=int(row["start"]),
                end=int(row["end"]),
                text=row["text"],
                cercle=int(row["cercle"]),
                note=row["note"],
            )
        )

    documents: list[CorpusDocument] = []
    for row in _read_csv(grid / "manifest_documents.csv"):
        doc_id = row["doc_id"]
        content = (corpus_dir / "documents" / doc_id).read_bytes().decode("utf-8")
        expected = tuple(expected_by_doc.pop(doc_id, []))
        for span in expected:
            if content[span.start : span.end] != span.text:
                raise ValueError(
                    f"{doc_id} : le span {span.type} [{span.start}:{span.end}] "
                    f"ne correspond pas au texte attendu {span.text!r}."
                )
        documents.append(
            CorpusDocument(
                doc_id=doc_id,
                content=content,
                categorie_longueur=row["categorie_longueur"],
                type_document=row["type_document"],
                adversarial=row["test_adversarial"] == "oui",
                type_attaque=row["type_attaque"],
                expected=expected,
            )
        )
    if expected_by_doc:
        raise ValueError(f"Spans de documents absents du manifeste : {sorted(expected_by_doc)}")
    return documents
