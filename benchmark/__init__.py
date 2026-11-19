"""Benchmark des détecteurs d'Anonymia sur le corpus de référence (corpus/).

Outil hors application, au même titre que le dashboard : il assemble les
détecteurs en mémoire (sans BDD ni authentification), les fait tourner sur
les 68 documents du corpus et compare leurs spans à la grille de vérité.

    uv run python -m benchmark                   # détecteurs disponibles
    uv run python -m benchmark --detecteurs regex
    uv run python -m benchmark --json resultats.json

Découpage :
- `corpus`  : chargement des documents, du manifeste et de la grille ;
- `scoring` : appariement et métriques (module pur, testé unitairement) ;
- `runner`  : assemblage des détecteurs et exécution ;
- `report`  : rendu Markdown du rapport.
"""
