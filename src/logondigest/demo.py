"""Fictional, reproducible observations. No endpoints, accounts or credentials."""

from .models import Collection, Observation, Reason, Report, Subject

# Stable fixture IDs are explicit and shared by both languages.
DEMO_SPACE = "ebc4abbcb70a410b951f0404cfbd289a"
_SAMPLE = (
    (1, "Studio shared folder", "Dossier partagé du studio", Subject.PATH, Reason.ALLOW),
    (2, "Studio profile", "Profil du studio", Subject.PATH, Reason.UNREADABLE),
    (3, "Design archive", "Archives de création", Subject.PATH, Reason.NO_MATCH),
    (4, "Printing service", "Service d’impression", Subject.OBJECT, Reason.ALLOW),
    (5, "Finance records", "Dossiers financiers", Subject.PATH, Reason.CONFLICT),
    (6, "Operations team", "Équipe d’exploitation", Subject.OBJECT, Reason.NO_MATCH),
    (7, "Editorial team", "Équipe de rédaction", Subject.OBJECT, Reason.ALLOW),
    (8, "Production profile", "Profil de production", Subject.PATH, Reason.NO_MATCH),
    (9, "Research archive", "Archives de recherche", Subject.PATH, Reason.LOCAL),
    (10, "Guest services", "Service d’accueil", Subject.OBJECT, Reason.NO_MATCH),
    (11, "Studio laptops", "Portables du studio", Subject.OBJECT, Reason.NO_MATCH),
    (12, "Library group", "Groupe Bibliothèque", Subject.OBJECT, Reason.NO_MATCH),
)


def demo(lang: str = "en") -> Report:
    return Report(
        tuple(
            Observation(fr if lang == "fr" else en, scope, reason, f"{key:032x}")
            for key, en, fr, scope, reason in _SAMPLE
        ),
        synthetic=True,
        identity_space=DEMO_SPACE,
        collection=Collection.COMPLETE,
    )
