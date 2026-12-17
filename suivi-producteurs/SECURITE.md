# Sécurisation de l'application — rapport (décembre 2026)

Branche : `security/hardening`. Point de départ : `772ddbf` (version en service).
Origine : analyse passive OWASP ZAP 2.17.1 sur https://ciafce.pythonanywhere.com, 11 catégories d'alertes.

## 1. Résumé

- Les 11 alertes ont été analysées. Les 6 alertes réelles (4 moyennes, 2 faibles) sont **corrigées**. Les
  5 alertes informatives sont expliquées : 2 d'entre elles ont quand même donné lieu à une amélioration.
- Deux failles qui n'étaient pas dans le rapport ZAP ont été trouvées et corrigées :
  - les **pièces justificatives** de la caisse étaient accessibles sans connexion ;
  - les **fichiers envoyés** n'étaient contrôlés que par leur extension.
- **Aucune modification de la base de données** :
  - aucun modèle n'a changé (`makemigrations --check` : « No changes detected ») ;
  - aucune migration n'est lancée ;
  - aucun compte ni mot de passe n'est modifié.
- Le design, les pages, les adresses (URL), le mode hors ligne et les exports sont **inchangés**. Les captures
  avant/après sont identiques au pixel près ; seules les heures affichées changent.

## 2. Alertes ZAP

| # | Alerte | Risque | Explication simple | Origine | Correction | Statut |
|---|---|---|---|---|---|---|
| 1 | CSP : script-src unsafe-inline | Moyen | La politique autorisait les scripts écrits dans les pages. Une injection de code aurait donc pu s'exécuter. | `producteurs/securite.py` (CSP), 5 `<script>` et 8 `onclick`/`onchange` dans `templates/` | Scripts déplacés dans `static/js/app.js` (attributs `data-*`). CSP `script-src 'self'`. | **Corrigé** |
| 2 | CSP : style-src unsafe-inline | Moyen | Même chose pour les styles : une injection de style pouvait modifier la page. | CSP, 6 `style=` et 1 `<style>` dans `templates/` | Barres de largeur posées par `app.js` (`data-pct`), styles dans `app.css` et `impression.css`. CSP `style-src 'self'`. | **Corrigé**. Exception : l'administration Django (adresse secrète), qui écrit elle-même des styles dans ses pages. Les scripts y restent interdits. |
| 3 | Cross-Domain Misconfiguration (CORS) | Moyen | Une réponse disait « n'importe quel site peut lire ce fichier » (`Access-Control-Allow-Origin: *`). | Google Fonts (réponses `*`), et les fichiers statiques servis hors de Django. L'application Django n'envoie aucun en-tête CORS. | Polices hébergées sur le site, plus aucune ressource extérieure. `WHITENOISE_ALLOW_ALL_ORIGINS = False`. Test : aucun en-tête CORS. | **Corrigé**, à confirmer par la nouvelle analyse |
| 4 | Sub Resource Integrity manquant | Moyen | Un fichier chargé depuis un autre site n'était pas vérifié par une empreinte. | Feuille Google Fonts dans `base.html` et les 2 pages imprimables. SRI impossible : son contenu change selon le navigateur. | Polices copiées dans `static/fonts/` (licence SIL OFL). Plus aucune ressource externe. | **Corrigé** |
| 5 | Strict-Transport-Security absent | Faible | Le navigateur n'était pas obligé de toujours utiliser HTTPS. | Django l'envoyait déjà sur ses pages. Il manquait sur `/static/`, servi directement par PythonAnywhere. | WhiteNoise sert `/static/` à travers Django : HSTS 1 an + `includeSubDomains` partout. | **Corrigé**, si la ligne « Static files /static/ » est supprimée dans l'onglet Web |
| 6 | X-Content-Type-Options absent | Faible | Le navigateur pouvait deviner le type d'un fichier. | Même cause : `/static/` | Même correction : `nosniff` partout | **Corrigé** (même condition) |
| 7 | Authentication Request Identified | Info | ZAP signale simplement qu'il a trouvé la page de connexion. | `/connexion/` | Rien à corriger. Blocage déjà en place : 5 essais par numéro, 20 par appareil, pendant 15 min. | Informatif |
| 8 | Re-examine Cache-control Directives | Info | Des pages pouvaient être gardées en cache. | Pages connectées et téléchargements | `Cache-Control: no-store, private` sur toute réponse à un utilisateur connecté et sur tout fichier téléchargé. Le hors-ligne reste possible (réserve du service worker). | Informatif, **amélioré** |
| 9 | Retrieved from Cache | Info | Une réponse venait d'un cache intermédiaire. | Google Fonts ou fichiers statiques | Disparaît avec les polices locales. Le cache des CSS/JS publics est voulu (60 s). | Informatif |
| 10 | Session Management Response Identified | Info | ZAP signale le cookie de session. | Cookie `sessionid` | Déjà `Secure`, `HttpOnly`, `SameSite=Lax`. CSRF actif. | Informatif |
| 11 | User Controllable HTML Element Attribute | Info | Une valeur tapée dans l'adresse était recopiée dans la page. | `?retour=` (`producteurs/views.py`, `templates/mobile/saisie.html`) | Django échappait déjà la valeur. Désormais seule la valeur `semaines` est acceptée. | Informatif, **amélioré** |

