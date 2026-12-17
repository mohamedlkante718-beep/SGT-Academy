# Suivi des producteurs — CIAF/CE

Application de suivi hebdomadaire des producteurs du **CIAF/CE — Centre d'Incubation Agroforestière Champ École**.

| Qui | Où | Ce qu'il fait |
|---|---|---|
| **Administrateur** | Ordinateur, page web `/gestion/` | Voit tout : valeur précédente, valeur actuelle, évolution (▲ hausse / ▼ baisse), dépenses, ventes, résultat net, prêts en cours. Il est le seul à créer les producteurs et les responsables, à **attribuer à chaque producteur ses produits** (et à les changer), à saisir les dépenses, les ventes et les prêts. Il peut aussi valider les fiches. |
| **Responsable** (ex. M. Traoré) | Ordinateur ou téléphone, même adresse | Voit **uniquement ses producteurs** et leur évolution, et **valide** leurs fiches, ou les renvoie au producteur pour correction avec un commentaire. Il voit aussi les finances et les rapports de ses producteurs, mais ne modifie rien. |
| **Producteur** | Téléphone (application installable) | Se connecte avec son numéro et son code PIN. Il remplit uniquement **les produits que l'administrateur lui a attribués** (quantité et/ou valeur), plus ses observations. Il voit ses chiffres de la semaine d'avant et le statut de ses fiches. |

**Secteurs et produits** : l'administrateur crée autant de secteurs qu'il veut, puis les produits de chaque secteur.
Pour chaque produit, il indique l'unité (têtes, œufs, kg, plants…) et s'il « se compte » (quantité), s'il « a une valeur » (F CFA), ou les deux.
Trois secteurs sont déjà créés :
- **Élevage**, avec les 28 produits de la fiche Excel ;
- **Agriculture**, vide, à compléter avec la fiche de M. Traoré ;
- **Pépinière**, vide, à compléter.

**Circuit d'une fiche** : le producteur envoie sa fiche (statut **À valider**). Le responsable la **valide**, ou demande une
**correction** avec un commentaire que le producteur voit sur son téléphone. Le producteur corrige et renvoie. Une fiche validée
ne peut plus être modifiée par le producteur. L'administrateur peut toujours la corriger dans l'administration.

La semaine de suivi va du **mercredi au mardi**, comme la fiche Excel de référence (du 14 au 20 octobre 2026).
On peut changer ce jour avec la variable `SEMAINE_JOUR_DEBUT`, où 0 = lundi.

## Mise en ligne sur PythonAnywhere (compte `gageetudes`)

### Méthode simple : fichier zip + script

L'application a sa propre adresse, **suivi.gage-etudes.org**. Elle ne touche ni à `www.gage-etudes.org` ni à
`gageetudes.pythonanywhere.com`.

1. **Créer l'application web vide** : onglet **Web** → **Add a new web app** → domaine `suivi.gage-etudes.org`
   → **Manual configuration** → **Python 3.13**.
2. **Relier l'adresse** : chez le fournisseur du nom de domaine `gage-etudes.org`, ajoutez un enregistrement
   **CNAME** `suivi` → l'adresse `webapp-…….pythonanywhere.com` affichée dans l'onglet Web, section **DNS setup**.
3. **Envoyer le code** : onglet **Files** → **Upload a file** → `suivi-producteurs.zip` dans `/home/gageetudes/`.
4. **Installer** : onglet **Consoles** → **Bash**, puis :
   ```bash
   unzip -o suivi-producteurs.zip && bash suivi-producteurs/installer_pythonanywhere.sh suivi.gage-etudes.org
   ```
   Le script installe tout, charge les fiches d'octobre, écrit le fichier de démarrage de CE site uniquement
   (il refuse d'écraser celui d'un autre site) et demande un nom et un mot de passe administrateur.
5. **Régler** dans l'onglet **Web** les éléments affichés à la fin du script (Virtualenv, Source code,
   Static files, certificat HTTPS, Force HTTPS), puis cliquez sur **Reload**.

Pour une mise à jour : envoyez le nouveau zip et relancez la même commande. La base de données est conservée.

