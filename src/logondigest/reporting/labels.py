"""Short labels and review guidance used by the local HTML renderer."""

from ..models import Reason

MESSAGES = {
    "title": ("Access review", "Revue des accès"),
    "demo": ("Sample report", "Données fictives"),
    "local": ("Local report", "Rapport local"),
    "theme": ("Dark mode", "Mode sombre"),
    "note": (
        "An ACL entry shows a declared permission. Verify effective access separately.",
        "Une entrée d’ACL décrit un droit déclaré. L’accès effectif reste à vérifier.",
    ),
    "unknown": (
        "Legacy audit. Completeness and the number of distinct resources are unknown. Coverage applies only to supplied rows.",
        "Ancien audit. Complétude et nombre de ressources distinctes inconnus. La couverture porte uniquement sur les lignes reçues.",
    ),
    "partial": (
        "Incomplete collection. Coverage applies only to received observations.",
        "Collecte incomplète. La couverture porte uniquement sur les observations reçues.",
    ),
    "duplicates": (
        "Duplicate object records excluded from coverage: {count}.",
        "Enregistrements d’objets en double exclus du calcul de couverture : {count}.",
    ),
    "ambiguous": (
        "{count} records excluded because their identities conflict. Coverage refers to the remaining observations only.",
        "{count} enregistrements exclus pour identité ambiguë. La couverture porte uniquement sur les autres observations.",
    ),
    "coverage": ("Coverage", "Couverture"),
    "assessed": ("assessed", "évalués"),
    "path": ("Path", "Chemin"),
    "object": ("AD object", "Objet AD"),
    "paths": ("Paths", "Chemins"),
    "objects": ("AD objects", "Objets AD"),
    "all": ("All findings", "Tous les constats"),
    "confirmed": ("Confirmed", "Confirmé"),
    "potential": ("Potential", "Potentiel"),
    "indeterminate": ("Indeterminate", "Indéterminé"),
    "filter": ("Filter findings", "Filtrer les constats"),
    "scope": ("Filter by type", "Filtrer par type"),
    "both": ("All types", "Tous les types"),
    "items": ("Findings", "Constats"),
    "subject": ("Resource", "Ressource"),
    "type": ("Type", "Type"),
    "finding": ("ACL evidence", "Constat"),
    "confidence": ("Confidence", "Confiance"),
    "next": ("Review step", "Vérification conseillée"),
    "empty": ("No findings for this selection.", "Aucun constat pour cette sélection."),
    "no_data": ("This report has no observations.", "Ce rapport ne contient aucun constat."),
    "unavailable": ("N/A", "N/D"),
    "guide": ("Reading guide", "Guide de lecture"),
    "back": ("Back to top", "Haut de page"),
    "potential_note": (
        "The access control list (ACL) contains a matching allow entry. Verify its effect.",
        "L’ACL contient une autorisation correspondante. Son effet reste à vérifier.",
    ),
    "indeterminate_note": (
        "Evidence is missing or conflicting. This check still counts toward the total.",
        "Les informations manquent ou se contredisent. Le contrôle reste inclus dans le total.",
    ),
    "confirmed_note": (
        "No matching allow entry was found in the ACL reviewed. Other access may exist.",
        "Seule l’absence d’autorisation correspondante dans l’ACL examinée est confirmée. "
        "D’autres droits peuvent exister.",
    ),
    "coverage_note": (
        "Coverage is the share of findings that could be assessed. It does not measure security.",
        "La couverture indique la part des contrôles évaluables. Elle ne mesure pas le niveau de sécurité.",
    ),
}

# Each code has a concise finding and one practical next step in each language.
GUIDANCE = {
    Reason.ALLOW: (
        ("Allow entry found", "Ask the owner to confirm effective access and the business need."),
        (
            "Autorisation relevée",
            "Demander au responsable de confirmer les droits effectifs et le besoin métier.",
        ),
    ),
    Reason.NO_MATCH: (
        (
            "No matching allow entry",
            "Limit this conclusion to the ACL reviewed. Other permissions may grant access.",
        ),
        (
            "Aucune autorisation correspondante",
            "Limiter cette conclusion à l’ACL examinée. D’autres droits peuvent exister.",
        ),
    ),
    Reason.CONFLICT: (
        ("Allow and deny entries", "Review restrictions and group membership with the owner."),
        ("Autorisation et refus", "Vérifier les restrictions et les groupes avec le responsable."),
    ),
    Reason.UNREADABLE: (
        ("ACL unavailable", "Ask the owner for a readable copy of the ACL."),
        ("ACL inaccessible", "Demander au responsable une copie lisible de l’ACL."),
    ),
    Reason.LOCAL: (
        ("Local path only", "Ask the device owner to review local permissions."),
        ("Chemin local", "Demander au responsable du poste de vérifier les droits locaux."),
    ),
    Reason.SKIPPED: (
        ("Outside review scope", "Document the exclusion when sharing coverage."),
        ("Hors périmètre", "Préciser cette exclusion dans le bilan de couverture."),
    ),
    Reason.MISSING: (
        ("Missing descriptor", "Request a complete record from the directory owner."),
        ("Descripteur manquant", "Demander un relevé complet au responsable de l’annuaire."),
    ),
    Reason.PARSE_ERROR: (
        (
            "Unverified descriptor",
            "Ask the owner to validate the original record before making changes.",
        ),
        ("Descripteur non vérifié", "Faire vérifier le relevé d’origine avant toute modification."),
    ),
    Reason.PARTIAL: (
        (
            "Incomplete evidence",
            "Document which parts of the review could not be verified.",
        ),
        ("Preuves incomplètes", "Consigner les éléments qui restent à vérifier."),
    ),
}
