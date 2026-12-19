"""Foresterie : suivi par espèce sur la fiche de la semaine.

Le producteur d'un secteur de foresterie (nom contenant « forest », « pépini », « reboise » ou « sylvi »)
remplit, pour chaque espèce : plants produits, vivants, morts, regarnis, reboisés, vendus, la valeur des
plants vivants et le montant des ventes. Il peut ajouter une espèce ; le nom rejoint la liste commune
(proposée aux autres quand ils tapent), mais ses chiffres restent sur sa fiche.
"""

import re
from collections import defaultdict

from .models import Espece, LigneEspece, cle_espece

MOTS_FORESTERIE = ("forest", "pepini", "reboise", "sylvi")
CHAMPS = [c for c, _ in LigneEspece.CHAMPS]
# Cases qui décrivent ce que le producteur a aujourd'hui (on garde le dernier chiffre) ;
# les autres décrivent la semaine (on les additionne).
ETAT = ("vivants", "valeur_vivants")
NOUVELLES_VIDES = 1  # lignes « nouvelle espèce » affichées même sans JavaScript


def suit_especes(producteur):
    """Le bloc « par espèce » apparaît pour un producteur de foresterie, ou qui a déjà des espèces."""
    for s in producteur.produits_attribues().values_list("secteur__nom", flat=True).distinct():
        if any(m in cle_espece(s) for m in MOTS_FORESTERIE):
            return True
    return LigneEspece.objects.filter(fiche__producteur=producteur).exists()


def _entier(texte):
    texte = (texte or "").replace(" ", "").replace("\u202f", "").replace("\xa0", "").strip()
    if texte == "":
        return None
    if not texte.isdigit():
        raise ValueError
    return int(texte)


class SaisieEspeces:
    """Lit, vérifie et enregistre la partie « par espèce » du formulaire de la fiche."""

    def __init__(self, producteur, fiche, precedente, post=None):
        self.actif = suit_especes(producteur)
        self.erreurs = {}
        self.lignes = []      # espèces déjà suivies par le producteur
        self.nouvelles = []   # espèces tapées dans « Ajouter une espèce »
        if not self.actif:
            return
        actuelles = {l.espece_id: l for l in (fiche.especes.select_related("espece") if fiche else [])}
        avant = {l.espece_id: l for l in (precedente.especes.all() if precedente else [])}
        # Toutes les espèces que ce producteur a déjà remplies, pour les lui reproposer chaque semaine.
        ids = set(actuelles) | set(LigneEspece.objects.filter(fiche__producteur=producteur)
                                   .values_list("espece_id", flat=True))
        for e in Espece.objects.filter(pk__in=ids).order_by("nom"):
            ligne = {"espece": e, "prefixe": f"es_{e.pk}", "avant": avant.get(e.pk), "valeurs": {}, "brut": {}}
            existante = actuelles.get(e.pk)
            for c in CHAMPS:
                ligne["valeurs"][c] = getattr(existante, c) if existante else None
            self.lignes.append(ligne)
        if post is not None:
            self._lire(post)
        for i in range(len(self.nouvelles), len(self.nouvelles) + NOUVELLES_VIDES):
            self.nouvelles.append({"prefixe": f"ne_{i}", "nom": "", "brut": {}, "valeurs": {}})

    def _nombres(self, post, prefixe, ligne):
        for c in CHAMPS:
            brut = post.get(f"{prefixe}_{c}", "")
            ligne["brut"][c] = brut
            try:
                ligne["valeurs"][c] = _entier(brut)
            except ValueError:
                ligne["valeurs"][c] = None
                self.erreurs[f"{prefixe}_{c}"] = "Nombre entier uniquement"

    def _lire(self, post):
        for ligne in self.lignes:
            self._nombres(post, ligne["prefixe"], ligne)
        indices = sorted({int(m.group(1)) for k in post for m in [re.match(r"ne_(\d+)_", k)] if m})
        for i in indices[:50]:
            prefixe = f"ne_{i}"
            nom = " ".join(post.get(f"{prefixe}_nom", "").split())[:80]
            ligne = {"prefixe": prefixe, "nom": nom, "brut": {}, "valeurs": {}}
            self._nombres(post, prefixe, ligne)
            remplie = any(v not in (None, "") for v in ligne["brut"].values())
            if remplie and not nom:
                self.erreurs[f"{prefixe}_nom"] = "Écrivez le nom de l'espèce"
            if nom or remplie:
                self.nouvelles.append(ligne)

    def enregistrer(self, fiche, utilisateur):
        """Remplace les chiffres par espèce de cette fiche. Une espèce laissée vide est retirée de la fiche."""
        if not self.actif:
            return
        a_garder = {}
        for ligne in self.lignes:
            a_garder[ligne["espece"].pk] = (ligne["espece"], ligne["valeurs"])
        for ligne in self.nouvelles:
            if not ligne["nom"]:
                continue
            espece = Espece.objects.filter(cle=cle_espece(ligne["nom"])).first()
            if espece is None:
                espece = Espece.objects.create(nom=ligne["nom"], cree_par=utilisateur)
            ancien = a_garder.get(espece.pk, (espece, {}))[1]
            # Espèce déjà dans la liste : les cases remplies dans la nouvelle ligne l'emportent.
            fusion = {c: (ligne["valeurs"].get(c) if ligne["valeurs"].get(c) is not None else ancien.get(c))
                      for c in CHAMPS}
            a_garder[espece.pk] = (espece, fusion)
        fiche.especes.filter(espece_id__in=list(a_garder)).delete()
        for espece, valeurs in a_garder.values():
            if any(valeurs.get(c) is not None for c in CHAMPS):
                LigneEspece.objects.create(fiche=fiche, espece=espece, **{c: valeurs.get(c) for c in CHAMPS})


def noms_proposes():
    return list(Espece.objects.filter(actif=True).values_list("nom", flat=True))


def bilan_especes(fiches):
    """Chiffres par espèce sur une période : les cases de la semaine sont additionnées ; les plants
    vivants et leur valeur sont ceux de la dernière fiche de chaque producteur pour cette espèce."""
    par_espece = defaultdict(lambda: {c: 0 for c in CHAMPS} | {"producteurs": set()})
    detail = {}
    for f in sorted(fiches, key=lambda f: f.semaine):
        for l in f.especes.all():
            e = par_espece[l.espece.nom]
            e["producteurs"].add(f.producteur_id)
            d = detail.setdefault((f.producteur.nom, l.espece.nom), {c: 0 for c in CHAMPS})
            for c in CHAMPS:
                v = getattr(l, c)
                if c in ETAT:
                    if v is not None:
                        d[c] = v  # dernière valeur connue de ce producteur pour cette espèce
                elif v:
                    d[c] += v
                    e[c] += v
    for (prod, esp), d in detail.items():
        for c in ETAT:
            par_espece[esp][c] += d[c]
    especes = [{"nom": n, **{k: v for k, v in x.items() if k != "producteurs"}, "nb_producteurs": len(x["producteurs"])}
               for n, x in sorted(par_espece.items())]
    total = {c: sum(x[c] for x in especes) for c in CHAMPS}
    lignes = [{"producteur": p, "espece": e, **d} for (p, e), d in sorted(detail.items())]
    return {"especes": especes, "total": total, "detail": lignes} if especes else None
