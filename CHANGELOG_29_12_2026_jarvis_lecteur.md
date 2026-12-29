# Changements du 29 décembre 2026 — Jarvis lit l'actualité pour le cerveau

## La demande

« Ok je voudrais que il nourri mon IA avec des infos qui pourrait aider »

Règle gardée : nourrir sans donner le droit d'ouvrir, aucune sécurité retirée.

## Ce qui manquait

- Le bot lit déjà cinq flux de presse crypto (`news_crypto.py`), mais il ne fait que compter des mots : « lawsuit » compte comme mauvais, « launch » comme bon. « La SEC abandonne son procès contre Ripple » est donc compté comme une mauvaise nouvelle.
- Ce comptage cherche les sigles n'importe où dans le texte : « near », « link », « uni » dans une phrase anglaise passent pour des cryptos.
- L'analyste du cerveau, lui, ne voyait aucune actualité.

## Ce qui est construit

Deux fichiers neufs et deux petits blocs dans `cerveau.py`.

### `jarvis_lecteur.py` — le lecteur

1. Il prend les titres déjà récupérés par le bot (pas de nouvelle source, pas de clé).
2. Il ne garde que ceux qui citent une crypto de l'univers du bot : nom écrit tel quel en mot entier, ou sigle en majuscules. Les sigles qui sont aussi des mots de la presse (AI, US, SEC...) ne comptent que précédés de « $ ».
3. Pour chaque couple titre / crypto, il pose à Jarvis une question fermée : CONCERNE oui ou non, VERDICT favorable, défavorable ou neutre, RAISON en une phrase.
4. Chaque titre est lu deux fois. Si les deux lectures ne disent pas la même chose, la note devient « neutre » et n'est jamais montrée.
5. Plafonds : 8 titres par passage, 3 par crypto, une pause entre deux, un passage toutes les 30 minutes. Ollama est partagé avec le dernier secours local du cerveau.
6. Tout ce qui vient de la presse ou du modèle local est nettoyé (une ligne, sans accolades ni guillemets, coupé) avant d'entrer dans le prompt de l'analyste.

### Ce que reçoit l'analyste

Un bloc placé juste après le texte des professeurs, par exemple :

```
ACTUALITE LUE PAR JARVIS (modele local, CONSULTATIF : une actualite ne justifie jamais un achat a elle seule ; ...) :
- SOL : DEFAVORABLE, il y a 3 h. Titre : ... — lecture : ...
- MARCHE (bitcoin) : FAVORABLE, il y a moins d'une heure. Titre : ...
```

- Seulement les notes favorables ou défavorables, de moins de 24 heures, 2 par crypto candidate, plus 2 sur le bitcoin (le marché), 6 lignes au plus.
- Quand il n'y a rien à dire, le prompt est celui d'avant, au caractère près (testé).
- Chaque bloc montré est écrit dans `jarvis_carnet.jsonl`, pour pouvoir mesurer plus tard si ces notes aident.

### L'essai qui arme ou non (réglage automatique)

- 14 titres d'essai écrits à la main, aux cas nets et avec des pièges (procès abandonné, avalanche en montagne, « near » en minuscules). Ce ne sont pas de vraies actualités.
- Le lecteur n'est armé que si Jarvis en lit juste au moins 75 %, sans une seule inversion bon / mauvais, et au moins aussi bien que le comptage de mots.
- Sinon tout reste posé, Jarvis continue de lire dans son carnet, et l'analyste ne reçoit rien.
- La boucle refait l'essai toute seule tous les 7 jours.

### `installer_jarvis_lecteur.py`

- Sauvegarde de `cerveau.py`, contrôle que le code se charge, retour arrière automatique sinon, relance du bot.
- Service `jarvis_lecteur.service` : priorité basse, 300 Mo au plus, ne lit pas le `.env` du bot (seulement ses lignes `JARVIS_*`).
- Commandes : pose, `etat`, `essai`, `annuler`.
- Coupure sans rien retirer : `JARVIS_LECTEUR=0` dans `.env`.

## Ce qui ne change pas

- Aucun droit d'ouvrir, aucune porte, aucun plafond, aucun score de signal.
- Le comptage de mots existant reste en place dans les signaux.
- Le chat Telegram, OpenJarvis et son réglage ne sont pas touchés.

## Ce qui a été testé, et où

Testé ici, dans le bac à sable :

- 51 tests hors ligne neufs (`tests/test_jarvis_lecteur.py`).
- Le trajet complet à travers le vrai serveur OpenJarvis, branché sur un faux modèle : la consigne du lecteur arrive bien au modèle, après celle de l'assistant.
- La lecture des vrais flux de presse : 25 couples titre / crypto repérés, 8 lus au premier passage, 17 en attente.
- L'installateur sur une copie du dossier du bot : pose, repose, état, retrait (fichier d'origine retrouvé à l'octet près), retour arrière sur code cassé, refus d'un `cerveau.py` inconnu, Jarvis absent.

Pas testé ici :

- La qualité de lecture du vrai modèle `qwen3.5:4b`. Le faux modèle répond toujours juste, son 14 sur 14 ne dit rien. C'est l'essai sur le VPS qui décide.
- La durée réelle de l'essai sur le VPS (28 questions).
- L'effet sur les résultats du bot : rien ne le mesure encore, le carnet servira à ça.

## Limites connues

- Sur le jeu d'essai, le comptage de mots fait 6 sur 14. Ce jeu contient des pièges choisis exprès : ce chiffre ne vaut pas mesure sur la vraie presse.
- Le serveur de Jarvis impose sa température (0,7) aux questions ; c'est la raison de la double lecture.
- Les candidates sont souvent de petites cryptos dont la presse parle peu : le bloc sera souvent réduit aux deux lignes sur le bitcoin, ou vide.
- Pendant l'essai (quelques minutes), Ollama est occupé : le dernier secours local du cerveau attend son tour.