### Méthode manuelle (avec git)

> Mêmes étapes 1 et 2 que ci-dessus (application web `suivi.gage-etudes.org` créée, CNAME en place), puis :

1. **Récupérer le code.** Dans l'onglet **Consoles**, ouvrez une console **Bash** et tapez :
   ```bash
   git clone -b claude/elegant-hypatia-q8zjzt https://github.com/mohamedlkante718-beep/SGT-Academy.git
   cd SGT-Academy/suivi-producteurs
   ```
   Si le dépôt est privé, GitHub demande un identifiant. Mettez votre nom d'utilisateur GitHub et, comme mot de passe,
   un *Personal access token* (GitHub → Settings → Developer settings → Personal access tokens).
2. **Créer l'environnement Python et installer Django :**
   ```bash
   mkvirtualenv suivi --python=python3.13
   pip install -r requirements.txt
   ```
3. **Créer la base, charger les fiches Excel d'octobre (semaines du 1er, du 8 et du 14) et créer le compte administrateur :**
   ```bash
   python manage.py migrate
   python manage.py charger_fiches_excel
   python manage.py createsuperuser
   python manage.py collectstatic --noinput
   ```
4. **Configurer l'application web** (onglet **Web**) :
   - Choisissez **Manual configuration** et Python 3.13, si vous créez une nouvelle application web.
   - **Virtualenv** : `/home/gageetudes/.virtualenvs/suivi`
   - **Source code** : `/home/gageetudes/SGT-Academy/suivi-producteurs`
   - **WSGI configuration file** : ouvrez-le, remplacez tout son contenu par celui de `pythonanywhere_wsgi.py`,
     et remplacez la clé secrète par une longue suite de caractères au hasard.
   - **Static files** : **aucune ligne**. L'application sert elle-même `/static/`, avec les protections de sécurité
     (si une ligne `/static/` existe, supprimez-la).
   - **Force HTTPS** : activé. C'est obligatoire pour installer l'application sur le téléphone.
   - Cliquez sur **Reload**.
5. Ouvrez `https://suivi.gage-etudes.org/gestion/` et connectez-vous avec le compte administrateur.

### Mettre à jour plus tard
```bash
cd ~/SGT-Academy && git pull
cd suivi-producteurs && workon suivi
python manage.py migrate && python manage.py collectstatic --noinput
```
Puis cliquez sur **Reload** dans l'onglet **Web**.

## Utilisation

**Donner l'accès à un producteur** : menu **Producteurs**, puis **Modifier** (ou **+ Ajouter un producteur**).
Cochez **ses produits**, choisissez son **responsable**, saisissez son **téléphone** et un **code PIN** de 4 à 6 chiffres, puis enregistrez. Communiquez-lui l'adresse
du site, son numéro et son code. Les 12 producteurs chargés depuis les fichiers Excel ont un numéro provisoire
« A-COMPLETER-… » : remplacez-le par leur vrai numéro et donnez-leur un code PIN.

**Installer l'application (téléphone ou ordinateur)** : ouvrez l'adresse du site et cliquez sur le bouton
**« 📲 Installer l'application »** en haut de la page, puis **« Installer »**. Une icône « Suivi CIAF/CE » apparaît sur
l'écran d'accueil du téléphone, ou sur le bureau et dans le menu Démarrer de l'ordinateur (Chrome ou Edge).
Sur iPhone / iPad, le bouton explique la marche à suivre dans Safari (Partager → « Sur l'écran d'accueil »).
Le bouton disparaît une fois l'application installée.

**Ajouter un secteur ou un produit** : menu **Secteurs et produits**. Cliquez sur **Ajouter**
pour un nouveau secteur, ou ouvrez un secteur et remplissez une ligne vide en bas (nom, unité, « se compte », « a une valeur »).
Ensuite, dans **Producteurs**, cochez ce produit pour les producteurs concernés : il apparaît aussitôt sur leur téléphone.
Pour retirer un produit sans perdre l'historique, décochez « actif ».

