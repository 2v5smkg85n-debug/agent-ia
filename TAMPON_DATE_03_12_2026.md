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

## Par Telegram

Depuis l'iPhone, sans taper de commande : on envoie un fichier au bot, il répond avec le certificat.

| Tu envoies | Le bot fait |
| --- | --- |
| Un fichier sans légende | Il le range, affiche son empreinte et attend. Rien n'est dépensé. |
| `tampon` (ou `tampon Mon titre`) en réponse, ou en légende du fichier | Il pose le tampon : 1 ELI7 détruit, certificat renvoyé. |
| `verifier` en réponse, ou en légende | Il cherche le tampon du fichier. Rien n'est dépensé. |
| `verifier` suivi d'une référence | Il vérifie le fichier contre cette opération précise. |
| `tampons` | Il liste les tampons posés. |
| Un fichier déjà tamponné | Il répond directement avec la date du tampon. |

Règles de sécurité :

- Rien n'est dépensé sans le mot `tampon`.
- Seul un fichier est accepté. Une photo envoyée normalement est recompressée par Telegram : son empreinte ne serait plus celle de l'original. Sur iPhone : trombone, puis Fichier, puis Photo ou vidéo ([TinyFile](https://tinyfile.bot/fr/does-telegram-compress-video)).
- 20 Mo au plus par fichier : c'est la limite de téléchargement des bots Telegram ([Telegram Bot API](https://core.telegram.org/bots/api)). Au-delà, passer par la commande avec un lien https.
- 10 tampons au plus par 24 heures (réglable avec `TAMPON_MAX_JOUR`).
- Seuls les messages de ton propre salon Telegram sont traités, comme pour le reste du chat.
- Un fichier reçu attend ta décision une heure, puis il est oublié.
- Les fichiers reçus sont gardés tels quels dans `crypto_perso/donnees/recus/`, hors du dépôt public.
- Si le module casse, le chat continue comme avant : les autres messages ne passent jamais par lui.

## Jamais deux dépenses pour un fichier

Avant de dépenser, la commande cherche maintenant le tampon directement sur le réseau, dans les 1 000 dernières opérations du compte. Si le registre du VPS est perdu, ou si une dépense est partie sans que la réponse revienne, le tampon est retrouvé et rien n'est payé une seconde fois.

Limite : au-delà de 1 000 opérations plus récentes sur le compte, seul le registre du VPS protège encore.

## Installer la réception Telegram

Une commande : elle télécharge les fichiers, vérifie qu'ils se compilent, garde une copie de l'ancien chat, puis redémarre le chat.

```
rm -rf /tmp/maj && mkdir -p /tmp/maj && curl -sL https://github.com/2v5smkg85n-debug/agent-ia/archive/refs/heads/main.tar.gz | tar xz -C /tmp/maj --strip-components=1 agent-ia-main/chat_naturel.py agent-ia-main/crypto_perso/creer_jeton.sh agent-ia-main/crypto_perso/tampon.py agent-ia-main/crypto_perso/tampon_telegram.py && grep -q "_tampon_telegram.traiter" /tmp/maj/chat_naturel.py && python3 -m py_compile /tmp/maj/chat_naturel.py /tmp/maj/crypto_perso/tampon.py /tmp/maj/crypto_perso/tampon_telegram.py && cd ~/agent-ia && cp chat_naturel.py chat_naturel.py.avant_tampon && cp /tmp/maj/chat_naturel.py . && cp /tmp/maj/crypto_perso/creer_jeton.sh /tmp/maj/crypto_perso/tampon.py /tmp/maj/crypto_perso/tampon_telegram.py crypto_perso/ && sudo systemctl restart chat_naturel && sleep 4 && systemctl is-active chat_naturel && echo TAMPON_TELEGRAM_INSTALLE; echo fin
```

Revenir en arrière :

```
cd ~/agent-ia && cp chat_naturel.py.avant_tampon chat_naturel.py && sudo systemctl restart chat_naturel && sleep 4 && systemctl is-active chat_naturel; echo fin
```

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

## Ce qui est vérifié pour Telegram

Sur un réseau Solana local, avec de faux messages Telegram passés au module :

| Cas | Résultat |
| --- | --- |
| Fichier sans légende | Reçu, rien dépensé |
| Réponse `tampon Mon dessin` | 1 jeton dépensé, certificat avec le titre |
| Même fichier renvoyé | Tampon reconnu, rien dépensé |
| Registre effacé puis `tampon` sur le même fichier | Tampon retrouvé sur le réseau, rien dépensé |
| Deux tampons demandés en même temps | Posés l'un après l'autre, 2 jetons |
| Photo avec la légende `tampon` | Refus avec l'explication |
| Photo sans légende, `status`, « vérifie les services » | Laissés au chat, comme avant |
| Fichier annoncé à 30 Mo, fichier vide, limite du jour atteinte | Refus sans dépense |

Sur le réseau principal, en lecture seule : la recherche sur le réseau retrouve bien le tampon du logo.

Suite de tests du dépôt : 282 réussis (13 nouveaux pour Telegram et la recherche sur le réseau).

## Premier tampon posé depuis Telegram

Le 3 décembre 2026 à 07:07:52 (heure de Paris), sur un fichier de test de 193 octets envoyé au bot depuis l'iPhone, avec le titre « Fichier de test ».

- Le bot a affiché à la réception l'empreinte attendue : le fichier est arrivé intact au VPS, et rien n'a été dépensé avant le mot `tampon`.
- Empreinte : `5ebf433c622ae2b1704ec26f0c05eedebc2e635df967a350a40181314ba38257`
- Opération : [voir sur l'explorateur Solana](https://explorer.solana.com/tx/3sH1bGfLjXNeGmi1Vv7TsPs8cW5UY5dP6oet7CvEWgP1bJcjarerBSDfKixNRFgKKkVpcBMJGYCnEGX9fxS2dirX)
- Relu de façon indépendante sur le réseau principal avec une autre copie du fichier : `TAMPON_VALIDE`, 1 ELI7 détruit, frais de 5 000 lamports. La recherche sur le réseau retrouve aussi ce tampon.
- Quantité totale du jeton après ce tampon : 20 999 998 ELI7.

## Ce qui n'est pas vérifié pour Telegram

- Les cas de refus (photo normale, fichier trop gros, limite du jour) et la commande `verifier` n'ont été testés que sur le réseau local, pas avec de vrais messages.
- Un seul type de fichier (texte) a traversé Telegram pour de vrai.

## Ce qui n'est pas vérifié

- Un seul tampon réel a été posé. Le comportement quand le réseau public est lent ou limite les requêtes n'a pas été observé en conditions réelles.
- Le tampon d'un lien https n'a été testé que sur le réseau local.
- Si le réseau met trop longtemps à répondre au moment de la dépense, la commande regarde elle-même si le tampon est passé. En cas de doute, attendre deux minutes avant de recommencer : un tampon déjà inscrit est alors retrouvé. Ce cas n'a été testé qu'en simulation.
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

- Le certificat envoyé comme fichier joint (il arrive en texte).
- Les fichiers de plus de 20 Mo par Telegram.
- Toute vente de dépôts : règles d'activité et d'impôts non étudiées.
