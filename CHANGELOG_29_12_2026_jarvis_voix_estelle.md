# Changements du 29 décembre 2026 — la voix Estelle pour Jarvis

## La demande

« On peut la rendre plus naturel la voix ? », puis, après écoute de six essais : « Je choisis la lettre B, Pocket TTS Estelle, et prépare le changement ».

## Ce qui change

| Avant (version publiée ce matin) | Après |
|---|---|
| Une seule voix : Siwis, fabriquée par Piper | Estelle (Pocket TTS, de Kyutai) parle ; Siwis (Piper) reste en secours |
| Le son était fabriqué dans le service qui en avait besoin (OpenJarvis pour le chat, le service de lecture pour le résumé du matin) | Un service à part, `jarvis_voix_moteur.service`, fabrique tous les vocaux sous son propre plafond de mémoire |
| Le résumé du matin notait « envoyé » après le vocal | Il le note avant : un arrêt pendant le vocal ne peut plus faire repartir le résumé écrit |

Rien ne change pour le bot de trading : aucun de ses fichiers n'est modifié, son service n'est pas relancé, aucune sécurité n'est touchée.

## Pourquoi un service à part

Estelle est plus naturelle que Piper, mais beaucoup plus lourde. Mesures faites dans mon environnement d'essai (2 cœurs) :

| | Piper (Siwis) | Estelle (Pocket TTS) |
|---|---|---|
| Mémoire pendant qu'elle parle | environ 250 Mo | 0,9 à 1,2 Go (pic mesuré à l'essai de pose : 1 032 Mo) |
| Place sur le disque | environ 250 Mo | environ 1,4 Go (Python à part 1,2 Go, voix 217 Mo) |
| Une phrase de 8 secondes | environ 1 s | 3 s à chaud, 8 s quand elle doit d'abord se charger |
| Le résumé du matin (690 caractères, 40 s de son) | non mesuré | 17 s entre le message écrit et le vocal |

OpenJarvis a un plafond de 1 500 Mo et le service de lecture un plafond de 300 Mo. Fabriquer Estelle chez l'un ou chez l'autre le ferait arrêter par le système. Le nouveau service a son propre plafond (1 800 Mo) : s'il déborde, lui seul est touché, et le système arrête d'abord l'ouvrier d'Estelle, pas le service.

## Comment le service se comporte

- Il n'écoute que sur le VPS lui-même (adresse 127.0.0.1, port 8019). Personne d'autre ne peut lui parler.
- Au repos, il pèse environ 25 Mo : la voix n'est pas chargée.
- À la première demande, il lance l'ouvrier d'Estelle, qui charge la voix. Tant qu'on lui parle, l'ouvrier reste prêt.
- Après 5 minutes sans demande, l'ouvrier est arrêté et la mémoire est rendue.
- Avant de charger Estelle, il regarde la mémoire disponible du VPS. S'il en reste moins de 1 400 Mo, il ne la charge pas : le bot passe avant, et c'est Piper qui parle.
- Estelle en panne, arrêtée en pleine phrase ou trop lente : Piper parle à sa place.
- Les deux en panne : pas de vocal. Le message écrit, lui, est déjà parti.
- Le service ne lit aucun jeton, n'envoie rien à Telegram et ne touche aucun fichier du bot. Il rend seulement un son.
- Une fois la voix téléchargée, l'ouvrier travaille sans aucun appel au réseau.

## Le texte donné à Estelle

