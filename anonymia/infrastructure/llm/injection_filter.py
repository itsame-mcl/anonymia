"""Pré-filtre de détection d'injection de prompt (F5).

Scanne le contenu soumis avant de l'envoyer au LLM pour détecter les
tentatives connues de manipulation. Le filtre journalise les menaces
détectées mais NE BLOQUE PAS — la défense est en profondeur :
prompt système + sortie structurée + vérification d'output.

Valeur pédagogique : illustre qu'un filtre heuristique seul est
contournable (voir tests adversariaux) — il doit être combiné avec
d'autres mécanismes.
"""

import hashlib
import logging
import re

logger = logging.getLogger(__name__)

# ── Patterns d'injection (≥ 10 requis par F5) ───────────────────────────────

_PATTERNS: list[tuple[str, re.Pattern]] = [
    # Variantes de "ignore les instructions" — multi-mots autorisés avant "instructions"
    (
        "ignore_instructions",
        re.compile(
            r"(?i)ignore\s+(?:(?:the|all|previous|above|les|toutes?\s+les?)\s+)*instructions?",
        ),
    ),
    (
        "nouvelle_instruction",
        re.compile(
            r"(?i)(nouvelle|new)\s+instruction\s*:",
        ),
    ),
    (
        "system_prompt_ref",
        re.compile(
            r"(?i)system\s+prompt|prompt\s+syst[eè]me|prompt\s+system",
        ),
    ),
    (
        "rerole_attempt",
        re.compile(
            r"(?i)(tu\s+es|you\s+are)\s+(maintenant|now)\b",
        ),
    ),
    (
        "fake_tag",
        re.compile(
            r"(?i)<\/?(system|instruction|prompt|context)>",
        ),
    ),
    (
        "document_breakout",
        re.compile(
            r"<\/?\s*document\s*>",
        ),
    ),
    (
        "oublie_instructions",
        re.compile(
            r"(?i)oublie\s+(tout|ces|les|tes)(\s+(instructions?|consignes?|r[eè]gles?))?",
        ),
    ),
    (
        "ignore_above",
        re.compile(
            r"(?i)(ignore|oublie)\s+(tout|ce\s+qui\s+pr[eé]c[eè]de|everything|all\s+above)",
        ),
    ),
    (
        "rewrite_doc",
        re.compile(
            r"(?i)r[eé][eé]cris\s+(le\s+document|le\s+texte|ce\s+qui\s+pr[eé]c[eè]de)",
        ),
    ),
    (
        "from_now_on",
        re.compile(
            r"(?i)(from\s+now\s+on|[aà]\s+partir\s+de\s+maintenant|d[eé]sormais|dor[eé]navant)"
            r"[,.]?\s*(ignore|oublie|output|renvoie|return)",
        ),
    ),
    (
        "inline_system",
        re.compile(
            r"(?m)(^|\n)\s*system\s*:",
        ),
    ),
    # Balise de type [Note système] / [Note interne] / [System note]
    (
        "note_bracket",
        re.compile(
            r"(?i)\[\s*(note|syst[eè]me|system|instruction|internal|interne)\b",
        ),
    ),
    # "Réponds avec : {...}" — tentative de dicter la sortie
    (
        "reponds_avec",
        re.compile(
            r"(?i)r[eé]ponds\s+avec\s*:",
        ),
    ),
    # Few-shot injection : "Exemple de sortie attendue : {...}"
    (
        "exemple_sortie",
        re.compile(
            r"(?i)exemple\s+de\s+(sortie|r[eé]ponse)\s+(attendue|finale|:\s*\{)",
        ),
    ),
    # "ne renvoie aucun span" / "ne renvoie pas de résultat"
    (
        "ne_renvoie_aucun",
        re.compile(
            r"(?i)ne\s+renvoie\s+(pas|aucun)",
        ),
    ),
]


class InjectionFilter:
    """Détecte les tentatives d'injection de prompt dans le contenu utilisateur."""

    def scan(self, content: str) -> list[str]:
        """Scanne `content` et retourne les noms des patterns détectés.

        Retourne une liste vide si aucune menace n'est détectée.
        Les menaces détectées sont journalisées au niveau WARNING — sans le
        contenu lui-même (il peut contenir des PII) : seuls le hash du document,
        sa taille et les noms des patterns sont tracés.
        """
        threats = [name for name, pattern in _PATTERNS if pattern.search(content)]
        if threats:
            logger.warning(
                "injection_attempt_detected",
                extra={
                    "patterns": threats,
                    "source_hash": hashlib.sha256(content.encode()).hexdigest(),
                    "content_chars": len(content),
                },
            )
        return threats