## 3. Autres corrections

- **Pièces justificatives** : `/media/pieces/` exige une connexion d'un compte de l'équipe (`gestion.fichier_envoye`).
  Le logo reste public, car il s'affiche sur la page de connexion.
- **Fichiers envoyés** (`producteurs/fichiers.py`) :
  - 5 Mo au maximum ;
  - le vrai contenu est vérifié : signature PDF, PNG, JPEG ou WebP, et SVG sans script ;
  - le contrôle est fait dans les formulaires, donc sans migration.
- **Mot de passe de l'équipe** (`MotDePasseEquipe`) :
  - au moins 10 caractères, pas uniquement des chiffres, pas un mot de passe courant ;
  - concerne seulement les nouveaux mots de passe des comptes « Statut équipe » ;
  - les codes PIN des producteurs et des responsables ne changent pas.
- **Dépendances** : versions fixées. Django 5.2.20 (LTS, suivi jusqu'en avril 2028), openpyxl 3.1.5, whitenoise 6.12.0.
  `pip-audit` : aucune faille connue.
- **Autres en-têtes** : `Cross-Origin-Resource-Policy: same-origin` ; `Permissions-Policy` complétée
  (payment, usb).
- **Export Excel** : il plantait quand aucun producteur n'existait. Corrigé.
- **Script d'installation** :
  - copie de sécurité **obligatoire et vérifiée** (`sauvegarder --verifier`) ;
  - **plus aucune migration automatique** sur une base existante.

## 4. Fichiers modifiés

- `producteurs/securite.py` : CSP, cache, règle de mot de passe.
- `suivi/settings.py`, `requirements.txt`.
- `producteurs/fichiers.py` (nouveau), `forms.py`, `admin.py`, `gestion.py`, `views.py`, `suivi/urls.py`.
- `producteurs/sauvegarde.py`, `management/commands/sauvegarder.py`, `installer_pythonanywhere.sh`.
- `static/js/app.js` (nouveau), `static/css/polices.css` (nouveau), `static/fonts/` (nouveau),
  `static/css/app.css`, `static/css/impression.css`.
- Gabarits : `base.html`, `_calendrier.html`, `gestion/caisse.html`, `fiche.html`, `paiement_imprimable.html`,
  `paiement_mois.html`, `paiements.html`, `prets.html`, `rapport.html`, `rapport_imprimable.html`,
  `tableau.html`, `sw.js`.
- `producteurs/tests.py`, `producteurs/rapports.py`, `README.md`, `SECURITE.md`.

## 5. Tests effectués (jamais sur les données réelles)

Les tests ont utilisé une base séparée, remplie de données inventées (`DJANGO_DB_PATH`), avec les réglages
de production (`DEBUG=0`).

- **79 tests automatiques** Django réussis, dont 12 nouveaux sur la sécurité.
- **Parcours de 29 pages** dans un navigateur :
  - avec chaque rôle : administrateur, responsable, comptable, promoteur, producteur ;
  - sur ordinateur et sur téléphone (Pixel 7) ;
  - résultat : **aucune violation CSP, aucune erreur JavaScript, aucune page en erreur**. Seul message :
    l'avertissement « unload » de Chromium dans l'administration Django, déjà présent avant.
- **29 tests de fonctionnement** réussis :
  - connexion et déconnexion ;
  - caisse avec pièce PDF (vrai PDF accepté, faux refusé) ;
  - prêts : cases à cocher, recherche, total, 2 prêts créés ;
  - filtres et listes automatiques ;
  - rapport, impression et Excel ;
  - paiement du mois ;
  - sauvegarde ;
  - accès aux pièces : administrateur oui, producteur non, visiteur non ;
  - paramètre piégé ;
  - saisie d'une fiche par le producteur ;
  - « Mes semaines » ;
  - **mode hors ligne** (accueil gardé et page « Pas de réseau »).
- **Captures avant/après** : 58 comparées, design identique.
- **Script d'installation** simulé avec une base inventée :
  1. mise à jour normale : copie vérifiée, « aucune migration nécessaire », base identique à l'octet près
     (même empreinte md5) ;
  2. migration en attente : arrêt, base inchangée ;
  3. copie de sécurité impossible : arrêt ;
  4. retour à la version précédente : site fonctionnel, base inchangée.
- `manage.py check --deploy` : 2 avertissements attendus.
  - `SECURE_SSL_REDIRECT` : la redirection HTTPS est faite par PythonAnywhere (« Force HTTPS »).
  - `HSTS_PRELOAD` : ne s'applique pas à un sous-domaine de pythonanywhere.com.

## 6. Risques restants

- L'administration Django tolère les styles écrits dans ses pages. Son adresse est secrète et réservée à
  l'administrateur ; les scripts y restent interdits.
- Les producteurs restent connectés 60 jours sur leur téléphone. C'est voulu pour le terrain, mais en cas de
  téléphone perdu, il faut désactiver le compte du producteur.
- Les codes PIN font 4 à 6 chiffres. Ils sont protégés par le blocage après 5 essais.
- Les alertes 5 et 6 ne disparaissent que si la ligne `/static/` est supprimée de l'onglet Web.
- L'en-tête HSTS est envoyé au navigateur ; il ne peut pas être inscrit sur la liste « preload » (domaine
  pythonanywhere.com).