**Créer un responsable** : dans **Responsables** → **Ajouter**, saisissez son nom, son téléphone et un code PIN, puis cochez
les producteurs qu'il suit. Il se connecte à la même adresse que les producteurs et arrive sur « Mes producteurs ».

**Dépenses et ventes** : dans **Fiches, dépenses et ventes**, ouvrez la fiche du producteur pour la semaine,
puis remplissez les lignes « Dépenses » et « Ventes » en bas de la page.

**Prêts** : dans **Prêts**, ajoutez chaque prêt ou avance accordé et chaque remboursement reçu.
Le tableau de bord calcule le montant restant dû.

**Sans réseau (hors ligne)** : sur le téléphone du producteur, l'accueil et la fiche de la semaine restent disponibles
sans réseau, à condition d'avoir ouvert l'application une fois avec du réseau. Une fiche envoyée sans réseau est gardée sur
le téléphone (bandeau « fiche en attente d'envoi ») et part automatiquement dès que le réseau revient. Il ne faut pas se
déconnecter tant qu'une fiche est en attente. Les pages de l'administrateur et des responsables demandent du réseau.

**Supprimer une fiche envoyée par erreur** : le producteur peut la supprimer lui-même depuis son téléphone
(lien « Supprimer cette fiche » en bas de sa fiche) tant qu'elle n'est pas validée. Une fois validée, seul
l'administrateur peut la supprimer (lien « Supprimer cette fiche » en bas de la fiche du producteur). Une page demande
toujours de confirmer. Le responsable ne peut rien supprimer.

**Prêts** (menu **Prêts**) : « Accorder un prêt » (cochez **un ou plusieurs producteurs**, y compris ceux qui
ne produisent plus ; tapez un nom pour le trouver vite ; chacun reçoit le même montant), montant, **taux d'intérêt**, **date d'échéance**,
objet), puis « Enregistrer un remboursement » en choisissant le prêt concerné. La page affiche le total prêté, les
intérêts attendus, le **% remboursé et le % non remboursé**, le reste dû et les **prêts en retard** (échéance dépassée).

**Caisse du centre** (menu **Caisse du centre**, administrateur seulement) : toutes les entrées et sorties d'argent du
centre — salaires, alimentation / cuisine, électricité, eau, réparations, transport et carburant, fournitures,
communication, intrants, apports du promoteur, subventions, ventes du centre… — avec une photo du reçu si besoin.
La page donne les totaux par catégorie (en %), le solde de la période et le solde cumulé. Les prêts accordés et les
remboursements y sont comptés automatiquement. Nouvelles catégories : **Réglages** → **Catégories de caisse**.
Les rapports (web, PDF, Excel) contiennent une partie « Prêts » et, pour l'administrateur, « Caisse du centre ».

**Logo** : menu **Réglages**, rubrique **Logo**, cliquez sur **Ajouter**, choisissez l'image (PNG ou JPG), puis **Enregistrer**.
Il s'affiche en haut des pages, sur la page de connexion et dans le rapport imprimable. Pour le changer, ouvrez la même rubrique.

**Semaines passées (depuis janvier)** : sur son téléphone, le producteur touche **« 📅 Remplir les semaines passées »**.
Toutes les semaines de l'année s'affichent, mois par mois, avec « À remplir » ou le statut de la fiche. S'il n'a pas le
détail de chaque semaine, il remplit au moins la dernière semaine de chaque mois. L'administrateur peut aussi le faire
à sa place : fiche du producteur → **« Remplir les semaines passées »** (la fiche est alors validée d'office).

**Rapport annuel** : menu **Rapports** → période **« Une année entière »** → choisissez l'**année**. Le rapport (web, PDF,
Excel) ajoute un tableau **mois par mois** (valeur des productions, dépenses, ventes, résultat), et le fichier Excel une
feuille « Mois par mois » avec le détail par producteur.

**Sécurité** :
- après **5 codes faux** pour un même numéro (ou 20 depuis un même appareil), la connexion est bloquée **15 minutes** ;
- l'administration Django a une **adresse secrète** (fichier `.adresse_admin`), affichée à la fin du script
  d'installation et dans le menu **Réglages** ; `/admin/` ne répond plus ;
