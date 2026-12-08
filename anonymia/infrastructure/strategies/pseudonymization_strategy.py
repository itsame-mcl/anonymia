import hashlib
from collections import Counter

from anonymia.service.entities.document import AnonymizedDocument
from anonymia.service.entities.pii import PIISpan, PIIType

_PERSON_PSEUDONYMS = [
    "Jean Martin",
    "Marie Dubois",
    "Paul Bernard",
    "Sophie Lefebvre",
    "Pierre Thomas",
    "Claire Moreau",
    "Louis Roux",
    "Camille Simon",
    "Antoine Leroy",
    "Julie Laurent",
    "François Girard",
    "Emma Marchand",
    "Hugo Fontaine",
    "Alice Perrin",
    "Étienne Lambert",
    "Inès Rousseau",
]

_EMAIL_PSEUDONYMS = [
    "jean.martin@example.fr",
    "marie.dubois@example.fr",
    "paul.bernard@example.fr",
    "sophie.lefebvre@example.fr",
    "pierre.thomas@example.fr",
    "claire.moreau@example.fr",
    "louis.roux@example.fr",
    "camille.simon@example.fr",
    "antoine.leroy@example.fr",
    "julie.laurent@example.fr",
    "francois.girard@example.fr",
    "emma.marchand@example.fr",
    "hugo.fontaine@example.fr",
    "alice.perrin@example.fr",
    "etienne.lambert@example.fr",
    "ines.rousseau@example.fr",
]

_PHONE_PSEUDONYMS = [
    "06 12 34 56 78",
    "07 98 76 54 32",
    "06 11 22 33 44",
    "07 55 66 77 88",
    "06 23 45 67 89",
    "07 34 56 78 90",
    "06 45 67 89 01",
    "07 56 78 90 12",
    "06 67 89 01 23",
    "07 78 90 12 34",
    "06 89 01 23 45",
    "07 90 12 34 56",
    "06 01 23 45 67",
    "07 12 34 56 78",
    "06 34 56 78 90",
    "07 23 45 67 89",
]

_DATE_PSEUDONYMS = [
    "01/01/1970",
    "15/06/1985",
    "22/03/1992",
    "07/11/1978",
    "30/04/1965",
    "12/08/1990",
    "03/02/1983",
    "25/09/1977",
    "18/07/1988",
    "09/12/1973",
    "14/05/1995",
    "28/01/1969",
    "06/10/1980",
    "19/03/1987",
    "11/06/1976",
    "24/08/1993",
]

_LOCATION_PSEUDONYMS = [
    "Aurillac",
    "Guéret",
    "Rodez",
    "Cahors",
    "Auch",
    "Tulle",
    "Foix",
    "Gap",
    "Privas",
    "Digne-les-Bains",
    "Mende",
    "Bourg-en-Bresse",
    "Laval",
    "Saint-Lô",
    "Alençon",
    "Périgueux",
]

_ORG_PSEUDONYMS = [
    "Entreprise Dupont SARL",
    "Cabinet Lefort & Associés",
    "Société Marchais SAS",
    "Groupe Renaud & Fils",
    "Agence Bertin et Cie",
    "Maison Garnier",
    "Établissements Vidal",
    "Coopérative Fauvel",
    "Bureau Lacroix",
    "Atelier Baudry",
    "Compagnie Millet SA",
    "Fédération Deschamps",
    "Union Chevallier",
    "Association Forestier",
    "Réseau Morin",
    "Consortium Barbier",
]

