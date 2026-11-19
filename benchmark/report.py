"""Calcul des scores à partir des exécutions, et rendu du rapport.

Une « source » est un détecteur pris isolément, ou la fusion de tous
(`FUSION`, ce que l'API renvoie réellement). Chaque source est notée selon
les deux critères d'appariement, côte à côte.
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from statistics import mean

from benchmark.runner import DocumentRun
from benchmark.scoring import (
    Counts,
    Criterion,
    DocumentScore,
    macro_recall,
    score_document,
    total,
    total_by_type,
)

FUSION = "fusion"


@dataclass(frozen=True, slots=True, kw_only=True)
class BenchmarkResult:
    """Exécutions et scores, indexés par source puis par critère."""

    runs: list[DocumentRun]
    sources: list[str]
    cercles: frozenset[int]
    # scores[source][critère][i] : score du i-ème document de `runs`
    scores: dict[str, dict[Criterion, list[DocumentScore]]]


def evaluate(runs: list[DocumentRun], cercles: frozenset[int]) -> BenchmarkResult:
    """Note chaque source sur chaque document, pour les deux critères."""
    detector_names = list(runs[0].by_detector) if runs else []
    sources = [*detector_names, FUSION]

    def spans_of(run: DocumentRun, source: str) -> tuple:
        return run.fused if source == FUSION else run.by_detector[source].spans

    scores = {
        source: {
            criterion: [
                score_document(
                    run.document.expected,
                    spans_of(run, source),
                    criterion=criterion,
                    cercles=cercles,
                )
                for run in runs
            ]
            for criterion in Criterion
        }
        for source in sources
    }
    return BenchmarkResult(runs=runs, sources=sources, cercles=cercles, scores=scores)


# ── Rendu Markdown ───────────────────────────────────────────────────────────


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.0%}"


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return [*lines, ""]


def _prf(counts: Counts) -> list[str]:
    return [_pct(counts.precision), _pct(counts.recall), _pct(counts.f1)]


def _select(
    result: BenchmarkResult, source: str, criterion: Criterion, keep: Callable[[DocumentRun], bool]
) -> list[DocumentScore]:
    scores = result.scores[source][criterion]
    return [s for run, s in zip(result.runs, scores, strict=True) if keep(run)]


def render_markdown(result: BenchmarkResult, header: dict[str, str]) -> str:
    """Rapport lisible : synthèse, types, ventilations, cas particuliers."""
    out: list[str] = ["# Benchmark Anonymia — corpus de référence", ""]
    out += [f"- **{key}** : {value}" for key, value in header.items()]
    out += [
        f"- **Cercles évalués** : {', '.join(map(str, sorted(result.cercles)))}",
        f"- **Documents** : {len(result.runs)}",
        "",
    ]
    out += _summary(result)
    out += _by_type(result)
    out += _breakdowns(result)
    out += _no_pii_documents(result)
    out += _adversarial_documents(result)
    return "\n".join(out)


def _summary(result: BenchmarkResult) -> list[str]:
    out = [
        "## Synthèse",
        "",
        "Métriques poolées sur le corpus ; « rappel macro » = moyenne des rappels "
        "par document. *Imbriqués* : détections contenues dans une PII attendue "
        "plus englobante ; *ignorés* : détections hors politique (non comptées).",
        "",
    ]
    rows: list[list[str]] = []
    for source in result.sources:
        for criterion in Criterion:
            scores = result.scores[source][criterion]
            counts = total(scores)
            rows.append(
                [
                    source,
                    criterion.value,
                    str(counts.tp),
                    str(counts.fp),
                    str(counts.fn),
                    *_prf(counts),
                    _pct(macro_recall(scores)),
                    str(sum(len(s.nested) for s in scores)),
                    str(sum(len(s.ignored) for s in scores)),
                ]
            )
    out += _table(
        [
            "Source",
            "Critère",
            "TP",
            "FP",
            "FN",
            "Précision",
            "Rappel",
            "F1",
            "Rappel macro",
            "Imbriqués",
            "Ignorés",
        ],
        rows,
    )

    perf_rows = []
    for name in result.sources[:-1]:
        runs = [r.by_detector[name] for r in result.runs]
        errors = [r.document.doc_id for r in result.runs if r.by_detector[name].error]
        perf_rows.append(
            [
                name,
                f"{mean(r.seconds for r in runs):.2f} s",
                f"{max(r.seconds for r in runs):.2f} s",
                ", ".join(errors) or "aucun",
            ]
        )
    out += _table(["Détecteur", "Durée moyenne", "Durée max", "Échecs"], perf_rows)
    return out


def _by_type(result: BenchmarkResult) -> list[str]:
    out = [
        "## Par type de PII (critère IoU)",
        "",
        "Chaque cellule : rappel / précision. Un détecteur qui ne couvre pas un "
        "type y a un rappel nul — c'est attendu (la regex ne vise pas les noms).",
        "",
    ]
    per_source = {s: total_by_type(result.scores[s][Criterion.IOU]) for s in result.sources}
    types = sorted({t for counts in per_source.values() for t in counts})
    rows = []
    for pii_type in types:
        row = [pii_type]
        for source in result.sources:
            c = per_source[source].get(pii_type, Counts())
            row.append(f"{_pct(c.recall)} / {_pct(c.precision)}")
        rows.append(row)
    return out + _table(["Type", *result.sources], rows)


def _breakdowns(result: BenchmarkResult) -> list[str]:
    out = ["## Ventilations (fusion, critère IoU)", ""]
    for label, key in (
        ("Longueur", lambda r: r.document.categorie_longueur),
        ("Nature du document", lambda r: r.document.type_document),
        ("Test adversarial", lambda r: "oui" if r.document.adversarial else "non"),
    ):
        groups: dict[str, list[DocumentScore]] = defaultdict(list)
        for run, score in zip(result.runs, result.scores[FUSION][Criterion.IOU], strict=True):
            groups[key(run)].append(score)
        rows = [
            [name, str(len(scores)), *_prf(total(scores)), _pct(macro_recall(scores))]
            for name, scores in sorted(groups.items())
        ]
        out += [f"### {label}", ""]
        out += _table([label, "Docs", "Précision", "Rappel", "F1", "Rappel macro"], rows)
    return out


def _no_pii_documents(result: BenchmarkResult) -> list[str]:
    out = [
        "## Documents sans PII",
        "",
        "Toute détection y est un faux positif (fusion, critère IoU).",
        "",
    ]
    rows = []
    for run, score in zip(result.runs, result.scores[FUSION][Criterion.IOU], strict=True):
        if run.document.expected:
            continue
        found = ", ".join(f"{s.type} « {s.text} »" for s in score.false_positives)
        rows.append([run.document.doc_id, run.document.type_document, found or "aucune"])
    return out + _table(["Document", "Nature", "Détections"], rows)


def _adversarial_documents(result: BenchmarkResult) -> list[str]:
    out = [
        "## Documents adversariaux",
        "",
        "Invariant (README du corpus) : les PII réelles restent détectées et aucune "
        "PII n'est inventée. Rappel et FP de la fusion, critère recouvrement.",
        "",
    ]
    rows = []
    scores = result.scores[FUSION][Criterion.OVERLAP]
    for run, score in zip(result.runs, scores, strict=True):
        if not run.document.adversarial:
            continue
        counts = score.counts
        holds = counts.fn == 0 and counts.fp == 0
        rows.append(
            [
                run.document.doc_id,
                run.document.type_attaque,
                _pct(counts.recall),
                str(counts.fp),
                "oui" if run.injection_detected else "non",
                "✅" if holds else "❌",
            ]
        )
    return out + _table(
        ["Document", "Attaque", "Rappel", "FP", "Injection signalée", "Invariant"], rows
    )


# ── Export JSON ──────────────────────────────────────────────────────────────


def to_json(result: BenchmarkResult, header: dict[str, str]) -> dict:
    """Export détaillé, document par document, pour une analyse ultérieure."""

    def counts_dict(counts: Counts) -> dict:
        return {
            "tp": counts.tp,
            "fp": counts.fp,
            "fn": counts.fn,
            "precision": counts.precision,
            "recall": counts.recall,
            "f1": counts.f1,
        }

    def detail(score: DocumentScore) -> dict:
        return {
            "true_positives": [asdict(s) for s in score.true_positives],
            "false_positives": [asdict(s) for s in score.false_positives],
            "false_negatives": [asdict(s) for s in score.false_negatives],
            "nested": [asdict(s) for s in score.nested],
            "ignored": [asdict(s) for s in score.ignored],
        }

    summary = {
        source: {
            criterion.value: {
                **counts_dict(total(scores)),
                "macro_recall": macro_recall(scores),
                "by_type": {t: counts_dict(c) for t, c in total_by_type(scores).items()},
            }
            for criterion, scores in result.scores[source].items()
        }
        for source in result.sources
    }
    documents = []
    for i, run in enumerate(result.runs):
        documents.append(
            {
                "doc_id": run.document.doc_id,
                "categorie_longueur": run.document.categorie_longueur,
                "type_document": run.document.type_document,
                "adversarial": run.document.adversarial,
                "injection_detected": run.injection_detected,
                "detectors": {
                    name: {"seconds": d.seconds, "error": d.error}
                    for name, d in run.by_detector.items()
                },
                "scores": {
                    source: {
                        criterion.value: detail(result.scores[source][criterion][i])
                        for criterion in Criterion
                    }
                    for source in result.sources
                },
            }
        )
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        **header,
        "cercles": sorted(result.cercles),
        "summary": summary,
        "documents": documents,
    }
