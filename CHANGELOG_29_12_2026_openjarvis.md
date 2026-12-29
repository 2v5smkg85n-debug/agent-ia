# 29/12/2026 — OpenJarvis (Stanford) pose a cote du bot

## Demande
« assistant personnel, remplacer le chat Telegram, nourrir le cerveau du bot [...] Fait moi tout ca »,
avec verification que cela tient sur le VPS avant toute proposition.

## Ce qui a ete verifie dans le bac d'essai (pas sur le VPS)
- OpenJarvis, version figee `5e15339ef6ff509e560296f92c62a61881e71bf5`, s'installe dans un Python 3.11 a part
  (le VPS est en 3.10) : environ 470 Mo dans `~/.openjarvis`, plus environ 100 Mo pour le Python 3.11 de uv.
- Son serveur au repos prend environ 120 a 130 Mo de memoire. Le calcul du modele se fait dans Ollama, pas dans ce service.
- Avec un faux Ollama et un faux Telegram locaux : le serveur repond sur `/v1/chat/completions`, le canal Telegram
  repond a la conversation autorisee, ignore une conversation inconnue, garde le fil d'un message a l'autre.
- L'envoi de statistiques d'usage (PostHog) est coupe par defaut dans cette version ; le reglage l'ecrit quand meme.
- La memoire documentaire d'OpenJarvis (`jarvis memory`) exige une extension Rust a compiler : non posee.
- Le serveur d'OpenJarvis n'applique pas la temperature ni la longueur demandees par l'appelant (0,2 et 200 demandes,
  0,7 et 1024 transmis a Ollama) et ajoute sa propre consigne : c'est pourquoi il n'est PAS branche au cerveau du bot.

## Ce qui est ajoute
- `installer_openjarvis.py` (rien d'autre n'est modifie dans le depot) :
  - sans argument : controles (2 Go libres, Ollama repond, un modele present, port 8017 libre), telechargement de la
    version figee, Python 3.11 a part, reglage, service `openjarvis.service`, puis un essai reel ;
  - `essai`, `etat`, `jeton` (deuxieme bot Telegram, saisie masquee), `telegram off`, `retirer`.
- Reglage ecrit : modele local deja present (`qwen3.5:4b` de preference), agent « simple » sans appel d'outil, ecoute
  sur `127.0.0.1:8017` seulement, statistiques coupees, verification de version coupee, fenetre de contexte egale a
  celle du cerveau du bot (`LLM_NUM_CTX`, 8192 sinon) pour qu'Ollama ne recharge pas le modele a chaque alternance.
- Consigne de l'assistant : francais, reponses courtes, aucun acces au bot ni aux comptes, aucun conseil d'achat ou
  de vente, renvoi vers le chat du bot pour tout prix, solde ou position.
- Service : `Nice=10`, `MemoryMax=1500M`, ne lit jamais le `.env` du bot.
- Telegram : refuse le jeton du bot de trading (deux programmes ne peuvent pas ecouter le meme bot), refuse de se
  brancher sans conversation autorisee (celles du `.env` du bot, `TELEGRAM_CHAT`), jeton range dans
  `~/.openjarvis/service.env` (droits 600), jamais affiche ni ecrit ailleurs.

## Ce qui n'est pas fait, volontairement
- `chat_naturel.service` n'est ni coupe ni remplace : il lit les donnees du bot et envoie ses alertes, ce
  qu'OpenJarvis ne sait pas faire.
- Rien n'est branche dans les decisions du cerveau. Aucune securite n'est retiree.

## Tests
- `tests/test_openjarvis.py` : 27 tests hors ligne (26 passes et 1 saute en Python 3.10, faute de `tomllib`).
- Essai complet dans un dossier simule, avec le vrai telechargement et la vraie installation : pose, essai, etat,
  jeton (mauvaise forme, jeton du bot, bon jeton), conversation Telegram simulee, `telegram off`, retrait.
- Unite systemd controlee par `systemd-analyze verify`.

## Non verifie
- La vitesse et la qualite des reponses de `qwen3.5:4b` sur le VPS par OpenJarvis : la commande d'essai la mesure.
- Le vrai Telegram (teste ici sur un faux serveur seulement) et systemd sur le VPS.

## Correction annexe
- `tests/test_equipe_hebdo.py` : un controle cherchait « 50 » dans tout le texte du bilan et echouait quand une heure
  affichee tombait sur xx:50. Il cherche maintenant « 50,00 ». Aucun code du bot n'est change.
