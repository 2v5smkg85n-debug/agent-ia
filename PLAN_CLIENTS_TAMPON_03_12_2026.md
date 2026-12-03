# Plan clients du tampon ELI7 — 3 décembre 2026

## L'idée en une phrase

Les gens paient en euros pour faire dater un fichier ; ELI7 reste le carburant interne (1 jeton détruit par tampon) et n'est jamais remis au client. Rien n'est lancé ni dépensé à ce stade : ce document est un plan.

## Ce que dit le marché

Le tampon de date « généraliste » est un marché encombré, et souvent gratuit. C'est le point le plus important du plan.

| Service | Prix relevé | Remarque |
| --- | --- | --- |
| e-Soleau (INPI) | 15 € jusqu'à 50 Mo, pour 5 ans ([INPI](https://www.inpi.fr/realiser-demarches/propriete-intellectuelle/deposer-une-e-soleau-ou-un-entiercement)) | Organisme public |
| Horodate | À partir de 5,90 € TTC par dépôt ([Horodate](https://www.horodate.fr/)) | Horodatage qualifié eIDAS, vise déjà les photos d'état des lieux |
| Incipite | 3 gratuits, puis 2 € par acte ([Incipite](https://incipite.com/fr/blog/prove-prior-creation)) | Créateurs |
| IPIPIP | 10 crédits pour 4,99 € HT ([IPIPIP](https://www.ipipip.fr/horodatage/)) | Soit environ 0,50 € HT le document |
| Ipocamp | 5 dépôts gratuits par adresse e-mail, puis abonnement dès 16 € TTC par mois ([Ipocamp](https://ipocamp.io/)) | Créateurs |
| Proxae | Gratuit et illimité ; 4,90 € par mois avec horodatage qualifié ([Proxae](https://proxae.com/alternative-enveloppe-soleau)) | Aucun fichier transmis |
| SecureAuthor | Gratuit ([SecureAuthor](https://secureauthor.com/fr/online/)) | 5 certificats sans compte |

Conséquences honnêtes :

- Le tampon ELI7 n'a aucun avantage technique sur ces services. Plusieurs sont gratuits, et deux proposent un horodatage qualifié, juridiquement plus fort que le nôtre.
- La seule place possible est un besoin précis, expliqué simplement, pour des gens qui ne connaissent pas ces outils.

## La cible que je recommande

Les locataires et les petits propriétaires, pour les photos d'état des lieux.

- Le besoin existe : un cabinet d'avocats écrit que les photos du jour du départ fixent l'état du logement à une date certaine quand elles sont horodatées ([Kohen Avocats](https://kohenavocats.fr/2026/11/09/etat-lieux-sortie-photos-refus-signature-absence-recuperer-depot-garantie-2026/)), et un logiciel de gestion locative recommande d'horodater les photos ([Alpaca](https://alpaca.immo/blog/etat-des-lieux-litige-depot-de-garantie-details/)).
- L'enjeu dépasse largement le prix : un dépôt de garantie contre quelques euros.
- Un concurrent fait déjà payer ce cas précis ([Horodate, photos d'état des lieux](https://www.horodate.fr/photos-etat-des-lieux)). C'est la preuve que des gens paient, et aussi la preuve que la place n'est pas vide.
- L'achat est ponctuel (à l'entrée, à la sortie) : pas d'abonnement à gérer, pas de relance.

Limite à écrire noir sur blanc dans le texte de vente : des photos prises seul restent un indice que le juge apprécie librement ; elles pèsent surtout quand elles sont annexées à l'état des lieux signé ([Snagbook](https://snagbook.ae/fr/photos-etat-des-lieux)). Le tampon complète l'état des lieux, il ne le remplace pas.

Autres cibles possibles plus tard : artisans (photos de chantier) et créateurs. Les deux sont déjà servis par des logiciels spécialisés ou par les services gratuits ci-dessus.

## L'offre

- Produit : « un dossier daté ». Le client choisit toutes ses photos d'un coup ; un seul tampon couvre le dossier entier.
- Ce qu'il reçoit : un certificat, la liste des empreintes de ses photos, et un lien de vérification publique.
- Confidentialité : les empreintes sont calculées sur le téléphone du client. Les photos ne quittent jamais son appareil.
- Prix proposé : 3 € le dossier, sans compte ni abonnement. C'est sous le concurrent qualifié à 5,90 €, ce qui est cohérent puisque notre tampon n'est pas qualifié.

Ce que le tampon prouve : le fichier existait au plus tard à la date inscrite, et n'a pas changé depuis. Ce qu'il ne prouve pas : qui a pris la photo, ni où, ni qu'elle n'a pas été retouchée avant le tampon.

## Les chiffres pour 2 000 €

Frais retenus : 1,5 % + 0,25 € par paiement pour une carte européenne standard ([Stripe](https://stripe.com/fr/pricing)), et des cotisations de 21,2 % du chiffre d'affaires pour une prestation de services commerciale, ou 25,6 % pour une activité libérale non réglementée ([Service Public](https://entreprendre.service-public.gouv.fr/vosdroits/F36232)). Je ne sais pas dans laquelle des deux catégories l'activité sera classée.

| Prix du dossier | Reste par vente | Ventes par mois pour 2 000 € | Par jour |
| --- | --- | --- | --- |
| 2 € | 1,21 à 1,30 € | 1 543 à 1 656 | 51 à 55 |
| 3 € | 1,94 à 2,07 € | 967 à 1 033 | 32 à 34 |
| 5 € | 3,40 à 3,62 € | 553 à 589 | 18 à 20 |
| 9 € | 6,31 à 6,71 € | 298 à 317 | 10 à 11 |

Calcul : prix, moins les frais de paiement, moins les cotisations ; l'impôt sur le revenu n'est pas compté. Le coût du réseau est négligeable : 0,000005 SOL par tampon ([Solana](https://solana.com/developers/docs/core/fees)), et le solde actuel d'environ 0,0457 SOL couvre à peu près 9 000 tampons.

Lecture honnête : 2 000 € par mois demande environ 1 000 ventes mensuelles à 3 €. Je n'ai aucune mesure qui permette de dire que c'est atteignable, encore moins sans publicité. Ce plan vise d'abord à savoir, pour moins de 50 €, si quelqu'un paie.

## Le parcours du client

1. Il arrive sur une page web depuis son téléphone.
2. Il choisit ses photos ; la page calcule les empreintes sur place.
3. Il paie par carte. La référence du dossier voyage avec le paiement grâce au paramètre prévu pour cela dans les liens de paiement ([Stripe, paramètres d'URL](https://docs.stripe.com/payment-links/url-parameters?locale=fr-FR)).
4. Le VPS voit le paiement, pose le tampon, et le certificat part par e-mail.
5. N'importe qui peut revérifier plus tard sur la page publique, sans compte.

Pourquoi pas dans le bot Telegram : Telegram impose que tout service numérique vendu dans un bot soit payé en Stars, sa monnaie interne ([Telegram](https://core.telegram.org/bots/payments-stars)). La vente se fait donc sur une page web, et le bot reste ton outil personnel.

## Le cadre légal

Je ne suis pas juriste ; voici ce que disent les sources officielles.

- Statut : la micro-entreprise suffit pour vendre un service, et son immatriculation est gratuite sur le guichet des formalités des entreprises ([Service Public](https://entreprendre.service-public.gouv.fr/vosdroits/F23961)). La société n'était exigée que pour vendre le jeton.
- TVA : pas de TVA à facturer tant que le chiffre d'affaires de services reste sous 37 500 € par an ([Service Public](https://entreprendre.service-public.gouv.fr/vosdroits/F21746)).
- Taxe locale (CFE) : rien l'année de création, puis exonération tant que le chiffre d'affaires ne dépasse pas 5 000 € ; une déclaration initiale reste à envoyer avant le 31 décembre de l'année de création ([Service Public](https://entreprendre.service-public.gouv.fr/vosdroits/F23999)).
- Compte bancaire : le compte personnel suffit, sauf si le chiffre d'affaires dépasse 10 000 € deux années de suite ([Service Public](https://entreprendre.service-public.gouv.fr/vosdroits/F35991)).
- Mentions sur la page : nom et prénom suivis de « EI », adresse de domiciliation, e-mail et téléphone, numéro d'immatriculation, hébergeur ([Service Public](https://entreprendre.service-public.gouv.fr/vosdroits/F37351)). Ton nom et ton adresse seront donc publics.
- Conditions de vente : obligatoires sur le site pour des clients particuliers ([Service Public](https://entreprendre.service-public.gouv.fr/vosdroits/F23455)).
- Médiateur : tout professionnel qui vend à des particuliers doit en désigner un, quelle que soit sa taille ([Service Public](https://entreprendre.service-public.gouv.fr/vosdroits/F33338)). Tarifs relevés : 25 € HT pour 3 ans sous 60 000 € de chiffre d'affaires chez l'un, d'après un [comparatif](https://mediationcommerciale.fr/guides/mediateur-de-la-consommation-obligatoire/) ; 40 € HT par an pour un auto-entrepreneur chez [NotreAccord](https://www.mediation-consommation.notreaccord.com/obligations-des-professionnels).
- Rétractation : le délai de 14 jours ne joue pas pour un service entièrement exécuté, à condition que le client ait donné son accord exprès et reconnu perdre ce droit ([article L221-28, Légifrance](https://www.legifrance.gouv.fr/codes/article_lc/LEGIARTI000044563170)). Il faut donc une case à cocher avant le paiement.

## Trois points non tranchés

- Service de confiance. Vendre des tampons de date fait probablement de toi un « prestataire de services de confiance non qualifié » au sens du règlement européen eIDAS. L'agence française de cybersécurité indique que ces prestataires ne sont pas contrôlés à l'avance, mais qu'ils doivent gérer les risques de sécurité, signaler les incidents importants et répondent des dommages causés par négligence ([ANSSI](https://cyber.gouv.fr/reglementation/reglementation-identite-confiance-numerique/securite-echanges-voie-electronique/reglement-eidas/services-de-confiance/)).
- Loi cybersécurité à venir. Le projet de loi qui transpose la directive NIS2 a été adopté en première lecture le 17 novembre 2026 mais n'est pas définitif ([CSIRT Bourgogne-Franche-Comté](https://www.csirt-bfc.fr/nis-2-arrive-en-france-collectivites-entreprises-et-associations-sont-elles-pretes/)). Les sources divergent sur les petits prestataires non qualifiés : visés quelle que soit leur taille selon [Mon Rempart](https://www.mon-rempart.fr/blog/nis2-projet-de-loi-resilience-assemblee-nationale-novembre-2026), seuls les qualifiés selon [Guide NIS2](https://guide-nis2.fr/faq). À relire quand le texte sera publié.
- Ta situation personnelle. Je ne connais pas l'effet d'une micro-entreprise sur ton emploi ou tes éventuelles allocations. À vérifier avant de t'immatriculer.

## Les mots à ne jamais employer

- « Qualifié », « certifié », « officiel », « preuve irréfutable », « protège vos droits ».
- Raison : un horodatage non qualifié est recevable en justice mais sans présomption d'exactitude ([APP](https://www.app.asso.fr/wp-content/uploads/APP-Livre-Blanc-Horodatage-electronique.pdf)). Le jugement de Marseille du 20 mars 2025 a retenu un horodatage sur la blockchain Bitcoin, confirmé par un constat de commissaire de justice, au sein d'un ensemble d'indices ([EUIPO](https://www.euipo.europa.eu/en/law/recent-case-law/he-court-of-marseille-recognised-blockchain-timestamping-as-legitimate-evidence-of-copyright-ownership)). Aucun tribunal ne s'est prononcé, à ma connaissance, sur un tampon Solana.
- Formulation juste : « un indice daté, vérifiable par tous, qui complète votre état des lieux ».

## Faire venir sans relancer

Sans TikTok, sans YouTube et sans relance, il reste des canaux lents :

1. Pages de réponses à des questions précises (« comment dater mes photos d'état des lieux », « mon propriétaire retient ma caution »). Je les écris ; l'effet sur les moteurs de recherche met des mois et n'est pas garanti.
2. Outil gratuit de vérification : chaque certificat montré à un propriétaire ou à un juge renvoie vers la page.
3. Inscription dans les annuaires et comparatifs d'outils pour locataires.
4. Publicité sur les moteurs de recherche, uniquement si tu le décides, avec un plafond fixé d'avance. Je n'ai pas vérifié le coût par clic.

## Le budget

| Poste | Coût | Obligatoire |
| --- | --- | --- |
| Immatriculation | 0 € | Oui |
| Médiateur | 25 € HT pour 3 ans à 40 € HT par an | Oui |
| Paiement par carte | Aucun frais fixe relevé, uniquement par transaction | Oui |
| Réseau Solana | Déjà couvert par le solde actuel | Oui |
| Nom de domaine | Prix non vérifié | Non |
| Publicité | Plafond à ta décision | Non |

Dépense fixe avant la première vente : environ 25 à 50 € HT sur ton budget de 1 000 €. Chaque dépense reste ta décision.

## Les étapes

1. Construction en mode essai (0 €, de mon côté) : page publique, dossier de plusieurs photos, pose automatique après paiement, vérification publique, textes légaux à compléter.
2. Statut (toi) : immatriculation, médiateur, compte de paiement. Je prépare la liste des champs ; je ne peux pas le faire à ta place car il faut ton identité.
3. Ouverture : paiement réel activé, plafond de tampons par jour, journal des ventes.
4. Pages de réponses et annuaires.
5. Bilan à 60 jours.

## La règle d'arrêt

- Moins de 20 ventes payées en 60 jours : on arrête ou on change de cible. La perte est limitée aux frais fixes.
- 20 ventes ou plus : on regarde d'où elles viennent avant d'envisager la moindre publicité.

Le seuil de 20 est mon choix, pas une norme ; il se discute.

## Ce qui reste à ta charge

Le service ne sera pas totalement automatique :

- Déclarer le chiffre d'affaires à l'Urssaf, chaque mois ou chaque trimestre.
- Répondre aux rares messages de clients, puisque l'adresse de contact est obligatoire.

## Ce qui n'est pas vérifié

- Rien de la partie publique n'existe encore : page, dossier de plusieurs fichiers, pose après paiement, envoi du certificat par e-mail.
- Le réseau Solana public limite les lectures ; la page de vérification pourrait demander un accès dédié, dont je n'ai pas vérifié le prix.
- Le classement de l'activité (21,2 % ou 25,6 %) et les obligations exactes d'un petit prestataire de tampons de date.
- La demande réelle : aucune mesure de trafic ni de taux d'achat. Les quantités du tableau sont des calculs, pas des prévisions.