- l'administrateur est déconnecté après 8 heures sans activité ; le **journal des connexions** est dans Réglages ;
- HTTPS obligatoire, cookies protégés, interdiction d'afficher le site dans un autre site, aucun script externe ;
- politique de sécurité du contenu (CSP) **stricte** : aucun script ni style écrit dans les pages, aucune ressource
  d'un autre site (les polices sont hébergées dans `static/fonts/`) ; pas d'en-tête CORS ;
- les **pièces justificatives** de la caisse ne s'ouvrent que pour l'équipe connectée ; les fichiers envoyés sont
  contrôlés (5 Mo au plus, vrai contenu PDF/PNG/JPEG/WebP) ;
- mot de passe de l'équipe : 10 caractères au moins (les producteurs gardent leur code PIN) ;
- la mise à jour s'arrête si la copie de sécurité échoue, et ne modifie jamais la structure de la base sans accord.
  Détails, procédures de mise à jour, de retour en arrière et d'analyse ZAP : voir **`SECURITE.md`** ;
- **copie de sécurité** : l'application en fait une par jour toute seule (à la première visite de la journée) dans
  `~/sauvegardes-suivi/`, et une à chaque mise à jour ; les 30 dernières sont gardées. Le menu **Sauvegarde**
  télécharge une copie toute fraîche sur l'ordinateur (à faire de temps en temps, sur une clé USB par exemple).

**Paiement mensuel des producteurs** (menu **Paiements**) :
1. le **comptable** choisit le mois, coche les producteurs payés et indique les montants (repris du mois précédent
   pour gagner du temps), puis clique **« Envoyer au promoteur pour validation »** ;
2. le **promoteur** voit un chiffre rouge sur « Paiements », ouvre le mois et clique **« Valider »**, ou
   **« Refuser »** avec un commentaire (le comptable corrige et renvoie) ;
3. quand l'argent est remis, le comptable clique **« Marquer comme payé »** : chaque paiement devient une sortie de la
   **caisse du centre** (rubrique « Paiement des producteurs »). Un **état de paiement** à imprimer porte une colonne
   pour la signature de chaque producteur et les visas du comptable et du promoteur.

Comptes : **Réglages → Utilisateurs → Ajouter** (identifiant = numéro de téléphone, mot de passe), puis cochez
**« Statut équipe »** et ajoutez le groupe **Comptable** ou **Promoteur**. Le super-administrateur peut tout faire.

**Rapports** (menu **Rapports**, pour l'administrateur et les responsables, chacun sur ses producteurs) :
choisissez une période (ce mois-ci, le mois dernier, ce trimestre, une année au choix ou des dates libres) et, si besoin, un secteur.
Le rapport donne pour chaque producteur la valeur au début et à la fin de la période, l'évolution, les dépenses, les ventes,
le résultat net et les prêts, avec la courbe semaine par semaine et les dépenses par catégorie. Ensuite :
- **Version imprimable / PDF** : une page A4 avec en plus le détail produit par produit de chaque producteur.
  Bouton « Imprimer ou enregistrer en PDF », puis choisissez « Enregistrer au format PDF » comme imprimante.
- **Télécharger le fichier Excel** : un classeur dans l'esprit du fichier CIAF. Il contient un récapitulatif, une feuille
  par producteur (semaine par semaine), et les feuilles Dépenses, Ventes, Prêts et Bilan financier, avec des formules.

Le tableau de bord garde l'export CSV de la semaine et un lien direct vers le rapport imprimable de la semaine.

## Développement local
```bash
pip install -r requirements.txt
python manage.py migrate && python manage.py charger_fiches_excel && python manage.py createsuperuser
python manage.py runserver
python manage.py test producteurs   # 68 tests
```

## À venir
- **Volet agriculture** : la fiche de suivi agricole de M. Traoré sera intégrée dès réception
  (superficies, cultures, rendements…). En attendant, l'administrateur peut déjà ajouter les produits agricoles
  et de pépinière dans leurs secteurs, et les attribuer aux producteurs.