- Je n'avais pas accès au site en ligne : les origines des alertes 3, 8 et 9 sont déduites du code. La nouvelle
  analyse ZAP les confirmera.

## 7. Mise à jour sur PythonAnywhere (uniquement après accord)

1. **Copie sur l'ordinateur** : connecté en administrateur, menu **Sauvegarde**. Gardez le fichier `.zip` téléchargé.
2. **Files** : envoyez `suivi-producteurs.zip` (nouvelle version) et `suivi-producteurs-avant-securite.zip`
   (version actuelle, pour le retour en arrière) dans `/home/ciafce/`.
3. **Consoles → Bash** :
   ```bash
   cd ~ && unzip -oq suivi-producteurs.zip && bash suivi-producteurs/installer_pythonanywhere.sh ciafce.pythonanywhere.com
   ```
   Le script doit afficher :
   - « Copie vérifiée » ;
   - « Structure de la base : inchangée ».

   S'il affiche **ARRÊT**, ne cliquez pas sur Reload et faites le retour en arrière (section 9).
4. **Web** :
   - dans « Static files », **supprimez la ligne `/static/`** (bouton corbeille) ;
   - vérifiez que « Force HTTPS » est activé ;
   - cliquez sur **Reload**.
5. **Vérifications** :
   - connexion administrateur, tableau de bord, caisse (ouvrir une pièce), rapport ;
   - sur un téléphone : accueil et fiche d'un producteur.

## 8. Sauvegarde et restauration

- **Copies automatiques** : une par jour, et une à chaque mise à jour. Elles sont dans `~/sauvegardes-suivi/`
  (30 gardées). Chaque copie contient la base `db.sqlite3` et le dossier `media/` (logo, pièces).
- **Vérifier une copie** :
  ```bash
  ~/.virtualenvs/suivi/bin/python ~/suivi-producteurs/manage.py sauvegarder --verifier
  ```
- **Restaurer** (seulement en cas de perte de données, et sur décision) :
  1. **Web** : désactivez le site (« Disable »).
  2. Lancez :
     ```bash
     cd ~/suivi-producteurs && cp db.sqlite3 db.sqlite3.avant-restauration
     unzip -o ~/sauvegardes-suivi/suivi-AAAA-MM-JJ-HHMMSS.zip db.sqlite3 'media/*'
     ```
  3. **Web** : Enable, puis Reload.

  Les saisies faites après la date de la copie sont perdues. C'est pourquoi la copie
  `db.sqlite3.avant-restauration` est gardée.

## 9. Retour à la version précédente

Cette mise à jour ne modifie pas la base : revenir en arrière ne touche pas aux données.

- **Retour rapide, sans réinstaller** (si un écran pose problème) :
  1. ouvrez le fichier WSGI (onglet Web) ;
  2. ajoutez `os.environ["DJANGO_CSP_STRICTE"] = "0"` sous les autres lignes `os.environ` ;
  3. cliquez sur Reload.

  Cela remet l'ancienne politique CSP.
- **Retour complet** :
  ```bash
  cd ~ && unzip -oq suivi-producteurs-avant-securite.zip && bash suivi-producteurs/installer_pythonanywhere.sh ciafce.pythonanywhere.com
  ```
  Puis cliquez sur Reload. La ligne `/static/` de l'onglet Web n'est pas nécessaire, car l'ancienne version sert
  aussi ses fichiers elle-même.

## 10. Nouvelle analyse passive avec ZAP

1. Après la mise à jour, ouvrez ZAP 2.17.1 et videz l'ancienne session (File → New Session).
2. **Manual Explore** : adresse `https://ciafce.pythonanywhere.com/` avec le navigateur lancé par ZAP.
3. Connectez-vous successivement :
   - en administrateur, puis visitez le tableau de bord, la caisse, les prêts, les paiements et le rapport ;
   - en producteur, sur l'accueil et la fiche.
4. N'utilisez **que l'analyse passive** : pas d'« Active Scan » sur le site en service, car il enverrait des
   formulaires.
5. **Alerts** : comparez avec la liste ci-dessus. Les alertes 7 et 10 resteront : ce sont des informations.
6. **Report → Generate Report** (HTML) et gardez-le avec ce document.
