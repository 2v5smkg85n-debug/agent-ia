# 6 décembre 2026 — Le jugement des professeurs externes comparait des euros à des dollars

## En deux phrases

Les trois professeurs externes (NASOS, E0V1E, NFI) votent, le bot juge ensuite si chaque vote aurait touché
l'objectif ou le stop. Ce jugement partait du prix noté par le bot (en euros) et le comparait à des bougies le plus
souvent en dollars : même défaut que le juge des refus (voir `CHANGELOG_06_12_2026_juge.md`, point 5 de la liste),
corrigé de la même façon.

## Le défaut

`professeurs_externes.py`, fonction `evaluer_votes` : le prix de départ était celui du vote (euros, lu par le chat sur
KuCoin converti), les bougies du jugement venaient de `indicateurs.historique_ohlcv` (dollars le plus souvent). Avec
environ 8 % d'écart de change et un objectif de 1,6 à 6 %, presque tous les votes sortaient « objectif ». Un
professeur pouvait donc être déclaré FIABLE à tort et donner un bonus de présélection (+0,5 par professeur, +1 au
plus). Deux autres défauts du même bloc : le temps des bougies n'était pas remis en secondes (source de repli en
millièmes de seconde), et un vote était classé « neutre » après 24 h d'horloge même si les bougies n'allaient pas
jusque-là.

## Le correctif (code à la version 051dc63031f17409592e4ac42f0e1174478be343)

