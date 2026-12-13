# Changements du 13 décembre 2026 — le carnet virtuel des « oui »

Demande : « Oui, construis le carnet virtuel des oui et teste-le ici avant de me donner la commande ».

## L'idée

Un « oui » d'agent est une preuve sur le passé. Le carnet répond à la question suivante : depuis que l'agent a dit « oui », est-ce que ça continue ?

- Dès qu'un agent dit « oui », un carnet est ouvert à cette date.
- Le carnet ne compte que les cas commencés après cette date. Les cas d'avant, qui ont servi à dire « oui », n'y entrent jamais.
- Le calcul est exactement celui de l'agent : achat à l'ouverture de la bougie Kraken qui suit le signal, revente à l'horizon de la règle, frais Kraken retirés, comparaison aux témoins.
- Aucun ordre n'est passé, ni réel ni dans le bot papier. Le capital papier (1000 €), les filtres et le mode réel ne sont pas touchés.

## Ce qui change

Un seul fichier du programme change : `agents_mille.py`.

- Nouveau fichier d'état `agents_mille_etat/carnets.json`, écrit à chaque tour.
- Au premier tour après la mise à jour, un carnet est ouvert pour chaque agent déjà vu « oui » dans l'historique des tours, daté de son premier « oui ». Ceux qui ne sont plus « oui » aujourd'hui ont aussi leur carnet : sinon seuls les survivants seraient suivis et le tableau serait flatteur.
- Les agents du bureau (secrétaires, contradicteurs, auditeurs) n'ont pas de carnet : ils ne mesurent rien eux-mêmes.
- Quatre états :
  - « trop jeune » : moins de 20 cas nouveaux, ou moins de 5 jours différents. Le carnet ne dit rien.
  - « en cours » : assez de cas pour être lu, pas assez pour trancher.
  - « confirmé » : au moins 60 cas sur 10 jours, et le résultat reste positif même en retirant la marge d'erreur.
  - « contredit » : le résultat est négatif marge d'erreur comprise, ou la moyenne est nulle ou négative après 60 cas.
- Ces seuils (60 cas, 10 jours) sont ceux qui servaient déjà au suivi des propositions transmises.
- Réunion générale : nouveau contrôle « teneur des carnets virtuels ». Un carnet « contredit » fait tomber la proposition. Un carnet « trop jeune » ne bloque rien. C'est une sécurité en plus, aucune n'est retirée.
- Rapport : nouvelle section « CARNETS VIRTUELS DES « OUI » » (8 carnets au plus, les plus parlants d'abord).
- Nouvelle commande : `python3 agents_mille.py carnets` (ajouter `tout` pour voir aussi les carnets sans cas nouveau).
- La fiche d'un agent (`python3 agents_mille.py agent 707`) montre son carnet et ses 5 derniers cas.
- Un carnet illisible n'empêche jamais un verdict : l'erreur est ignorée et le tour continue.

## Essai fait ici (pas sur le serveur)

Essai sur les vraies bougies Kraken déjà posées par l'historique long, en deux temps :

1. Les bougies sont coupées au 14/09/2026 et un tour est lancé à cette date. Résultat : 17 agents de mesure disent « oui ».
2. Les bougies complètes sont remises et un tour est lancé au 13/12/2026. Les carnets sont ouverts à partir du seul historique des tours, comme sur le serveur. Les 90 jours écoulés entre les deux sont donc des cas que les agents n'avaient pas vus au moment de dire « oui ».

Résultat sur ces 90 jours :

| État | Carnets |
|---|---:|
| confirmé | 11 |
| en cours | 1 |
| trop jeune | 7 |
| contredit | 0 |
| total | 19 (17 du 14/09, 2 ouverts le 13/12) |

- Les 17 « oui » du 14/09 sont tous encore « oui » le 13/12.
- Les 11 confirmés : l'horloger n° 406 (agitation pendant le chevauchement Europe–États-Unis : +0,32 % par cas dans l'historique, +0,71 % sur 8 460 cas nouveaux) et dix régleurs de la fréquence du stop (n° 558 à 563 et 566 à 569, 8 359 cas nouveaux chacun ; par exemple n° 566 : 86 % des cas dans l'historique, 90 % depuis).
- Le n° 707 (météo, dispersion forte) est « en cours » : +2,71 points dans l'historique, +1,61 point sur 31 cas nouveaux.
- Coût : le tour passe de 107 à environ 110 secondes de calcul (109 et 111 sur deux passages) et la mémoire reste autour de 700 Mo (697 et 701).

À lire avec prudence :

- Les 19 carnets sont tous des constats (agitation, fréquence à laquelle un stop est touché, météo du marché). Aucun n'est une règle d'achat. « Confirmé » veut dire « la mesure tient », pas « ça rapporte ».
- Un essai de 90 jours sur une seule période ne prouve rien pour la suite.
- Le premier essai a montré un défaut, corrigé avant livraison : les agents du bureau recevaient un carnet vide.

## Tests

- 5 tests nouveaux dans `tests/test_agents_mille.py` : seuls les cas d'après l'ouverture comptent ; les quatre états ; les frais et les témoins sont retirés comme dans le calcul de l'agent ; premiers carnets datés du premier « oui », y compris pour ceux qui sont retombés, sans le bureau ; un carnet par « oui » pendant le tour ; un carnet repris avance et donne le même résultat au tour suivant ; le contrôle en réunion générale (tombe, tient, sans objet) ; la commande `carnets`.
- Suite complète : voir le message de livraison.

## Limites

- Le prix d'achat est l'ouverture de la bougie Kraken qui suit le signal. Ce n'est pas un carnet d'ordres : pas d'écart achat-vente réel, pas de glissement.
- Un carnet reste muet tant qu'il n'a pas 20 cas sur 5 jours. Pour les agents qui ont un cas par jour, il faut donc attendre trois semaines ; pour ceux dont le régime est rare, bien plus.
- Les bougies d'une heure sont gardées un an : au-delà, les cas les plus anciens d'un carnet sortent du calcul.
- Les carnets des « oui » déjà dans l'historique du serveur démarrent à la date de leur premier « oui » connu (4 000 lignes d'historique gardées).
- Rien ici ne promet un gain.

## Pose

Seul `agents_mille.py` change : l'étape 1 de l'installateur du 13/12 suffit (sauvegarde, pose, vérification, redémarrage du service des agents, retour arrière en cas d'échec).
