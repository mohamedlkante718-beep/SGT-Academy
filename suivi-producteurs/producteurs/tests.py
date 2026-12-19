from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import (CategorieCaisse, Depense, Fiche, LigneEffectif, LigneValeur, OperationCaisse, Pret, Producteur,
                     Produit, Responsable, Secteur)
from .services import debut_semaine, evolution

S1 = date(2026, 10, 14)
S2 = date(2026, 10, 21)
SAISIE_S2 = reverse("saisie_semaine", args=["2026-10-21"])


def compte(username, pin="1234"):
    return get_user_model().objects.create_user(username=username, password=pin)


def creer_producteur(nom, tel, produits=()):
    p = Producteur.objects.create(nom=nom, telephone=tel, utilisateur=compte(tel))
    p.produits.set(produits)
    return p


def produit(nom):
    return Produit.objects.get(secteur__nom="Élevage", nom=nom)


class CalculsTests(TestCase):
    def test_debut_semaine_mercredi(self):
        self.assertEqual(debut_semaine(date(2026, 10, 20)), S1)  # mardi → mercredi précédent
        self.assertEqual(debut_semaine(date(2026, 10, 21)), S2)

    def test_evolution(self):
        self.assertEqual(evolution(None, 10)["etat"], "nouveau")
        self.assertEqual(evolution(100, 150)["etat"], "hausse")
        self.assertEqual(evolution(100, 150)["pct"], 50.0)
        self.assertEqual(evolution(100, 80)["etat"], "baisse")
        self.assertEqual(evolution(5, 5)["etat"], "stable")
        self.assertEqual(evolution(3, 6, inverse=True)["etat"], "baisse")  # mortalités

    def test_secteurs_crees_par_les_migrations(self):
        self.assertEqual(list(Secteur.objects.values_list("nom", flat=True)), ["Élevage", "Agriculture", "Pépinière"])
        self.assertFalse(produit("Mortalités cailleteaux").valoriser)
        self.assertFalse(produit("Ovins & caprins").compter)

    def test_chargement_des_fiches_excel(self):
        call_command("charger_fiches_excel", verbosity=0)
        self.assertEqual(Producteur.objects.count(), 12)
        totaux = {s: sum(f.total_valeurs for f in Fiche.objects.filter(semaine=s))
                  for s in (date(2026, 10, 1), date(2026, 10, 8), S1)}
        self.assertEqual(totaux, {date(2026, 10, 1): 6_289_600, date(2026, 10, 8): 6_152_600, S1: 6_430_000})
        self.assertEqual(sum(d.montant for d in Depense.objects.all()), 278_000 + 150_000)
        alpha = Producteur.objects.get(nom="Alpha GANO")
        self.assertIn(produit("Nouvelles éclosions pintadeaux"), alpha.produits.all())
        self.assertFalse(produit("Nouvelles éclosions pintadeaux").valoriser)
        self.assertFalse(Fiche.objects.exclude(statut=Fiche.VALIDEE).exists())
        self.assertEqual(Fiche.objects.count(), 34)  # Thara KANOUTE n'a de fiche que pour la 3e semaine
        call_command("charger_fiches_excel", verbosity=0)  # relancer ne crée pas de doublon
        self.assertEqual(Fiche.objects.count(), 34)


