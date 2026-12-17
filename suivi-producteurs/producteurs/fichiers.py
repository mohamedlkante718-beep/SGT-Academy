"""Contrôle des fichiers envoyés (pièces justificatives de la caisse, logo).

L'extension seule ne suffit pas : un fichier renommé en « .pdf » peut contenir autre chose. On vérifie
donc aussi la taille et les premiers octets du fichier (signature propre à chaque format).
Ce contrôle est fait dans les formulaires : la base de données et les fichiers déjà envoyés ne changent pas.
"""

import re

from django.core.exceptions import ValidationError

TAILLE_MAX = 5 * 1024 * 1024  # 5 Mo : largement assez pour la photo d'un reçu

SIGNATURES = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
}
SVG_DANGEREUX = re.compile(rb"<script|\bon[a-z]+\s*=|javascript:|<foreignObject|<iframe|<embed|<object", re.I)


def verifier_fichier(fichier, extensions):
    """Lève ValidationError si le fichier est trop gros ou si son contenu ne correspond pas à son extension."""
    if not fichier or not hasattr(fichier, "read") or getattr(fichier, "_committed", False):
        return fichier  # aucun nouveau fichier envoyé : on garde celui qui existe déjà
    if fichier.size > TAILLE_MAX:
        raise ValidationError("Fichier trop gros (5 Mo au maximum). Reprenez la photo en qualité normale.")
    ext = fichier.name.rsplit(".", 1)[-1].lower() if "." in fichier.name else ""
    if ext not in extensions:
        raise ValidationError("Cette extension de fichier est refusée. Formats acceptés : %s." % ", ".join(extensions))
    fichier.seek(0)
    debut = fichier.read(64 if ext != "svg" else TAILLE_MAX)
    fichier.seek(0)
    if ext == "webp":
        valide = debut[:4] == b"RIFF" and debut[8:12] == b"WEBP"
    elif ext == "svg":
        valide = b"<svg" in debut.lower() and not SVG_DANGEREUX.search(debut)
    else:
        valide = debut.startswith(SIGNATURES[ext])
    if not valide:
        raise ValidationError("Le contenu du fichier ne correspond pas à un vrai fichier %s." % ext.upper())
    return fichier
