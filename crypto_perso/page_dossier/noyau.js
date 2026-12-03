/* noyau.js — le coeur de la page "dossier date" : empreintes, liste du dossier, archive, lecture du reseau.
   Aucun fichier ne quitte l'appareil : tout est calcule ici, dans le navigateur. Le seul echange avec l'exterieur
   est une LECTURE du reseau Solana (chercherTampon), qui n'envoie que l'empreinte du dossier.
   Ce fichier fonctionne aussi sous Node (tests) : il n'utilise ni le document ni la fenetre. */
(function (racine) {
  'use strict';

  var RESEAU = {
    symbole: 'ELI7',
    jeton: 'C1TkKQwxJFK7xBmjYDUK7kjAtNZbSfg5uG1YRG8cRYho',
    compte: 'HoDNNshptCYpQqHPDCWXL4X224Sv7SYxQNfcYdJBqiUK',
    acces: ['https://solana-rpc.publicnode.com', 'https://api.mainnet-beta.solana.com'],
    explorateur: 'https://explorer.solana.com/tx/'
  };
  // lien : l'adresse du lien de paiement par carte. Vide = paiement simule, rien n'est debite.
  // vendeur : la ligne d'identite obligatoire du vendeur (nom, numero SIRET, contact, mediateur), affichee en pied de page.
  // contact : l'adresse e-mail affichee aux clients (questions, reclamations, remboursements).
  var PAIEMENT = { lien: '', vendeur: '', contact: '' };
  var LIMITES = { fichiers: 300, total: 2 * 1024 * 1024 * 1024, morceau: 4 * 1024 * 1024, pages: 5 };
  var ENTETE = 'ELI7-DOSSIER:1';

  // ------------------------------------------------------------ SHA-256 (par morceaux)
  var K = new Uint32Array([
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]);

  function Sha256() {
    this.h = new Int32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
    this.tampon = new Uint8Array(64);
    this.n = 0;
    this.longueur = 0;
    this.w = new Int32Array(64);
  }
  Sha256.prototype.bloc = function (d, p) {
    var w = this.w, h = this.h, i, s0, s1, t1, t2;
    for (i = 0; i < 16; i++, p += 4) w[i] = (d[p] << 24) | (d[p + 1] << 16) | (d[p + 2] << 8) | d[p + 3];
    for (i = 16; i < 64; i++) {
      s0 = w[i - 15]; s1 = w[i - 2];
      w[i] = (w[i - 16] + (((s0 >>> 7) | (s0 << 25)) ^ ((s0 >>> 18) | (s0 << 14)) ^ (s0 >>> 3)) +
              w[i - 7] + (((s1 >>> 17) | (s1 << 15)) ^ ((s1 >>> 19) | (s1 << 13)) ^ (s1 >>> 10))) | 0;
    }
    var a = h[0], b = h[1], c = h[2], e0 = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
    for (i = 0; i < 64; i++) {
      t1 = (hh + (((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7))) +
            ((e & f) ^ (~e & g)) + K[i] + w[i]) | 0;
      t2 = ((((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10))) +
            ((a & b) ^ (a & c) ^ (b & c))) | 0;
      hh = g; g = f; f = e; e = (e0 + t1) | 0; e0 = c; c = b; b = a; a = (t1 + t2) | 0;
    }
    h[0] = (h[0] + a) | 0; h[1] = (h[1] + b) | 0; h[2] = (h[2] + c) | 0; h[3] = (h[3] + e0) | 0;
    h[4] = (h[4] + e) | 0; h[5] = (h[5] + f) | 0; h[6] = (h[6] + g) | 0; h[7] = (h[7] + hh) | 0;
  };
  Sha256.prototype.ajouter = function (d) {
    var i = 0, L = d.length;
    this.longueur += L;
    if (this.n) {
      while (i < L && this.n < 64) this.tampon[this.n++] = d[i++];
      if (this.n < 64) return this;
      this.bloc(this.tampon, 0);
      this.n = 0;
    }
    for (; i + 64 <= L; i += 64) this.bloc(d, i);
    while (i < L) this.tampon[this.n++] = d[i++];
    return this;
  };
  Sha256.prototype.hex = function () {
    var haut = Math.floor(this.longueur / 0x20000000), bas = (this.longueur % 0x20000000) * 8;
    var fin = new Uint8Array(((this.n < 56) ? 56 : 120) - this.n + 8);
    fin[0] = 0x80;
    var p = fin.length - 8;
    fin[p] = haut >>> 24; fin[p + 1] = haut >>> 16; fin[p + 2] = haut >>> 8; fin[p + 3] = haut;
    fin[p + 4] = bas >>> 24; fin[p + 5] = bas >>> 16; fin[p + 6] = bas >>> 8; fin[p + 7] = bas;
    var total = this.longueur;
    this.ajouter(fin);
    this.longueur = total;
    var s = '', i;
    for (i = 0; i < 8; i++) s += ('00000000' + (this.h[i] >>> 0).toString(16)).slice(-8);
    return s;
  };

  // ------------------------------------------------------------ CRC-32 (pour l'archive)
  var TABLE_CRC = (function () {
    var t = new Uint32Array(256), n, c, k;
    for (n = 0; n < 256; n++) {
      c = n;
      for (k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
      t[n] = c >>> 0;
    }
    return t;
  })();
  function crc32(d, depart) {
    var c = (depart === undefined ? 0 : depart) ^ 0xffffffff, i, L = d.length;
    for (i = 0; i < L; i++) c = TABLE_CRC[(c ^ d[i]) & 0xff] ^ (c >>> 8);
    return (c ^ 0xffffffff) >>> 0;
  }

  // ------------------------------------------------------------ lecture d'un fichier
  function octets(texte) { return new TextEncoder().encode(texte); }
  function texteDe(o) { return new TextDecoder('utf-8').decode(o); }

  function lireTranche(blob, debut, fin) {
    var t = blob.slice(debut, fin);
    if (t.arrayBuffer) return t.arrayBuffer().then(function (b) { return new Uint8Array(b); });
    return new Promise(function (ok, ko) {
      var l = new FileReader();
      l.onload = function () { ok(new Uint8Array(l.result)); };
      l.onerror = function () { ko(l.error || new Error('lecture impossible')); };
      l.readAsArrayBuffer(t);
    });
  }

  /** Empreinte SHA-256, CRC-32 et taille d'un fichier, lu par morceaux (rien n'est garde en memoire). */
  function empreinteFichier(blob, suivi) {
    var h = new Sha256(), c = 0, p = 0, taille = blob.size;
    function suite() {
      if (p >= taille) return Promise.resolve({ empreinte: h.hex(), crc: c, taille: taille });
      var fin = Math.min(taille, p + LIMITES.morceau);
      return lireTranche(blob, p, fin).then(function (d) {
        h.ajouter(d);
        c = crc32(d, c);
        p = fin;
        if (suivi) suivi(p, taille);
        return suite();
      });
    }
    return suite();
  }
  function empreinteOctets(d) { return new Sha256().ajouter(d).hex(); }

  // ------------------------------------------------------------ la liste du dossier
  function nomPropre(nom) {
    var n = String(nom || '').replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/[\\/]/g, '_').replace(/\s+/g, ' ').trim();
    if (!n || n === '.' || n === '..') n = 'fichier';
    return n.slice(0, 180);
  }

  /** Donne a chaque fichier un nom unique dans le dossier (photo.jpg, photo (2).jpg, ...). */
  function nomsUniques(noms) {
    var vus = {}, sortie = [];
    noms.forEach(function (brut) {
      var n = nomPropre(brut), cle = n.toLowerCase(), i = 1, point, base, ext, essai = n;
      while (vus[cle]) {
        i += 1;
        point = n.lastIndexOf('.');
        base = point > 0 ? n.slice(0, point) : n;
        ext = point > 0 ? n.slice(point) : '';
        essai = base + ' (' + i + ')' + ext;
        cle = essai.toLowerCase();
      }
      vus[cle] = true;
      sortie.push(essai);
    });
    return sortie;
  }

  function comparerNoms(a, b) {
    return a.nom.localeCompare(b.nom, 'fr', { numeric: true, sensitivity: 'base' }) || (a.nom < b.nom ? -1 : a.nom > b.nom ? 1 : 0);
  }

  /** Le texte de la liste : c'est LUI qui recoit le tampon. Une ligne par fichier : empreinte, taille, nom. */
  function construireListe(titre, fichiers, quand) {
    var t = String(titre || '').replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 120);
    var tries = fichiers.slice().sort(comparerNoms), total = 0;
    tries.forEach(function (f) { total += f.taille; });
    var lignes = [
      ENTETE,
      'Titre: ' + (t || 'Dossier sans titre'),
      'Préparé le: ' + (quand || new Date()).toISOString().replace(/\.\d+Z$/, 'Z') + ' (horloge de l\'appareil, indicative)',
      'Fichiers: ' + tries.length,
      'Total: ' + total + ' octets',
      ''
    ];
    tries.forEach(function (f) { lignes.push(f.empreinte + '\t' + f.taille + '\t' + f.nom); });
    lignes.push('');
    lignes.push('Chaque ligne donne l\'empreinte SHA-256, la taille en octets et le nom d\'un fichier du dossier.');
    lignes.push('Le tampon de date porte sur ce fichier-ci : il date donc toutes les empreintes d\'un coup.');
    lignes.push('Garder ce fichier et les fichiers du dossier sans les modifier : un octet changé et l\'empreinte ne correspond plus.');
    return lignes.join('\n') + '\n';
  }

  /** Relit une liste. Renvoie { titre, prepare, fichiers } ou leve une erreur lisible. */
  function lireListe(texte) {
    var lignes = String(texte).replace(/^\ufeff/, '').split(/\r?\n/);
    if (lignes[0] !== ENTETE) throw new Error('Ce fichier n\'est pas une liste de dossier (première ligne attendue : ' + ENTETE + ').');
    var d = { titre: '', prepare: '', fichiers: [] }, annonce = null, m, i;
    for (i = 1; i < lignes.length; i++) {
      if ((m = /^Titre: (.*)$/.exec(lignes[i]))) d.titre = m[1];
      else if ((m = /^Préparé le: (\S+)/.exec(lignes[i]))) d.prepare = m[1];
      else if ((m = /^Fichiers: (\d+)$/.exec(lignes[i]))) annonce = parseInt(m[1], 10);
      else if ((m = /^([0-9a-f]{64})\t(\d+)\t(.+)$/.exec(lignes[i]))) d.fichiers.push({ empreinte: m[1], taille: parseInt(m[2], 10), nom: m[3] });
    }
    if (!d.fichiers.length) throw new Error('Cette liste ne contient aucun fichier.');
    if (annonce !== null && annonce !== d.fichiers.length) throw new Error('Liste incomplète : ' + annonce + ' fichiers annoncés, ' + d.fichiers.length + ' lus.');
    return d;
  }

  /** Compare la liste aux fichiers fournis (par empreinte, pas par nom). */
  function comparer(liste, fournis) {
    var parEmpreinte = {}, parNom = {}, utilises = {};
    fournis.forEach(function (f, i) {
      (parEmpreinte[f.empreinte] = parEmpreinte[f.empreinte] || []).push(i);
      parNom[nomPropre(f.nom).toLowerCase()] = i;
    });
    var lignes = liste.fichiers.map(function (attendu) {
      var etat = 'absent', vu = null;
      if (parEmpreinte[attendu.empreinte]) { etat = 'intact'; vu = parEmpreinte[attendu.empreinte][0]; parEmpreinte[attendu.empreinte].forEach(function (i) { utilises[i] = true; }); }
      else if (parNom[attendu.nom.toLowerCase()] !== undefined) { etat = 'modifie'; vu = parNom[attendu.nom.toLowerCase()]; utilises[vu] = true; }
      return { nom: attendu.nom, empreinte: attendu.empreinte, taille: attendu.taille, etat: etat, fourni: vu === null ? null : fournis[vu].nom };
    });
    var compte = { intact: 0, modifie: 0, absent: 0 };
    lignes.forEach(function (l) { compte[l.etat] += 1; });
    var enTrop = fournis.filter(function (f, i) { return !utilises[i]; }).map(function (f) { return f.nom; });
    return { lignes: lignes, compte: compte, enTrop: enTrop, complet: compte.modifie === 0 && compte.absent === 0 };
  }

  // ------------------------------------------------------------ archive (.zip sans compression)
  function champDate(q) {
    var heure = (q.getHours() << 11) | (q.getMinutes() << 5) | (q.getSeconds() >> 1);
    var jour = ((Math.max(1980, q.getFullYear()) - 1980) << 9) | ((q.getMonth() + 1) << 5) | q.getDate();
    return [heure & 0xffff, jour & 0xffff];
  }

  /** Fabrique une archive .zip : entrees = [{ nom, donnees (Blob ou Uint8Array), crc, taille }]. Renvoie les morceaux d'un Blob. */
  function construireArchive(entrees, quand) {
    var hd = champDate(quand || new Date()), morceaux = [], centre = [], position = 0;
    if (entrees.length > 65000) throw new Error('Trop de fichiers pour une seule archive.');
    entrees.forEach(function (e) {
      var nom = octets(e.nom);
      var local = new Uint8Array(30 + nom.length), v = new DataView(local.buffer);
      v.setUint32(0, 0x04034b50, true); v.setUint16(4, 20, true); v.setUint16(6, 0x0800, true); v.setUint16(8, 0, true);
      v.setUint16(10, hd[0], true); v.setUint16(12, hd[1], true); v.setUint32(14, e.crc >>> 0, true);
      v.setUint32(18, e.taille, true); v.setUint32(22, e.taille, true); v.setUint16(26, nom.length, true); v.setUint16(28, 0, true);
      local.set(nom, 30);
      var c = new Uint8Array(46 + nom.length), w = new DataView(c.buffer);
      w.setUint32(0, 0x02014b50, true); w.setUint16(4, 20, true); w.setUint16(6, 20, true); w.setUint16(8, 0x0800, true); w.setUint16(10, 0, true);
      w.setUint16(12, hd[0], true); w.setUint16(14, hd[1], true); w.setUint32(16, e.crc >>> 0, true);
      w.setUint32(20, e.taille, true); w.setUint32(24, e.taille, true); w.setUint16(28, nom.length, true);
      w.setUint32(42, position, true);
      c.set(nom, 46);
      centre.push(c);
      morceaux.push(local, e.donnees);
      position += local.length + e.taille;
      if (position > 0xfffffffe) throw new Error('Dossier trop gros pour une seule archive (plus de 4 Go).');
    });
    var tailleCentre = 0;
    centre.forEach(function (c) { tailleCentre += c.length; morceaux.push(c); });
    var fin = new Uint8Array(22), f = new DataView(fin.buffer);
    f.setUint32(0, 0x06054b50, true); f.setUint16(8, entrees.length, true); f.setUint16(10, entrees.length, true);
    f.setUint32(12, tailleCentre, true); f.setUint32(16, position, true);
    morceaux.push(fin);
    return morceaux;
  }

  /** Lit le sommaire d'une archive .zip. Renvoie [{ nom, chemin, taille, donnees() }]. */
  function lireArchive(blob) {
    var queue = Math.min(blob.size, 65557);
    return lireTranche(blob, blob.size - queue, blob.size).then(function (q) {
      var p = -1, i;
      for (i = q.length - 22; i >= 0; i--) if (q[i] === 0x50 && q[i + 1] === 0x4b && q[i + 2] === 0x05 && q[i + 3] === 0x06) { p = i; break; }
      if (p < 0) throw new Error('Archive illisible : ce n\'est pas un fichier .zip valide.');
      var v = new DataView(q.buffer, q.byteOffset + p, 22);
      var nombre = v.getUint16(10, true), taille = v.getUint32(12, true), debut = v.getUint32(16, true);
      if (nombre === 0xffff || debut === 0xffffffff) throw new Error('Archive trop grosse pour cette page (format zip64).');
      return lireTranche(blob, debut, debut + taille).then(function (c) {
        var sortie = [], o = 0, n;
        for (n = 0; n < nombre; n++) {
          if (o + 46 > c.length) throw new Error('Archive abîmée : sommaire incomplet.');
          var w = new DataView(c.buffer, c.byteOffset + o, 46);
          if (w.getUint32(0, true) !== 0x02014b50) throw new Error('Archive abîmée : sommaire illisible.');
          var methode = w.getUint16(10, true), comp = w.getUint32(20, true), reel = w.getUint32(24, true);
          var ln = w.getUint16(28, true), le = w.getUint16(30, true), lc = w.getUint16(32, true), local = w.getUint32(42, true);
          var chemin = texteDe(c.subarray(o + 46, o + 46 + ln));
          o += 46 + ln + le + lc;
          if (/\/$/.test(chemin) || /(^|\/)__MACOSX\//.test(chemin) || /(^|\/)\.DS_Store$/.test(chemin)) continue;
          sortie.push(entree(blob, chemin, methode, comp, reel, local));
        }
        return sortie;
      });
    });
  }
  function entree(blob, chemin, methode, comp, reel, local) {
    return {
      chemin: chemin, nom: chemin.split('/').pop(), taille: reel,
      donnees: function () {
        return lireTranche(blob, local, local + 30).then(function (h) {
          var v = new DataView(h.buffer, h.byteOffset, 30);
          if (v.getUint32(0, true) !== 0x04034b50) throw new Error('Archive abîmée : ' + chemin);
          var d = local + 30 + v.getUint16(26, true) + v.getUint16(28, true), brut = blob.slice(d, d + comp);
          if (methode === 0) return brut;
          if (methode === 8 && typeof DecompressionStream !== 'undefined') {
            return new Response(brut.stream().pipeThrough(new DecompressionStream('deflate-raw'))).blob();
          }
          throw new Error('Archive compressée d\'une façon que cette page ne sait pas lire : décompresse-la et choisis les fichiers.');
        });
      }
    };
  }

  // ------------------------------------------------------------ le reseau (lecture seule)
  function texteDuTampon(empreinte) { return RESEAU.symbole + '-TAMPON:1:sha256:' + empreinte; }

  function appel(methode, parametres, options) {
    var acces = (options && options.acces) || RESEAU.acces, aller = (options && options.fetch) || racine.fetch, i = 0, derniere = null;
    function essai() {
      if (i >= acces.length) return Promise.reject(new Error('Le réseau ne répond pas pour le moment' + (derniere ? ' (' + derniere + ')' : '') + '. Réessayez dans une minute.'));
      var url = acces[i++];
      return aller(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: methode, params: parametres }) })
        .then(function (r) { if (!r.ok) throw new Error('réponse ' + r.status); return r.json(); })
        .then(function (j) { if (j.error) throw new Error(String(j.error.message || 'erreur').slice(0, 80)); return j.result; })
        .catch(function (e) { derniere = String(e && e.message || e).slice(0, 80); return essai(); });
    }
    return essai();
  }

  /** Controle complet d'une operation : elle doit porter ce tampon ET avoir detruit le bon jeton. */
  function controler(operation, empreinte) {
    if (!operation) return { valide: false, raison: 'opération inconnue du réseau' };
    var meta = operation.meta || {};
    if (meta.err !== null && meta.err !== undefined) return { valide: false, raison: 'l\'opération a échoué sur le réseau' };
    var ins = (((operation.transaction || {}).message || {}).instructions || []).slice();
    (meta.innerInstructions || []).forEach(function (x) { ins = ins.concat(x.instructions || []); });
    var attendu = texteDuTampon(empreinte), porte = false, jeton = null;
    ins.forEach(function (i) {
      if (typeof i.parsed === 'string' && i.parsed.trim() === attendu) porte = true;
      if (i.parsed && typeof i.parsed === 'object' && (i.parsed.type === 'burnChecked' || i.parsed.type === 'burn') &&
          (i.parsed.info || {}).account === RESEAU.compte) jeton = i.parsed.info.mint || jeton;
    });
    if (!porte) return { valide: false, raison: 'cette opération ne porte pas le tampon de ce dossier' };
    if (jeton !== RESEAU.jeton) return { valide: false, raison: 'le tampon n\'a pas dépensé le jeton attendu' };
    return { valide: true, date: operation.blockTime || null };
  }

  /** Cherche le tampon d'une empreinte. Renvoie { reference, date, lien } ou null. Ne depense rien. */
  function chercherTampon(empreinte, options) {
    if (!/^[0-9a-f]{64}$/.test(empreinte)) return Promise.reject(new Error('Empreinte invalide.'));
    var attendu = texteDuTampon(empreinte), trouve = null, pages = 0;
    function page(avant) {
      var reglage = { limit: 1000, commitment: 'confirmed' };
      if (avant) reglage.before = avant;
      return appel('getSignaturesForAddress', [RESEAU.compte, reglage], options).then(function (liste) {
        liste = liste || [];
        liste.forEach(function (op) {                                    // du plus recent au plus ancien : on garde le plus ancien
          if (op.err !== null && op.err !== undefined) return;
          var memos = String(op.memo || '').split('; ').map(function (m) { return m.split('] ').slice(1).join('] ').trim() || m.trim(); });
          if (memos.indexOf(attendu) >= 0) trouve = { reference: op.signature, date: op.blockTime || null };
        });
        pages += 1;
        if (liste.length === 1000 && pages < LIMITES.pages) return page(liste[liste.length - 1].signature);
        return null;
      });
    }
    return page(null).then(function () {
      if (!trouve) return null;
      return appel('getTransaction', [trouve.reference, { encoding: 'jsonParsed', maxSupportedTransactionVersion: 0, commitment: 'confirmed' }], options)
        .then(function (op) {
          var bilan = controler(op, empreinte);
          if (!bilan.valide) return null;
          return { reference: trouve.reference, date: bilan.date || trouve.date, lien: RESEAU.explorateur + trouve.reference };
        });
    });
  }

  // L'adresse de paiement d'un dossier : le lien, suivi de l'empreinte (c'est elle que le guichet tamponne).
  // Renvoie '' si le lien n'est pas une adresse https simple ou si l'empreinte n'en est pas une.
  function lienPaiement(empreinte, lien) {
    if (lien === undefined) lien = PAIEMENT.lien;
    if (typeof lien !== 'string' || !/^https:\/\/[a-z0-9.-]+\/[A-Za-z0-9_\/-]+$/.test(lien)) return '';
    if (!/^[0-9a-f]{64}$/.test(empreinte || '')) return '';
    return lien + '?client_reference_id=' + empreinte;
  }

  function dateParis(secondes) {
    if (!secondes) return 'date non encore confirmée par le réseau';
    return new Intl.DateTimeFormat('fr-FR', { timeZone: 'Europe/Paris', dateStyle: 'long', timeStyle: 'medium' }).format(new Date(secondes * 1000)) + ' (heure de Paris)';
  }
  function tailleLisible(n) {
    if (n < 1024) return n + ' octets';
    if (n < 1024 * 1024) return (n / 1024).toFixed(n < 10240 ? 1 : 0).replace('.', ',') + ' Ko';
    if (n < 1024 * 1024 * 1024) return (n / 1048576).toFixed(n < 10485760 ? 1 : 0).replace('.', ',') + ' Mo';
    return (n / 1073741824).toFixed(2).replace('.', ',') + ' Go';
  }

  var api = {
    RESEAU: RESEAU, LIMITES: LIMITES, ENTETE: ENTETE, Sha256: Sha256, crc32: crc32, octets: octets, texteDe: texteDe,
    empreinteFichier: empreinteFichier, empreinteOctets: empreinteOctets, nomPropre: nomPropre, nomsUniques: nomsUniques,
    construireListe: construireListe, lireListe: lireListe, comparer: comparer, construireArchive: construireArchive,
    lireArchive: lireArchive, texteDuTampon: texteDuTampon, controler: controler, chercherTampon: chercherTampon,
    dateParis: dateParis, tailleLisible: tailleLisible, PAIEMENT: PAIEMENT, lienPaiement: lienPaiement
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  racine.Dossier = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
