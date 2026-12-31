"""Short labels and review guidance used by the local HTML renderer."""

from ..models import Reason

MESSAGES = {
    "title": ("Access review", "Revue des accès"),
    "scope": ("Directory permissions", "Autorisations de l’annuaire"),
    "demo": ("Synthetic data", "Données fictives"),
    "local": ("Local report", "Rapport local"),
    "note": (
        "The review covers matching ACL entries. Effective access requires a separate check.",
        "Cette revue porte sur les entrées des ACL. Les droits effectifs restent à vérifier.",
    ),
    "coverage": ("Review coverage", "Couverture"),
    "path": ("Path", "Chemin"),
    "object": ("Object", "Objet"),
    "paths": ("Paths", "Chemins"),
    "objects": ("Objects", "Objets"),
    "all": ("All", "Tout"),
    "confirmed": ("Confirmed", "Confirmé"),
    "potential": ("Potential", "Potentiel"),
    "indeterminate": ("Indeterminate", "Indéterminé"),
    "confirmed_note": ("No matching allow entry", "Aucune autorisation correspondante"),
    "potential_note": ("Access needs validation", "Accès à vérifier"),
    "indeterminate_note": ("Evidence is insufficient", "Preuves insuffisantes"),
    "filter": ("Filter by confidence", "Filtrer par niveau de confiance"),
    "items": ("Observations", "Observations"),
    "subject": ("Subject", "Élément"),
    "type": ("Type", "Type"),
    "finding": ("Evidence", "Constat"),
    "confidence": ("Confidence", "Confiance"),
    "next": ("Review step", "Vérification conseillée"),
    "empty": ("No matching observations.", "Aucune observation correspondante."),
    "footer": ("Generated locally", "Généré localement"),
}

# Each code has a concise finding and one practical next step in each language.
GUIDANCE = {
    Reason.ALLOW: (
        ("Allow entry observed", "Ask the owner to confirm effective access and business need."),
        (
            "Autorisation relevée",
            "Faire valider les droits effectifs et le besoin par le responsable.",
        ),
    ),
    Reason.NO_MATCH: (
        (
            "No matching allow entry",
            "Keep this result scoped to the reviewed ACL. Other access may exist.",
        ),
        (
            "Aucune autorisation correspondante",
            "Limiter cette conclusion à l’ACL examinée. D’autres droits peuvent exister.",
        ),
    ),
    Reason.CONFLICT: (
        ("Allow and deny entries", "Have the owner review restrictions and group membership."),
        ("Autorisations et refus", "Vérifier les restrictions et les groupes avec le responsable."),
    ),
    Reason.UNREADABLE: (
        ("ACL unavailable", "Record the gap and ask the owner for a verified access review."),
        (
            "ACL inaccessible",
            "Consigner la lacune et demander au responsable une revue des droits.",
        ),
    ),
    Reason.LOCAL: (
        ("Local path only", "Ask the endpoint owner to review local permissions."),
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
        ("Incomplete evidence", "Document which parts of the review could not be verified."),
        ("Preuves incomplètes", "Consigner les éléments qui restent à vérifier."),
    ),
}
