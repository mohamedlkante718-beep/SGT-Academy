/* Petits comportements communs à toutes les pages.
   Ils étaient écrits directement dans les pages (onclick, onchange, <script>) ; ils sont réunis ici
   pour que la politique de sécurité (CSP) puisse refuser tout script écrit dans une page. */
(function () {
  "use strict";

  function chaque(selecteur, action) {
    document.querySelectorAll(selecteur).forEach(action);
  }

  // Application installable et utilisable sans réseau (adresse du service worker dans data-sw).
  var moi = document.currentScript;
  if (moi && moi.dataset.sw && "serviceWorker" in navigator) {
    navigator.serviceWorker.register(moi.dataset.sw).catch(function () {});
  }

  // Liste déroulante qui envoie son formulaire dès qu'on change de choix.
  chaque("[data-envoi-auto]", function (el) {
    el.addEventListener("change", function () { if (el.form) el.form.submit(); });
  });

  // Liste déroulante qui ouvre une autre page : data-aller="/gestion/producteur/0/" (0 = valeur choisie).
  chaque("[data-aller]", function (el) {
    el.addEventListener("change", function () {
      if (/^\d+$/.test(el.value)) location.href = el.dataset.aller.replace("/0/", "/" + el.value + "/");
    });
  });

  // Boutons « Imprimer » et « Réessayer ».
  chaque("[data-imprimer]", function (el) { el.addEventListener("click", function () { window.print(); }); });
  chaque("[data-recharger]", function (el) { el.addEventListener("click", function () { location.reload(); }); });

  // Barres de progression : la largeur est donnée par data-pct (0 à 100).
  chaque("[data-pct]", function (el) {
    var pct = parseFloat(String(el.dataset.pct).replace(",", "."));
    el.style.width = (isFinite(pct) ? Math.max(0, Math.min(100, pct)) : 0) + "%";
  });

  // Filtres par période (rapport, caisse) : changer une date passe en « dates libres » ;
  // choisir une période prédéfinie envoie le formulaire ; choisir une année aussi.
  var filtres = document.getElementById("filtres"), periode = document.getElementById("periode");
  if (filtres && periode) {
    ["debut", "fin"].forEach(function (id) {
      var champ = document.getElementById(id);
      if (champ) champ.addEventListener("change", function () { periode.value = "libre"; });
    });
    periode.addEventListener("change", function () { if (periode.value !== "libre") filtres.submit(); });
    var annee = filtres.querySelector("#annee");
    if (annee) annee.addEventListener("change", function () { periode.value = "annee"; filtres.submit(); });
  }

  // Accorder un prêt : trouver un nom en le tapant, compter les personnes cochées et le total prêté.
  var zone = document.getElementById("choix-producteurs");
  if (zone) {
    var filtre = document.getElementById("filtre-producteurs"), cases = zone.querySelectorAll(".case-prod");
    var montant = document.getElementById("id_pret-montant"), total = document.getElementById("total-prets");
    var sansAccents = function (t) { return t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); };
    var gras = function (texte) { var b = document.createElement("b"); b.textContent = texte; return b; };
    var compter = function () {
      var n = zone.querySelectorAll("input:checked").length;
      var m = parseInt((montant.value || "").replace(/\s/g, ""), 10) || 0;
      document.getElementById("nb-coches").textContent = n;
      cases.forEach(function (c) { c.classList.toggle("cochee", c.querySelector("input").checked); });
      total.hidden = !(n > 1 && m);
      total.replaceChildren(gras(n + " prêts"), " de " + m.toLocaleString("fr-FR") + " F : total prêté ",
        gras((n * m).toLocaleString("fr-FR") + " F"), ".");
    };
    filtre.addEventListener("input", function () {
      var q = sansAccents(filtre.value.trim());
      cases.forEach(function (c) { c.hidden = q && sansAccents(c.textContent).indexOf(q) < 0; });
    });
    filtre.addEventListener("keydown", function (e) { if (e.key === "Enter") e.preventDefault(); });
    document.getElementById("tout-decocher").addEventListener("click", function (e) {
      e.preventDefault();
      zone.querySelectorAll("input:checked").forEach(function (i) { i.checked = false; });
      compter();
    });
    zone.addEventListener("change", compter);
    montant.addEventListener("input", compter);
    compter();
  }

  // Foresterie : « + Ajouter une espèce » ajoute un bloc vide (copie du modèle <template>).
  var ajouter = document.getElementById("ajouter-espece"), modele = document.getElementById("modele-espece");
  if (ajouter && modele) {
    ajouter.addEventListener("click", function () {
      var k = parseInt(ajouter.dataset.suivant, 10) || 0;
      ajouter.dataset.suivant = k + 1;
      var bloc = modele.content.cloneNode(true);
      bloc.querySelectorAll("[id], [name], [for]").forEach(function (el) {
        ["id", "name", "for"].forEach(function (a) {
          if (el.hasAttribute(a)) el.setAttribute(a, el.getAttribute(a).replace("__p__", "ne_" + k));
        });
      });
      var nom = bloc.querySelector("input[type=text]");
      document.getElementById("nouvelles-especes").appendChild(bloc);
      if (nom) nom.focus();
    });
  }

  // Paiement du mois : total en direct, et la case se coche quand on tape un montant.
  var paie = document.querySelector("table.paie[data-modifiable]");
  if (paie) {
    var totalPaie = function () {
      var t = 0, n = 0;
      paie.querySelectorAll("tbody tr").forEach(function (tr) {
        var c = tr.querySelector("input[type=checkbox]"), m = tr.querySelector("[data-montant]");
        if (!c || !m) return;
        tr.classList.toggle("non-coche", !c.checked);
        if (c.checked) { n += 1; t += parseInt((m.value || "").replace(/\s/g, ""), 10) || 0; }
      });
      document.getElementById("total-paie").textContent = t.toLocaleString("fr-FR");
      document.getElementById("nb-paie").textContent = n;
    };
    paie.querySelectorAll("[data-montant]").forEach(function (m) {
      m.addEventListener("input", function () {
        if (m.value) m.closest("tr").querySelector("input[type=checkbox]").checked = true;
        totalPaie();
      });
    });
    paie.querySelectorAll("input[type=checkbox]").forEach(function (c) { c.addEventListener("change", totalPaie); });
    totalPaie();
  }
})();