Un seul fichier du bot est modifié : `professeurs_externes.py`, trois blocs (jugement et fiabilité, dossier de
l'analyste, rapport).

- Départ = clôture de la bougie d'une heure qui contient l'instant du vote. Stop et objectif sont calculés sur ce
  départ. Le jugement porte sur les bougies strictement suivantes, jusqu'à 24 h après cette bougie.
- Temps des bougies remis en secondes (au-dessus de 1e11, ce sont des millièmes de seconde).
- Stop et objectif dans la même bougie : stop (comme avant).
- « Neutre » seulement quand les bougies vont jusqu'au bout des 24 h ; rendement calculé sur le même départ.
- Bougie du vote introuvable : rien n'est écrit, nouvel essai au passage suivant. Si le vote est plus vieux que la
  série de bougies (60 heures), ou a plus de 72 h sans bougie : classé « expire », jamais compté.
- Chaque vote jugé porte `"juge": 2` et `"ref"` (le départ utilisé).

Inchangés : les seuils (20 votes tranchés, 45 % d'objectifs, barrière 24 h, attente de 2 h entre deux votes), le
calcul des votes, la barrière, le bonus. Les professeurs votent toujours sans rien ouvrir.

## La fiabilité ne repose plus que sur le jugement corrigé

- Les compteurs justes sont tenus sous une clé à part du fichier `professeurs_externes.json` : `stats_juge2`.
  La fiabilité, le bonus de présélection, le dossier de l'analyste et le rapport ne lisent que ceux-là.
- Les anciens compteurs (`stats`) ne sont pas effacés. Le rapport les affiche à part : « ancien jugement, fausse par
  la devise, ignore ».
- Au premier passage du code corrigé, les votes déjà jugés par l'ancien juge sont repris : ceux dont la bougie est
  encore dans la série (à peu près les 59 dernières heures) sont remis en attente et rejugés ; les plus vieux gardent
  leur ancien résultat, marqué « ancien », sans compter.
- Conséquence : un professeur déclaré « fiable » sur l'ancien jugement repasse « en observation » et perd son bonus
  de présélection, jusqu'à 20 votes jugés justes (objectif ou stop) avec au moins 45 % d'objectifs.

## Pourquoi une clé à part (choix de conception)

Le fichier `professeurs_externes.json` est réécrit en entier par tout programme qui a le module en mémoire. Lu dans
le dépôt : le chat (`chat_naturel.py`) note et juge les votes, toutes les 30 minutes quand le portefeuille a moins de
3 positions et assez de liquidités ; le bot (`paper_trading.py`, par `cerveau.py`) ne fait que lire la fiabilité pour
le bonus ; le tableau de bord lit le rapport. Un programme non redémarré garde l'ancien code.

Plutôt que de dépendre du redémarrage de tous les services, la mesure est faite pour qu'un ancien programme ne puisse
pas la fausser :

- il n'écrit que dans `stats` (anciens compteurs), que plus personne ne lit ;
- il recopie `stats_juge2` tel quel (il relit et réécrit le fichier entier, clés inconnues comprises) ;
- les votes qu'il juge n'ont pas `"juge": 2` : ils ne comptent pas, et le code corrigé les rouvre et les rejuge ;
- s'il réécrit une copie périmée du fichier, compteurs et votes reviennent ensemble au même état : rien n'est compté
  deux fois (testé).

Ce que cette conception ne fait pas : tant que le chat n'est pas redémarré, c'est lui qui juge, à l'ancienne. Rien
n'est faussé, mais la nouvelle mesure n'avance pas, et les anciens compteurs continuent de gonfler pour rien. Il
faut donc redémarrer le chat une fois ; l'installateur dit comment.

## L'installateur : `installer_professeurs_devise.py`

Même modèle que `installer_juge_devise.py`.

1. Contrôle que `professeurs_externes.py` contient une fois chacun des trois anciens blocs ; sinon arrêt, empreinte
   du fichier affichée, rien n'est changé. Le dépôt n'a connu qu'une version de ce fichier avant la correction
   (23/10/2026, empreinte `6165f4539fc1…`).
2. Vérifie que la version corrigée se compile et juge juste un cas d'essai dans un dossier à part (vote noté en
   euros, bougies en dollars et en millièmes de seconde, un vote déjà jugé « objectif » à tort, faux compteurs
   « fiable »).
3. Arrête `paper_trading.service` (`sudo -n`), garde l'ancien code et `professeurs_externes.json` dans
   `sauvegardes/professeurs_devise/`, pose le code corrigé, redémarre, vérifie que le service tourne.
4. Si le service ne repart pas : remet l'ancien code et l'ancien fichier, redémarre, le dit.
5. Cherche les autres programmes Python en marche lancés depuis le dossier, qui chargent `professeurs_externes`
   (directement ou par un autre fichier) et qui ont démarré avant la pose. Pour chacun, il affiche le nom du service
   tel que le système le donne (lu dans `/proc`, pas deviné) et la commande d'une ligne pour les redémarrer. Il ne
   les redémarre pas lui-même.
6. `annuler` remet le code et le fichier ; ce qui a été écrit depuis est rangé dans le dossier de sauvegarde, pas
   effacé. `SANS_REDEMARRAGE=1` pose le code sans toucher au service.

L'installateur ne réécrit pas `professeurs_externes.json` : c'est le code corrigé qui s'en charge à son premier
passage.

## Les commandes (une ligne chacune, depuis le serveur)

Installer :

    cd ~/agent-ia && curl -fsSL -o installer_professeurs_devise.py https://raw.githubusercontent.com/2v5smkg85n-debug/agent-ia/051dc63031f17409592e4ac42f0e1174478be343/installer_professeurs_devise.py && python3 installer_professeurs_devise.py ; echo fin

Annuler :

    cd ~/agent-ia && python3 installer_professeurs_devise.py annuler ; echo fin

Regarder sans rien écrire (ne pas ajouter `evaluer`, qui écrit) :

    cd ~/agent-ia && python3 -B professeurs_externes.py ; echo fin

Mesurer le rythme réel des votes (lecture seule) :

    cd ~/agent-ia && python3 -B -c "import json, time, collections; d=json.load(open('professeurs_externes.json')); t=time.time(); print('votes des 7 derniers jours :', dict(collections.Counter(v['prof'] for v in d['votes'] if t-v['ts']<7*86400))); print('juges par le juge 2 :', dict(collections.Counter(v['prof']+' '+str(v['resultat']) for v in d['votes'] if v.get('juge')==2)))" ; echo fin

## Lignes à guetter

À l'installation :

- `PROFESSEURS_DEVISE_POSE` : c'est posé. `ARRET` : rien n'a été changé (lire la ligne, et l'empreinte s'il y en a
  une). `RETOUR ARRIERE` : le bot ne repartait pas, tout a été remis.
- `Programmes de ce dossier en marche qui … ont encore l'ancien code en memoire`, suivi de
  `Pour les redemarrer : sudo -n systemctl restart … ; echo fin` : copier cette ligne et la lancer.
- `Declares fiables par l'ancien jugement` : les professeurs qui perdent leur bonus.

Dans le rapport :

- `Jugement corrige le 6/12/2026` : le code corrigé est en place.
- `ancien jugement, fausse par la devise, ignore` : les anciens compteurs, pour mémoire.
- `en observation` / `FIABLE` : l'état de chaque professeur sur le jugement corrigé.
- Dans « Derniers votes » : `(ancien jugement, ignore)` et `expire` ne comptent pas.

## Délai avant qu'un professeur ait 20 votes justes (estimation)

Non mesuré : le rythme des votes sur le serveur n'a pas été lu. Ce que dit le code : au plus un vote par professeur
et par crypto toutes les 2 h, sur les cryptos que le chat analyse ; un vote n'existe que si les conditions du
professeur sont réunies (achat dans un creux) et si le chat fait son analyse (moins de 3 positions ouvertes, assez
de liquidités) ; il est jugé au plus tôt 1 h après, au plus tard environ 25 h après ; les « neutres » ne comptent pas
dans les 20. Ordre de grandeur estimé : quelques jours pour un professeur qui vote souvent, plusieurs semaines pour
un professeur qui vote peu. La commande « rythme réel » ci-dessus donne le nombre de votes par professeur sur 7
jours : c'est elle qui permettra de dire mieux.

## Les 1000 agents

Aucun des 1000 agents ne lit `professeurs_externes.json` ni la fiabilité des professeurs externes (recherche dans
`agents_mille.py`, `agents_mille_calculs.py`, `agents_mille_metiers.py` : aucune occurrence). La couche
« professeurs » que surveillent les contrôleurs de filtres est le veto de `professeurs_veto.py`, un autre fichier.
Rien n'a donc été changé aux agents. Possible plus tard, non fait : un contrôleur qui lirait `stats_juge2` et
signalerait un professeur devenu fiable ou resté sans vote jugé.

## Vérifié, et où

- Tests hors ligne, Python 3.10 : 24 tests dans `tests/test_professeurs_devise.py` (vote en euros contre bougies en
  dollars : stop, objectif, neutre ; millièmes de seconde ; bougie introuvable ; vote expiré ; anciens compteurs
  ignorés ; professeur « fiable » à tort qui repasse en observation, bonus à 0 ; programme resté sur l'ancien code
  qui réécrit le fichier ; lecture sans écriture ; installateur : normal, relance, annuler, code non reconnu,
  redémarrage raté, sudo refusé, sans redémarrage, bot arrêté). Suite complète : 392 tests verts.
- Sur une copie du dépôt (bac à sable, Python 3.10, faux `sudo` et faux `systemctl`) : la commande d'installation
  exacte avec téléchargement réel à la version 051dc63, puis l'annulation, puis une nouvelle installation. Le
  fichier posé est identique à celui du dépôt ; l'annulation rend le code et le fichier des votes à l'octet près.
  Même essai sur une copie du dépôt à sa version du 23/10/2026 (a9f1805).
- `python3 -B professeurs_externes.py` : le fichier des votes n'est pas modifié et aucun fichier n'est créé.
- Avec de vraies bougies (depuis le bac à sable) : votes récents rejugés avec leur départ pris dans les bougies,
  vieux votes marqués « ancien », compteurs `stats_juge2` remplis, anciens compteurs intacts.
- Détection des programmes restés sur l'ancien code : faite sur le vrai `/proc` du bac à sable avec un programme
  d'essai (trouvé avant son redémarrage, plus trouvé après).

## Non vérifié

- Rien n'a tourné sur le serveur. Le `professeurs_externes.py` du serveur n'a pas été lu : s'il diffère de la
  version du dépôt, l'installateur s'arrête sans rien changer et affiche son empreinte.
- Le vrai `sudo` et le vrai `systemd` n'ont pas été exercés. La lecture du nom de service dans `/proc/…/cgroup` a
  été testée sur un faux `/proc` au format habituel d'Ubuntu, pas sur un vrai service.
- Les noms réels des services du chat et du tableau de bord sur le serveur ne sont pas connus ; c'est pourquoi
  l'installateur les lit sur place au lieu de les supposer.
- Le rythme réel des votes, donc le délai avant 20 votes justes.

## Limites

- Tant que le chat n'est pas redémarré, la nouvelle mesure n'avance pas (voir plus haut).
- Un programme lancé par un autre utilisateur avec un chemin relatif peut échapper à la détection (son dossier de
  travail n'est pas lisible) ; un programme qui a démarré avant la pose est listé même s'il n'a pas encore chargé le
  module.
- Si le chat ne fait aucune analyse pendant plus de 35 h environ après un vote (arrêt, 3 positions ouvertes en
  continu), ce vote peut sortir de la série de 60 bougies avant d'être jugé : il est alors classé « expire ».
- `annuler` remet le fichier des votes tel qu'il était à l'installation : les votes notés depuis sont rangés dans
  `sauvegardes/professeurs_devise/`, pas fusionnés.
- Les autres points de la liste du 6/12 (1, 2, 3, 4, 6, 7, 8, 9) ne sont pas corrigés.
