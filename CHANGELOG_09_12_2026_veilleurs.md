# Changements du 9 décembre 2026 — les 70 veilleurs

## En une phrase

70 nouveaux agents, numérotés de 1001 à 1070, s'ajoutent aux 1000 agents d'observation : chacun a un métier différent, lit les fichiers du bot sans rien y changer, et dit « rien à signaler », « à regarder » ou « donnée introuvable ».

## Ce que ça change pour le bot

Rien. Les veilleurs ne peuvent ni ouvrir une position, ni en fermer une, ni bloquer un trade, ni modifier un réglage. Ils tournent dans le service qui existe déjà (`agents_mille.service`, priorité basse), juste après le passage horaire des 1000 agents. Si les veilleurs tombent en panne, les 1000 agents continuent.

## Les règles que chaque veilleur respecte

- Lecture seule : aucun fichier du bot n'est modifié. La base SQLite est ouverte en mode « lecture seule, immuable ».
- Aucun module du bot n'est importé, aucun appel réseau n'est fait, aucun modèle d'IA n'est appelé.
- Aucun secret n'est lu ni écrit : du fichier `.env`, seuls les noms des réglages sont regardés, jamais leurs valeurs. Tout texte recopié d'un journal passe par un nettoyage qui masque ce qui ressemble à une clé.
- Les gros fichiers ne sont lus que par la fin.
- Tout ce que les veilleurs écrivent va dans `agents_mille_etat/veilleurs/`.
- Un veilleur qui plante est noté « donnée introuvable », et les 69 autres continuent.

## Les 70 métiers

### Santé technique (17)

| N° | Métier | Question posée |
|---|---|---|
| 1001 | Contrôleur de devise | Le prix noté par le bot et les bougies du juge parlent-ils de la même chose ? |
| 1002 | Veilleur des services | Les programmes en marche tournent-ils avec le code qui est sur le disque ? |
| 1003 | Gardien des bougies | Les bougies gardées par les agents sont-elles à jour ? |
| 1004 | Lecteur du journal d'erreurs | Quelle erreur de trade coûte le plus, et le journal suit-il les trades ? |
| 1005 | Vérificateur des fichiers d'état | Les fichiers où le bot garde sa mémoire sont-ils tous lisibles ? |
| 1006 | Surveillant du disque et de la mémoire | Reste-t-il de la place, et un fichier grossit-il sans fin ? |
| 1007 | Inspecteur du chien de garde | Le chien de garde tourne-t-il, et que répare-t-il ? |
| 1008 | Contrôleur des sources de prix | Le bot reçoit-il bien le prix de toutes ses cryptos ? |
| 1009 | Gardien du flux Kraken | Le fil de prix en direct de Kraken est-il vivant ? |
| 1010 | Gardien des sauvegardes | Existe-t-il une copie récente du portefeuille ? |
| 1011 | Vérificateur du fichier de réglages | Le fichier .env est-il propre (sans doublon, sans ligne vide, bien fermé) ? |
| 1012 | Registre des installations | Les correctifs posés depuis le 6/12 sont-ils toujours en place ? |
| 1013 | Horloger | L'heure du serveur est-elle la bonne, et le bot bat-il encore ? |
| 1014 | Veilleur des alertes Telegram | Les messages Telegram peuvent-ils partir et arriver ? |
| 1057 | Contrôleur des tâches planifiées | Les tâches lancées à heure fixe se terminent-elles bien ? |
| 1058 | Vérificateur de la base de données | La base agent_ia.sqlite suit-elle le portefeuille ? |
| 1066 | Recenseur des modules éteints | Quels modules du bot n'écrivent plus rien depuis longtemps ? |

### Entrées (16)

