"""Copies de sécurité de la base de données et des fichiers envoyés (logo, reçus).

Le compte gratuit de PythonAnywhere n'a pas de tâches programmées : l'application fait donc elle-même
une copie par jour, à la première visite de la journée, et l'administrateur peut en télécharger une."""

import sqlite3
import time
import zipfile
from datetime import datetime
from pathlib import Path

from django.conf import settings


def dossier_sauvegardes():
    return Path(settings.SAUVEGARDES_DIR)


def faire_sauvegarde(dossier=None, garder=30):
    """Crée suivi-AAAA-MM-JJ-HHMMSS.zip (base + fichiers envoyés) et garde les `garder` dernières copies."""
    base = Path(settings.DATABASES["default"]["NAME"])
    if not base.exists():
        return None
    dossier = Path(dossier or dossier_sauvegardes())
    dossier.mkdir(parents=True, exist_ok=True)
    dossier.chmod(0o700)
    cible = dossier / f"suivi-{datetime.now():%Y-%m-%d-%H%M%S}.zip"
    # Copie cohérente même si quelqu'un enregistre une fiche au même moment. Elle est faite dans le
    # dossier des sauvegardes (pas dans /tmp), et les connexions sont bien fermées avant de zipper.
    copie = dossier / f".copie-{cible.stem}.sqlite3"
    src, dst = sqlite3.connect(base), sqlite3.connect(copie)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    try:
        with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copie, "db.sqlite3")
            media = Path(settings.MEDIA_ROOT)
            if media.exists():
                for f in media.rglob("*"):
                    if f.is_file():
                        z.write(f, Path("media") / f.relative_to(media))
    finally:
        copie.unlink(missing_ok=True)
    cible.chmod(0o600)
    anciennes = sorted(dossier.glob("suivi-*.zip"))[:-garder] if garder > 0 else []
    for f in anciennes:
        f.unlink()
    return cible


def verifier_sauvegarde(cible):
    """Vérifie une copie de sécurité SANS rien modifier : le zip est lisible, la base copiée est intacte
    (PRAGMA integrity_check) et contient autant de lignes que la vraie base, table par table, et tous
    les fichiers envoyés sont présents. Renvoie la liste des problèmes (vide = copie bonne)."""
    problemes = []
    cible = Path(cible)
    base = Path(settings.DATABASES["default"]["NAME"])
    copie = cible.parent / f".verif-{cible.stem}.sqlite3"
    try:
        with zipfile.ZipFile(cible) as z:
            abime = z.testzip()
            if abime:
                return [f"fichier abîmé dans le zip : {abime}"]
            noms = set(z.namelist())
            copie.write_bytes(z.read("db.sqlite3"))
        media = Path(settings.MEDIA_ROOT)
        if media.exists():
            manquants = [f for f in media.rglob("*") if f.is_file()
                         and str(Path("media") / f.relative_to(media)) not in noms]
            if manquants:
                problemes.append(f"{len(manquants)} fichier(s) envoyé(s) absent(s) de la copie")
        dst = sqlite3.connect(f"file:{copie}?mode=ro", uri=True)
        src = sqlite3.connect(f"file:{base}?mode=ro", uri=True)
        try:
            etat = dst.execute("PRAGMA integrity_check").fetchone()[0]
            if etat != "ok":
                problemes.append(f"base copiée abîmée : {etat}")
            tables = [t for (t,) in src.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            for t in tables:
                n_src = src.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                n_dst = dst.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                # La vraie base peut avoir reçu une ligne de plus entre-temps (fiche envoyée, connexion).
                if n_dst > n_src or n_src - n_dst > 5:
                    problemes.append(f"table {t} : {n_dst} lignes copiées pour {n_src}")
        finally:
            dst.close()
            src.close()
    except (OSError, KeyError, zipfile.BadZipFile, sqlite3.Error) as e:
        problemes.append(f"copie illisible : {e}")
    finally:
        copie.unlink(missing_ok=True)
    return problemes


def derniere_sauvegarde():
    copies = sorted(dossier_sauvegardes().glob("suivi-*.zip"))
    return copies[-1] if copies else None


class SauvegardeQuotidienne:
    """Une fois par jour au plus, à la première visite, fait une copie de sécurité.
    On ne regarde le dossier qu'une fois par heure, pour ne pas ralentir le site."""

    def __init__(self, get_response):
        self.get_response = get_response
        self.prochain_controle = 0

    def __call__(self, request):
        reponse = self.get_response(request)
        if settings.SAUVEGARDE_AUTO and time.time() >= self.prochain_controle:
            self.prochain_controle = time.time() + 3600
            try:
                derniere = derniere_sauvegarde()
                if derniere is None or time.time() - derniere.stat().st_mtime > 23 * 3600:
                    faire_sauvegarde()
            except Exception:  # une copie ratée ne doit jamais empêcher d'utiliser le site
                pass
        return reponse
