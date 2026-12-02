# Objectif « 4 % par jour » — ce que dit la mesure, et ce qui a été construit — 2 décembre 2026

## La demande

Gagner 4 % par jour sur le capital, arrêter les trades de la journée une fois l'objectif atteint, limiter la perte d'un
trade à 2 %, ne plus déclencher sur le bitcoin mais sur un scan libre des cryptos capables de faire 4 % dans la journée.

## Réponse courte

- La règle a été rejouée sur 8 ans de bougies horaires de Kraken avant d'être construite. Elle perd, quelle que soit la
  façon de choisir les cryptos, et le filtre bitcoin n'y change rien.
- Elle est quand même construite, exactement comme demandée, mais en virtuel et à part : `journee.py`. Capital fictif
  de 1000 €, vrais prix Kraken, aucune clé, aucun ordre. Le module réel et le bot papier ne sont pas modifiés.
- Il n'existe pas de commande pour passer ce mode en réel. Au vu des chiffres ci-dessous, ce n'est pas recommandé.

## Pourquoi 4 % par jour ne tient pas

Arithmétique seule : 4 % par jour réinvesti, c'est ×3,2 en un mois et ×1,65 million en un an. Aucun fonds au monde ne
fait cela ; une règle simple sur un petit compte non plus.

Le point d'équilibre : avec un objectif à +4 % et un stop à −2 %, il faut qu'un trade sur trois gagne pour être à zéro
avant frais. Aux frais de Kraken Pro au premier palier (0,40 % pour un ordre en attente, 0,80 % pour un ordre au marché,
voir la [grille Kraken Pro](https://www.kraken.com/fr/pro/fees)), un aller-retour coûte 1,2 % si l'objectif est touché
et 1,6 % sinon : il faut alors plus de 60 % de trades gagnants. Le rejeu en donne 30 %.

## Les mesures (rejeu maison, à lire comme tel)

Données : bougies d'une heure de 38 cryptos en euros sur Kraken, 2018 à septembre 2026. Règle : objectif +4 %,
stop −2 %, 24 heures au plus. Scan : cryptos dont l'amplitude journalière moyenne atteint 6 %, volume suffisant.

| Façon de choisir la crypto | Trades | Objectif touché | Stop touché | Résultat moyen avant frais |
|---|---|---|---|---|
| Élan (cassure du plus haut de 24 h avec volume) | 10 500 | 29,8 % | 62,6 % | −0,016 % |
| Meneuse (+3 % en 6 h) | 29 889 | 30,1 % | 65,6 % | −0,083 % |
| Rebond (RSI sous 25) | 1 738 | 29,2 % | 62,5 % | −0,005 % |
| Repli dans une tendance | 2 488 | 28,3 % | 63,3 % | −0,055 % |
| Au hasard (témoin) | 30 099 | 27,8 % | 61,8 % | −0,048 % |

Aucune façon de choisir ne fait nettement mieux que le hasard. Après frais : environ −0,2 à −0,3 % par trade avec les
frais du bot papier (0,2 % l'aller-retour), environ −1,5 % par trade aux frais de Kraken.

Portefeuille de 1000 €, 4 positions de 200 €, 200 € de réserve, arrêt du jour à +4 % ou −3 %, sur 3 162 jours
(règle « élan », frais de Kraken) :

- objectif du jour atteint 6 fois, soit 0,2 % des jours ;
- 56 % des jours en perte ;
- −7,4 € par jour en moyenne : les 1000 € sont perdus en 4 à 5 mois.

(Premier calcul, sur trades fermés seulement. La simulation heure par heure ajoutée le soir donne 7 jours à +4 %,
59 % de jours en perte et −8,84 € par jour : même conclusion.)

Avec une seule grosse position de 800 €, l'objectif du jour est atteint plus souvent (4 à 11 % des jours selon la
variante), mais les pertes sont plus fortes encore.

Filtre bitcoin : que le bitcoin soit au-dessus ou au-dessous de sa moyenne de 100 jours, la part de trades qui touchent
l'objectif reste entre 28 et 30 %. L'enlever ne coûte donc rien pour ce type de trade, mais ne rapporte rien non plus.

Limites du rejeu : bougies d'une heure sans carnet d'ordres ; quand l'objectif et le stop sont dans la même bougie,
c'est le stop qui est compté ; gains non réinvestis ; cryptos encore cotées aujourd'hui seulement.

## Quatrième ajout du soir : suivre hors du VPS

Demande : « je veux suivre en dehors du VPS ». Deux moyens, sans ouvrir Termius :

- une page « Journée » dans le tableau de bord du bot, à ouvrir dans Safari. Elle montre le gain du jour face à
  l'objectif, chaque position aux prix du moment (variation, gain, distance au stop et à l'objectif), les derniers
  achats et ventes et les jours précédents, à l'heure de Paris. Elle se recharge seule toutes les 10 secondes et ne
  fait que lire. Elle est protégée par le jeton du tableau de bord, comme les autres pages. Dans Safari : bouton de
  partage, puis « Sur l'écran d'accueil » pour l'avoir comme une application ;
- un point sur Telegram toutes les 60 minutes (les positions aux prix du passage), en plus du message déjà envoyé à
  chaque achat et vente. Le rapprocher : `cd ~/agent-ia && python3 journee.py regler point 30; echo fin` ; le couper :
  `cd ~/agent-ia && python3 journee.py regler point 0; echo fin`.

Mise en place en une ligne (met à jour, relance le tableau de bord, puis envoie l'adresse de la page sur Telegram) :

```
cd ~/agent-ia && curl -sL https://github.com/2v5smkg85n-debug/agent-ia/archive/refs/heads/main.tar.gz | tar xz --strip-components=1 agent-ia-main/journee.py agent-ia-main/page_journee.py agent-ia-main/dashboard_premium.py agent-ia-main/tests/test_journee.py && sudo systemctl restart dashboard.service && python3 journee.py lien; echo fin
```

L'adresse contient le jeton du tableau de bord : elle est envoyée sur Telegram et n'est jamais affichée dans le
terminal. Pour la recevoir à nouveau : `cd ~/agent-ia && python3 journee.py lien; echo fin`.

Limites : la page passe en http simple (non chiffré), comme le reste du tableau de bord ; elle n'affiche que du
virtuel et ne permet aucune action. Si le tableau de bord est arrêté, la page ne répond plus, mais le bot continue et
les messages Telegram aussi. Vérifié d'ici : le tableau de bord du VPS répond bien depuis l'extérieur sur le port 8765
(il refuse l'accès sans jeton). Non vérifiable d'ici : la bonne réception des messages Telegram.

## Troisième ajout du soir : voir en direct

Demande : « pourquoi je ne peux pas voir en direct ? ». Le mode journée n'avait pas d'écran : il écrivait dans un
fichier toutes les 5 minutes. Deux ajouts :

- un écran en direct dans Termius : `cd ~/agent-ia && python3 journee.py direct; echo fin`. Il affiche, toutes les
  10 secondes et aux prix du moment, le gain du jour face à l'objectif, chaque position (variation, gain, distance au
  stop et à l'objectif) et les derniers achats et ventes, à l'heure de Paris. Quitter : touche ctrl puis C. Il
  s'arrête seul au bout d'une heure. Il ne fait que lire : les achats et ventes restent faits par le passage du bot,
  toutes les 5 minutes, que l'écran soit ouvert ou non ;
- un message Telegram à chaque passage où il y a eu un achat ou une vente, avec le compteur du jour. Le couper :
  `cd ~/agent-ia && python3 journee.py regler messages 0; echo fin`.

Mise à jour puis ouverture de l'écran, en une ligne :

```
cd ~/agent-ia && curl -sL https://github.com/2v5smkg85n-debug/agent-ia/archive/refs/heads/main.tar.gz | tar xz --strip-components=1 agent-ia-main/journee.py agent-ia-main/tests/test_journee.py && python3 journee.py direct; echo fin
```

## Second ajout du soir : tout de suite, sur toutes les cryptos capables de faire 4 %

Demande : « qu'il commence directement à trader sans perdre de temps, qu'il cherche toutes les cryptos qui pourraient
faire 4 % et trade ». C'est fait, c'est le nouveau réglage par défaut (rythme 2).

- Plus d'attente : il scanne et achète dès le premier passage, à n'importe quelle minute. Il n'attend plus ni un
  départ, ni une hausse.
- Toutes les cryptos : il lit toutes les paires en euros de Kraken assez échangées (51 le 2 décembre), plus seulement
  les 40 premières. Sont « capables de faire 4 % » celles qui bougent d'au moins 6 % par jour en moyenne (34 ce soir).
- Ordre d'achat : d'abord celles qui partent, puis les autres, de la plus forte hausse sur 6 heures à la plus faible.
- Les quatre places sont donc toujours remplies ; une place libérée est reprise dans les 5 minutes.
- Garde-fous conservés : stop à −2 %, réserve de 200 €, limite de perte du jour à −3 %, une crypto une fois par heure.

Essai en direct à 18 h 38 (heure de Paris) : 51 cryptos lues en 70 secondes, 4 achats aussitôt (BILL, SPACE, USELESS,
KNTQ), compteur du jour à −13,82 € dès l'achat (frais et écart entre prix d'achat et de vente).

Rejeu des trois rythmes (mêmes conditions que le tableau plus bas ; l'archive ne contient que 38 cryptos) :

| Rythme | Trades par jour | Trades gagnants | Jours à +4 % | Jours où la limite de perte est atteinte | Jours en perte | Moyenne par jour |
|---|---|---|---|---|---|---|
| 0 — seulement les départs | 2,7 | 31,5 % | 7 (0,2 %) | 355 (11 %) | 59 % | −8,84 € |
| 1 — départs et hausses | 7,2 | 31,1 % | 25 (0,8 %) | 1 703 (54 %) | 85 % | −23,81 € |
| 2 — tout de suite, toujours en position | 7,6 | 31,1 % | 29 (0,9 %) | 1 812 (57 %) | 84 % | −25,13 € |

Changer de rythme : `cd ~/agent-ia && python3 journee.py regler non_stop 0; echo fin` (ou 1, ou 2).

## Premier ajout du soir : le non stop

Demande : « qu'il trade non stop pour atteindre son objectif journalier ». C'est fait (rythme 1, devenu rythme 2
avec le second ajout ci-dessus).

Ce que ça change :

- avant, il n'achetait que les cryptos qui « partent » (cassure du plus haut de 24 h), une fois par heure, et restait
  souvent sans position ;
- maintenant, à défaut de départ, il prend les cryptos amples qui montent depuis 6 heures, les plus fortes hausses
  d'abord. Dès qu'une place se libère (stop ou objectif), il rachète au passage suivant, toutes les 5 minutes,
  jusqu'à l'objectif du jour ou la limite de perte du jour ;
- une même crypto n'est achetée qu'une fois par heure ; une « hausse » n'est achetée que si le prix du moment est
  encore au-dessus du cours d'il y a 6 heures ;
- la limite de perte du jour (−3 %) et la réserve de 200 € restent en place.

Ce que dit le rejeu (portefeuille de 1000 €, 4 positions de 200 €, frais de Kraken, 3 164 jours, simulation heure par
heure plus fidèle que la première : positions ouvertes comptées dans l'objectif du jour, glissement de 0,2 % au stop) :

| Réglage | Trades par jour | Trades gagnants | Jours à +4 % | Jours où la limite de perte est atteinte | Jours en perte | Moyenne par jour |
|---|---|---|---|---|---|---|
| Seulement les départs | 2,7 | 31,5 % | 7 (0,2 %) | 355 (11 %) | 59 % | −8,84 € |
| Non stop, limite de perte 3 % | 7,2 | 31,1 % | 25 (0,8 %) | 1 703 (54 %) | 85 % | −23,81 € |
| Non stop, limite de perte 10 % | 10,5 | 31,5 % | 28 (0,9 %) | 219 (7 %) | 84 % | −34,60 € |
| Non stop, limite de perte 20 % | 11,0 | 31,6 % | 28 (0,9 %) | 12 (0,4 %) | 84 % | −35,87 € |
| Non stop, objectif du jour 2 % | 6,8 | 31,0 % | 197 (6,2 %) | 1 676 (53 %) | 82 % | −22,70 € |
| Non stop, une seule position de 800 € | 1,4 | 31,3 % | 246 (7,8 %) | 2 175 (69 %) | 79 % | −18,36 € |

Lecture : trader plus souvent ne rend pas un trade meilleur (toujours 31 % de gagnants). Chaque trade coûte en
moyenne 1,5 % de sa mise en frais, donc plus il y en a, plus la perte va vite : en non stop, les 1000 € fictifs sont
perdus en 6 semaines environ dans le rejeu, contre 4 mois avec les seuls départs. Élargir la limite de perte du jour
n'apporte presque aucun jour à +4 % de plus et creuse la perte.

Essai en direct du 2 décembre à 18 h 30 (heure de Paris) : 4 achats au premier passage, compteur du jour à −13,45 €
aussitôt (frais d'achat, frais de revente à venir et écart entre prix d'achat et de vente).

Revenir aux seuls départs : `cd ~/agent-ia && python3 journee.py regler non_stop 0; echo fin`

## Ce qui a été construit : le mode journée (virtuel)

Fichier `journee.py`, autonome (bibliothèque standard seulement, aucun autre fichier du bot importé).

- Scan de toutes les paires en euros de Kraken, sans regarder le bitcoin : volume 24 h d'au moins 100 000 €, écart
  achat-vente d'au plus 1 %. Sont retenues celles dont l'amplitude journalière moyenne sur 14 jours atteint 6 %.
  Passent en premier celles qui partent (dernière heure au-dessus du plus haut des 24 h précédentes, volume au
  moins doublé) ; au rythme 0, ce sont les seules achetées, une fois par heure.
- Achat au prix demandé ; stop à −2 % ; objectif du trade à +4 % ; vente au bout de 24 h sinon.
- Mise : (capital − 200 € de réserve) / 4 positions.
- Objectif du jour : dès que le gain de la journée (trades fermés et positions ouvertes) atteint 4 % du capital du
  matin, tout est vendu et plus rien n'est ouvert jusqu'au lendemain.
- Limite du jour : à −3 % du capital du matin, plus aucune ouverture jusqu'au lendemain.
- Frais comptés : ceux de Kraken (0,80 % à l'achat et aux ventes au marché, 0,40 % à l'objectif).
- Les jours sont comptés en temps universel : la journée change à 1 h du matin, heure de Paris (2 h en été).
- Telegram : « Objectif du jour atteint », « Limite de perte du jour atteinte », « Bilan d'hier ».

Un passage toutes les 5 minutes (xx:01, xx:06, xx:11...). Un scan dure environ 70 secondes, 100 au plus : il est
fini avant le passage du module réel (xx:03).

## Installation sur le VPS (une ligne)

```
cd ~/agent-ia && curl -sL https://github.com/2v5smkg85n-debug/agent-ia/archive/refs/heads/main.tar.gz | tar xz --strip-components=1 agent-ia-main/journee.py agent-ia-main/installer_journee.sh agent-ia-main/tests/test_journee.py && bash installer_journee.sh; echo fin
```

La même commande sert à mettre à jour (elle peut être relancée sans risque : l'état et les réglages sont conservés).

## Commandes

| Pour | Commande |
|---|---|
| Voir l'état | `cd ~/agent-ia && python3 journee.py etat; echo fin` |
| Voir en direct (ctrl puis C pour quitter) | `cd ~/agent-ia && python3 journee.py direct; echo fin` |
| Recevoir sur Telegram l'adresse de la page de suivi | `cd ~/agent-ia && python3 journee.py lien; echo fin` |
| Voir ce que le scan regarde | `cd ~/agent-ia && python3 journee.py scan; echo fin` |
| Refaire le rejeu (si les bougies sont sur le VPS) | `cd ~/agent-ia && python3 journee.py rejeu; echo fin` |
| Changer un réglage, par exemple l'objectif du jour à 2 % | `cd ~/agent-ia && python3 journee.py regler objectif_jour 2; echo fin` |
| Arrêter les ouvertures | `cd ~/agent-ia && python3 journee.py arreter; echo fin` |
| Reprendre | `cd ~/agent-ia && python3 journee.py reprendre; echo fin` |
| Tout désinstaller | `cd ~/agent-ia && bash installer_journee.sh desinstaller; echo fin` |

Réglages possibles : capital, objectif_jour, perte_jour, cible, stop, positions, reserve, duree, amplitude, volume,
non_stop, messages, point.

## Ce qui n'a pas changé

- Le module réel (`kraken_reel.py`), son minuteur, sa clé, la tirelire bitcoin.
- Le bot papier de 1000 € et ses sécurités.
- Le témoin et la veille.

## Comment lire les résultats

Un bon jour ne prouve rien. Un mois complet commence à parler. Si, après un mois, le mode journée est en perte comme
le rejeu l'annonce, la piste à suivre reste celle qui a tenu sur 8 ans : le suivi de tendance du module réel, avec
moins de trades et des gains qu'on laisse courir.