_ADDRESS_PSEUDONYMS = [
    "12 rue des Lilas, 75011 Paris",
    "3 avenue Victor Hugo, 69003 Lyon",
    "47 boulevard Gambetta, 13001 Marseille",
    "8 rue de la République, 33000 Bordeaux",
    "25 place du Général de Gaulle, 59000 Lille",
    "11 rue Jean Jaurès, 44000 Nantes",
    "6 avenue de la Paix, 67000 Strasbourg",
    "32 cours Aristide Briand, 31000 Toulouse",
    "17 promenade des Anglais, 06000 Nice",
    "4 rue du Palais, 35000 Rennes",
    "9 rue des Fleurs, 51000 Reims",
    "14 boulevard Clemenceau, 21000 Dijon",
    "21 rue Nationale, 37000 Tours",
    "38 avenue Foch, 49000 Angers",
    "5 rue des Acacias, 76000 Rouen",
    "16 rue du Commerce, 86000 Poitiers",
]

_PSEUDONYMS_BY_TYPE: dict[PIIType, list[str]] = {
    PIIType.PERSON: _PERSON_PSEUDONYMS,
    PIIType.EMAIL: _EMAIL_PSEUDONYMS,
    PIIType.PHONE: _PHONE_PSEUDONYMS,
    PIIType.DATE_OF_BIRTH: _DATE_PSEUDONYMS,
    PIIType.LOCATION: _LOCATION_PSEUDONYMS,
    PIIType.ORG: _ORG_PSEUDONYMS,
    PIIType.ADDRESS_FULL: _ADDRESS_PSEUDONYMS,
}


class PseudonymizationStrategy:
    """Substitution cohérente : même valeur source → même pseudonyme dans le document.

    PERSON → prénom + nom fictifs français.
    EMAIL → adresse fictive dérivée du même catalogue de noms.
    PHONE → numéro mobile français fictif.
    DATE_OF_BIRTH → date fictive.
    LOCATION → commune française peu connue.
    ORG → raison sociale fictive.
    ADDRESS_FULL → adresse complète fictive.
    Autres types (NIR, IBAN, etc.) → labels positionnels [TYPE_N].
    Toutes les listes sont cycliques si le document contient plus d'entrées uniques
    que d'entrées pré-définies.
    """

    def name(self) -> str:
        return "pseudonymization"

    async def apply(
        self,
        content: str,
        spans: list[PIISpan],
        *,
        injection_suspected: bool = False,
    ) -> AnonymizedDocument:
        """Remplace chaque span par son pseudonyme (spans triés, sans chevauchement)."""
        # Clé (texte, type) : un même texte détecté sous deux types différents
        # (ex. « Paris » LOCATION puis ORG) reçoit un pseudonyme par type.
        pseudonyms: dict[tuple[str, PIIType], str] = {}
        distinct_values: Counter[PIIType] = Counter()
        occurrences: Counter[PIIType] = Counter()
        parts: list[str] = []
        cursor = 0
        for span in spans:
            # UNKNOWN : détecté (visible dans la trace) mais non anonymisé par convention
            if span.type == PIIType.UNKNOWN:
                continue
            # Chevauchement (précondition non respectée) : le span est ignoré.
            # Le traiter ferait reculer le curseur et recopier en clair une
            # partie de la PII précédente.
            if span.start < cursor:
                continue
            key = (span.text, span.type)
            if key not in pseudonyms:
                distinct_values[span.type] += 1
                pseudonyms[key] = _pseudonym(span.type, distinct_values[span.type])
            occurrences[span.type] += 1
            parts.append(content[cursor : span.start])
            parts.append(pseudonyms[key])
            cursor = span.end
        parts.append(content[cursor:])

        return AnonymizedDocument(
            source_id=hashlib.sha256(content.encode()).hexdigest(),
            content="".join(parts),
            strategy=self.name(),
            # Occurrences totales par type (cohérent avec MaskingStrategy).
            pii_count=dict(occurrences),
        )


def _pseudonym(pii_type: PIIType, rank: int) -> str:
    """Pseudonyme de la `rank`-ième valeur distincte (à partir de 1) de ce type."""
    pool = _PSEUDONYMS_BY_TYPE.get(pii_type)
    if pool is None:
        return f"[{pii_type}_{rank}]"
    return pool[(rank - 1) % len(pool)]