| N° | Métier | Question posée |
|---|---|---|
| 1015 | Arbitre des filtres | Parmi les filtres de la porte, lesquels protègent et lesquels coûtent ? |
| 1016 | Chasseur de refus en double | Le même refus est-il compté plusieurs fois ? |
| 1017 | Examinateur du filtre support et résistance | Le filtre « trop près d'une résistance » refuse-t-il à raison ? |
| 1018 | Examinateur du filtre « attendre un repli » | Le filtre de repli a-t-il les données pour travailler ? |
| 1019 | Compteur des jours sans trade | Depuis quand le bot n'a-t-il rien ouvert, et qui le retient ? |
| 1020 | Compteur de l'argent dormant | Quelle part du capital ne travaille pas ? |
| 1021 | Gardien du plancher de 200 € | Les liquidités restent-elles au-dessus des 200 € demandés ? |
| 1022 | Mesureur de la taille des positions | Les mises sont-elles à la mesure du capital disponible ? |
| 1023 | Gardien de la règle « pas de Binance » | Le bot parle-t-il encore à Binance ? |
| 1024 | Guetteur des étoiles filantes | Le scanner trouve-t-il des étoiles filantes, et fonctionne-t-il ? |
| 1025 | Lecteur du régime de marché | Quel régime le bot voit-il, et change-t-il souvent ? |
| 1026 | Juge du score | Un score élevé annonce-t-il un meilleur résultat ? |
| 1027 | Greffier du consensus des IA | Les modèles d'IA consultés répondent-ils ? |
| 1028 | Lecteur du calendrier économique | Le filtre des annonces économiques fonctionne-t-il ? |
| 1029 | Mesureur de corrélation | Les cryptos du bot bougent-elles toutes ensemble ? |
| 1065 | Greffier de l'entonnoir | Quels filtres sont débranchés en ce moment, et cela change-t-il ? |

### Sorties (5)

| N° | Métier | Question posée |
|---|---|---|
| 1030 | Compteur des sorties | Par où sortent les trades, et qu'est-ce que chaque sortie rapporte ? |
| 1031 | Mesureur du glissement | Quel écart entre le prix du bot et le prix auquel Kraken aurait vendu ou acheté ? |
| 1032 | Sentinelle des chutes brutales | Le marché a-t-il chuté d'un coup, et le coupe-circuit a-t-il réagi ? |
| 1033 | Inspecteur de la protection du capital | Le bot est-il en pause forcée, ou près de l'être ? |
| 1034 | Chercheur de positions oubliées | Une position traîne-t-elle quelque part sans que personne ne la suive ? |

### IA et apprentissage (16)

| N° | Métier | Question posée |
|---|---|---|
| 1035 | Suiveur des professeurs externes | Les professeurs externes votent-ils encore, et avec quel résultat ? |
| 1036 | Suiveur du professeur Hyperliquid | Le professeur Hyperliquid est-il à jour, et ses avis se vérifient-ils ? |
| 1037 | Suiveur du professeur TabPFN | Le professeur TabPFN tourne-t-il chaque jour sans erreur ? |
| 1038 | Suiveur du professeur virtuel | Le professeur virtuel apprend-il encore de chaque trade ? |
| 1039 | Compteur des quotas d'IA | Les fournisseurs d'IA répondent-ils, et les quotas tiennent-ils ? |
| 1040 | Greffier du cerveau | Le cerveau décide-t-il, et sa confiance veut-elle dire quelque chose ? |
| 1041 | Lecteur des leçons | Le bot écrit-il encore des leçons ? |
| 1042 | Contrôleur du filtre appris | Les modèles appris sont-ils récents, et font-ils mieux que pile ou face ? |
| 1043 | Inspecteur des modules ajoutés | Les filtres ajoutés (plugins) travaillent-ils sans erreur ni excès ? |
| 1044 | Suiveur de l'auto-évolution | Les stratégies inventées par le bot sont-elles un jour essayées ? |
| 1045 | Greffier de l'élagage et du registre | Quelles stratégies ont encore le droit d'ouvrir ? |
| 1046 | Contrôleur des poids | Les poids des stratégies suivent-ils le registre ? |
| 1047 | Contrôleur des réglages automatiques | Les objectifs et stops réglés tout seuls restent-ils raisonnables ? |
| 1048 | Suiveur du laboratoire | Le laboratoire juge-t-il encore ses trades virtuels ? |
| 1049 | Archiviste des mémoires | Les mémoires du bot sont-elles tenues à jour et de taille raisonnable ? |
| 1050 | Veilleur du chat | Le chat est-il en marche et lui parle-t-on ? |