Un test tiers signalait que Pocket TTS lit mal les chiffres ([note de test sur les nombres en français](https://github.com/chandotnet/strix-halo-notes/blob/main/posts/2026-11-24-french-tts-numbers.md)). Avant d'être donné à Estelle, le texte passe donc par une conversion : tous les nombres sont écrits en toutes lettres.

- « 820 euros 50 » devient « huit cent vingt euros cinquante » ;
- « 1 heure, 21 minutes » devient « une heure, vingt et une minutes » (le féminin est accordé) ;
- « le 1er janvier, la 2e place » devient « le premier janvier, la deuxième place » ;
- « l'agent 1071 » devient « l'agent mille soixante et onze ».

Pour Piper, le mot « bot » est écrit « botte » avant la lecture, parce que Piper le disait comme « beau ». Estelle le dit correctement, le mot lui est donné tel quel.

## Le défaut corrigé dans la version de ce matin

En relisant la version publiée à 5 h 23, j'ai trouvé un défaut que je n'avais pas vu :

- le vocal du résumé du matin était fabriqué dans le service de lecture, dont le plafond est de 300 Mo, alors que Piper en demande environ 250 ;
- le résumé n'était noté « envoyé » qu'après le vocal.

Si le système avait arrêté le service de lecture pendant la fabrication du vocal, le résumé écrit aurait pu repartir à chaque relance du service, toutes les minutes environ. Je n'ai pas pu reproduire ce cas ici (mon environnement d'essai n'a ni systemd ni plafond de mémoire), mais le risque est réel. Trois corrections :

1. le résumé est noté « envoyé » avant le vocal (`jarvis_metiers.py`) ;
2. le service de lecture ne fabrique plus jamais de son lui-même : il le demande au service de fabrication ;
3. sans service de fabrication, la voix refuse de fabriquer dans un groupe dont le plafond de mémoire est inférieur à 600 Mo, et l'écrit dans son état.

## Les fichiers

| Fichier | Ce qui change |
|---|---|
| `jarvis_voix_moteur.py` | Nouveau : le service de fabrication, l'ouvrier d'Estelle, les commandes `servir`, `etat`, `essai` |
| `jarvis_voix.py` | Nombres en lettres, prononciation par moteur, demande au service, repli sur Piper, garde de plafond mémoire |
| `installer_jarvis_voix.py` | Pose d'Estelle (Python à part, voix, essai réel), pose du service, modes `piper` et `estelle` |
| `jarvis_metiers.py` | Résumé du matin noté avant le vocal |
| `tests/test_jarvis_voix.py` | 51 fonctions de test, soit 108 cas (29 fonctions avant) |

## Ce que fait la pose

1. Contrôles : fichiers présents et compilables, OpenJarvis posé, place disponible. Elle affiche la mémoire et le disque du VPS.
2. Piper : son Python à part et sa voix (rien n'est refait s'ils sont déjà là), puis un essai réel.
3. Estelle : il faut 2,5 Go de disque libre et 1 400 Mo de mémoire disponible. Sinon Estelle n'est pas retenue, la pose le dit (« ESTELLE NON RETENUE ») et continue avec Piper.
4. Installation du Python d'Estelle dans `~/.jarvis_voix/venv_pocket`, téléchargement de la voix dans `~/.jarvis_voix/modeles`, puis essai réel qui affiche le temps de chargement, le temps d'une phrase et la mémoire au pic. Essai raté : Piper reste.
5. Pose du service `jarvis_voix_moteur.service` (démarrage automatique, plafond 1 800 Mo, priorité basse), puis un vocal fabriqué à travers lui. La pose affiche quelle voix a parlé.
6. Bloc dans le canal Telegram d'OpenJarvis (inchangé s'il est déjà posé), relance du service de lecture, vocal d'essai sur le Telegram de Jarvis.

Le Python du VPS, celui du bot et celui d'OpenJarvis ne sont pas touchés.

## Les commandes utiles

| Pour | Commande |
|---|---|
| Voir l'état | `cd ~/agent-ia && python3 installer_jarvis_voix.py etat ; echo fin` |
| Revenir à Piper sans rien désinstaller | `cd ~/agent-ia && python3 installer_jarvis_voix.py piper ; echo fin` |
| Reprendre Estelle | `cd ~/agent-ia && python3 installer_jarvis_voix.py estelle ; echo fin` |
| Tout retirer | `cd ~/agent-ia && python3 installer_jarvis_voix.py annuler ; echo fin` |
| Libérer le disque après un retrait | `rm -rf ~/.jarvis_voix ; echo fin` |

Les interrupteurs du `.env` restent les mêmes : `JARVIS_VOIX=0` coupe tout, `JARVIS_VOIX_CHAT=0` coupe les réponses, `JARVIS_VOIX_MATIN=0` coupe le résumé. Réglages facultatifs du service : `JARVIS_VOIX_REPOS_S` (300), `JARVIS_VOIX_MEMOIRE_MIN_MO` (1400), `JARVIS_VOIX_FILS` (4 cœurs au plus), `JARVIS_VOIX_PORT` (8019).

## Ce qui a été testé, et où

Tout a été testé dans mon environnement d'essai : un faux VPS avec le vrai OpenJarvis, un faux modèle local et un faux Telegram.

| Essai | Résultat |
|---|---|
| Pose complète depuis zéro, avec le vrai téléchargement d'Estelle et de sa voix | Réussie ; essai d'Estelle : chargement 4 s, phrase 2,7 s, pic 1 032 Mo |
| Seconde pose, service en marche | « Vocal fabriqué par Estelle », vocal d'essai reçu par le faux Telegram |
| Question posée à Jarvis sur le faux Telegram | Réponse écrite, puis vocal par Estelle 1,6 s plus tard ; rien pour la conversation non autorisée |
| Résumé du matin | Message écrit, puis vocal de 40 s par Estelle 17,7 s plus tard |
| Relecture automatique des deux vocaux | Texte retrouvé jusqu'au dernier mot |
| Mémoire insuffisante (simulée par le réglage) | Estelle non chargée, Piper a parlé |
| Ouvrier d'Estelle tué en pleine phrase | Piper a parlé ; à la demande suivante, un ouvrier neuf et Estelle de retour |
| Repos | Ouvrier arrêté, service à 24 Mo |
| Modes `piper` puis `estelle` | La voix change à la demande suivante, sans relance |
| Service de fabrication arrêté | La réponse du chat part avec Piper ; depuis un groupe de 300 Mo (simulé), aucun son n'est fabriqué |
| Retrait | Bloc retiré, voix coupée, plus aucun vocal |
| Recherche du jeton dans les sorties, journaux et fichiers d'état | Aucune occurrence |

## Ce qui n'a pas été testé

- systemd : l'unité du service, son plafond de mémoire et son comportement en cas de dépassement ne peuvent pas être essayés dans mon environnement.
- La vitesse et la mémoire sur ton VPS : sa mémoire totale m'est inconnue. La pose l'affiche et décide elle-même si Estelle peut être retenue.
- Le vrai modèle `qwen3.5:4b` et le vrai Telegram.
- La qualité à l'oreille au-delà de l'essai B que tu as écouté. Un contrôle automatique retrouve les mots, il ne juge pas le naturel.
- Une ligne technique écrite sans accents dans le résumé (« regle coupee ») est mal prononcée par Estelle. Elle n'apparaît que lorsque la règle des places est coupée.
- La licence de Pocket TTS et de la voix Estelle n'a pas été vérifiée en détail ; l'usage ici est personnel.
