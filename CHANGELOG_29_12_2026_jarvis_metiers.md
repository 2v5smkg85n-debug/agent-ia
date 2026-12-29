# Changements du 29 décembre 2026 — les six métiers de Jarvis

## La demande

« Trouve moi d'autre truc pour jarvis », puis « Preparer les 6 ».

Règles gardées : Jarvis nourrit sans droit d'ouvrir, aucune sécurité retirée, rien n'est écrit dans les fichiers du bot.

## La règle de construction

Jarvis est un petit modèle local. Lors de ta vérification sur Telegram, ses verdicts étaient justes mais il a inventé une raison. Donc :

- tous les faits (soldes, comptes, heures, motifs, incidents) sont calculés par le code à partir des fichiers du bot, lus sans les modifier ;
- Jarvis n'ajoute que des phrases de commentaire, et chacune est contrôlée : une seule ligne, courte, aucun nombre absent des faits qu'on lui a donnés. Une phrase refusée est jetée ; le fait part quand même ;
- jetons et clés sont masqués avant tout affichage ou envoi.

## Les six métiers

| N° | Métier | Ce qu'il fait | Où ça arrive |
|---|---|---|---|
| 1 | Leçons après une perte | Pour un trade perdant resté sans leçon, Jarvis écrit une phrase (2 par passage au plus, abandon après 2 phrases refusées) | `jarvis_lecons.json` ; le cerveau la lit comme « Leçon retenue » |
| 2 | Résumé du matin | Un message par jour à 8 h, heure de Paris : état, 24 h, refus, publications du jour, Kraken, journal, leçons | Telegram de Jarvis |
| 3 | Calendrier économique | Publications à fort impact (dollar, euro) | Analyste : fait brut dans les 6 h avant ; toi : explication dans le résumé |
| 4 | Annonces de Kraken | Page d'état officielle (incidents) et annonces de cotation | Analyste : incident qui touche une crypto candidate ou la plateforme ; annonces lues par le lecteur comme un titre de presse |
| 5 | Traducteur des refus | Une fiche du bot en mots simples, refaite toutes les 5 minutes | Jarvis la relit à chaque message Telegram |
| 6 | Relecteur du journal | Compte les lignes d'erreur par forme, jour après jour ; signale ce qui est nouveau ou bien plus fréquent | Résumé du matin |

## Ce qui a changé par rapport à l'idée de départ

- Piste 3 : l'analyste reçoit le fait calculé par le code (« publication à fort impact dans 1 h 20 »), pas une phrase de Jarvis. L'explication en mots simples vient d'un glossaire écrit à la main (CPI, emploi, banques centrales...) ; Jarvis n'est sollicité que pour un titre inconnu, et sa phrase est marquée « à vérifier ».
- Piste 1 : le bot n'appelle pas Jarvis. C'est un rattrapage toutes les 30 minutes, rangé dans un fichier à part. `journal_erreurs.json` n'est jamais écrit par ce service (le bot y écrit ; deux écrivains s'écraseraient).
- Piste 5 : pas de nouvelle commande Telegram. Jarvis reçoit une fiche dans sa mémoire, et sa consigne change d'une phrase : il peut citer le relevé, sans changer un nombre.

## La fiche et sa garde

Constat fait par essai sur le vrai serveur OpenJarvis : son fichier mémoire est relu à chaque message Telegram, mais une seule fois, à la première question, pour le chemin qu'utilise le lecteur d'actualité. Sans précaution, la fiche du bot se serait retrouvée dans chaque lecture de presse.

- Garde : le service OpenJarvis efface ce fichier à chaque démarrage (un fichier dans `/etc/systemd/system/openjarvis.service.d/`).
- Amorce : si le fichier est absent, une question est posée à Jarvis avant d'écrire ; le chemin du lecteur se fige alors sans fiche.
- Contrôle : si Jarvis a redémarré alors que la fiche était encore là, la fiche est coupée, l'état et le résumé du matin le disent, et relancer l'installateur remet tout d'aplomb.
- Sans garde posée, aucune fiche n'est écrite. Un fichier mémoire qui contient autre chose n'est jamais touché.

## Fichiers

- `jarvis_metiers.py` (nouveau) : les six métiers. Commandes : `etat`, `matin`, `matin envoyer`, `fiche`, `tour`.
- `installer_jarvis_metiers.py` (nouveau) : pose, `etat`, `annuler`. Sauvegarde, contrôle de chargement et retour arrière à chaque étape.
- `jarvis_lecteur.py` : la boucle appelle les métiers (passage complet toutes les 30 minutes, fiche et heure du résumé toutes les 5 minutes) ; les annonces Kraken rejoignent les titres lus ; le texte pour l'analyste ajoute les faits calendrier et Kraken.
- `journal_erreurs.py` (bloc posé par l'installateur) : la leçon de Jarvis complète un trade perdant sans leçon, en lecture seule.
- `installer_openjarvis.py` : la consigne contient la nouvelle phrase.
- `tests/test_jarvis_metiers.py` : 79 tests hors ligne.

Interrupteurs dans le `.env` du bot : `JARVIS_METIERS=0` coupe tout ; `JARVIS_MATIN=0`, `JARVIS_FICHE=0`, `JARVIS_LECONS=0`, `JARVIS_FAITS_IA=0` coupent un métier ; `JARVIS_MATIN_HEURE=8` règle l'heure.

## Ce qui a été testé, et où

Testé dans l'environnement de travail, pas sur le VPS :

- suite complète : 912 tests passés, 1 sauté (833 avant, plus les 79 nouveaux) ;
- essai de bout en bout avec le vrai serveur OpenJarvis, un faux modèle, un faux Telegram et une copie du bot : pose, premier passage (fiche écrite, leçons, calendrier, Kraken, journal), message Telegram reçu avec la fiche, lectures de presse sans la fiche (56 sur 56), témoin sans la garde (la fiche apparaît dans la lecture, ce qui prouve son utilité), redémarrage détecté, résumé envoyé, nombre inventé rejeté, aucun jeton visible, heure du matin, retrait complet puis nouvelle pose ;
- flux réels lus : calendrier, page d'état de Kraken, annonces de cotation ;
- `journal_erreurs.json` identique avant et après (même empreinte).

Pas testé : la qualité des phrases du vrai modèle `qwen3.5:4b`. Elle ne peut se voir que sur le VPS.

## Limites

- La consigne de Jarvis change et OpenJarvis est relancé : l'essai des 14 titres est refait. Si le score baisse, le lecteur se désarme tout seul (il continue de noter, l'analyste ne reçoit plus ses notes).
- La fiche allonge chaque message Telegram de Jarvis : réponses plus lentes.
- Jarvis peut encore répondre « je ne sais pas » malgré la fiche, ou mal la citer. Le résumé du matin, lui, ne dépend pas de lui pour les chiffres.
- Journal : le premier jour sert d'apprentissage, la comparaison commence après deux jours d'historique.
- Rien ne garantit un meilleur résultat du bot. Aucun effet sur les trades n'est mesuré.

## Commandes

Voir : `python3 installer_jarvis_metiers.py etat` — Retirer : `python3 installer_jarvis_metiers.py annuler` (le lecteur d'actualité reste).
