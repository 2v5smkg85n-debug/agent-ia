/* Essai du noyau de la page "dossier date" sous Node, sans reseau. Lance par tests/test_page_dossier.py.
   Usage : node page_dossier_essai.js <dossier de travail> ; ecrit resultat.json, dossier.zip et dossier_eli7.txt. */
const path = require('path'), fs = require('fs'), crypto = require('crypto');
const D = require(path.join(__dirname, '..', 'crypto_perso', 'page_dossier', 'noyau.js'));
const travail = process.argv[2];
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');

function fauxReseau(memo, operation, journal) {
  return async (url, o) => {
    const q = JSON.parse(o.body);
    journal.push(q.method);
    const result = q.method === 'getSignaturesForAddress' ? memo : operation;
    return { ok: true, status: 200, json: async () => ({ jsonrpc: '2.0', id: 1, result }) };
  };
}
function operation(texte, jeton, compte, err) {
  return { blockTime: 1796280000, meta: { err: err || null, innerInstructions: [] }, transaction: { message: { instructions: [
    { program: 'spl-memo', parsed: texte },
    { program: 'spl-token', parsed: { type: 'burnChecked', info: { account: compte || D.RESEAU.compte, mint: jeton || D.RESEAU.jeton } } }] } } };
}

(async () => {
  const r = { limites: true };
  // 1) empreintes : memes resultats que la bibliotheque de reference, y compris aux tailles limites
  for (const L of [0, 1, 55, 56, 57, 63, 64, 65, 119, 120, 128, 1000, 70000]) {
    const b = crypto.randomBytes(L);
    if (D.empreinteOctets(new Uint8Array(b)) !== sha(b)) r.limites = false;
  }
  const sources = [['été 1.jpg', crypto.randomBytes(300000)], ['b.pdf', Buffer.from('%PDF-1.4 essai\n')], ['vide.dat', Buffer.alloc(0)], ['a 10.jpg', crypto.randomBytes(5000)], ['a 9.jpg', crypto.randomBytes(4100000)]];
  const fichiers = [];
  r.morceaux = true;
  for (const [nom, b] of sources) {
    const blob = new Blob([b]), e = await D.empreinteFichier(blob);
    if (e.empreinte !== sha(b) || e.taille !== b.length) r.morceaux = false;
    fichiers.push({ nom, donnees: blob, empreinte: e.empreinte, crc: e.crc, taille: e.taille });
  }
  // 2) la liste : meme texte quel que soit l'ordre de choix, relue sans perte
  const quand = new Date('2026-12-03T06:40:00.123Z');
  const texte = D.construireListe('  Etat des lieux\n 12 rue X ', fichiers, quand);
  r.deterministe = texte === D.construireListe('Etat des lieux 12 rue X', fichiers.slice().reverse(), new Date('2026-12-03T06:40:00.900Z'));
  r.texte = texte;
  const octets = D.octets(texte), empreinte = D.empreinteOctets(octets);
  r.empreinte = empreinte;
  const relue = D.lireListe(texte);
  r.relue = { titre: relue.titre, noms: relue.fichiers.map((f) => f.nom), prepare: relue.prepare };
  r.refus = [];
  for (const mauvais of ['bonjour', D.ENTETE + '\nTitre: x\nFichiers: 2\n\n' + 'a'.repeat(64) + '\t1\tx\n', D.ENTETE + '\nTitre: x\n']) {
    try { D.lireListe(mauvais); r.refus.push(false); } catch (e) { r.refus.push(true); }
  }
  // 3) l'archive : ecrite ici, relue ici, puis relue par Python
  const entrees = fichiers.map((f) => ({ nom: f.nom, donnees: f.donnees, crc: f.crc, taille: f.taille }));
  entrees.push({ nom: 'dossier_eli7.txt', donnees: octets, crc: D.crc32(octets), taille: octets.length });
  const archive = new Blob(D.construireArchive(entrees, quand));
  fs.writeFileSync(path.join(travail, 'dossier.zip'), Buffer.from(await archive.arrayBuffer()));
  fs.writeFileSync(path.join(travail, 'dossier_eli7.txt'), octets);
  const fournis = [];
  for (const e of await D.lireArchive(archive)) {
    if (e.nom === 'dossier_eli7.txt') continue;
    fournis.push({ nom: e.nom, ...(await D.empreinteFichier(await e.donnees())) });
  }
  const intact = D.comparer(relue, fournis);
  r.intact = { compte: intact.compte, complet: intact.complet, enTrop: intact.enTrop };
  const abime = fournis.map((f) => ({ ...f }));
  abime[0].empreinte = 'a'.repeat(64);                       // un fichier modifie (meme nom, autre contenu)
  abime.splice(1, 1);                                        // un fichier absent
  abime[1].nom = 'renomme.jpg';                              // un fichier renomme : reste intact
  abime.push({ nom: 'intrus.png', empreinte: 'b'.repeat(64), taille: 3 });
  const bilan = D.comparer(relue, abime);
  r.abime = { compte: bilan.compte, complet: bilan.complet, enTrop: bilan.enTrop };
  r.noms = D.nomsUniques(['a.jpg', 'A.jpg', 'a.jpg', 'dir/x', '', '..']);
  // 4) le reseau, simule : seul un tampon complet (bon texte, bon jeton, bon compte, sans erreur) est accepte
  const attendu = D.texteDuTampon(empreinte);
  r.texteTampon = D.texteDuTampon('0'.repeat(64));
  const ligne = (texte, sig, err) => ({ signature: sig, err: err || null, blockTime: 1796280000, memo: '[' + texte.length + '] ' + texte });
  const cas = async (memos, op) => { const j = []; const t = await D.chercherTampon(empreinte, { acces: ['https://exemple.invalid'], fetch: fauxReseau(memos, op, j) }); return { trouve: t, appels: j }; };
  r.reseau = {
    bon: await cas([ligne(attendu, 'RECENTE'), ligne('ELI7-TAMPON:1:sha256:' + 'c'.repeat(64), 'AUTRE'), ligne(attendu, 'ANCIENNE')], operation(attendu)),
    aucun: await cas([ligne('ELI7-TAMPON:1:sha256:' + 'c'.repeat(64), 'AUTRE')], operation(attendu)),
    echec: await cas([ligne(attendu, 'ECHEC', { InstructionError: [0, 'x'] })], operation(attendu)),
    fauxJeton: await cas([ligne(attendu, 'X')], operation(attendu, 'So11111111111111111111111111111111111111112')),
    fauxCompte: await cas([ligne(attendu, 'X')], operation(attendu, null, 'AutreCompte1111111111111111111111111111111')),
    fauxTexte: await cas([ligne(attendu, 'X')], operation('ELI7-TAMPON:1:sha256:' + 'c'.repeat(64))),
    opEchouee: await cas([ligne(attendu, 'X')], operation(attendu, null, null, { InstructionError: [0, 'x'] }))
  };
  let panne = null;
  try { await D.chercherTampon(empreinte, { acces: ['https://a.invalid', 'https://b.invalid'], fetch: async () => { throw new Error('coupure'); } }); } catch (e) { panne = e.message; }
  r.panne = panne;
  let invalide = false;
  try { await D.chercherTampon('pas une empreinte'); } catch (e) { invalide = true; }
  r.invalide = invalide;
  r.date = D.dateParis(1796278072);
  fs.writeFileSync(path.join(travail, 'resultat.json'), JSON.stringify(r));
})().catch((e) => { console.error(e); process.exit(1); });
