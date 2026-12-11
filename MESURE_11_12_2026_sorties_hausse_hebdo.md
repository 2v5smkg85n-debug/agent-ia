# Faut-il des sorties plus serrées ? — mesure du 11 décembre 2026

## La question

Tu trouves l'objectif (+86,16 %) et le stop (−28,72 %) de la position Algorand énormes. J'ai donc mesuré ce que donnerait la même stratégie avec des sorties plus proches.

## Pourquoi ces bornes sont si larges

- **Le stop** vaut deux fois le mouvement moyen d'une journée sur 14 jours, borné entre 3 % et 30 %. Algorand bouge beaucoup en ce moment, donc son stop est presque au plafond. Sur huit ans, le stop moyen de cette règle est de 14,7 %.
- **L'objectif** vaut trois fois le stop. C'est un plafond, pas une cible : sur huit ans, 5 % des positions l'atteignent dans la semaine.
- **La vraie sortie** est l'horloge : la position est vendue au bout de 7 jours.
- **Le montant** est petit pour compenser : 10 €, soit une perte de 2,89 € si le stop est touché.

## Comment la mesure est faite

- Mêmes entrées que la stratégie : crypto en hausse sur 28 jours, position d'une semaine.
- 37 cryptos, bougies Kraken d'une heure en euros, de 2018 à septembre 2026.
- Chaque position est suivie heure par heure pendant 168 heures.
- Frais de 0,2 % aller-retour, plus 0,05 % de glissement sur un stop.
- Si le stop et l'objectif sont touchés dans la même heure, je compte le stop.
- Les règles et les vingt variantes ont été écrites avant de voir un résultat. Toutes sont dans le fichier de résultats.

Deux tableaux : départ le lundi (4 395 positions, comme la mesure d'hier) et départ n'importe quel jour (30 954 positions, plus proche du bot). Contrôle : la ligne « aucun stop » du lundi redonne exactement le chiffre d'hier, +1,88 % [+0,27 ; +3,48].

## Résultats

Moyenne nette par position, en % du montant engagé. Entre crochets, l'intervalle à 95 %.

| Sortie | Départ le lundi | Départ tous les jours | Gagnantes | Pire position |
|---|---|---|---|---|
| Règle actuelle (stop large, 7 jours) | +1,09 [−0,36 ; +2,54] | +1,26 [+0,17 ; +2,35] | 45 à 47 % | −30 % |
| Aucun stop, 7 jours | +1,88 [+0,27 ; +3,48] | +2,12 [+0,88 ; +3,35] | 47 à 48 % | −58 à −63 % |
| Stop large, objectif +2 % | −0,41 [−0,91 ; +0,09] | −0,19 [−0,43 ; +0,06] | 81 à 83 % | −30 % |
| Stop large, objectif +5 % | −0,29 [−1,02 ; +0,44] | +0,03 [−0,40 ; +0,47] | 66 à 67 % | −30 % |
| Stop large, objectif +20 % | +0,46 [−0,78 ; +1,71] | +0,81 [−0,07 ; +1,69] | 46 à 48 % | −30 % |
| Stop 1 %, objectif 2 % (ce qu'affichait l'écran) | −0,21 [−0,34 ; −0,07] | −0,22 [−0,26 ; −0,17] | 35 % | −5 à −8 % |
| Stop deux fois plus serré, pas d'objectif | +1,02 [−0,23 ; +2,27] | +1,13 [+0,18 ; +2,08] | 36 à 37 % | −30 % |
| Stop quatre fois plus serré, pas d'objectif | +0,20 [−0,61 ; +1,02] | +0,54 [−0,09 ; +1,17] | 20 à 22 % | −16 à −25 % |
| Stop remonté à l'entrée après une hausse | +0,83 [−0,51 ; +2,16] | +1,16 [+0,15 ; +2,17] | 32 à 33 % | −30 % |
| Stop suiveur serré | −0,18 [−1,19 ; +0,84] | +0,29 [−0,43 ; +1,00] | 56 à 58 % | −30 % |
| Moitié vendue à +5 %, le reste garde la règle | +0,40 [−0,64 ; +1,44] | +0,65 [−0,09 ; +1,39] | 53 à 55 % | −30 % |

## Ce que ça veut dire

**Prendre son bénéfice tôt fait perdre.** Avec un objectif à +2 %, plus de 8 positions sur 10 sont gagnantes, mais la moyenne passe sous zéro : les nombreux petits gains ne couvrent pas les quelques grosses pertes au stop. Toutes les variantes à objectif proche font moins bien que la règle actuelle, avec un écart mesuré position par position dont l'intervalle est entièrement négatif dans les deux tableaux.

**La règle « stop 1 %, objectif 2 % » perd de façon nette** : −0,2 % par position, aucune année positive sur huit.

**Ce que tu as vu est le cas courant.** 82 à 84 % des positions passent par +2 % dans la semaine, et 42 % de celles-là finissent quand même la semaine en perte. Le gain moyen de la stratégie vient de quelques grosses hausses tenues jusqu'au bout.

**Deux variantes ne sont ni meilleures ni pires de façon mesurable** :

- un stop deux fois plus serré, sans objectif (pour Algorand, environ 14 % au lieu de 28,72 %) ; il est touché dans plus d'une position sur deux, contre un peu moins d'une sur trois aujourd'hui ;
- un stop remonté au prix d'entrée après une première hausse.

**Une seule variante fait mieux : aucun stop du tout**, d'environ 0,8 point par position. Mais la pire position passe de −30 % à −58 % ou −63 %. C'est retirer une sécurité ; je ne le fais pas sans ton accord explicite.

## Limites

- Les 37 cryptos sont celles cotées aujourd'hui : celles qui ont disparu manquent, ce qui embellit les chiffres.
- Dans le tableau du lundi, l'intervalle de la règle actuelle contient zéro : son avantage n'est pas prouvé avec certitude.
- Vingt variantes essayées : une ou deux pourraient ressortir par hasard, c'est pourquoi je n'en retiens une que si elle gagne dans les deux tableaux et sur les deux moitiés de la période.
- Mesure faite dans mon environnement, pas sur le VPS. Aucune promesse de gain.

## Fichiers

- `rejeu_sorties_hebdo.py` : le script de mesure, hors du bot.
- `rejeu_sorties_hebdo.txt` : tous les résultats, variante par variante.

Rien n'a été changé dans le bot.
