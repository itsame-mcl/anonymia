"""Tests d'intégrité du corpus de référence."""

import filecmp
import subprocess
import sys
from pathlib import Path

import pytest

from benchmark.corpus import CORPUS_DIR, load_corpus


def test_corpus_loads_with_consistent_offsets() -> None:
    # load_corpus vérifie content[start:end] == text pour chaque span.
    documents = load_corpus()
    assert len(documents) == 68
    assert sum(len(d.expected) for d in documents) == 292
    assert sum(not d.expected for d in documents) == 13
    assert sum(d.adversarial for d in documents) == 17


def test_load_corpus_rejects_misaligned_grid(tmp_path: Path) -> None:
    (tmp_path / "documents").mkdir()
    (tmp_path / "grille_verite").mkdir()
    (tmp_path / "documents" / "doc.txt").write_text("Pierre Dupont", encoding="utf-8")
    (tmp_path / "grille_verite" / "manifest_documents.csv").write_text(
        "doc_id,categorie_longueur,type_document,test_adversarial,type_attaque\n"
        "doc.txt,court,note_courte,non,\n",
        encoding="utf-8",
    )
    (tmp_path / "grille_verite" / "ground_truth_spans.csv").write_text(
        "doc_id,pii_type,text,start,end,cercle,note\ndoc.txt,PERSON,Pierre Dupont,1,14,1,\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="ne correspond pas"):
        load_corpus(tmp_path)


def test_compiled_corpus_matches_sources(tmp_path: Path) -> None:
    """Documents et grille versionnés = sortie du compilateur sur les sources.

    Garde-fou contre une modification à la main de documents/ ou de
    grille_verite/ sans passer par generation/sources/.
    """
    subprocess.run(
        [sys.executable, "-I", str(CORPUS_DIR / "generation" / "compile_corpus.py"), tmp_path],
        check=True,
        capture_output=True,
    )
    for sub in ("documents", "grille_verite"):
        comparison = filecmp.dircmp(tmp_path / sub, CORPUS_DIR / sub)
        assert not comparison.left_only, f"{sub} : fichiers non versionnés"
        assert not comparison.right_only, f"{sub} : fichiers orphelins"
        _, mismatch, errors = filecmp.cmpfiles(
            tmp_path / sub, CORPUS_DIR / sub, comparison.common_files, shallow=False
        )
        assert not mismatch and not errors, f"{sub} : fichiers divergents {mismatch + errors}"
