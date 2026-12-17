"""Protection contre le piratage : blocage des essais répétés de code PIN, en-têtes de sécurité,
session courte pour l'administrateur."""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import TentativeConnexion


def adresse_ip(request):
    """Adresse du visiteur. Chez PythonAnywhere, elle est transmise dans l'en-tête X-Real-IP."""
    ip = request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR") or ""
    return ip.strip() or None


def est_bloque(identifiant, ip):
    """Trop d'essais ratés récemment, pour ce numéro ou depuis cette adresse ?"""
    depuis = timezone.now() - timedelta(minutes=settings.CONNEXION_BLOCAGE_MINUTES)
    rates = TentativeConnexion.objects.filter(quand__gte=depuis, reussie=False)
    if identifiant and rates.filter(identifiant=identifiant).count() >= settings.CONNEXION_ESSAIS_MAX:
        return True
    return bool(ip) and rates.filter(ip=ip).count() >= settings.CONNEXION_ESSAIS_MAX_IP


def noter(identifiant, ip, reussie):
    TentativeConnexion.objects.create(identifiant=(identifiant or "")[:150], ip=ip, reussie=reussie)
    if reussie:
        # Une connexion réussie remet le compteur à zéro pour ce numéro.
        TentativeConnexion.objects.filter(identifiant=identifiant, reussie=False).delete()
    # Le journal garde 6 mois.
    TentativeConnexion.objects.filter(quand__lt=timezone.now() - timedelta(days=180)).delete()


class EnTetesSecurite:
    """En-têtes de sécurité ajoutés à chaque réponse de l'application.

    - Content-Security-Policy (CSP) : le navigateur n'exécute que les scripts et styles venant du site
      lui-même (fichiers de static/). Aucun script ou style écrit dans une page n'est accepté
      ('unsafe-inline' retiré), aucune ressource d'un autre site (les polices sont hébergées ici).
    - Permissions-Policy : caméra (photo d'un reçu) autorisée pour le site seulement ; micro et
      position refusés.
    - Cache-Control : les pages d'un utilisateur connecté et les fichiers téléchargés (Excel, CSV,
      sauvegarde) ne sont jamais gardés par le navigateur ni par un serveur intermédiaire. Le mode
      hors ligne n'en dépend pas : il utilise sa propre réserve (service worker).

    Retour en arrière sans toucher au code : DJANGO_CSP_STRICTE=0 dans le fichier de démarrage remet
    l'ancienne politique (avec 'unsafe-inline').
    """

    CSP_STRICTE = ("default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; "
                   "img-src 'self' data: blob:; connect-src 'self'; worker-src 'self'; manifest-src 'self'; "
                   "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
    # L'administration Django (adresse secrète, réservée à l'administrateur) écrit encore quelques
    # styles dans ses pages : seuls les styles y sont tolérés, jamais les scripts.
    CSP_ADMIN = CSP_STRICTE.replace("style-src 'self'", "style-src 'self' 'unsafe-inline'")
    CSP_ANCIENNE = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                    "font-src 'self' data:; img-src 'self' data: blob:; connect-src 'self'; worker-src 'self'; "
                    "manifest-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
                    "frame-ancestors 'none'")

    def __init__(self, get_response):
        self.get_response = get_response

    def politique(self, request):
        if not settings.CSP_STRICTE:
            return self.CSP_ANCIENNE
        if request.path.startswith("/" + settings.ADMIN_URL):
            return self.CSP_ADMIN
        return self.CSP_STRICTE

    def __call__(self, request):
        reponse = self.get_response(request)
        reponse.setdefault("Content-Security-Policy", self.politique(request))
        reponse.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=(), payment=(), usb=()")
        reponse.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if not request.path.startswith((settings.STATIC_URL, "/sw.js", "/manifest.webmanifest")):
            connecte = getattr(getattr(request, "user", None), "is_authenticated", False)
            if connecte or reponse.get("Content-Disposition", "").startswith("attachment"):
                reponse["Cache-Control"] = "no-store, private"
                reponse["Pragma"] = "no-cache"
        return reponse


class SessionAdministrateur:
    """Les comptes administrateur sont déconnectés après quelques heures sans activité (les producteurs
    restent connectés sur leur téléphone). Ainsi un ordinateur oublié ouvert ne reste pas accessible."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.is_staff:
            request.session.set_expiry(settings.SESSION_ADMIN_SECONDES)
        return self.get_response(request)


class MotDePasseEquipe:
    """Règle de mot de passe pour l'équipe (administrateur, comptable, promoteur, comptes « Statut équipe ») :
    au moins 10 caractères, pas uniquement des chiffres, pas un mot de passe trop courant.

    Les producteurs et responsables gardent leur code PIN à 4-6 chiffres : la règle ne s'applique pas à eux.
    Elle ne vérifie que les NOUVEAUX mots de passe ; les mots de passe existants ne sont pas touchés."""

    def __init__(self):
        from django.contrib.auth.password_validation import CommonPasswordValidator, MinimumLengthValidator
        self.regles = [MinimumLengthValidator(10), CommonPasswordValidator()]

    def validate(self, password, user=None):
        from django.core.exceptions import ValidationError
        if user is None or not (user.is_staff or user.is_superuser):
            return
        for regle in self.regles:
            regle.validate(password, user)
        if password.isdigit():
            raise ValidationError("Le mot de passe d'un compte de l'équipe ne doit pas contenir que des chiffres.",
                                  code="mot_de_passe_chiffres")

    def get_help_text(self):
        return ("Compte de l'équipe : au moins 10 caractères, avec des lettres et des chiffres. "
                "(Les producteurs et responsables gardent leur code PIN.)")
