/* app.js — l'ecran : relie les boutons au noyau. Rien n'est garde apres fermeture de la page. */
(function () {
  'use strict';
  var D = window.Dossier;
  var NOM_LISTE = 'dossier_eli7.txt';
  var EXEMPLE = 'Fichier de test pour le tampon de date ELI7.\n' +
    'Cree le 3 decembre 2026 a 07:00 (heure de Paris).\n' +
    'Code unique : e64956691833c897dc485481\n' +
    'Ce fichier ne sert qu a essayer la reception par Telegram.\n';

  function $(id) { return document.getElementById(id); }
  function noeud(balise, classe, texte) {
    var n = document.createElement(balise);
    if (classe) n.className = classe;
    if (texte !== undefined) n.textContent = texte;
    return n;
  }
  function vider(n) { while (n.firstChild) n.removeChild(n.firstChild); }
  function montrer(n, texte) { n.textContent = texte; n.hidden = !texte; }
  function pluriel(n, mot) { return n + ' ' + mot + (n > 1 ? 's' : ''); }
  function court(e) { return e.slice(0, 12) + '…' + e.slice(-6); }

  var etat = { fichiers: [], tour: 0, calcul: false, paye: false, liste: null, empreinte: null, quand: null };

  // ------------------------------------------------------------ onglets
  var onglets = [$('onglet-creer'), $('onglet-verifier')];
  function ouvrir(onglet) {
    onglets.forEach(function (o) {
      var actif = o === onglet;
      o.setAttribute('aria-selected', actif ? 'true' : 'false');
      o.tabIndex = actif ? 0 : -1;
      $(o.getAttribute('aria-controls')).hidden = !actif;
    });
  }
  onglets.forEach(function (o, i) {
    o.addEventListener('click', function () { ouvrir(o); });
    o.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      var autre = onglets[(i + 1) % 2];
      ouvrir(autre); autre.focus();
    });
  });

  // ------------------------------------------------------------ progression
  function progression(prefixe) {
    var bloc = $('progression-' + prefixe), barre = $('barre-' + prefixe), texte = $('texte-progression-' + prefixe);
    return {
      montrer: function (part, message) { bloc.hidden = false; barre.style.width = Math.round(Math.max(0, Math.min(1, part)) * 100) + '%'; texte.textContent = message; },
      cacher: function () { bloc.hidden = true; texte.textContent = ''; }
    };
  }

  // ------------------------------------------------------------ creer : les fichiers
  var progCreer = progression('creer');

  function totalOctets() { return etat.fichiers.reduce(function (s, f) { return s + f.taille; }, 0); }

  function dessinerFichiers() {
    var ul = $('liste-fichiers');
    vider(ul);
    etat.fichiers.forEach(function (f, i) {
      var li = noeud('li', 'fichier'), texte = noeud('div', 'fichier__texte');
      texte.appendChild(noeud('p', 'fichier__nom', f.nom));
      texte.appendChild(noeud('p', 'fichier__detail', D.tailleLisible(f.taille) + ' · ' + (f.empreinte ? court(f.empreinte) : 'calcul en attente')));
      li.appendChild(texte);
      if (!etat.paye) {
        var b = noeud('button', 'fichier__retirer', 'Retirer');
        b.type = 'button';
        b.setAttribute('aria-label', 'Retirer ' + f.nom);
        b.addEventListener('click', function () { etat.fichiers.splice(i, 1); renommer(); calculer(); });
        li.appendChild(b);
      }
      ul.appendChild(li);
    });
    var n = etat.fichiers.length, pret = n > 0 && !etat.calcul && etat.fichiers.every(function (f) { return f.empreinte; });
    $('libelle-choix').textContent = n ? 'Ajouter d’autres fichiers' : 'Choisir les photos';
    montrer($('bilan-fichiers'), n ? pluriel(n, 'fichier') + ' · ' + D.tailleLisible(totalOctets()) + (pret ? ' · empreintes calculées' : '') : '');
    var paiement = $('etape-paiement');
    paiement.classList.toggle('etape--fermee', !pret);
    $('etape-fichiers').classList.toggle('etape--faite', pret);
    majPayer();
  }

  function renommer() {
    var noms = D.nomsUniques(etat.fichiers.map(function (f) { return f.source.name; }));
    etat.fichiers.forEach(function (f, i) { f.nom = noms[i]; });
  }

  function calculer() {
    var tour = ++etat.tour, total = totalOctets() || 1, fait = 0;
    etat.fichiers.forEach(function (f) { if (f.empreinte) fait += f.taille; });
    etat.calcul = etat.fichiers.some(function (f) { return !f.empreinte; });
    dessinerFichiers();
    function suivant() {
      if (tour !== etat.tour) return;
      var f = etat.fichiers.filter(function (x) { return !x.empreinte; })[0];
      if (!f) { etat.calcul = false; progCreer.cacher(); ecarterDoublons(); dessinerFichiers(); return; }
      var avant = fait;
      D.empreinteFichier(f.source, function (lu) {
        if (tour === etat.tour) progCreer.montrer((avant + lu) / total, 'Calcul de l’empreinte : ' + f.nom);
      }).then(function (r) {
        if (tour !== etat.tour) return;
        f.empreinte = r.empreinte; f.crc = r.crc; f.taille = r.taille; fait = avant + r.taille;
        dessinerFichiers();
        suivant();
      }).catch(function () {
        if (tour !== etat.tour) return;
        etat.fichiers.splice(etat.fichiers.indexOf(f), 1);
        renommer();
        montrer($('message-creer'), 'Impossible de lire « ' + f.nom + ' ». Il a été retiré du dossier.');
        calculer();
      });
    }
    suivant();
  }

  function ecarterDoublons() {
    var vus = {}, avant = etat.fichiers.length;
    etat.fichiers = etat.fichiers.filter(function (f) { if (vus[f.empreinte]) return false; vus[f.empreinte] = true; return true; });
    var retires = avant - etat.fichiers.length;
    if (retires) { renommer(); montrer($('message-creer'), pluriel(retires, 'fichier') + ' en double ' + (retires > 1 ? 'ont été écartés' : 'a été écarté') + ' (contenu identique).'); }
  }

  $('choix-fichiers').addEventListener('change', function (e) {
    var choisis = Array.prototype.slice.call(e.target.files || []);
    e.target.value = '';
    if (!choisis.length || etat.paye) return;
    montrer($('message-creer'), '');
    var refus = '';
    choisis.forEach(function (source) {
      if (etat.fichiers.length >= D.LIMITES.fichiers) { refus = 'Le dossier est limité à ' + D.LIMITES.fichiers + ' fichiers. Les suivants n’ont pas été ajoutés.'; return; }
      if (totalOctets() + source.size > D.LIMITES.total) { refus = 'Le dossier est limité à ' + D.tailleLisible(D.LIMITES.total) + '. « ' + source.name + ' » n’a pas été ajouté.'; return; }
      etat.fichiers.push({ source: source, nom: source.name, taille: source.size, empreinte: null, crc: 0 });
    });
    renommer();
    montrer($('message-creer'), refus);
    calculer();
  });

  // ------------------------------------------------------------ creer : paiement (simule tant qu'aucun lien n'est regle)
  var REEL = !!D.lienPaiement(new Array(65).join('0')), CLE_ATTENTE = 'dossier-date-attente';
  var TEXTE_PAYER = REEL ? 'Payer 3 € par carte' : 'Essayer sans payer';
  function garder(valeur) {                                  // la liste d'un dossier paye survit a un rechargement de l'onglet
    try { if (valeur) localStorage.setItem(CLE_ATTENTE, JSON.stringify(valeur)); else localStorage.removeItem(CLE_ATTENTE); } catch (e) { /* stockage refuse : on s'en passe */ }
  }
  function gardee() {
    try {
      var v = JSON.parse(localStorage.getItem(CLE_ATTENTE) || 'null');
      return v && /^[0-9a-f]{64}$/.test(v.empreinte) && typeof v.liste === 'string' && D.empreinteOctets(D.octets(v.liste)) === v.empreinte ? v : null;
    } catch (e) { return null; }
  }
  function oublierSiComplet() {                              // dossier enregistre et tampon vu : plus rien a garder
    if ($('etape-remise').classList.contains('etape--faite') && $('etape-tampon').classList.contains('etape--faite')) garder(null);
  }
  function surveiller() {                                    // cherche le tampon tout seul : toutes les 15 secondes, 5 minutes
    var tour = etat.tour, empreinte = etat.empreinte, reste = 20, suivi = $('suivi-tampon');
    function fin(texte) { montrer(suivi, texte); }
    function regard() {
      if (tour !== etat.tour || empreinte !== etat.empreinte || $('etape-tampon').classList.contains('etape--faite')) return;
      if (reste-- <= 0) { fin('La recherche automatique s’est arrêtée. Si vous avez payé, touchez « Chercher le tampon ».'); return; }
      D.chercherTampon(empreinte).then(function (t) {
        if (tour !== etat.tour || empreinte !== etat.empreinte) return;
        if (t) { fin(''); $('bouton-chercher').click(); } else setTimeout(regard, 15000);
      }).catch(function () { if (tour === etat.tour) setTimeout(regard, 15000); });
    }
    fin('Après le paiement, la page cherche le tampon toute seule, toutes les 15 secondes pendant 5 minutes.');
    setTimeout(regard, 15000);
  }
  (function () {                                           // l'identite du vendeur et son contact, regles dans noyau.js
    var v = D.PAIEMENT.vendeur, c = D.PAIEMENT.contact, a = $('contact-vendeur');
    if (v) Array.prototype.forEach.call(document.querySelectorAll('.nom-vendeur'), function (n) { n.textContent = v; });
    if (c && /^[^\s@<>"']+@[^\s@<>"']+\.[A-Za-z]{2,}$/.test(c)) { a.textContent = c; a.href = 'mailto:' + c; }
  })();
  if (REEL) {
    $('etat-paiement').textContent = 'Paiement par carte sur la page sécurisée de Stripe. Le tampon est posé automatiquement après le paiement, en général en moins de deux minutes.';
    $('note-prix').textContent = 'Paiement par carte sur la page sécurisée de Stripe, qui s’ouvre dans un nouvel onglet. Gardez celui-ci ouvert.';
    $('bouton-payer').textContent = TEXTE_PAYER;
    $('bandeau-essai').hidden = true;
    $('pied-vendeur').textContent = 'Service vendu par ' + (D.PAIEMENT.vendeur || 'vendeur non renseigné') + '. Paiement encaissé par Stripe. La liste d’un dossier payé est gardée sur cet appareil tant qu’il n’est pas enregistré et tamponné.';
    $('texte-tampon').textContent = 'Dès que le paiement est reçu, le tampon est posé automatiquement, en général en moins de deux minutes. Pensez à enregistrer votre dossier à l’étape 3 : c’est lui qui prouve la date.';
    (function () {                                           // un dossier paye dont l'onglet a ete recharge : on rend la liste
      var v = gardee();
      if (!v) return;
      var boite = noeud('div', 'resultat'), liste = D.octets(v.liste);
      boite.appendChild(noeud('p', 'verdict', 'Un dossier préparé sur cet appareil attend peut-être son tampon. Sa liste a été gardée ici : enregistrez-la, c’est elle qui est tamponnée.'));
      boite.appendChild(noeud('p', 'empreinte', v.empreinte));
      var b1 = noeud('button', 'bouton bouton--plein', 'Enregistrer la liste'), b2 = noeud('button', 'bouton bouton--plein', 'Chercher son tampon'), b3 = noeud('button', 'lien-bouton', 'Oublier ce dossier'), zone = noeud('div', 'resultat');
      [b1, b2, b3].forEach(function (b) { b.type = 'button'; });
      b1.addEventListener('click', function () { telecharger(new Blob([liste], { type: 'text/plain' }), NOM_LISTE); });
      b2.addEventListener('click', function () { afficherTampon(zone, v.empreinte, 'ce dossier'); });
      b3.addEventListener('click', function () { garder(null); boite.parentNode.removeChild(boite); });
      [b1, b2, zone, b3].forEach(function (n) { boite.appendChild(n); });
      $('volet-creer').insertBefore(boite, $('volet-creer').firstChild);
    })();
  }

  function majPayer() {
    var pret = etat.fichiers.length > 0 && !etat.calcul && etat.fichiers.every(function (f) { return f.empreinte; });
    $('bouton-payer').disabled = !(pret && $('accord').checked) || etat.paye;
  }
  $('accord').addEventListener('change', majPayer);

  $('bouton-payer').addEventListener('click', function () {
    if ($('bouton-payer').disabled) return;
    etat.quand = new Date();
    etat.liste = D.octets(D.construireListe($('titre-dossier').value, etat.fichiers, etat.quand));
    etat.empreinte = D.empreinteOctets(etat.liste);
    etat.paye = true;
    $('titre-dossier').disabled = true;
    $('accord').disabled = true;
    $('choix-fichiers').disabled = true;
    document.querySelector('label[for="choix-fichiers"]').setAttribute('aria-disabled', 'true');
    var adresse = D.lienPaiement(etat.empreinte);
    if (adresse) {
      garder({ empreinte: etat.empreinte, liste: D.texteDe(etat.liste), quand: etat.quand.getTime() });
      var secours = $('secours-paiement'), lien = noeud('a', '', 'Ouvrir la page de paiement');
      lien.href = adresse; lien.target = '_blank'; lien.rel = 'noopener noreferrer';
      vider(secours);
      secours.appendChild(document.createTextNode('La page de paiement ne s’est pas ouverte ? '));
      secours.appendChild(lien);
      secours.hidden = false;
      try { window.open(adresse, '_blank', 'noopener'); } catch (e) { /* le lien de secours reste affiche */ }
      $('bouton-payer').textContent = 'Paiement ouvert dans un nouvel onglet';
      surveiller();
    } else $('bouton-payer').textContent = 'Essai fait — rien n’a été débité';
    $('etape-paiement').classList.add('etape--faite');
    $('etape-remise').classList.remove('etape--fermee');
    $('etape-tampon').classList.remove('etape--fermee');
    $('empreinte-dossier').textContent = etat.empreinte;
    $('resume-dossier').textContent = pluriel(etat.fichiers.length, 'fichier') + ' · ' + D.tailleLisible(totalOctets()) + ' · liste préparée le ' +
      new Intl.DateTimeFormat('fr-FR', { dateStyle: 'long', timeStyle: 'short' }).format(etat.quand) + ' (horloge de l’appareil)';
    $('bouton-partager').hidden = !peutPartager();
    dessinerFichiers();
    $('etape-remise').scrollIntoView({ behavior: 'smooth', block: 'start' });
  });

  // ------------------------------------------------------------ creer : remise
  function fichierListe() { return new File([etat.liste], NOM_LISTE, { type: 'text/plain' }); }
  function peutPartager() {
    try { return !!(navigator.canShare && navigator.share && navigator.canShare({ files: [fichierListe()] })); } catch (e) { return false; }
  }
  function telecharger(blob, nom) {
    var url = URL.createObjectURL(blob), a = document.createElement('a');
    a.href = url; a.download = nom; a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 120000);
  }
  function nomArchive() {
    var j = etat.quand, deux = function (n) { return (n < 10 ? '0' : '') + n; };
    return 'dossier_date_' + j.getFullYear() + '-' + deux(j.getMonth() + 1) + '-' + deux(j.getDate()) + '_' + etat.empreinte.slice(0, 8) + '.zip';
  }

  $('bouton-archive').addEventListener('click', function () {
    try {
      var entrees = etat.fichiers.slice().sort(function (a, b) { return a.nom < b.nom ? -1 : 1; }).map(function (f) {
        return { nom: f.nom, donnees: f.source, crc: f.crc, taille: f.taille };
      });
      entrees.push({ nom: NOM_LISTE, donnees: etat.liste, crc: D.crc32(etat.liste), taille: etat.liste.length });
      telecharger(new Blob(D.construireArchive(entrees, etat.quand), { type: 'application/zip' }), nomArchive());
      $('etape-remise').classList.add('etape--faite');
      oublierSiComplet();
      montrer($('message-remise'), 'Dossier prêt : ' + nomArchive() + '. S’il n’apparaît pas dans vos téléchargements, réessayez ou utilisez « Partager la liste ».');
    } catch (e) {
      montrer($('message-remise'), 'Le dossier n’a pas pu être préparé : ' + (e && e.message || e));
    }
  });
  $('bouton-liste').addEventListener('click', function () {
    telecharger(new Blob([etat.liste], { type: 'text/plain;charset=utf-8' }), NOM_LISTE);
    montrer($('message-remise'), 'Liste prête : ' + NOM_LISTE + '. C’est ce fichier qui reçoit le tampon.');
  });
  $('bouton-partager').addEventListener('click', function () {
    navigator.share({ files: [fichierListe()], title: NOM_LISTE, text: 'tampon' }).then(function () {
      montrer($('message-remise'), 'Liste partagée. C’est ce fichier qui reçoit le tampon.');
    }).catch(function (e) {
      if (e && e.name === 'AbortError') return;
      montrer($('message-remise'), 'Le partage n’est pas possible ici. Téléchargez la liste, puis envoyez-la depuis l’application Fichiers.');
    });
  });

  // ------------------------------------------------------------ le tampon (affichage commun)
  function afficherTampon(zone, empreinte, sujet, apres) {
    vider(zone);
    zone.appendChild(noeud('p', 'aide', 'Lecture du réseau en cours…'));
    return D.chercherTampon(empreinte).then(function (t) {
      vider(zone);
      if (!t) {
        var vide = noeud('div', 'tampon tampon--absent');
        vide.appendChild(noeud('span', 'tampon__mot', 'Pas de tampon'));
        zone.appendChild(vide);
        zone.appendChild(noeud('p', 'verdict', 'Aucun tampon n’a été trouvé pour ' + sujet + '. S’il vient d’être demandé, attendez une minute puis cherchez de nouveau.'));
      } else {
        var quand = t.date ? new Date(t.date * 1000) : null, boite = noeud('div', 'tampon');
        boite.appendChild(noeud('span', 'tampon__mot', 'Tamponné'));
        boite.appendChild(noeud('span', 'tampon__date', quand ? new Intl.DateTimeFormat('fr-FR', { timeZone: 'Europe/Paris', dateStyle: 'long' }).format(quand) : 'date à confirmer'));
        if (quand) boite.appendChild(noeud('span', 'tampon__heure', new Intl.DateTimeFormat('fr-FR', { timeZone: 'Europe/Paris', timeStyle: 'medium' }).format(quand) + ' · heure de Paris'));
        zone.appendChild(boite);
        zone.appendChild(noeud('p', 'verdict', 'Un tampon existe pour ' + sujet + ' : ' + D.dateParis(t.date) + '.'));
        var ref = noeud('div', 'reference'), a = noeud('a', '', 'Voir l’inscription sur l’explorateur Solana');
        a.href = t.lien; a.target = '_blank'; a.rel = 'noopener noreferrer';
        ref.appendChild(a);
        ref.appendChild(noeud('p', 'reference__adresse', t.lien));
        zone.appendChild(ref);
      }
      if (apres) apres(t);
      return t;
    }).catch(function (e) {
      vider(zone);
      zone.appendChild(noeud('p', 'message', (e && e.message) || 'Le réseau ne répond pas pour le moment.'));
      var b = noeud('button', 'bouton bouton--plein', 'Réessayer');
      b.type = 'button';
      b.addEventListener('click', function () { afficherTampon(zone, empreinte, sujet, apres); });
      zone.appendChild(b);
      return null;
    });
  }

  $('bouton-chercher').addEventListener('click', function () {
    if (!etat.empreinte) return;
    afficherTampon($('resultat-creer'), etat.empreinte, 'ce dossier', function (t) { if (t) { $('etape-tampon').classList.add('etape--faite'); oublierSiComplet(); } });
  });

  $('bouton-recommencer').addEventListener('click', function () {
    etat = { fichiers: [], tour: etat.tour + 1, calcul: false, paye: false, liste: null, empreinte: null, quand: null };
    $('titre-dossier').value = ''; $('titre-dossier').disabled = false;
    $('accord').checked = false; $('accord').disabled = false;
    $('choix-fichiers').disabled = false;
    document.querySelector('label[for="choix-fichiers"]').removeAttribute('aria-disabled');
    $('bouton-payer').textContent = TEXTE_PAYER;
    $('secours-paiement').hidden = true; montrer($('suivi-tampon'), '');
    ['etape-fichiers', 'etape-paiement', 'etape-remise', 'etape-tampon'].forEach(function (id) { $(id).classList.remove('etape--faite'); });
    ['etape-remise', 'etape-tampon'].forEach(function (id) { $(id).classList.add('etape--fermee'); });
    vider($('resultat-creer'));
    montrer($('message-remise'), ''); montrer($('message-creer'), '');
    progCreer.cacher();
    dessinerFichiers();
    $('etape-fichiers').scrollIntoView({ behavior: 'smooth', block: 'start' });
  });

  // ------------------------------------------------------------ verifier
  var progVerifier = progression('verifier'), tourVerifier = 0;
  var LIBELLES = { intact: 'Intact', modifie: 'Modifié', absent: 'Absent', trop: 'Hors liste' };

  function lireTexte(blob) {
    return new Response(blob).arrayBuffer().then(function (b) { return new Uint8Array(b); });
  }
  function estArchive(f) {
    return new Response(f.slice(0, 4)).arrayBuffer().then(function (b) { var o = new Uint8Array(b); return o[0] === 0x50 && o[1] === 0x4b && o[2] === 0x03 && o[3] === 0x04; });
  }

  /** Transforme le choix en pieces : [{ nom, taille, donnees() -> Blob }]. Une archive seule est ouverte. */
  function pieces(choisis) {
    var simples = choisis.map(function (f) { return { nom: f.name, taille: f.size, donnees: function () { return Promise.resolve(f); } }; });
    if (choisis.length !== 1) return Promise.resolve(simples);
    return estArchive(choisis[0]).then(function (oui) { return oui ? D.lireArchive(choisis[0]) : simples; });
  }

  /** Cherche la liste parmi les pieces : d'abord par son nom, sinon tout petit fichier texte qui commence comme une liste. */
  function trouverListe(lot) {
    var candidats = lot.filter(function (p) { return p.nom.toLowerCase() === NOM_LISTE; })
      .concat(lot.filter(function (p) { return p.nom.toLowerCase() !== NOM_LISTE && /\.txt$/i.test(p.nom) && p.taille < 2000000; }));
    function essai(i) {
      if (i >= candidats.length) return Promise.resolve(null);
      return candidats[i].donnees().then(lireTexte).then(function (o) {
        if (D.texteDe(o.subarray(0, D.ENTETE.length)) !== D.ENTETE) return essai(i + 1);
        return { piece: candidats[i], octets: o };
      });
    }
    return essai(0);
  }

  function controlerChoix(choisis) {
    var tour = ++tourVerifier, zone = $('resultat-verifier');
    vider(zone); $('detail-verifier').hidden = true; montrer($('message-verifier'), '');
    progVerifier.montrer(0, 'Lecture du dossier…');
    pieces(choisis).then(function (lot) {
      return trouverListe(lot).then(function (trouvee) {
        if (!trouvee) {
          if (lot.length !== 1) throw new Error('La liste ' + NOM_LISTE + ' manque. Choisissez le dossier .zip complet, ou bien la liste avec les fichiers.');
          return lot[0].donnees().then(function (b) {
            return D.empreinteFichier(b, function (lu, total) { if (tour === tourVerifier) progVerifier.montrer(total ? lu / total : 1, 'Calcul de l’empreinte : ' + lot[0].nom); });
          }).then(function (r) {
            if (tour !== tourVerifier) return;
            progVerifier.cacher();
            $('titre-detail').textContent = lot[0].nom;
            $('bilan-verifier').textContent = 'Fichier seul, sans liste de dossier · empreinte ' + court(r.empreinte);
            vider($('liste-verifier'));
            $('detail-verifier').hidden = false;
            return afficherTampon(zone, r.empreinte, 'ce fichier');
          });
        }
        var liste = D.lireListe(D.texteDe(trouvee.octets)), empreinte = D.empreinteOctets(trouvee.octets);
        var autres = lot.filter(function (p) { return p !== trouvee.piece; }), fournis = [];
        var total = autres.reduce(function (s, p) { return s + p.taille; }, 0) || 1, fait = 0;
        function suivant(i) {
          if (tour !== tourVerifier) return Promise.resolve();
          if (i >= autres.length) return Promise.resolve();
          var p = autres[i], avant = fait;
          return p.donnees().then(function (b) {
            return D.empreinteFichier(b, function (lu) { if (tour === tourVerifier) progVerifier.montrer((avant + lu) / total, 'Contrôle : ' + p.nom); });
          }).then(function (r) { fournis.push({ nom: p.nom, empreinte: r.empreinte, taille: r.taille }); fait = avant + p.taille; return suivant(i + 1); });
        }
        return suivant(0).then(function () {
          if (tour !== tourVerifier) return;
          progVerifier.cacher();
          var bilan = D.comparer(liste, fournis);
          dessinerControle(liste, bilan, fournis.length);
          var sujet = fournis.length === 0 ? 'cette liste' : (bilan.complet ? 'ce dossier' : 'la liste de ce dossier');
          return afficherTampon(zone, empreinte, sujet, function (t) {
            if (!t) return;
            var phrase = fournis.length === 0
              ? 'La liste est datée. Ajoutez les fichiers pour contrôler qu’ils sont bien ceux de la liste.'
              : bilan.complet
                ? 'Les ' + pluriel(bilan.compte.intact, 'fichier') + ' fournis sont exactement ceux de la liste datée.'
                : 'Attention : la liste est datée, mais les fichiers fournis ne correspondent pas tous. Seuls les fichiers marqués « Intact » sont couverts par ce tampon.';
            zone.appendChild(noeud('p', bilan.complet || fournis.length === 0 ? 'message message--info' : 'message', phrase));
          });
        });
      });
    }).catch(function (e) {
      if (tour !== tourVerifier) return;
      progVerifier.cacher();
      montrer($('message-verifier'), (e && e.message) || 'Ce dossier n’a pas pu être lu.');
    });
  }

  function dessinerControle(liste, bilan, nombreFournis) {
    var ul = $('liste-verifier'), c = bilan.compte;
    vider(ul);
    $('titre-detail').textContent = liste.titre || 'Dossier sans titre';
    var morceaux = [pluriel(liste.fichiers.length, 'fichier') + ' dans la liste'];
    if (nombreFournis === 0) morceaux.push('aucun fichier fourni');
    else {
      morceaux.push(c.intact + ' intact' + (c.intact > 1 ? 's' : ''));
      if (c.modifie) morceaux.push(c.modifie + ' modifié' + (c.modifie > 1 ? 's' : ''));
      if (c.absent) morceaux.push(c.absent + ' absent' + (c.absent > 1 ? 's' : ''));
      if (bilan.enTrop.length) morceaux.push(bilan.enTrop.length + ' hors liste');
    }
    $('bilan-verifier').textContent = morceaux.join(' · ');
    function ligne(nom, detail, etatLigne) {
      var li = noeud('li', 'fichier'), texte = noeud('div', 'fichier__texte');
      texte.appendChild(noeud('p', 'fichier__nom', nom));
      texte.appendChild(noeud('p', 'fichier__detail', detail));
      li.appendChild(texte);
      if (etatLigne) li.appendChild(noeud('span', 'etat etat--' + etatLigne, LIBELLES[etatLigne]));
      ul.appendChild(li);
    }
    bilan.lignes.forEach(function (l) {
      var detail = D.tailleLisible(l.taille) + ' · ' + court(l.empreinte);
      if (l.etat === 'intact' && l.fourni && l.fourni !== l.nom) detail += ' · fourni sous le nom ' + l.fourni;
      ligne(l.nom, detail, nombreFournis === 0 ? null : l.etat);
    });
    bilan.enTrop.forEach(function (nom) { ligne(nom, 'Ce fichier n’est pas dans la liste : le tampon ne le couvre pas.', 'trop'); });
    $('detail-verifier').hidden = false;
  }

  $('choix-verifier').addEventListener('change', function (e) {
    var choisis = Array.prototype.slice.call(e.target.files || []);
    e.target.value = '';
    if (choisis.length) controlerChoix(choisis);
  });
  $('bouton-exemple').addEventListener('click', function () {
    controlerChoix([new File([EXEMPLE], 'test_tampon_eli7.txt', { type: 'text/plain' })]);
  });

  dessinerFichiers();
})();
