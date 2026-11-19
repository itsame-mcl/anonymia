"""Point d'entrée : `uv run python -m benchmark --help`."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from anonymia.observability import configure_logging
from anonymia.settings import get_settings
from benchmark.corpus import load_corpus
from benchmark.report import evaluate, render_markdown, to_json
from benchmark.runner import AVAILABLE_DETECTORS, build_detectors, default_detectors, run_corpus
from benchmark.scoring import DEFAULT_CERCLES


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark",
        description="Évalue les détecteurs d'Anonymia sur le corpus de référence (corpus/).",
    )
    parser.add_argument(
        "--detecteurs",
        help=(
            f"liste séparée par des virgules parmi {', '.join(AVAILABLE_DETECTORS)} "
            "(défaut : ceux activés par la configuration, comme l'API)"
        ),
    )
    parser.add_argument(
        "--cercles",
        default=",".join(map(str, sorted(DEFAULT_CERCLES))),
        help="cercles de la typologie évalués (défaut : 1,2 ; le cercle 3 n'est pas implémenté)",
    )
    parser.add_argument(
        "--documents",
        help="restreint à certains documents (ex. doc_001.md,doc_005.txt)",
    )
    parser.add_argument(
        "--concurrence",
        type=int,
        default=4,
        help="documents traités en parallèle (défaut : 4 ; ménage le fournisseur LLM)",
    )
    parser.add_argument("--sortie", type=Path, help="écrit le rapport Markdown dans ce fichier")
    parser.add_argument("--json", type=Path, help="écrit le détail document par document en JSON")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    settings = get_settings()
    configure_logging(settings.log_level)

    names = args.detecteurs.split(",") if args.detecteurs else default_detectors(settings)
    cercles = frozenset(int(c) for c in args.cercles.split(","))
    try:
        detectors = build_detectors(names, settings)
    except ValueError as exc:
        sys.stderr.write(f"{exc}\n")
        return 2

    documents = load_corpus()
    if args.documents:
        wanted = set(args.documents.split(","))
        documents = [d for d in documents if d.doc_id in wanted]

    runs = asyncio.run(run_corpus(documents, detectors, concurrency=args.concurrence))
    result = evaluate(runs, cercles)

    header = {"Détecteurs": ", ".join(names)}
    if "llm" in names:
        header["Modèle LLM"] = settings.llm_model
    markdown = render_markdown(result, header)
    if args.sortie:
        args.sortie.write_text(markdown, encoding="utf-8")
    else:
        sys.stdout.write(markdown + "\n")
    if args.json:
        args.json.write_text(
            json.dumps(to_json(result, header), ensure_ascii=False, indent=2), encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
