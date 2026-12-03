# Page d'essai du dossier de photos — 3 décembre 2026

La page « Dossier daté » est la vitrine d'essai du service décrit dans `PLAN_CLIENTS_TAMPON_03_12_2026.md` : un client rassemble ses photos d'état des lieux dans un dossier, et c'est l'empreinte du dossier qui reçoit un tampon de date ELI7. Elle est en mode essai : aucun paiement réel, aucun service vendu, rien de dépensé.

## Ce que fait la page

| Étape | Ce qui se passe | Où |
|---|---|---|
| 1. Les fichiers | Titre du dossier, choix des photos ou PDF (300 fichiers et 2 Go au plus), empreinte SHA-256 de chaque fichier, doublons écartés | Sur l'appareil, rien n'est envoyé |
| 2. Le paiement | Prix affiché 3 €, case d'accord sur le début immédiat du service, bouton « Simuler le paiement » | Simulé : aucune carte, aucun débit |
| 3. Votre dossier | Empreinte du dossier, téléchargement du dossier `.zip` (les fichiers tels quels + la liste `dossier_eli7.txt`) ou de la liste seule, partage si l'appareil le permet | Sur l'appareil |
| 4. Le tampon | En mode essai, c'est toi qui poses le tampon : envoyer `dossier_eli7.txt` au bot Telegram avec la légende `tampon`, puis « Chercher le tampon » | Lecture du réseau Solana |

L'onglet « Vérifier un dossier » accepte le `.zip`, ou la liste avec les fichiers, ou un fichier seul. Il recalcule chaque empreinte, marque chaque fichier (Intact, Modifié, Absent, Hors liste), puis lit la date du tampon sur le réseau et donne le lien de l'inscription. Le bouton « Essayer avec un fichier déjà tamponné » montre un vrai résultat : le fichier de test tamponné ce matin à 07:07:52, heure de Paris.

## Comment c'est fait

- La liste `dossier_eli7.txt` commence par `ELI7-DOSSIER:1`, puis le titre, la date de l'appareil (indicative), le nombre de fichiers, et une ligne par fichier : empreinte, taille, nom. L'empreinte du dossier est le SHA-256 de ce fichier. Tamponner la liste date donc toutes les empreintes d'un coup, pour le prix d'un seul tampon.
- Le tampon est celui qui existe déjà (`crypto_perso/tampon.py`) : le texte `ELI7-TAMPON:1:sha256:<empreinte>` inscrit avec la destruction d'un jeton ELI7. Aucun changement sur le VPS.
- La page n'accepte un tampon que si l'inscription porte ce texte, a réussi, et a bien détruit le jeton ELI7 depuis le compte du service. S'il y en a plusieurs, la plus ancienne fait foi.
- Le seul échange avec l'extérieur est la lecture du réseau : la page envoie l'empreinte du dossier, jamais les fichiers. Elle ne garde rien après fermeture.

## Ce qui est vérifié

- Empreintes identiques à celles de l'outil de référence, y compris aux tailles limites et sur un fichier de 4 Mo lu par morceaux.
- Dossier `.zip` relu sans erreur par deux outils indépendants, fichiers identiques aux originaux à l'octet près ; même contrôle refait depuis la version en ligne.
- Parcours complet dans un navigateur à la taille d'un téléphone et d'un ordinateur : choix de fichiers, doublon écarté, paiement simulé, deux téléchargements, contrôle d'un dossier intact puis abîmé, liste seule, fichier seul, réseau coupé.
- Lecture réelle du réseau : le fichier de test est retrouvé avec sa date, une empreinte au hasard ne l'est pas.
- 8 essais ajoutés (`tests/test_page_dossier.py`), 290 au total.

## Ce qui n'est pas vérifié

- Le comportement sur iPhone : choix des photos, téléchargement du `.zip`, partage. Safari peut convertir les photos HEIC en JPEG au moment du choix ; ce sont alors les copies du `.zip` qui correspondent à l'empreinte, pas les originaux de la photothèque.
- Le cas « dossier complet avec tampon » n'a été vu qu'avec un réseau simulé : aucun dossier créé par la page n'a encore reçu de vrai tampon.
- La valeur du tampon devant un juge. La page dit ce qu'il établit et ce qu'il n'établit pas, et qu'il complète l'état des lieux signé sans le remplacer.

## Ce qui manque pour vendre

- Le paiement réel et la pose automatique du tampon après paiement.
- Les mentions légales, le médiateur et la micro-entreprise (voir le plan clients).
- Une adresse permanente : l'aperçu actuel est privé.

## Fichiers

- `crypto_perso/page_dossier/` : `index.html`, `style.css`, `base.css`, `app.js` (l'écran), `noyau.js` (empreintes, liste, archive, lecture du réseau), `logo.png`, `favicon.png`.
- `tests/test_page_dossier.py` et `tests/page_dossier_essai.js` : essais sans réseau, ignorés si Node est absent.
