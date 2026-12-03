# ELI7 : monnaie, banques en ligne, objectif 2 000 € — 3 décembre 2026

Ce document garde tout ce qui a été décidé et construit le 3 décembre 2026 autour du jeton Eli (ELI7), et dit ce qui est vérifié et ce qui ne l'est pas. Aucune dépense n'a été faite. Aucun revenu n'est promis.

## L'essentiel

- ELI7 vaut aujourd'hui 0 € : il n'a aucun marché. Ce qui peut rapporter des euros, c'est le service (le tampon de date), pas le jeton.
- Les banques en ligne ne peuvent pas proposer ELI7 aujourd'hui. Leur rôle réaliste : encaisser les euros des ventes.
- Le chemin vers une monnaie d'usage courant existe, en cinq paliers, mais il ne rapporte rien à court terme et il est incompatible avec une cotation du jeton.
- Nouveau sur le VPS : un guichet qui pose le tampon tout seul quand un client a payé. Il est éteint tant que tu ne l'allumes pas.

## Banques en ligne

Revolut X n'admet un jeton que s'il a un livre blanc conforme au règlement européen publié et notifié, s'il respecte des seuils de liquidité (volume, écart de prix, plusieurs fournisseurs de liquidité), et après vérification de l'émetteur et de son équipe ; des critères alternatifs peuvent être étudiés pour un jeton récent, sous approbation interne ([règles de trading Revolut](https://cdn.revolut.com/terms_and_conditions/pdf/r_gles_de_trading_de_l_change_de_crypto_actifs_18d696dc_1.0.1_1766756709_fr.pdf)).

ELI7 n'a ni livre blanc, ni société émettrice, ni liquidité : il n'est pas admissible aujourd'hui. Les autres banques en ligne n'ont pas été vérifiées une par une.

## Monnaie d'usage courant : cinq paliers

Les blocages de départ :

- Un jeton à valeur stable en euros est réservé aux établissements de crédit ou de monnaie électronique, avec remboursement au pair ([synthèse EUR-Lex du règlement MiCA](https://eur-lex.europa.eu/legal-content/FR/LSU/?uri=CELEX:32023R1114)). Le capital exigé est de 350 000 €, ou 100 000 € en agrément simplifié ([ORWL Avocats](https://www.orwl.fr/expertise/regulatory/etablissements-paiement-monnaie-electronique/)).
- Une monnaie locale n'a pas cours légal et peut être refusée ([Banque de France](https://www.banque-france.fr/system/files/2026-10/826322%20Mot-Actu%20Monnaie%20locale.pdf)) ; elle est réservée aux structures de l'économie sociale et solidaire dont c'est l'unique objet ([Légifrance, article L311-5](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000029315623)).
- Repère de rythme : l'eusko compte 4 600 particuliers et 1 400 professionnels après treize ans ([Sud Ouest](https://www.sudouest.fr/pyrenees-atlantiques/pays-basque/pays-basque-la-monnaie-alternative-eusko-inspire-cote-espagnol-l-idee-d-une-monnaie-locale-dans-tout-le-pays-basque-progresse-31533701.php)).
- L'euro numérique arrive : pilote au second semestre 2027, première émission possible en 2029 ([BCE](https://www.ecb.europa.eu/euro/digital_euro/pilot/html/index.fr.html)).

| Palier | Ce qu'on fait | Seuil pour passer au suivant |
|---|---|---|
| 1 | Payer en ELI7 entre deux téléphones par QR code, standard Solana Pay lu par Phantom et Solflare ([documentation Solana](https://solana.com/developers/docs/tools/solana-pay)) | 5 proches y arrivent sans aide |
| 2 | Valeur d'usage fixe : 1 ELI7 = 1 tampon. Un jeton qui donne accès à un service existant est dispensé de livre blanc ([MiCA, article 4](https://eur-lex.europa.eu/eli/reg/2023/1114/oj/eng)) | des inconnus dépensent des ELI7 en tampons |
| 3 | Cercle de 3 à 5 commerçants avec accord écrit (« réseau limité », même article) ; une association demande au moins 2 personnes ([Service Public](https://www.service-public.gouv.fr/particuliers/vosdroits/F3109)) et se déclare gratuitement ([Associations.gouv.fr](https://associations.gouv.fr/declarer-et-publier-son-association-1901-la-prefecture)) | usage régulier mesuré |
| 4 | Ville puis région ; au-delà de 1 000 000 € sur 12 mois, notification à l'AMF ([instruction AMF](https://www.amf-france.org/sites/institutionnel/files/private/2026-05/Instruction%20AMF%20DOC-2025-01_0.pdf)) | décision d'un professionnel du droit |
| 5 | Établissement agréé, ou partenariat avec un établissement qui l'est | — |

Deux verrous à garder en tête :

- Racheter des ELI7 contre des euros à prix fixe revient à émettre de la monnaie électronique : interdit sans agrément.
- Les dispenses tombent si l'on annonce vouloir faire coter le jeton (article 4, paragraphe 4). Ce chemin se choisit donc à la place d'un marché, pas en plus.

Non vérifié : que ces dispenses s'appliquent bien à ton cas. Un avis d'avocat est nécessaire avant le palier 3. Le QR code du palier 1 n'a pas été testé avec ELI7, et certains QR ne sont pas reconnus par les portefeuilles ([signalement sur GitHub](https://github.com/solana-foundation/pay/issues/251)).

## Objectif 2 000 € par mois : les chiffres

Hypothèses : frais de carte de 1,5 % + 0,25 € par paiement ([tarifs Stripe](https://stripe.com/fr/pricing)) ; cotisations de micro-entrepreneur de 21,2 % ou 25,6 % du montant encaissé selon le classement de l'activité ([Service Public](https://entreprendre.service-public.gouv.fr/vosdroits/F36232)). Le classement de l'activité n'est pas vérifié. Les prix sont des hypothèses : aucune demande n'a été mesurée.

| Offre | Reste par vente | Ventes pour 2 000 € par mois |
|---|---|---|
| Dossier daté à 3 € | 1,94 à 2,07 € | 967 à 1 033 par mois |
| Carnet de 10 tampons à 19 € | 13,60 à 14,44 € | 139 à 148 par mois |
| Abonnement à 9 € par mois | 6,31 à 6,71 € | 299 à 317 abonnés |
| Abonnement à 19 € par mois | 13,60 à 14,44 € | 139 à 148 abonnés |

Lecture honnête : à 3 € pièce, il faut une trentaine de ventes par jour, tous les jours. Le dossier à l'unité sert à vérifier que des inconnus paient ; les 2 000 € ne sont atteignables qu'avec des carnets ou des abonnements vendus à des professionnels (agences de location, artisans, photographes). Ces deux offres demandent des comptes clients, donc un point d'entrée public : à décider après les premières ventes, pas avant.

Règle d'arrêt inchangée : moins de 20 ventes en 60 jours après la mise en ligne, on arrête ou on change de cible.

## Ce qui est construit

### Le guichet (nouveau)

Fichier `crypto_perso/guichet.py`, service `guichet` sur le VPS.

1. Le client prépare son dossier sur la page. La page calcule l'empreinte sur son appareil et l'attache au paiement. Stripe accepte cette référence dans l'adresse d'un lien de paiement ([Stripe, paramètres d'adresse](https://docs.stripe.com/payment-links/url-parameters?locale=fr-FR)).
2. Le guichet interroge Stripe toutes les 30 secondes, en lecture seule ([Stripe, liste des paiements](https://docs.stripe.com/api/checkout/sessions/list)). Aucun port n'est ouvert sur le VPS.
3. Pour chaque paiement réglé, il pose le tampon de l'empreinte (1 ELI7 dépensé) et te prévient sur Telegram.
4. La page du client cherche le tampon toute seule, toutes les 15 secondes pendant 5 minutes.

Aucun fichier du client n'arrive sur le VPS. Le registre des ventes ne contient que la référence du paiement, le montant et l'empreinte.

Sécurités :

- Éteint par défaut : il faut `GUICHET_ACTIF=oui` et `STRIPE_CLE` dans `.env`.
- Un paiement n'est servi qu'une fois ; un dossier déjà tamponné ne dépense rien.
- Seuls les paiements réglés, en euros, d'au moins 3 €, postérieurs à l'allumage, sont servis.
- Un paiement d'essai (carte de test) ne dépense aucun ELI7.
- Paiement sans empreinte, d'un montant trop faible, ou en double : non servi, tu es prévenu pour le rembourser.
- Plafond de 50 tampons par 24 heures ; après 5 échecs sur un même paiement, il t'alerte et n'insiste plus.
- Deux tampons ne partent jamais en même temps (Telegram, guichet, ligne de commande).

Dans Telegram, le mot `guichet` renvoie le bilan : ventes servies, recettes sur 30 jours, part de l'objectif atteinte.

### La page

Dossier `crypto_perso/page_dossier/`. Tant qu'aucun lien de paiement n'est réglé dans `noyau.js`, elle reste en paiement simulé, comme avant. Avec un lien, le bouton devient « Payer 3 € par carte », ouvre la page de paiement dans un nouvel onglet, et la liste du dossier payé est gardée sur l'appareil du client pour survivre à un rechargement de l'onglet.

### Déjà en place

Le jeton réel, le tampon en ligne de commande et par Telegram, la vérification publique d'un tampon, le plan clients (`PLAN_CLIENTS_TAMPON_03_12_2026.md`).

## Ce qui manque pour vendre

Ces quatre points sont tes décisions ; rien n'a été engagé :

1. Une micro-entreprise (numéro SIRET).
2. Un compte Stripe, relié à ton compte bancaire, avec un lien de paiement à 3 €.
3. La ligne d'identité du vendeur et le médiateur de la consommation, à afficher sur la page.
4. Une adresse permanente pour la page.

Ensuite l'allumage tient en trois réglages : la clé Stripe et `GUICHET_ACTIF=oui` dans `.env` (tu saisis la clé toi-même sur le VPS, elle ne doit être envoyée à personne), puis le lien de paiement dans la page.

## Vérifié et non vérifié

Vérifié ici :

- 309 tests automatiques passent, dont 19 pour le guichet (faux Stripe, faux tampon) : un paiement = un tampon, jamais deux ; refus, essai, plafond, pannes, double paiement.
- La page a été essayée dans un navigateur de test, en mode simulé et en mode réel avec un faux lien : onglet de paiement ouvert avec la bonne empreinte, tampon trouvé automatiquement, liste rendue après rechargement.

Non vérifié :

- Le guichet contre un vrai compte Stripe (il n'en existe pas encore). Premier essai à faire avec une clé d'essai et une carte de test : rien n'est dépensé.
- La page sur iPhone, en particulier le retour depuis l'onglet de paiement.
- La valeur d'un tampon devant un juge : ce n'est ni un horodatage qualifié ni un constat de commissaire de justice.
- La demande : personne n'a encore payé.

## Commandes utiles sur le VPS

```
python3 ~/agent-ia/crypto_perso/guichet.py essai; echo fin
```

```
python3 ~/agent-ia/crypto_perso/guichet.py etat; echo fin
```

```
journalctl -u guichet -n 20 --no-pager; echo fin
```