### Passage au réel (6)

| N° | Métier | Question posée |
|---|---|---|
| 1051 | Comparateur papier et Kraken virtuel | Les mêmes trades rapportent-ils autant aux prix et frais de Kraken ? |
| 1052 | Compteur des frais | Combien les frais mangent-ils du résultat ? |
| 1053 | Examinateur « prêt pour le réel » | Les résultats virtuels justifient-ils de l'argent réel ? |
| 1054 | Gardien du mode réel | Le module réel de Kraken passe-t-il à l'heure, sans échec ni arrêt ? |
| 1055 | Comptable de la tirelire | Où en est la tirelire bitcoin ? |
| 1056 | Suiveur du mode journée | Le mode journée virtuel gagne-t-il ses 4 % par jour ? |

### Signaux extérieurs (6)

| N° | Métier | Question posée |
|---|---|---|
| 1059 | Lecteur du flux d'ordres | Le filtre du flux d'ordres refuse-t-il à raison ? |
| 1060 | Lecteur de TradingView | Les avis de TradingView arrivent-ils ? |
| 1061 | Lecteur du consensus social | Le filtre des réseaux sociaux fonctionne-t-il ? |
| 1062 | Lecteur des maîtres traders | Les maîtres traders ont-ils les données pour donner un avis ? |
| 1063 | Lecteur des actualités | Les actualités arrivent-elles, et se renouvellent-elles ? |
| 1064 | Lecteur du sentiment de marché | Que dit l'indice de peur et d'avidité, et son filtre marche-t-il ? |

### Agents sur les agents (4)

| N° | Métier | Question posée |
|---|---|---|
| 1067 | Compteur de hasard | Parmi les « oui » des 1000 agents, combien peuvent être dus à la chance ? |
| 1068 | Vérificateur des découvertes | Les « oui » des 1000 agents tiennent-ils d'un jour à l'autre ? |
| 1069 | Chronométreur | Les agents passent-ils à l'heure, sans peser sur le serveur ? |
| 1070 | Rédacteur des décisions | Quels points attendent une décision depuis plusieurs jours ? |

## Quatre métiers remplacés

Par rapport à la liste proposée le 6/12, quatre métiers n'avaient aucune donnée à lire sur le VPS, ou auraient demandé une nouvelle source sur Internet (ce que les veilleurs s'interdisent). Ils sont remplacés par des métiers que l'inventaire du 9/12 a montrés utiles :

| N° | Métier prévu le 6/12 | Métier installé |
|---|---|---|
| 1057 | Pont Revolut | Contrôleur des tâches planifiées |
| 1058 | Staking | Vérificateur de la base de données |
| 1065 | Taux de financement | Greffier de l'entonnoir |
| 1066 | Données on-chain | Recenseur des modules éteints |

## Les réunions

- Réunion de groupe : dans chacun des 7 groupes, les veilleurs comptent leurs verdicts et gardent les points à regarder.
- Réunion générale : quand au moins deux veilleurs signalent le même sujet chacun de leur côté (le bot n'ouvre plus, des filtres à revoir, des modules éteints, les stops, l'argent, le réel, un code ancien), le sujet remonte en tête du compte rendu.
- Le veilleur n° 1070 tient la liste des points qui attendent une décision depuis plusieurs jours.

## Les commandes

