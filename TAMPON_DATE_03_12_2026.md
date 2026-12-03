# Tampon de date ELI7 — version d'essai — 3 décembre 2026

## Ce que ça fait

Une commande prend un fichier (ou un lien https), calcule son empreinte SHA-256, l'inscrit sur Solana en dépensant 1 ELI7, puis produit un certificat. Une deuxième commande revérifie le tampon à partir du fichier, sans portefeuille.

Seule l'empreinte part sur le réseau, sous la forme `ELI7-TAMPON:1:sha256:<empreinte>`. Le fichier, son nom et son titre restent sur le VPS.

## Les trois commandes

Tamponner un fichier du VPS ou un lien https :

```
cd ~/agent-ia && bash crypto_perso/creer_jeton.sh tamponner reel ELI7 crypto_perso/jetons/ELI7.png "Logo ELI7"; echo fin
```

Vérifier (lecture seule, ne dépense rien) :

```
cd ~/agent-ia && bash crypto_perso/creer_jeton.sh verifier reel crypto_perso/jetons/ELI7.png; echo fin
```

Lister les tampons posés :

```
cd ~/agent-ia && bash crypto_perso/creer_jeton.sh tampons; echo fin
```

Pour vérifier un fichier tamponné ailleurs, ajouter la référence du certificat à la fin de la commande `verifier`.

## Ce que coûte un tampon

- 1 ELI7 détruit définitivement, sur 21 000 000. C'est irréversible : la quantité totale du jeton baisse d'une unité à chaque tampon.
- 0,000005 SOL de frais de réseau, soit 5 000 lamports par signature ([Solana](https://solana.com/developers/docs/core/fees)).
- Le même fichier n'est jamais tamponné deux fois : la commande répond `DEJA_TAMPONNE` et ne dépense rien.

## Ce qui est vérifié

Sur un réseau Solana local, avec un jeton de test créé par le même script :

| Cas | Résultat |
| --- | --- |
| Tamponner un fichier | `TAMPON_POSE`, 1 jeton dépensé, certificat écrit |
| Retamponner le même fichier | `DEJA_TAMPONNE`, rien dépensé |
| Vérifier le fichier | `TAMPON_VALIDE` avec la date |
| Vérifier un fichier modifié avec la référence | `TAMPON_REFUSE : FICHIER_DIFFERENT` |
| Vérifier sans registre, avec la seule référence | `TAMPON_VALIDE` |
| Référence d'une opération sans tampon, inconnue ou mal formée | refus |
| Tamponner un lien https | `TAMPON_POSE` |
| Fichier absent, fichier vide, jeton inconnu | arrêt avant toute dépense |

Sur le réseau principal, en lecture seule uniquement : le portefeuille du VPS détient bien 21 000 000 ELI7 et environ 0,0457 SOL, et les deux programmes de mémo existent.

Suite de tests du dépôt : 269 réussis (5 nouveaux pour le tampon).

## Premier tampon réel

Posé depuis le VPS le 3 décembre 2026 à 06:37:00 (heure de Paris), sur le logo `ELI7.png`.

- Empreinte : `d0c55e1a21b980e22f963b2b1648df429dea37322893f7deaac16886ac04ba6d`
- Opération : [voir sur l'explorateur Solana](https://explorer.solana.com/tx/ULdsykpxYWtGpcSXw5FqDs8YBp5SCVnGS3k1mL6j5WSRJuZ5tqym2pyrh4Ux3pePacB17sQkBtY6wmYAucuXkMe)
- Relu de façon indépendante sur le réseau principal, depuis une autre machine et sans le registre du VPS : `TAMPON_VALIDE`, texte inscrit conforme, 1 ELI7 détruit, frais de 5 000 lamports.
- Quantité totale du jeton après le tampon : 20 999 999 ELI7.

## Ce qui n'est pas vérifié

- Un seul tampon réel a été posé. Le comportement quand le réseau public est lent ou limite les requêtes n'a pas été observé en conditions réelles.
- Le tampon d'un lien https n'a été testé que sur le réseau local.
- Si le réseau met trop longtemps à répondre au moment de la dépense, la commande peut s'arrêter alors que le jeton est parti. Dans ce cas, ne pas relancer tout de suite : regarder d'abord le portefeuille sur l'explorateur.
- Il n'existe pas de jeton ELI7 sur le réseau d'essai public. Un essai gratuit demanderait d'y créer un jeton et d'obtenir des SOL d'essai.

## Limites de preuve

- Le tampon prouve qu'un fichier, à l'octet près, existait à une date. Il ne prouve pas qui en est l'auteur.
- Ce n'est ni un dépôt légal ni un titre de propriété. Un horodatage non qualifié est recevable mais sans présomption : sa valeur est appréciée par le juge ([APP](https://www.app.asso.fr/wp-content/uploads/APP-Livre-Blanc-Horodatage-electronique.pdf)).
- La décision française connue (TJ Marseille, 20 mars 2025) est une première instance ([Legalis](https://www.legalis.net/actualite/droit-dauteur-preuve-de-la-titularite-par-la-blockchain/)), elle portait sur Bitcoin ([BlockchainyourIP](https://blockchainyourip.com/communique-de-presse-la-france-reconnait-officiellement-la-preuve-blockchain-dans-une-affaire-de-contrefacon)) et d'autres éléments figuraient au dossier ([La Maison des Artistes](https://www.lamaisondesartistes.fr/site/photographes-prouver-lanteriorite-et-loriginalite-de-ses-oeuvres/)). Aucune décision sur un tampon Solana n'a été trouvée.
- Il faut garder le fichier d'origine intact : une seule modification change l'empreinte.
- Repère de prix : l'e-Soleau de l'INPI coûte 15 € jusqu'à 50 Mo pour 5 ans ([INPI](https://www.inpi.fr/realiser-demarches/propriete-intellectuelle/deposer-une-e-soleau-ou-un-entiercement)).

## Sécurité

- `tampon.py` ne lit jamais la clé du portefeuille : la dépense passe par l'outil officiel `spl-token`, avec une quantité fixée à 1.
- La vérification et la liste ne créent ni portefeuille ni installation.
- Les certificats et le registre sont dans `crypto_perso/donnees/`, hors du dépôt public.

## Pas encore construit

- Recevoir un fichier envoyé au bot Telegram et répondre avec le certificat.
- Toute vente de dépôts : règles d'activité et d'impôts non étudiées.
