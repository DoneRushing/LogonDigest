"""Fictional, reproducible observations. No endpoints, accounts or credentials."""

from .models import Observation, Reason, Report, Subject

# Only the bundled fixture has translations. Imported labels are source data.
_SAMPLE = (
    ("Studio shared folder", "Dossier partagé du studio", Subject.PATH, Reason.ALLOW),
    ("Studio profile", "Profil du studio", Subject.PATH, Reason.UNREADABLE),
    ("Design archive", "Archives de création", Subject.PATH, Reason.NO_MATCH),
    ("Printing service", "Service d’impression", Subject.OBJECT, Reason.ALLOW),
    ("Finance records", "Dossiers financiers", Subject.PATH, Reason.CONFLICT),
    ("Operations team", "Équipe d’exploitation", Subject.OBJECT, Reason.NO_MATCH),
    ("Editorial team", "Équipe de rédaction", Subject.OBJECT, Reason.ALLOW),
    ("Production profile", "Profil de production", Subject.PATH, Reason.NO_MATCH),
    ("Research archive", "Archives de recherche", Subject.PATH, Reason.LOCAL),
    ("Guest services", "Service d’accueil", Subject.OBJECT, Reason.NO_MATCH),
    ("Studio laptops", "Portables du studio", Subject.OBJECT, Reason.NO_MATCH),
    ("Library group", "Groupe Bibliothèque", Subject.OBJECT, Reason.NO_MATCH),
)


def demo(lang: str = "en") -> Report:
    return Report(
        tuple(
            Observation(fr if lang == "fr" else en, scope, reason)
            for en, fr, scope, reason in _SAMPLE
        ),
        synthetic=True,
    )