| Commande (depuis `~/agent-ia`) | Ce qu'elle fait |
|---|---|
| `python3 agents_mille.py veille` | Fait un relevé tout de suite et affiche le compte rendu des veilleurs |
| `python3 agents_mille.py liste veilleurs` | Les 70 métiers, avec le dernier verdict |
| `python3 agents_mille.py agent 1019` | La fiche d'un veilleur : question, verdict, depuis quand |
| `python3 agents_mille.py vu 1010` | Met un point de côté (« j'ai vu ») ; il revient s'il change |
| `python3 agents_mille.py rapport` | Le compte rendu des 1000 agents, avec une section sur les veilleurs |

## Fichiers

| Fichier | Rôle |
|---|---|
| `agents_veille_metiers.py` (nouveau) | Les 70 veilleurs et leurs outils de lecture |
| `agents_veille.py` (nouveau) | Relevé, mémoire, réunions, compte rendu, commandes |
| `agents_mille.py` (modifié) | Lance le relevé après chaque tour ; nouvelles commandes ; section dans le compte rendu ; `agent 0` est maintenant refusé |
| `installer_agents_mille.py` (modifié) | Pose 5 fichiers, contrôle « 70 veilleurs différents », nouvelle commande `precedent` |
| `tests/test_agents_veille.py` (nouveau) | 26 tests |
| `tests/test_agents_mille.py` (modifié) | `agents_veille` ajouté aux imports permis ; 2 tests ajoutés ; tests d'installateur passés à 5 fichiers |
| `tests/test_kraken_reel.py` (modifié) | Voir « Un test corrigé » |

## Un test corrigé

Le test qui vérifie que personne n'importe le module du mode réel interdisait à tout autre fichier de contenir le mot « kraken_reel ». Or l'inventaire déposé le matin du 9/12 (commit `ed1b5a5`) cite les fichiers d'état de ce mode pour les lire : ce test était donc rouge sur `main` depuis ce dépôt, et je ne l'avais pas vu. Il est corrigé : pour les deux fichiers de lecture seule (`inventaire_veilleurs.py`, `agents_veille_metiers.py`), le contrôle porte maintenant sur les imports ; pour tous les autres fichiers, il est inchangé.

## Ce qui est vérifié, et où

Vérifié dans le bac à sable (Python 3.10, pas sur le VPS) :

- 420 tests verts sur toute la suite du dépôt, dont 26 pour les veilleurs.
- Relevé complet sur un dossier d'essai construit d'après l'inventaire du VPS : 70 verdicts, aucune erreur, environ 0,1 seconde.
- Aucun fichier écrit hors de `agents_mille_etat/veilleurs/` ; aucun fichier créé à côté de la base SQLite ; aucune connexion réseau ouverte.
- Installation par-dessus les vrais fichiers de la version du 6/12, puis `precedent` : les trois fichiers remis sont identiques octet pour octet, avec un faux `systemctl`.

Non vérifié :

- Le comportement sur le VPS lui-même. Le dossier d'essai imite l'inventaire, mais les vrais fichiers peuvent avoir des formes que je n'ai pas vues ; un veilleur concerné répondrait « donnée introuvable » au lieu de planter.
- La durée d'un relevé sur le VPS (les fichiers y sont bien plus gros que dans l'essai).

## À quoi s'attendre au premier relevé

Dans l'essai, 25 veilleurs sur 70 disaient « à regarder ». C'est normal pour un premier relevé : tout ce qui traîne depuis des semaines apparaît d'un coup. Ce n'est pas une alarme. Les relevés suivants ne mettent en avant que ce qui change.

## Installer

```
cd ~/agent-ia && curl -fsSL -o installer_agents_mille.py https://raw.githubusercontent.com/2v5smkg85n-debug/agent-ia/1602c6274716b4d69c0398f299c3cf4f6c6d111f/installer_agents_mille.py && python3 installer_agents_mille.py 1602c6274716b4d69c0398f299c3cf4f6c6d111f && python3 agents_mille.py veille ; echo fin
```

## Revenir en arrière

Remettre la version du 6/12 (les 1000 agents sans les veilleurs), en gardant les comptes rendus :

```
cd ~/agent-ia && python3 installer_agents_mille.py precedent ; echo fin
```

Tout enlever (les 1000 agents et les veilleurs) :

```
cd ~/agent-ia && python3 installer_agents_mille.py annuler ; echo fin
```
