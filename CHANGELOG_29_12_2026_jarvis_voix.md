# Changements du 29 décembre 2026 — la voix de Jarvis

## La demande

« C'est possible que Jarvis réponde en vocal », puis « Oui, construis les deux niveaux de voix ».

## Ce qui est construit

| Niveau | Ce que tu reçois | Quand |
|---|---|---|
| 1. Résumé du matin | Le message écrit, puis un message vocal qui en lit une version courte | Chaque matin, à l'heure du résumé (8 h, heure de Paris) |
| 2. Réponses de Jarvis | La réponse écrite, puis la même réponse en message vocal | À chaque réponse de Jarvis sur son Telegram |

Le message écrit reste toujours : c'est lui qui fait foi pour les chiffres. La voix lit le texte, elle n'ajoute rien et ne corrige rien.

## Comment ça marche

- La voix est Piper, un programme libre installé sur le VPS ([fiche du paquet piper-tts](https://pypi.org/project/piper-tts/)). Aucun service payant, aucune clé, aucun abonnement : le son est fabriqué sur ta machine.
- Piper vit dans son propre Python (`~/.jarvis_voix/venv`). Le Python du VPS, celui du bot et celui d'OpenJarvis ne sont pas touchés.
- Le son est envoyé au format OGG/Opus, celui que Telegram affiche comme un message vocal ([documentation de l'API des bots Telegram](https://core.telegram.org/bots/api)).
- OpenJarvis n'envoie que du texte sur Telegram. La pose ajoute donc un bloc de onze lignes dans son canal Telegram : une fois la réponse écrite partie, il lance `jarvis_voix.py` à côté, sans l'attendre. Une panne de la voix ne change rien à la réponse écrite.
- Pour le résumé du matin, `jarvis_metiers.py` appelle la voix après l'envoi réussi du message écrit, jamais à sa place.

## Le texte avant d'être lu

Un texte écrit se lit mal tel quel. Avant la fabrication du son, le code :

- retire la mise en forme (astérisques, titres, puces), les blocs de code, les adresses web, les emojis ;
- masque tout ce qui ressemble à un jeton ou à une clé (rien de tel n'est jamais prononcé) ;
- écrit les nombres pour l'oreille : « 820.50 EUR » devient « 820 euros 50 », « +2.31 » devient « plus 2 euros 31 », « -2.1% » devient « moins 2 virgule 1 pour cent », « 04:23 » devient « 4 heures 23 », « 29/12 » devient « 29 décembre », « hausse_hebdo » devient « hausse hebdo » ;
- coupe à une fin de phrase si le texte est long (environ 900 caractères pour une réponse, 1 700 pour le résumé) et termine par « La suite est dans le message écrit. ».

Pour le résumé du matin, la version lue garde la phrase de chaque rubrique et ses deux premières lignes. La phrase technique d'introduction n'est pas lue, et une ligne « À FAIRE » devient « Attention, une action est à faire : elle est dans le message écrit. ».

## Les sécurités

- Un vocal ne part que vers les conversations autorisées dans le réglage de Jarvis. Le contrôle est fait avant de fabriquer le son.
- Le jeton du bot Telegram est lu dans `~/.openjarvis/service.env` au moment d'envoyer. Il n'est jamais affiché ni écrit ailleurs.
- Une seule fabrication à la fois (verrou), pour ne pas disputer le processeur au modèle local.
- Le bot de trading n'est pas concerné : aucun de ses fichiers n'est modifié, son service n'est pas relancé, son `.env` n'est pas changé.
- La voix n'écoute pas (pas de reconnaissance vocale) et ne lit aucun message Telegram : OpenJarvis reste le seul lecteur de ce bot.

## La pose, étape par étape

`installer_jarvis_voix.py` fait, dans l'ordre :

1. contrôles (fichiers présents et compilables, OpenJarvis posé, forme attendue de son canal Telegram, 1 Go de libre). Si les six métiers ne sont pas posés, il lance d'abord leur pose ;
2. installation du Python de la voix ;
3. téléchargement de la voix française `fr_FR-siwis-medium` (63 Mo environ) ;
4. essai réel de fabrication d'un vocal. S'il rate : arrêt, rien n'est changé dans OpenJarvis ;
5. pose du bloc dans le canal Telegram d'OpenJarvis (sauvegarde gardée), contrôle de compilation, relance d'OpenJarvis. S'il ne répond plus : le fichier d'avant est remis et il est relancé ;
6. relance du service de lecture ;
7. envoi d'un vocal d'essai sur le Telegram de Jarvis.

## Réglages

| Réglage | Effet |
|---|---|
| `JARVIS_VOIX=0` dans le `.env` du bot | Coupe toute la voix |
| `JARVIS_VOIX_CHAT=0` | Coupe la voix des réponses, garde celle du matin |
| `JARVIS_VOIX_MATIN=0` | Coupe la voix du matin, garde celle des réponses |
| `VOIX=fr_FR-tom-medium python3 installer_jarvis_voix.py` | Change de voix (ici une voix d'homme) |
| `python3 installer_jarvis_voix.py etat` | Où en est la voix |
| `python3 installer_jarvis_voix.py essai` | Renvoie un vocal d'essai |
| `python3 installer_jarvis_voix.py annuler` | Retire le bloc d'OpenJarvis et coupe la voix |

## Ce qui a été testé ici

Essai de bout en bout avec le vrai serveur OpenJarvis, la vraie fabrication du son par Piper, un faux modèle local et un faux Telegram qui enregistre ce qu'il reçoit :

| Vérification | Résultat |
|---|---|
| Pose complète (Python de la voix, téléchargement réel de la voix, essai, bloc) | Faite, vocal d'essai reçu |
| Format du vocal reçu | OGG/Opus, une piste mono |
| Réponse de Jarvis sur Telegram | Texte reçu, puis vocal 0,8 s après |
| Résumé du matin | Texte reçu, puis vocal de 61 s reçu 3,9 s après |
| Message d'une conversation non autorisée | Aucun vocal, aucun son fabriqué |
| Interrupteurs `JARVIS_VOIX_CHAT=0` et `JARVIS_VOIX=0` | Aucun vocal, le texte part quand même |
| Sans `ffmpeg` sur la machine | Vocal fabriqué par l'autre encodeur |
| Réponse faite seulement de code | Rien à dire, aucun vocal |
| Réponse très longue | Coupée à une fin de phrase (46 s de son) |
| Deux réponses en même temps | Deux vocaux, l'un après l'autre |
| Fichier de la voix absent ou abîmé | Aucun vocal, aucune erreur visible, rien ne traîne sur le disque |
| Retrait | Fichier d'OpenJarvis identique à l'original, réponse en texte seul |
| Nouvelle pose après retrait | Texte puis vocal |
| Métiers absents au départ | Posés d'abord, puis la voix |
| Jeton dans les fichiers du bot et les journaux d'essai | Aucune trace |

Mesures sur la machine d'essai (2 processeurs) : 0,7 s pour une phrase courte, 3,5 s pour un résumé du matin, 5,0 s pour le texte le plus long accepté ; 254 Mo de mémoire au plus fort ; 250 Mo sur le disque pour le Python de la voix et la voix ; le bloc ajoute 14 ms à l'envoi d'une réponse.

Tests hors ligne : 58 nouveaux dans `tests/test_jarvis_voix.py`.

## Ce qui n'a pas été testé

- Je ne peux pas écouter le son : le format, la durée et le texte envoyé à la voix sont vérifiés, pas la qualité à l'oreille. Deux extraits sont joints pour que tu juges.
- La vitesse sur ton VPS : elle dépend de son processeur et de ce que fait le modèle local au même moment.
- La partie systemd (relance d'OpenJarvis et du service de lecture), absente de la machine d'essai.
- Le vrai modèle `qwen3.5:4b` : les réponses lues ici venaient d'un faux modèle.

## À savoir

- La voix lit ce que Jarvis a écrit, erreurs comprises.
- La pose relance OpenJarvis une fois (quelques secondes sans réponse sur son Telegram).
- Une mise à jour d'OpenJarvis (nouvelle pose par `installer_openjarvis.py`) efface le bloc. `python3 installer_jarvis_voix.py etat` le dit, et relancer `python3 installer_jarvis_voix.py` le repose.
- Tout message que Jarvis envoie sur Telegram est lu, pas seulement ses réponses à tes questions.
- La fabrication du son tourne dans le même groupe de mémoire que le service OpenJarvis (plafond de 1 500 Mo).
- Les mots anglais (noms d'incidents Kraken, par exemple) sont prononcés à la française.

## Fichiers

| Fichier | Rôle |
|---|---|
| `jarvis_voix.py` (nouveau) | Préparation du texte, fabrication du son, envoi du vocal |
| `installer_jarvis_voix.py` (nouveau) | Pose, état, essai, retrait |
| `jarvis_metiers.py` | Le résumé du matin appelle la voix après l'envoi écrit |
| `tests/test_jarvis_voix.py` (nouveau) | 58 tests hors ligne |
| `.gitignore` | `jarvis_voix.json` |