class SaisieMobileTests(TestCase):
    def setUp(self):
        self.poulets, self.mort = produit("Poulets"), produit("Mortalités pintadeaux")
        self.p = creer_producteur("Alpha GANO", "76000001", [self.poulets, self.mort])
        self.autre = creer_producteur("Mariam KONE", "76000002")
        f = Fiche.objects.create(producteur=self.p, semaine=S1, statut=Fiche.VALIDEE)
        LigneEffectif.objects.create(fiche=f, produit=self.poulets, libelle="Poulets", quantite=45)
        LigneValeur.objects.create(fiche=f, produit=self.poulets, libelle="Poulets", montant=270000)
        self.client.login(username="76000001", password="1234")

    def test_connexion_par_telephone_avec_espaces(self):
        self.client.logout()
        self.assertContains(self.client.get(reverse("connexion")), "Centre d&#x27;Incubation Agroforestière Champ École")
        r = self.client.post(reverse("connexion"), {"username": "76 00 00 01", "password": "1234"})
        self.assertRedirects(r, reverse("accueil"))

    def test_producteur_ne_voit_pas_le_tableau_de_bord(self):
        self.assertRedirects(self.client.get(reverse("tableau")), reverse("accueil"))

    def test_seuls_les_produits_attribues(self):
        r = self.client.get(SAISIE_S2)
        self.assertContains(r, 'name="q_%d"' % self.poulets.pk)
        self.assertContains(r, 'name="v_%d"' % self.poulets.pk)
        self.assertContains(r, 'name="q_%d"' % self.mort.pk)
        self.assertNotContains(r, 'name="v_%d"' % self.mort.pk)  # une mortalité n'a pas de valeur
        self.assertNotContains(r, "Taureau")
        self.assertContains(r, "270 000 F")  # rappel de la semaine d'avant
        self.assertNotContains(r, "Dépenses")

    def test_envoyer_fiche(self):
        r = self.client.post(SAISIE_S2, {f"q_{self.poulets.pk}": "50", f"v_{self.poulets.pk}": "300000",
                                         f"q_{self.mort.pk}": "", "observations": "RAS"})
        self.assertRedirects(r, reverse("accueil"))
        f = Fiche.objects.get(producteur=self.p, semaine=S2)
        self.assertEqual((f.statut, f.total_valeurs, f.observations), (Fiche.SOUMISE, 300000, "RAS"))
        self.assertEqual([(l.produit, l.quantite) for l in f.effectifs.all()], [(self.poulets, 50)])
        self.assertFalse(Fiche.objects.filter(producteur=self.autre).exists())

    def test_valeur_non_numerique_refusee(self):
        r = self.client.post(SAISIE_S2, {f"q_{self.poulets.pk}": "cinquante"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Nombre entier uniquement")
        self.assertFalse(Fiche.objects.filter(semaine=S2).exists())

    def test_fiche_validee_verrouillee(self):
        self.client.post(reverse("saisie_semaine", args=["2026-10-14"]), {f"q_{self.poulets.pk}": "999"})
        self.assertEqual(Fiche.objects.get(semaine=S1).effectifs.get().quantite, 45)

    def test_correction_repasse_a_valider(self):
        f = Fiche.objects.get(semaine=S1)
        f.statut, f.commentaire = Fiche.A_CORRIGER, "Vérifiez le nombre de poulets"
        f.save()
        self.assertContains(self.client.get(reverse("accueil")), "Vérifiez le nombre de poulets")
        self.client.post(reverse("saisie_semaine", args=["2026-10-14"]), {f"q_{self.poulets.pk}": "44",
                                                                          f"v_{self.poulets.pk}": "270000"})
        f.refresh_from_db()
        self.assertEqual((f.statut, f.effectifs.get().quantite), (Fiche.SOUMISE, 44))


class ResponsableTests(TestCase):
    def setUp(self):
        self.r = Responsable.objects.create(nom="M. Traoré", telephone="76000100", utilisateur=compte("76000100"))
        self.mien = creer_producteur("Siaka KEITA", "76000003")
        self.mien.responsable = self.r
        self.mien.save()
        self.autre = creer_producteur("Thara KANOUTE", "76000004")
        self.fiche = Fiche.objects.create(producteur=self.mien, semaine=S1)
        Fiche.objects.create(producteur=self.autre, semaine=S1)
        Depense.objects.create(fiche=self.fiche, date=S1, categorie="aliments", montant=20000)
        self.client.login(username="76000100", password="1234")

    def test_voit_seulement_ses_producteurs_avec_finances(self):
        r = self.client.get(reverse("tableau"))
        self.assertEqual([l["producteur"].nom for l in r.context["lignes"]], ["Siaka KEITA"])
        self.assertEqual(len(r.context["a_valider"]), 1)
        self.assertEqual(r.context["lignes"][0]["depenses"], 20000)
        self.assertNotContains(r, "Secteurs et produits")  # pas de liens d'administration
        self.assertEqual(self.client.get(reverse("fiche_producteur", args=[self.autre.pk])).status_code, 404)

    def test_pas_d_acces_administration(self):
        r = self.client.get(reverse("admin:producteurs_producteur_changelist"))
        self.assertEqual(r.status_code, 302)

    def test_valider(self):
        url = reverse("fiche_producteur", args=[self.mien.pk])
        self.client.post(url, {"semaine": "2026-10-14", "decision": "valider"})
        self.fiche.refresh_from_db()
        self.assertEqual(self.fiche.statut, Fiche.VALIDEE)
        self.assertEqual(self.fiche.valide_par.username, "76000100")

    def test_correction_exige_un_commentaire(self):
        url = reverse("fiche_producteur", args=[self.mien.pk])
        r = self.client.post(url, {"semaine": "2026-10-14", "decision": "corriger"})
        self.assertContains(r, "Expliquez au producteur")
        self.client.post(url, {"semaine": "2026-10-14", "decision": "corriger", "commentaire": "Il manque les œufs"})
        self.fiche.refresh_from_db()
        self.assertEqual((self.fiche.statut, self.fiche.commentaire), (Fiche.A_CORRIGER, "Il manque les œufs"))


class RapportTests(TestCase):
    def setUp(self):
        call_command("charger_fiches_excel", verbosity=0)
        get_user_model().objects.create_superuser("chef", password="secret-123", first_name="Chef")
        self.client.login(username="chef", password="secret-123")
        self.octobre = "?periode=libre&debut=2026-10-01&fin=2026-10-31"

    def test_bornes_des_periodes(self):
        from .rapports import bornes
        j = date(2026, 10, 22)
        self.assertEqual(bornes("mois", j), (date(2026, 10, 1), date(2026, 10, 31)))
        self.assertEqual(bornes("mois_precedent", j), (date(2026, 9, 1), date(2026, 9, 30)))
        self.assertEqual(bornes("trimestre", j), (date(2026, 10, 1), date(2026, 12, 31)))
        self.assertEqual(bornes("libre", j, date(2026, 10, 20), date(2026, 10, 1)), (date(2026, 10, 1), date(2026, 10, 20)))

    def test_rapport_du_mois(self):
        r = self.client.get(reverse("rapport") + self.octobre)
        self.assertEqual(r.status_code, 200)
        tot = r.context["tot"]
        self.assertEqual((tot["nb"], tot["depenses"], tot["ventes"]), (34, 428_000, 198_500))
        alpha = next(l for l in r.context["lignes"] if l["producteur"].nom == "Alpha GANO")
        self.assertEqual((alpha["debut"], alpha["fin"]), (3_556_600, 3_705_500))  # 1er octobre → 14 octobre
        self.assertEqual(alpha["evo"]["ecart"], 148_900)
        self.assertEqual(len(r.context["courbe"]["points"]), 3)
        # Thara KANOUTE n'a pas de fiche avant le 14 : pas de valeur de départ dans le total.
        self.assertEqual((tot["debut"], tot["fin"]), (6_289_600, 6_430_000))

    def test_rapport_imprimable(self):
        r = self.client.get(reverse("rapport_imprimable") + self.octobre)
        self.assertContains(r, "Suivi des producteurs — Octobre 2026")
        self.assertContains(r, "CIAF/CE · Centre d&#x27;Incubation Agroforestière Champ École")
        self.assertContains(r, "Imprimer ou enregistrer en PDF")
        self.assertContains(r, "Détail par producteur")

    def test_export_excel(self):
        from io import BytesIO

        from openpyxl import load_workbook
        r = self.client.get(reverse("rapport_excel") + self.octobre)
        self.assertEqual(r["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        wb = load_workbook(BytesIO(r.content))
        self.assertEqual(wb.sheetnames[0], "Récapitulatif")
        self.assertEqual(wb["Récapitulatif"]["A1"].value, "CIAF/CE · Suivi des producteurs — Récapitulatif")
        self.assertTrue(wb["Récapitulatif"]["A3"].value.startswith("Centre d'Incubation Agroforestière Champ École"))
        self.assertIn("Alpha GANO", wb.sheetnames)
        self.assertEqual(wb.sheetnames[-5:], ["Dépenses", "Ventes", "Prêts", "Caisse du centre", "Bilan financier"])
        self.assertEqual(wb["Dépenses"].max_row, 5 + 10 + 1)  # en-tête, 10 dépenses, total
        self.assertEqual(wb["Prêts"]["A6"].value, "Aucun prêt.")
        recap = wb["Récapitulatif"]
        self.assertEqual((recap["A6"].value, recap["E6"].value, recap["F6"].value), ("Alpha GANO", 3_556_600, 3_705_500))
        self.assertEqual(recap["G6"].value, '=IF(OR(E6="",F6=""),"",F6-E6)')

    def test_responsable_rapport_limite_a_ses_producteurs(self):
        r = Responsable.objects.create(nom="M. Traoré", telephone="76000100", utilisateur=compte("76000100"))
        Producteur.objects.filter(nom="Alpha GANO").update(responsable=r)
        self.client.login(username="76000100", password="1234")
        rep = self.client.get(reverse("rapport") + self.octobre)
        self.assertEqual([l["producteur"].nom for l in rep.context["lignes"]], ["Alpha GANO"])
        self.assertEqual(rep.context["tot"]["depenses"], 24_500 + 75_000)


class AdministrateurTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser("chef", password="secret-123")
        self.p = creer_producteur("Alpha GANO", "76000001", [produit("Poulets")])
        for s, montant in ((S1, 100000), (S2, 150000)):
            f = Fiche.objects.create(producteur=self.p, semaine=s)
            LigneValeur.objects.create(fiche=f, libelle="Poulets", montant=montant)
        Depense.objects.create(fiche=Fiche.objects.get(semaine=S2), date=S2, categorie="aliments", montant=20000)
        Pret.objects.create(producteur=self.p, date=S2, montant=50000)
        Pret.objects.create(producteur=self.p, date=S2, type=Pret.TYPE_REMBOURSEMENT, montant=10000)
        self.client.login(username="chef", password="secret-123")

    def test_tableau_montre_evolution_et_bilan(self):
        r = self.client.get(reverse("tableau"))
        ligne = r.context["lignes"][0]
        self.assertEqual((ligne["precedent"], ligne["actuel"]), (100000, 150000))
        self.assertEqual(ligne["evo"]["etat"], "hausse")
        self.assertEqual((ligne["resultat"], ligne["prets"]), (-20000, 40000))
        self.assertContains(r, "▲ +50 000 F")

    def test_filtre_par_secteur(self):
        pepiniere = Secteur.objects.get(nom="Pépinière")
        plants = Produit.objects.create(secteur=pepiniere, nom="Plants de manguiers", unite="plants")
        autre = creer_producteur("Pépiniériste", "76000009", [plants])
        Fiche.objects.create(producteur=autre, semaine=S2)
        r = self.client.get(reverse("tableau") + f"?semaine=2026-10-21&secteur={pepiniere.pk}")
        self.assertEqual([l["producteur"].nom for l in r.context["lignes"]], ["Pépiniériste"])
        self.assertEqual(len(self.client.get(reverse("tableau")).context["lignes"]), 2)

    def test_export_csv(self):
        r = self.client.get(reverse("tableau") + "?format=csv")
        self.assertIn("Alpha GANO;À valider;100000;150000;50000;20000;0;-20000;40000", r.content.decode("utf-8-sig"))

    def test_creer_producteur_avec_produits_et_pin(self):
        r = self.client.post(reverse("admin:producteurs_producteur_add"), {
            "nom": "Siaka KEITA", "produits": [produit("Poulets adultes").pk, produit("Poulets moyens").pk],
            "actif": "on", "ordre": "3", "telephone": "+223 66 00 00 03", "code_pin": "4321",
            "prets-TOTAL_FORMS": "0", "prets-INITIAL_FORMS": "0",
        })
        self.assertEqual(r.status_code, 302)
        p = Producteur.objects.get(nom="Siaka KEITA")
        self.assertEqual((p.telephone, p.produits.count()), ("+22366000003", 2))
        self.client.logout()
        self.assertTrue(self.client.login(username="+22366000003", password="4321"))

    def test_creer_responsable_et_attribuer_producteurs(self):
        r = self.client.post(reverse("admin:producteurs_responsable_add"), {
            "nom": "M. Traoré", "actif": "on", "producteurs": [self.p.pk],
            "telephone": "76 00 01 00", "code_pin": "5555"})
        self.assertEqual(r.status_code, 302)
        self.p.refresh_from_db()
        self.assertEqual(self.p.responsable.nom, "M. Traoré")
        self.assertTrue(self.client.login(username="76000100", password="5555"))


class PagesGestionTests(TestCase):
    """Les pages de gestion restent dans l'application (pas l'administration Django)."""

    def setUp(self):
        get_user_model().objects.create_superuser("chef", password="secret-123")
        self.client.login(username="chef", password="secret-123")
        self.p = creer_producteur("Alpha GANO", "76000001", [produit("Poulets")])
        self.fiche = Fiche.objects.create(producteur=self.p, semaine=S1)

    def test_pages_accessibles_et_menu_interne(self):
        for nom in ("producteurs", "responsables", "secteurs", "prets", "caisse", "producteur_ajouter", "responsable_ajouter",
                    "secteur_ajouter"):
            r = self.client.get(reverse(nom))
            self.assertEqual(r.status_code, 200, nom)
            if nom != "caisse":  # la caisse renvoie volontairement vers l'administration des catégories
                self.assertNotContains(r, "/admin/producteurs/")
        self.assertEqual(self.client.get(reverse("finances", args=[self.fiche.pk])).status_code, 200)

    def test_ajouter_producteur(self):
        r = self.client.post(reverse("producteur_ajouter"), {
            "nom": "Sada COULIBALY", "telephone": "76 11 22 33", "code_pin": "2468",
            "produits": [produit("Poulets").pk], "actif": "on", "ordre": "13"})
        self.assertRedirects(r, reverse("producteurs"))
        p = Producteur.objects.get(nom="Sada COULIBALY")
        self.assertEqual((p.telephone, p.produits.count()), ("76112233", 1))
        self.client.logout()
        self.assertTrue(self.client.login(username="76112233", password="2468"))

    def test_modifier_produits_sans_changer_le_pin(self):
        r = self.client.post(reverse("producteur_modifier", args=[self.p.pk]), {
            "nom": "Alpha GANO", "telephone": "76000001", "code_pin": "",
            "produits": [produit("Pintades").pk, produit("Dindes").pk], "actif": "on", "ordre": "1"})
        self.assertRedirects(r, reverse("producteurs"))
        self.assertEqual(sorted(x.nom for x in self.p.produits.all()), ["Dindes", "Pintades"])
        self.client.logout()
        self.assertTrue(self.client.login(username="76000001", password="1234"))

    def test_responsable_et_ses_producteurs(self):
        r = self.client.post(reverse("responsable_ajouter"), {
            "nom": "M. Traoré", "telephone": "76000100", "code_pin": "5555", "actif": "on", "producteurs": [self.p.pk]})
        self.assertRedirects(r, reverse("responsables"))
        self.p.refresh_from_db()
        self.assertEqual(self.p.responsable.nom, "M. Traoré")

    def test_secteur_pepiniere_avec_produits(self):
        pep = Secteur.objects.get(nom="Pépinière")
        data = {"nom": "Pépinière", "ordre": "3", "actif": "on",
                "produits-TOTAL_FORMS": "3", "produits-INITIAL_FORMS": "0",
                "produits-0-nom": "Plants de manguiers", "produits-0-unite": "plants", "produits-0-compter": "on",
                "produits-0-valoriser": "on", "produits-0-ordre": "1", "produits-0-actif": "on",
                "produits-1-ordre": "0", "produits-1-actif": "on", "produits-1-compter": "on", "produits-1-valoriser": "on",
                "produits-2-ordre": "0", "produits-2-actif": "on", "produits-2-compter": "on", "produits-2-valoriser": "on"}
        r = self.client.post(reverse("secteur_modifier", args=[pep.pk]), data)
        self.assertRedirects(r, reverse("secteurs"))
        self.assertEqual(list(pep.produits.values_list("nom", flat=True)), ["Plants de manguiers"])
        r = self.client.get(reverse("producteur_modifier", args=[self.p.pk]))
        self.assertContains(r, "Plants de manguiers")

    def test_saisir_depenses_et_ventes(self):
        url = reverse("finances", args=[self.fiche.pk])
        data = {"depenses-TOTAL_FORMS": "2", "depenses-INITIAL_FORMS": "0",
                "depenses-0-date": "2026-10-15", "depenses-0-categorie": "aliments", "depenses-0-montant": "25000",
                "depenses-0-description": "Aliment démarrage",
                "depenses-1-date": "2026-10-14",
                "ventes-TOTAL_FORMS": "2", "ventes-INITIAL_FORMS": "0",
                "ventes-0-date": "2026-10-16", "ventes-0-categorie": "Aviculture", "ventes-0-montant": "40000",
                "ventes-1-date": "2026-10-14"}
        r = self.client.post(url, data)
        self.assertRedirects(r, reverse("fiche_producteur", args=[self.p.pk]) + "?semaine=2026-10-14")
        self.fiche.refresh_from_db()
        self.assertEqual((self.fiche.total_depenses, self.fiche.total_ventes), (25000, 40000))

    def test_prets(self):
        self.client.post(reverse("prets"), {"action": "accorder", "pret-producteur": self.p.pk, "pret-date": "2026-10-20",
                                            "pret-montant": "100000", "pret-taux_interet": "10",
                                            "pret-description": "Achat poussins"})
        pret = Pret.objects.get(type="pret")
        self.assertEqual((pret.interets, pret.total_du), (10000, 110000))
        self.client.post(reverse("prets"), {"action": "rembourser", "rembt-pret_rembourse": pret.pk,
                                            "rembt-date": "2026-10-21", "rembt-montant": "30000"})
        r = self.client.get(reverse("prets"))
        self.assertEqual(r.context["tot"]["reste"], 80000)
        self.client.post(reverse("prets"), {"supprimer": Pret.objects.get(type="remboursement").pk})
        self.assertEqual(self.p.prets_en_cours(), 110000)

    def test_responsable_n_a_pas_acces(self):
        Responsable.objects.create(nom="R", telephone="76000200", utilisateur=compte("76000200"))
        self.client.login(username="76000200", password="1234")
        self.assertRedirects(self.client.get(reverse("producteurs")), reverse("tableau"))


class LogoTests(TestCase):
    def setUp(self):
        import tempfile
        from django.test import override_settings
        self.dossier = tempfile.mkdtemp()
        self.reglage = override_settings(MEDIA_ROOT=self.dossier)
        self.reglage.enable()
        get_user_model().objects.create_superuser("chef", password="secret-123")
        self.client.login(username="chef", password="secret-123")

    def tearDown(self):
        import shutil
        self.reglage.disable()
        shutil.rmtree(self.dossier, ignore_errors=True)

    def test_envoyer_le_logo_depuis_l_administration(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import Parametres
        self.assertNotContains(self.client.get(reverse("tableau")), 'class="logo"')
        image = SimpleUploadedFile("logo-ciaf.png", b"\x89PNG\r\n\x1a\n" + b"0" * 100, content_type="image/png")
        r = self.client.post(reverse("admin:producteurs_parametres_add"), {"logo": image})
        self.assertEqual(r.status_code, 302)
        url = Parametres.objects.get().logo.url
        self.assertContains(self.client.get(reverse("tableau")), f'<img class="logo" src="{url}"')
        self.client.logout()
        self.assertContains(self.client.get(reverse("connexion")), 'class="logo-connexion"')
        self.assertEqual(self.client.get(url).status_code, 200)
        # Une seule ligne de réglages : pas de deuxième « Ajouter ».
        self.client.login(username="chef", password="secret-123")
        self.assertEqual(self.client.get(reverse("admin:producteurs_parametres_add")).status_code, 403)

    def test_fichier_refuse(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        r = self.client.post(reverse("admin:producteurs_parametres_add"),
                             {"logo": SimpleUploadedFile("virus.exe", b"MZ", content_type="application/octet-stream")})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "extension")


class SuppressionTests(TestCase):
    def setUp(self):
        self.p = creer_producteur("Alpha GANO", "76000001", [produit("Poulets")])
        self.fiche = Fiche.objects.create(producteur=self.p, semaine=S1)
        LigneValeur.objects.create(fiche=self.fiche, libelle="Poulets", montant=1000)

    def test_producteur_supprime_sa_fiche_non_validee(self):
        self.client.login(username="76000001", password="1234")
        url = reverse("saisie_supprimer", args=["2026-10-14"])
        self.assertContains(self.client.get(url), "Oui, supprimer")
        self.assertTrue(Fiche.objects.exists())  # rien n'est supprimé sans confirmation
        self.assertRedirects(self.client.post(url), reverse("accueil"))
        self.assertFalse(Fiche.objects.exists())

    def test_producteur_ne_supprime_pas_une_fiche_validee(self):
        self.fiche.statut = Fiche.VALIDEE
        self.fiche.save()
        self.client.login(username="76000001", password="1234")
        self.client.post(reverse("saisie_supprimer", args=["2026-10-14"]))
        self.assertTrue(Fiche.objects.exists())

    def test_producteur_ne_supprime_pas_la_fiche_d_un_autre(self):
        creer_producteur("Autre", "76000002")
        self.client.login(username="76000002", password="1234")
        self.assertEqual(self.client.post(reverse("saisie_supprimer", args=["2026-10-14"])).status_code, 404)
        self.assertTrue(Fiche.objects.exists())

    def test_administrateur_supprime_meme_validee(self):
        self.fiche.statut = Fiche.VALIDEE
        self.fiche.save()
        get_user_model().objects.create_superuser("chef", password="secret-123")
        self.client.login(username="chef", password="secret-123")
        url = reverse("fiche_supprimer", args=[self.fiche.pk])
        self.assertContains(self.client.get(url), "Oui, supprimer définitivement")
        self.assertRedirects(self.client.post(url), reverse("fiche_producteur", args=[self.p.pk]))
        self.assertFalse(Fiche.objects.exists())

    def test_responsable_ne_supprime_pas(self):
        r = Responsable.objects.create(nom="R", telephone="76000200", utilisateur=compte("76000200"))
        self.p.responsable = r
        self.p.save()
        self.client.login(username="76000200", password="1234")
        self.client.post(reverse("fiche_supprimer", args=[self.fiche.pk]))
        self.assertTrue(Fiche.objects.exists())


class PretsEtCaisseTests(TestCase):
    def setUp(self):
        get_user_model().objects.create_superuser("chef", password="secret-123")
        self.client.login(username="chef", password="secret-123")
        self.p = creer_producteur("Alpha GANO", "76000001")
        self.q = creer_producteur("Mariam KONE", "76000002")

    def accorder(self, producteur, montant, taux="0", date_="2026-10-01", echeance=""):
        self.client.post(reverse("prets"), {"action": "accorder", "pret-producteur": producteur.pk, "pret-date": date_,
                                            "pret-montant": montant, "pret-taux_interet": taux, "pret-echeance": echeance})
        return Pret.objects.filter(type="pret").latest("id")

    def rembourser(self, pret, montant, date_="2026-10-10"):
        return self.client.post(reverse("prets"), {"action": "rembourser", "rembt-pret_rembourse": pret.pk,
                                                   "rembt-date": date_, "rembt-montant": montant})

    def test_pourcentages_retard_et_remboursement_complet(self):
        a = self.accorder(self.p, "100000", taux="10", echeance="2026-10-15")   # 110 000 à rembourser, échu
        b = self.accorder(self.q, "50000", echeance="2027-01-31")               # 50 000, pas encore échu
        self.rembourser(a, "55000")
        self.rembourser(b, "50000")
        from .caisse import portefeuille_prets
        lignes, t = portefeuille_prets(jusqu_au=date(2026, 10, 24))
        self.assertEqual((t["du"], t["rembourse"], t["reste"]), (160000, 105000, 55000))
        self.assertEqual((t["pct_rembourse"], t["pct_non_rembourse"]), (65.6, 34.4))
        etats = {l["pret"].producteur.nom: l["statut"] for l in lignes}
        self.assertEqual(etats, {"Alpha GANO": "retard", "Mariam KONE": "rembourse"})
        self.assertEqual((t["retard"], t["nb_retard"]), (55000, 1))

    def test_remboursement_superieur_au_reste_refuse(self):
        a = self.accorder(self.p, "20000")
        r = self.rembourser(a, "25000")
        self.assertContains(r, "Le reste à rembourser sur ce prêt est de 20")
        self.assertFalse(Pret.objects.filter(type="remboursement").exists())

    def test_echeance_avant_le_pret_refusee(self):
        r = self.client.post(reverse("prets"), {"action": "accorder", "pret-producteur": self.p.pk,
                                                "pret-date": "2026-10-20", "pret-montant": "1000",
                                                "pret-taux_interet": "0", "pret-echeance": "2026-10-01"})
        self.assertContains(r, "L&#x27;échéance doit être après la date du prêt.")

    def test_caisse_du_centre(self):
        salaires = CategorieCaisse.objects.get(nom="Salaires et indemnités")
        cuisine = CategorieCaisse.objects.get(nom="Alimentation / cuisine")
        apport = CategorieCaisse.objects.get(nom="Apport du promoteur")
        url = reverse("caisse") + "?periode=libre&debut=2026-10-01&fin=2026-10-31"
        for cat, lib, montant in ((apport, "Apport octobre", "500000"), (salaires, "Salaire gardien", "60000"),
                                  (cuisine, "Repas formation", "40000")):
            r = self.client.post(url, {"date": "2026-10-05", "categorie": cat.pk, "libelle": lib, "montant": montant,
                                       "mode_paiement": "especes"})
            self.assertEqual(r.status_code, 302)
        a = self.accorder(self.p, "100000", date_="2026-10-06")
        self.rembourser(a, "30000", date_="2026-10-20")
        r = self.client.get(url)
        b = r.context["b"]
        self.assertEqual((b["total_entrees"], b["total_sorties"], b["solde_periode"]), (530000, 200000, 330000))
        sorties = {l["categorie"]: l["montant"] for l in b["sorties"]}
        self.assertEqual(sorties, {"Salaires et indemnités": 60000, "Alimentation / cuisine": 40000,
                                   "Prêts accordés aux producteurs": 100000})
        self.assertContains(r, "Salaire gardien")
        self.assertEqual(OperationCaisse.objects.get(libelle="Salaire gardien").saisie_par.username, "chef")

    def test_justificatif_photo(self):
        import shutil
        import tempfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        dossier = tempfile.mkdtemp()
        with override_settings(MEDIA_ROOT=dossier):
            elec = CategorieCaisse.objects.get(nom="Électricité")
            recu = SimpleUploadedFile("recu.jpg", b"\xff\xd8\xff" + b"0" * 50, content_type="image/jpeg")
            self.client.post(reverse("caisse"), {"date": "2026-10-05", "categorie": elec.pk, "libelle": "Facture EDM",
                                                 "montant": "35000", "piece": recu})
            self.assertTrue(OperationCaisse.objects.get().piece.name.startswith("pieces/"))
        shutil.rmtree(dossier, ignore_errors=True)

    def test_rapport_excel_avec_caisse_et_prets(self):
        from io import BytesIO
        from openpyxl import load_workbook
        Fiche.objects.create(producteur=self.p, semaine=date(2026, 10, 7))
        CategorieCaisse.objects.get(nom="Électricité").operations.create(date=date(2026, 10, 9), libelle="Facture",
                                                                           montant=35000)
        self.accorder(self.p, "100000", taux="5")
        r = self.client.get(reverse("rapport_excel") + "?periode=libre&debut=2026-10-01&fin=2026-10-31")
        wb = load_workbook(BytesIO(r.content))
        self.assertIn("Caisse du centre", wb.sheetnames)
        self.assertEqual(wb["Prêts"]["G6"].value, "=D6+F6")
        self.assertEqual(wb["Prêts"]["E6"].value, 5.0)
        page = self.client.get(reverse("rapport") + "?periode=libre&debut=2026-10-01&fin=2026-10-31")
        self.assertContains(page, "Caisse du centre")

    def test_responsable_sans_acces_a_la_caisse(self):
        r = Responsable.objects.create(nom="R", telephone="76000200", utilisateur=compte("76000200"))
        self.p.responsable = r
        self.p.save()
        self.client.login(username="76000200", password="1234")
        self.assertRedirects(self.client.get(reverse("caisse")), reverse("tableau"))
        self.assertRedirects(self.client.get(reverse("prets")), reverse("tableau"))
        rapport = self.client.get(reverse("rapport"))
        self.assertNotIn("centre", rapport.context)


class RattrapageEtRapportAnnuelTests(TestCase):
    """Saisie des semaines passées depuis janvier, et rapport d'une année entière."""

    def setUp(self):
        self.p = creer_producteur("Awa", "70000001", [produit("Pintades")])
        self.admin = get_user_model().objects.create_user("chef", password="motdepasse", is_staff=True,
                                                         is_superuser=True)
        self.pc = produit("Pintades")

    def test_calendrier_des_semaines_depuis_janvier(self):
        from .services import calendrier
        Fiche.objects.create(producteur=self.p, semaine=date(2026, 1, 7))
        cal = calendrier(self.p, 2026)
        semaines = [x["semaine"] for m in cal["mois"] for x in m["semaines"]]
        self.assertEqual(semaines[0], date(2026, 1, 7))   # 1re semaine commençant en 2026 (un mercredi)
        self.assertEqual(semaines[-1], debut_semaine())   # jusqu'à la semaine en cours
        self.assertEqual(cal["mois"][0]["nom"], "Janvier")
        self.assertEqual(cal["remplies"], 1)
        self.assertEqual(cal["mois"][0]["remplies"], 1)

    def test_le_producteur_remplit_une_semaine_de_fevrier(self):
        self.client.login(username="70000001", password="1234")
        r = self.client.get(reverse("mes_semaines"))
        self.assertContains(r, "Février 2026")
        self.assertContains(r, reverse("saisie_semaine", args=["2026-02-04"]))
        r = self.client.post(reverse("saisie_semaine", args=["2026-02-04"]),
                             {f"q_{self.pc.pk}": "120", f"v_{self.pc.pk}": "300000", "retour": "semaines"})
        self.assertRedirects(r, reverse("mes_semaines") + "?annee=2026")
        f = Fiche.objects.get(producteur=self.p, semaine=date(2026, 2, 4))
        self.assertEqual((f.statut, f.total_valeurs), (Fiche.SOUMISE, 300_000))

    def test_l_administrateur_remplit_a_la_place_du_producteur(self):
        self.client.login(username="chef", password="motdepasse")
        self.assertContains(self.client.get(reverse("semaines_producteur", args=[self.p.pk])), "Mars 2026")
        url = reverse("saisie_admin", args=[self.p.pk, "2026-03-04"])
        self.assertContains(self.client.get(url), "à la place de Awa")
        r = self.client.post(url, {f"v_{self.pc.pk}": "250000"})
        self.assertRedirects(r, reverse("semaines_producteur", args=[self.p.pk]) + "?annee=2026")
        f = Fiche.objects.get(producteur=self.p, semaine=date(2026, 3, 4))
        self.assertEqual((f.statut, f.valide_par, f.total_valeurs), (Fiche.VALIDEE, self.admin, 250_000))
        # Un producteur n'a pas accès à cette page.
        self.client.login(username="70000001", password="1234")
        self.assertRedirects(self.client.get(url), reverse("accueil"), fetch_redirect_response=False)

    def test_rapport_annuel_mois_par_mois(self):
        for semaine, valeur, vente in ((date(2025, 12, 3), 50_000, 0), (date(2026, 1, 7), 100_000, 20_000),
                                       (date(2026, 1, 28), 120_000, 0), (date(2026, 3, 4), 150_000, 10_000)):
            f = Fiche.objects.create(producteur=self.p, semaine=semaine, statut=Fiche.VALIDEE)
            LigneValeur.objects.create(fiche=f, produit=self.pc, libelle=self.pc.nom, montant=valeur)
            if vente:
                f.ventes.create(date=semaine, description="Poulets", montant=vente)
        self.client.login(username="chef", password="motdepasse")
        r = self.client.get(reverse("rapport"), {"periode": "annee", "annee": "2026"})
        self.assertEqual((r.context["debut"], r.context["fin"]), (date(2026, 1, 1), date(2026, 12, 31)))
        self.assertEqual(r.context["titre"], "Année 2026")
        mois = r.context["mois_par_mois"]
        self.assertEqual(len(mois), 12)
        self.assertEqual((mois[0]["valeur"], mois[0]["ventes"], mois[0]["nb"]), (120_000, 20_000, 2))
        self.assertIsNone(mois[1]["valeur"])
        self.assertEqual(mois[2]["evo"]["ecart"], 30_000)
        self.assertEqual(r.context["tot"]["debut"], 50_000)  # fin décembre 2025
        self.assertIn(2025, r.context["annees"])
        r = self.client.get(reverse("rapport"), {"periode": "annee", "annee": "2025"})
        self.assertEqual(r.context["tot"]["fin"], 50_000)
        # Excel : une feuille « Mois par mois »
        from io import BytesIO
        from openpyxl import load_workbook
        r = self.client.get(reverse("rapport_excel"), {"periode": "annee", "annee": "2026"})
        wb = load_workbook(BytesIO(r.content))
        self.assertEqual(wb.sheetnames[1], "Mois par mois")
        self.assertEqual(wb["Mois par mois"]["A6"].value, "Janvier 2026")
        self.assertEqual(wb["Mois par mois"]["D6"].value, 120_000)


class SecuriteTests(TestCase):
    def setUp(self):
        creer_producteur("Awa", "70000001")

    def connexion(self, pin, tel="70000001", ip="10.0.0.1"):
        return self.client.post(reverse("connexion"), {"username": tel, "password": pin}, REMOTE_ADDR=ip)

    def test_blocage_apres_cinq_codes_faux(self):
        for _ in range(5):
            self.assertContains(self.connexion("0000"), "incorrect")
        r = self.connexion("1234")  # même le bon code est refusé pendant le blocage
        self.assertContains(r, "connexion est bloquée")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_connexion_reussie_remet_le_compteur_a_zero(self):
        from .models import TentativeConnexion
        for _ in range(3):
            self.connexion("0000")
        self.assertRedirects(self.connexion("1234"), reverse("accueil"), fetch_redirect_response=False)
        self.assertFalse(TentativeConnexion.objects.filter(reussie=False).exists())
        self.assertTrue(TentativeConnexion.objects.filter(reussie=True, identifiant="70000001").exists())

    def test_blocage_par_appareil(self):
        for i in range(20):
            self.connexion("0000", tel=f"7100000{i:02d}")
        self.assertContains(self.connexion("1234"), "connexion est bloquée")
        self.assertRedirects(self.connexion("1234", ip="10.0.0.2"), reverse("accueil"), fetch_redirect_response=False)

    def test_en_tetes_de_securite(self):
        r = self.client.get(reverse("connexion"))
        self.assertIn("frame-ancestors 'none'", r["Content-Security-Policy"])
        self.assertEqual(r["X-Frame-Options"], "DENY")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")

    def test_connexion_administration_passe_par_la_page_protegee(self):
        r = self.client.get(reverse("admin:login"))
        self.assertTrue(r["Location"].startswith(reverse("connexion")))

    def test_session_administrateur_courte(self):
        get_user_model().objects.create_user("chef", password="motdepasse", is_staff=True)
        self.client.post(reverse("connexion"), {"username": "chef", "password": "motdepasse"})
        self.client.get(reverse("tableau"))
        self.assertEqual(self.client.session.get_expiry_age(), 8 * 3600)

    def test_sauvegarde(self):
        import tempfile
        import zipfile
        from pathlib import Path
        from django.test import override_settings
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "db.sqlite3"
            import sqlite3
            with sqlite3.connect(base) as c:
                c.execute("create table t (x)")
            with override_settings(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": base}}):
                call_command("sauvegarder", dossier=str(Path(d) / "sauv"), verbosity=0, stdout=open("/dev/null", "w"))
            zips = list((Path(d) / "sauv").glob("suivi-*.zip"))
            self.assertEqual(len(zips), 1)
            self.assertIn("db.sqlite3", zipfile.ZipFile(zips[0]).namelist())


class SauvegardeTests(TestCase):
    def test_telechargement_et_copie_quotidienne(self):
        import tempfile
        import zipfile
        from io import BytesIO
        from pathlib import Path
        from django.test import override_settings
        get_user_model().objects.create_user("chef", password="motdepasse", is_staff=True)
        with tempfile.TemporaryDirectory() as d, override_settings(SAUVEGARDES_DIR=d, SAUVEGARDE_AUTO=True):
            # La base de test est en mémoire : on sauvegarde une vraie petite base SQLite.
            import sqlite3
            base = Path(d) / "base.sqlite3"
            c = sqlite3.connect(base)
            c.execute("create table t (x)")
            c.close()
            with override_settings(DATABASES={"default": {"NAME": base}}):
                from .sauvegarde import SauvegardeQuotidienne, faire_sauvegarde
                m = SauvegardeQuotidienne(lambda r: "ok")
                m(None)
                m(None)  # pas de 2e copie le même jour
                self.assertEqual(len(list(Path(d).glob("suivi-*.zip"))), 1)
                self.assertIsNotNone(faire_sauvegarde())
            self.client.login(username="chef", password="motdepasse")
            from unittest import mock
            with mock.patch("producteurs.sauvegarde.faire_sauvegarde", return_value=sorted(Path(d).glob("suivi-*.zip"))[-1]):
                r = self.client.get(reverse("sauvegarde"))
            self.assertEqual(r.status_code, 200)
            self.assertIn("db.sqlite3", zipfile.ZipFile(BytesIO(b"".join(r.streaming_content))).namelist())


class AccesReglagesTests(TestCase):
    def test_seul_l_administrateur_entre_dans_les_reglages(self):
        creer_producteur("Awa", "70000001")
        r = Responsable.objects.create(nom="Traoré", telephone="70000002", utilisateur=compte("70000002"))
        for tel in ("70000001", "70000002"):
            self.client.login(username=tel, password="1234")
            rep = self.client.get(reverse("admin:index"), follow=True)
            self.assertNotIn(reverse("admin:index"), rep.redirect_chain[-1][0])
            self.assertNotContains(self.client.get(reverse("tableau"), follow=True), "Réglages")
            self.client.logout()
        get_user_model().objects.create_user("chef", password="motdepasse", is_staff=True, is_superuser=True)
        self.client.login(username="chef", password="motdepasse")
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)
        self.assertContains(self.client.get(reverse("tableau")), "Réglages")


class PaiementsMensuelsTests(TestCase):
    """Le comptable prépare, le promoteur valide ou refuse, le comptable paie (sortie de caisse)."""

    def setUp(self):
        from django.contrib.auth.models import Group
        self.a = creer_producteur("Awa", "70000001")
        self.b = creer_producteur("Bina", "70000002")
        U = get_user_model()
        self.comptable = U.objects.create_user("compta", password="motdepasse", is_staff=True)
        self.comptable.groups.add(Group.objects.get(name="Comptable"))
        self.promoteur = U.objects.create_user("pdg", password="motdepasse", is_staff=True)
        self.promoteur.groups.add(Group.objects.get(name="Promoteur"))
        self.url = reverse("paiement_mois", args=["2026-10"])

    def preparer(self, action="envoyer", **montants):
        donnees = {"action": action}
        for p, m in montants.items():
            pk = getattr(self, p).pk
            donnees.update({f"p_{pk}": "1", f"m_{pk}": m, f"o_{pk}": "Prime"})
        return self.client.post(self.url, donnees)

    def test_circuit_complet(self):
        from .models import OperationCaisse, PaiementMensuel
        self.client.login(username="compta", password="motdepasse")
        self.assertContains(self.client.get(self.url), "Awa")
        self.preparer(a="50 000", b="30000")
        p = PaiementMensuel.objects.get(mois=date(2026, 10, 1))
        self.assertEqual((p.statut, p.total, p.prepare_par), (PaiementMensuel.A_VALIDER, 80_000, self.comptable))
        # Le comptable ne peut pas valider lui-même.
        self.client.post(self.url, {"action": "valider"})
        p.refresh_from_db()
        self.assertEqual(p.statut, PaiementMensuel.A_VALIDER)
        # Le promoteur refuse avec un commentaire…
        self.client.login(username="pdg", password="motdepasse")
        self.assertContains(self.client.get(reverse("tableau")), 'class="badge">1<')
        self.client.post(self.url, {"action": "refuser", "commentaire": "Bina : 25 000 seulement"})
        p.refresh_from_db()
        self.assertEqual((p.statut, p.valide_par), (PaiementMensuel.REFUSE, self.promoteur))
        # … le comptable corrige et renvoie, le promoteur valide.
        self.client.login(username="compta", password="motdepasse")
        self.preparer(a="50000", b="25000")
        self.client.login(username="pdg", password="motdepasse")
        self.client.post(self.url, {"action": "valider"})
        p.refresh_from_db()
        self.assertEqual((p.statut, p.total), (PaiementMensuel.VALIDE, 75_000))
        # Le promoteur ne peut pas modifier les montants après coup.
        self.preparer(a="999999")
        self.assertEqual(p.lignes.get(producteur=self.a).montant, 50_000)
        # Le comptable paie : deux sorties de caisse.
        self.client.login(username="compta", password="motdepasse")
        self.client.post(self.url, {"action": "payer", "date_paiement": "2026-11-05", "mode_paiement": "orange_money"})
        p.refresh_from_db()
        self.assertEqual(p.statut, PaiementMensuel.PAYE)
        ops = OperationCaisse.objects.filter(categorie__nom="Paiement des producteurs")
        self.assertEqual(sorted(o.montant for o in ops), [25_000, 50_000])
        self.assertEqual({o.tiers for o in ops}, {"Awa", "Bina"})
        self.assertContains(self.client.get(reverse("paiement_imprimer", args=["2026-10"])), "Signature du producteur")

    def test_mois_suivant_repris_et_montant_obligatoire(self):
        from .models import PaiementMensuel
        self.client.login(username="compta", password="motdepasse")
        self.preparer(action="enregistrer", a="40000")
        r = self.client.get(reverse("paiement_mois", args=["2026-11"]))
        self.assertContains(r, "repris du dernier paiement")
        self.assertContains(r, 'value="40000"')
        self.url = reverse("paiement_mois", args=["2026-11"])
        r = self.preparer(a="")
        self.assertContains(r, "Indiquez le montant")
        self.assertFalse(PaiementMensuel.objects.filter(mois=date(2026, 11, 1)).exists())

    def test_sans_role_on_consulte_seulement(self):
        get_user_model().objects.create_user("autre", password="motdepasse", is_staff=True)
        self.client.login(username="autre", password="motdepasse")
        self.assertContains(self.client.get(reverse("paiements")), "seulement consulter")
        self.preparer(a="10000")
        from .models import PaiementMensuel
        self.assertFalse(PaiementMensuel.objects.exists())


class PretGroupeTests(TestCase):
    """Un même prêt accordé d'un coup à plusieurs producteurs cochés, anciens producteurs compris."""

    def setUp(self):
        get_user_model().objects.create_user("chef", password="motdepasse", is_staff=True, is_superuser=True)
        self.client.login(username="chef", password="motdepasse")
        self.a = creer_producteur("Awa", "70000001")
        self.b = creer_producteur("Bina", "70000002")
        self.c = creer_producteur("Coumba", "70000003")
        self.c.actif = False
        self.c.save()

    def test_cases_a_cocher_avec_anciens_producteurs(self):
        r = self.client.get(reverse("prets"))
        self.assertContains(r, 'type="checkbox" name="pret-producteur"', count=3)
        self.assertContains(r, "Coumba (ne produit plus)")
        self.assertContains(r, 'id="filtre-producteurs"')

    def test_un_pret_par_producteur_coche(self):
        r = self.client.post(reverse("prets"), {
            "action": "accorder", "pret-producteur": [self.a.pk, self.c.pk], "pret-date": "2026-11-20",
            "pret-montant": "50000", "pret-taux_interet": "10", "pret-echeance": "2027-02-20",
            "pret-description": "Aliment volaille"}, follow=True)
        prets = Pret.objects.filter(type="pret").order_by("producteur__nom")
        self.assertEqual([(p.producteur.nom, p.montant, p.total_du, p.description) for p in prets],
                         [("Awa", 50_000, 55_000, "Aliment volaille"), ("Coumba", 50_000, 55_000, "Aliment volaille")])
        self.assertContains(r, "2 prêts de 50")

    def test_au_moins_un_producteur(self):
        r = self.client.post(reverse("prets"), {"action": "accorder", "pret-date": "2026-11-20",
                                                "pret-montant": "50000", "pret-taux_interet": "0"})
        self.assertContains(r, "Cochez au moins un producteur")
        self.assertFalse(Pret.objects.exists())


class InstallationTests(TestCase):
    def test_bouton_installer_et_manifeste(self):
        r = self.client.get(reverse("connexion"))
        self.assertContains(r, 'id="installer"')
        self.assertContains(r, "js/installer.js")
        self.assertContains(r, 'id="aide-installation"')
        m = self.client.get(reverse("manifest")).json()
        self.assertEqual((m["id"], m["display"], m["start_url"]), ("/", "standalone", "/"))
        self.assertEqual({i["sizes"] for i in m["icons"]}, {"192x192", "512x512"})
        self.assertIn("installer.js", self.client.get(reverse("service_worker")).content.decode())


class DurcissementSecuriteTests(TestCase):
    """Corrections de l'audit ZAP : CSP stricte, pas de CORS, cache, pièces protégées, paramètre retour,
    contrôle des fichiers envoyés, règle de mot de passe de l'équipe."""

    def setUp(self):
        import tempfile
        from django.test import override_settings
        self.dossier = tempfile.mkdtemp()
        self.reglage = override_settings(MEDIA_ROOT=self.dossier)
        self.reglage.enable()
        self.chef = get_user_model().objects.create_superuser("chef", password="secret-123")

    def tearDown(self):
        import shutil
        self.reglage.disable()
        shutil.rmtree(self.dossier, ignore_errors=True)

    def test_csp_stricte_sans_unsafe_inline_ni_site_exterieur(self):
        csp = self.client.get(reverse("connexion"))["Content-Security-Policy"]
        self.assertIn("script-src 'self';", csp)
        self.assertIn("style-src 'self';", csp)
        self.assertNotIn("unsafe-inline", csp)
        self.assertNotIn("https://", csp)

    def test_csp_de_l_administration_tolere_seulement_les_styles(self):
        from django.conf import settings
        self.client.login(username="chef", password="secret-123")
        csp = self.client.get("/" + settings.ADMIN_URL)["Content-Security-Policy"]
        self.assertIn("style-src 'self' 'unsafe-inline'", csp)
        self.assertIn("script-src 'self';", csp)

    def test_csp_ancienne_politique_possible_en_secours(self):
        from django.test import override_settings
        with override_settings(CSP_STRICTE=False):
            self.assertIn("unsafe-inline", self.client.get(reverse("connexion"))["Content-Security-Policy"])

    def test_aucune_page_ne_contient_de_script_ni_de_style_ecrit_dans_la_page(self):
        import re
        from django.conf import settings
        from django.template.loader import get_template
        dossier = settings.BASE_DIR / "templates"
        for f in dossier.rglob("*.html"):
            texte = f.read_text()
            self.assertIsNone(re.search(r"<script>|<style|\sstyle=\"|\son[a-z]+=\"", texte), f"{f} : code écrit dans la page")
            self.assertNotIn("googleapis", texte, f)
            get_template(str(f.relative_to(dossier)))

    def test_pas_d_en_tete_cors(self):
        r = self.client.get(reverse("connexion"), HTTP_ORIGIN="https://site-pirate.example")
        self.assertFalse(r.has_header("Access-Control-Allow-Origin"))
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r["X-Frame-Options"], "DENY")

    def test_pages_connectees_et_telechargements_jamais_en_cache(self):
        self.client.login(username="chef", password="secret-123")
        self.assertIn("no-store", self.client.get(reverse("tableau"))["Cache-Control"])
        self.assertIn("no-store", self.client.get(reverse("rapport_excel"))["Cache-Control"])

    def test_pieces_justificatives_reservees_a_l_equipe(self):
        from django.core.files.base import ContentFile
        op = OperationCaisse(date=date.today(), categorie=CategorieCaisse.objects.filter(sens="sortie").first(),
                             libelle="Repas", montant=1000)
        op.piece.save("recu.pdf", ContentFile(b"%PDF-1.4 test"), save=True)
        url = op.piece.url
        self.assertEqual(self.client.get(url).status_code, 302)  # pas connecté : page de connexion
        compte("70000001")
        self.client.login(username="70000001", password="1234")
        self.assertEqual(self.client.get(url).status_code, 404)  # producteur : refusé
        self.client.login(username="chef", password="secret-123")
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r["Cache-Control"])

    def test_logo_reste_public(self):
        from django.core.files.base import ContentFile
        from .models import Parametres
        p = Parametres()
        p.logo.save("logo.png", ContentFile(b"\x89PNG\r\n\x1a\n0000"), save=True)
        self.assertEqual(self.client.get(p.logo.url).status_code, 200)

    def test_parametre_retour_n_accepte_que_semaines(self):
        prod = creer_producteur("Awa", "70000002")
        self.client.login(username=prod.telephone, password="1234")
        r = self.client.get(reverse("saisie") + '?retour="><script>alert(1)</script>')
        self.assertEqual(r.context["retour"], "")
        self.assertNotContains(r, "alert(1)")
        r = self.client.get(reverse("saisie") + "?retour=semaines")
        self.assertEqual(r.context["retour"], "semaines")

    def test_controle_du_contenu_des_fichiers(self):
        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .fichiers import verifier_fichier
        ok = SimpleUploadedFile("recu.pdf", b"%PDF-1.7 contenu")
        self.assertIs(verifier_fichier(ok, ["pdf"]), ok)
        for faux in [SimpleUploadedFile("recu.pdf", b"<html><script>alert(1)</script>"),
                     SimpleUploadedFile("photo.jpg", b"GIF89a"),
                     SimpleUploadedFile("logo.svg", b"<svg onload=alert(1)></svg>"),
                     SimpleUploadedFile("page.html", b"<html>"),
                     SimpleUploadedFile("gros.png", b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024))]:
            with self.assertRaises(ValidationError, msg=faux.name):
                verifier_fichier(faux, ["pdf", "png", "jpg", "jpeg", "webp", "svg"])
        self.assertTrue(verifier_fichier(SimpleUploadedFile("logo.svg", b"<svg><path d='M0 0'/></svg>"), ["svg"]))

    def test_mot_de_passe_equipe_solide_mais_pin_des_producteurs_inchange(self):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            validate_password("1234", self.chef)
        with self.assertRaises(ValidationError):
            validate_password("82051111999", self.chef)
        validate_password("Ciaf-Bamako-2026", self.chef)
        validate_password("1234", compte("70000003"))  # producteur : code PIN accepté

    def test_sauvegarde_verifiee(self):
        import tempfile
        from .sauvegarde import faire_sauvegarde, verifier_sauvegarde
        compte("70000004")
        cible = faire_sauvegarde(tempfile.mkdtemp(), garder=2)
        if cible is not None:  # base de test en mémoire : pas de fichier à copier
            self.assertEqual(verifier_sauvegarde(cible), [])


class ForesterieParEspeceTests(TestCase):
    """Foresterie : chiffres par espèce, espèces ajoutées par le producteur, rapports, Réglages."""

    def setUp(self):
        from .models import Secteur
        self.foret = Secteur.objects.create(nom="Foresterie", ordre=5)
        self.plants = Produit.objects.create(secteur=self.foret, nom="Pépinière générale")
        self.moussa = creer_producteur("Moussa", "71000001", [self.plants])
        self.awa = creer_producteur("Awa", "71000002", [self.plants])
        self.eleveur = creer_producteur("Bakary", "71000003", [produit("Pintades")])
        self.semaine = debut_semaine()

    def envoyer(self, prod, donnees, semaine=None):
        self.client.login(username=prod.telephone, password="1234")
        url = reverse("saisie_semaine", args=[(semaine or self.semaine).isoformat()])
        return self.client.post(url, donnees)

    def test_bloc_visible_seulement_en_foresterie(self):
        self.client.login(username="71000001", password="1234")
        self.assertContains(self.client.get(reverse("saisie")), "Foresterie — par espèce")
        self.client.login(username="71000003", password="1234")
        self.assertNotContains(self.client.get(reverse("saisie")), "Foresterie — par espèce")

    def test_ajouter_une_espece_et_ses_chiffres(self):
        from .models import Espece, LigneEspece
        r = self.envoyer(self.moussa, {"ne_0_nom": "Néré", "ne_0_produits": "300", "ne_0_vivants": "280",
                                       "ne_0_morts": "20", "ne_0_vendus": "50", "ne_0_valeur_vivants": "140000",
                                       "ne_0_montant_ventes": "25000"})
        self.assertEqual(r.status_code, 302)
        nere = Espece.objects.get()
        self.assertEqual(nere.nom, "Néré")
        l = LigneEspece.objects.get()
        self.assertEqual((l.produits, l.vivants, l.morts, l.regarnis, l.vendus, l.montant_ventes),
                         (300, 280, 20, None, 50, 25000))
        # La semaine suivante, l'espèce est reproposée avec le rappel « semaine d'avant ».
        self.client.login(username="71000001", password="1234")
        page = self.client.get(reverse("saisie_semaine", args=[(self.semaine + timedelta(days=7)).isoformat()]))
        self.assertContains(page, 'name="es_%d_vivants"' % nere.pk)
        self.assertContains(page, "<b>280</b> vivants")

    def test_meme_espece_ecrite_autrement_n_est_pas_dupliquee(self):
        from .models import Espece, LigneEspece
        self.envoyer(self.moussa, {"ne_0_nom": "Néré", "ne_0_vivants": "10"})
        self.envoyer(self.awa, {"ne_0_nom": "  nere ", "ne_0_vivants": "5"})
        self.assertEqual(Espece.objects.count(), 1)
        self.assertEqual(LigneEspece.objects.filter(fiche__producteur=self.awa).get().espece.nom, "Néré")

    def test_les_chiffres_d_un_producteur_ne_s_affichent_pas_chez_un_autre(self):
        from .models import Espece
        self.envoyer(self.moussa, {"ne_0_nom": "Karité", "ne_0_vivants": "77"})
        karite = Espece.objects.get()
        self.client.login(username="71000002", password="1234")
        page = self.client.get(reverse("saisie"))
        self.assertNotContains(page, 'name="es_%d_vivants"' % karite.pk)  # pas sur sa fiche
        self.assertContains(page, '<option value="Karité">')               # seulement proposé dans la liste

    def test_nombre_faux_ou_nom_manquant_refuse_sans_rien_enregistrer(self):
        from .models import Fiche, LigneEspece
        r = self.envoyer(self.moussa, {"ne_0_nom": "Néré", "ne_0_vivants": "douze"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Nombre entier uniquement")
        r = self.envoyer(self.moussa, {"ne_0_nom": "", "ne_0_vivants": "12"})
        self.assertContains(r, "Écrivez le nom de l&#x27;espèce")
        self.assertFalse(Fiche.objects.exists())
        self.assertFalse(LigneEspece.objects.exists())

    def test_vider_une_espece_la_retire_de_la_fiche(self):
        from .models import Espece, LigneEspece
        self.envoyer(self.moussa, {"ne_0_nom": "Néré", "ne_0_vivants": "10"})
        pk = Espece.objects.get().pk
        self.envoyer(self.moussa, {f"es_{pk}_vivants": ""})
        self.assertFalse(LigneEspece.objects.exists())
        self.assertTrue(Espece.objects.filter(pk=pk).exists())  # le nom reste dans la liste commune

    def test_fiche_validee_verrouillee_pour_le_producteur(self):
        from .models import Espece, Fiche, LigneEspece
        self.envoyer(self.moussa, {"ne_0_nom": "Néré", "ne_0_vivants": "10"})
        Fiche.objects.update(statut=Fiche.VALIDEE)
        pk = Espece.objects.get().pk
        self.envoyer(self.moussa, {f"es_{pk}_vivants": "999"})
        self.assertEqual(LigneEspece.objects.get().vivants, 10)

    def test_rapport_par_espece_et_excel(self):
        from openpyxl import load_workbook
        from io import BytesIO
        s1, s2 = self.semaine - timedelta(days=14), self.semaine - timedelta(days=7)
        self.envoyer(self.moussa, {"ne_0_nom": "Néré", "ne_0_produits": "100", "ne_0_vivants": "90",
                                   "ne_0_vendus": "5", "ne_0_montant_ventes": "2500"}, s1)
        self.envoyer(self.moussa, {"ne_0_nom": "Néré", "ne_0_produits": "20", "ne_0_vivants": "95",
                                   "ne_0_vendus": "10", "ne_0_montant_ventes": "5000"}, s2)
        self.envoyer(self.awa, {"ne_0_nom": "Néré", "ne_0_vivants": "40"}, s2)
        get_user_model().objects.create_superuser("chef", password="secret-123")
        self.client.login(username="chef", password="secret-123")
        q = f"?periode=libre&debut={s1.isoformat()}&fin={self.semaine.isoformat()}"
        r = self.client.get(reverse("rapport") + q)
        nere = r.context["foresterie"]["especes"][0]
        self.assertEqual((nere["produits"], nere["vivants"], nere["vendus"], nere["montant_ventes"], nere["nb_producteurs"]),
                         (120, 95 + 40, 15, 7500, 2))  # vivants = dernier chiffre de chacun
        self.assertContains(r, "Foresterie — suivi par espèce")
        wb = load_workbook(BytesIO(self.client.get(reverse("rapport_excel") + q).content))
        self.assertIn("Foresterie par espèce", wb.sheetnames)
        page = self.client.get(reverse("fiche_producteur", args=[self.moussa.pk]) + f"?semaine={s2.isoformat()}")
        self.assertContains(page, "Foresterie — par espèce")

    def test_reglages_ajouter_une_espece_sans_doublon(self):
        from .models import Espece
        get_user_model().objects.create_superuser("chef", password="secret-123")
        self.client.login(username="chef", password="secret-123")
        r = self.client.post(reverse("admin:producteurs_espece_add"), {"nom": "Moringa", "actif": "on"})
        self.assertEqual(r.status_code, 302)
        r = self.client.post(reverse("admin:producteurs_espece_add"), {"nom": "MORINGA", "actif": "on"})
        self.assertContains(r, "Cette espèce existe déjà")
        self.assertEqual(Espece.objects.count(), 1)
        self.client.login(username="71000001", password="1234")
        self.assertContains(self.client.get(reverse("saisie")), '<option value="Moringa">')

    def test_donnees_passees_restent_visibles_si_le_produit_est_retire(self):
        from .models import Fiche
        s = self.semaine - timedelta(days=7)
        self.envoyer(self.moussa, {f"q_{self.plants.pk}": "500", f"v_{self.plants.pk}": "90000"}, s)
        self.moussa.produits.clear()
        self.client.login(username="71000001", password="1234")
        page = self.client.get(reverse("saisie_semaine", args=[s.isoformat()]))
        self.assertContains(page, "Pépinière générale")
        self.assertContains(page, 'value="500"')
        self.assertEqual(Fiche.objects.get().effectifs.get().quantite, 500)
