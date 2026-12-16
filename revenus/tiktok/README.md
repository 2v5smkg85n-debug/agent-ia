# Studio TikTok — un épisode par jour, sans clé ni API payante

Le VPS écrit, dit, anime, monte et livre chaque soir un épisode de mini-série (40 s par défaut, 65-75 s avec `STUDIO_DUREE=70` ; vertical 1080×1920).
Toi, tu publies depuis l'iPhone en deux minutes. Rien ne sort du serveur à part la vidéo envoyée sur Telegram.

## Chaîne de fabrication

| Étape | Outil | Sur le VPS |
|---|---|---|
| Scénario (79-91 mots pour 40 s, 180-230 en format long) | Ollama local, à partir de `bible.json` (3 séries, 12 épisodes chacune, personnages, suspens) | déjà installé |
| Voix | une narratrice (Kokoro `ff_siwis`) et un narrateur (Supertonic 3 `M2`), choisis selon la série, dans leur environnement isolé ; Piper `fr_FR-siwis-medium` en dernier secours | `python3 revenus/tiktok/studio.py voix` (une fois) |
| Image | plans photographiques réalistes mis en mouvement (`photos.py`, images dans `medias/<serie>/`) quand la série en a, sinon décors animés dessinés image par image (`scenes.py`) ; un plan par phrase, caméra qui bouge, sous-titres mot à mot calés sur la voix, titre d'ouverture, carte « La suite demain à 20 h » | `pillow numpy` |
| Nappe sonore | générée (bourdons + souffle), libre de droits | — |
| Montage | ffmpeg H.264 + AAC, 40 s et 10 Mo environ (70-90 s et 20-40 Mo en format long) (débit plafonné pour rester sous la limite Telegram) | `sudo apt-get install -y ffmpeg` |
| Livraison | Telegram `sendVideo` + légende (titre, accroche, hashtags) à coller | déjà configuré |

Timer : `revenus-tiktok.timer` à 17:30 UTC (18:30 Paris l'hiver) ; la vidéo est sur Telegram vers 18:40, à publier à 20 h.

## Commandes

```
python3 revenus/tiktok/studio.py test        # vérifie ffmpeg / pillow / numpy / voix
python3 revenus/tiktok/studio.py voix        # installe les deux voix (une fois, 5 à 8 minutes, 1 Go de disque)
python3 revenus/tiktok/studio.py apercu      # 25 s de rendu envoyées sur Telegram (les deux voix : Malik, puis l'annonce de la radio)
python3 revenus/tiktok/studio.py episode     # l'épisode suivant, tout de suite
python3 revenus/tiktok/studio.py episode sept_b   # force une série (inconnu | jour1 | frigo | ligne13 | lettres2043 | sept_b)
python3 revenus/tiktok/studio.py refaire     # refait le dernier épisode envoyé, même texte, sans avancer la série (refaire ligne13 : le dernier de cette série)
python3 revenus/tiktok/studio.py etat        # avancement des séries
```

Réglages `.env` (facultatifs) : `STUDIO_DUREE` (40 = durée visée en secondes ; 70 = format long, plus d'une minute ; voir « La durée » plus bas), `STUDIO_MODELE` (défaut `OLLAMA_MODEL`), `STUDIO_ALLURE` (0.90 = débit de la narratrice, plus grand = plus rapide), `STUDIO_ALLURE_HOMME` (0.86 = débit du narrateur),
`STUDIO_VOIX_HOMME` (`M2` par défaut ; `M5` et `M3` sont aussi graves, `M4` et `M1` plus aiguës), `STUDIO_DIALOGUES=0` (une seule voix par épisode), `STUDIO_NETTETE=0` (finition plus ronde du narrateur, comme avant),
`STUDIO_MOTEUR_VOIX=piper` (revenir à l'ancienne voix ;
`STUDIO_VITESSE` 1.06 règle alors son débit, plus grand = plus lent),
`STUDIO_NAPPE` (0.10 = volume de la nappe), `STUDIO_ROTATION` (`alternance` = une série différente chaque jour, `suite` = une série jusqu'au bout ; voir « Le programme »), `STUDIO_SERIES=a,b,c` (les séries qui passent d'abord),
`STUDIO_TELEPHONE=0` (« Numéro inconnu » sans son écran de téléphone),
`STUDIO_GARDER` (7 vidéos conservées dans `revenus/donnees/tiktok/videos/`), `STUDIO_CRF` / `STUDIO_PRESET` / `STUDIO_DEBIT` (qualité ffmpeg),
`STUDIO_FPS` (24 images par seconde ; 20 allège le calcul sur un petit VPS), `STUDIO_FLASH=0` (coupes sans flash ni parasites),
`STUDIO_PHOTOS=0` (revenir aux décors dessinés pour toutes les séries), `STUDIO_DEFILE=0` (tunnel figé), `STUDIO_VIBRATION=0` (cabine sans vibration),
`STUDIO_PLAN_MAXI` (durée maximale d'un plan photographique, en secondes : 2.4 en mode viral, 3.4 en mode classique),
`STUDIO_STYLE=classique` (le montage d'avant le 15 décembre), `STUDIO_APERCU=0` (pas d'images éclair en ouverture), `STUDIO_BRUITAGES` (1 = volume des bruitages, 0 = aucun).
`STUDIO_JEU=0` (personnages immobiles : les images redeviennent de simples photos animées).

## La durée : 40 secondes par défaut

`STUDIO_DUREE` fixe la durée visée, carte de fin comprise (40 par défaut, de 20 à 120).

- **En dessous de 55** : format court. Le studio lit d'abord `textes/<série>/court/epNN.txt` ; sans texte court, Ollama reçoit une cible de mots
  calculée sur le débit de la voix (79 à 91 mots pour 40 secondes) et le texte est coupé à la fin d'une phrase s'il déborde, suspens conservé.
- **`STUDIO_DUREE=70`** : format long, les textes de `textes/<série>/` (150 à 170 mots) et les réglages d'origine (180 à 230 mots pour Ollama).
- `refaire` reprend le dernier épisode au format en cours : un épisode fabriqué en long est réécrit en court, sans avancer la série.

À savoir avant de choisir : le programme Récompenses Créateurs de TikTok ne rémunère que les vidéos de **plus d'une minute**. Le format court
sert à gagner des vues complètes et des abonnés ; le jour où le compte approche des 10 000 abonnés, `STUDIO_DUREE=70` remet les épisodes au-dessus
de la minute sans rien changer d'autre.

## L'animation (ce qui retient le regard)

Tout est calculé sur le VPS, sans clé ni téléchargement au rendu : `scenes.py` dessine chaque image en 540×960, `studio.py` la cadre en 1080×1920.
Les séries qui ont des photographies passent par `photos.py` (voir plus bas), directement en 1080×1920.

- **Un décor par série** : métro (tunnel qui défile, radio de cabine, quai fantôme, rame qui passe, plan de la ligne), lettres (lettre qui s'écrit,
  fenêtre sous la pluie avec le chat, enveloppes qui tombent, horloges, cachet de la poste, tache d'encre), immeuble (façade, cage d'escalier,
  porte du 7B, plan d'architecte, marches comptées).
- **Un plan par phrase** (2 à 6 s) : la scène est choisie d'après les mots de la phrase (« radio » → la radio, « porte » → la porte). Une heure
  (« 2 h 14 ») déclenche l'horloge lumineuse, un nombre (« 640 euros », « 108 marches ») le compteur.
- **Caméra** : elle avance, recule ou glisse à chaque plan ; coupe avec flash doux, à-coup de zoom ou parasites ; petite secousse sur les mots forts.
- **La voix pilote l'image** : l'onde de la radio, les néons, les halos battent avec le volume réel de la voix.
- **Sous-titres** : chaque mot arrive quand il est dit, le mot en cours est surligné ; chaque phrase et chaque virgule sont calées sur la voix
  réelle (écart médian mesuré : 0,05 s).
- **Début et fin** : le titre claque dans les deux premières secondes ; sur la phrase de suspens l'image se resserre et s'assombrit, coupe au noir,
  puis carte « LA SUITE / DEMAIN À 20 H » avec le numéro du prochain épisode.
- Les textes restent dans la zone visible de TikTok (hors boutons de droite et légende du bas).

Pour une nouvelle série dans `bible.json`, ajoute si tu veux `"animation": {"decor": "metro"}` (`metro`, `lettres`, `immeuble` ; sinon un décor
« mystère » mélange les scènes) et, au choix, `panneau`, `fantome`, `stations`, `date`, `cachet`, `annees`, `porte`, `etage`, `etages`.

### Plans photographiques (personnages réalistes)

Quand `medias/<serie>/plans.json` existe, la série est montée avec de vraies images au lieu des décors dessinés. « Le Veilleur de la ligne 13 »
en a vingt-quatre. Les onze premières : Malik en cabine, son visage, le tunnel, la radio, le plan de ligne, le carnet, l'horloge à 02:14,
la femme du quai, le poste de commande, les archives, le quai Sainte-Blaise. Les dix suivantes font avancer l'histoire d'épisode en
épisode : Malik au micro de la radio, la rame vide au terminus, Malik au dépôt, Josiane qui blêmit (épisode 3), la photo de Roland en 1972
(3), l'ouverture murée de parpaings clairs (4), le journal de 1972 avec le portrait de Lucienne (5), Roland et son morceau de parpaing (6),
Lucienne qui tend la lanterne (7), la photo d'Anselme devant le panneau allumé (8). Les trois dernières servent la fin de la saison : le banc des carnets sur le quai (10),
le contrôleur du terminus qui regarde sa montre (11), Inès, la nouvelle conductrice, un carnet neuf dans la poche (12). Les deux autres séries gardent leurs décors dessinés
tant qu'elles n'ont pas d'images.

- **Relief** : chaque image a une carte de profondeur (`<nom>_prof.png`, blanc = proche). Quand la caméra avance ou glisse, le premier plan
  bouge plus que le fond, comme dans une vraie prise de vue, au lieu d'un simple zoom sur une photo.
- **Le tunnel défile** : derrière le pare-brise et les vitres, le tunnel avance vers la caméra (deux copies de la zone lointaine grossissent
  en boucle autour du point de fuite et se relaient ; `defile` dans `plans.json`). La cabine, elle, reste nette et vibre légèrement, avec un
  double à-coup à chaque joint de rail (`roule`). `STUDIO_DEFILE=0` fige le tunnel, `STUDIO_VIBRATION=0` coupe les vibrations.
- **Montage nerveux** : un plan toutes les deux à trois secondes (3,4 s au plus, réglable avec `STUDIO_PLAN_MAXI`), coupé à la fin d'une
  phrase ou à une virgule, jamais au milieu d'un groupe de mots. Environ 34 plans pour un épisode de 85 s.
- **Pas de révélation avant l'heure** : `depuis` réserve une image aux épisodes qui ont le droit de la montrer (les archives à partir de
  l'épisode 2, Josiane et la photo de Roland à l'épisode 3, la femme, le quai et le mur à l'épisode 4, le journal au 5, Roland au 6, la
  lanterne au 7, la photo d'Anselme au 8, le banc des carnets au 10, le contrôleur au 11, Inès au 12). Chaque épisode apporte ainsi au moins une image que le spectateur n'a jamais vue.
- **Lumière vivante** : les néons vacillent, les voyants respirent, le voyant de la radio suit la voix, les lumières du tunnel passent sur la
  cabine, la poussière flotte sur le quai, aux archives et sur les vieilles photos, la flamme de la lanterne respire. Vignettage et grain de pellicule sont refaits à chaque image.
- **Choix du plan** : par les mots de la phrase, comme pour les décors (`mots` dans `plans.json`). Une phrase sans mot-clé prend un plan
  passe-partout (`repli`), jamais un plan précis ; « Pas de quai » ne montre pas le quai ; « 2 h 14 » montre l'horloge.
- **Reprises** : une image déjà vue revient cadrée autrement (`cadrages` : visage serré, main sur le levier, voyant de la radio…), et un
  cadrage qui a ses propres mots est pris dès que la phrase les contient (« mes mains » → la main sur le manipulateur). Si la phrase désigne
  un détail de l'image déjà à l'écran, le montage reste dessus et serre.
- **Sécurité** : image absente ou illisible → le décor dessiné indiqué par `dessin` prend sa place, l'épisode sort quand même.
- **Coût en calcul** : environ 0,17 s par image de vidéo, soit 6 minutes pour un épisode de 85 s ; fichier de 20 à 25 Mo.

Ajouter une image : un JPEG 9:16 d'au moins 1080 px de large dans `medias/<serie>/`, une fiche dans `plans.json` (`nom`, `fichier`, `mots`,
`cadrages`, `effets` parmi `neons`, `voyants`, `voix`, `passage`, `poussiere`, `roule`, et `dessin` ; en option `defile` et `depuis`). La carte de profondeur est facultative : sans
elle l'image reste plane mais garde caméra, lumières et grain. Celles de la ligne 13 ont été calculées une fois, hors VPS, avec le modèle
Depth Anything V2 Small (https://huggingface.co/onnx-community/depth-anything-v2-small).

Limite à connaître : ces plans restent des photographies animées, pas des vidéos tournées. Les personnages ne clignent pas des yeux et ne
bougent pas les lèvres. Les clips vidéo ci-dessous lèvent cette limite, image par image.

### Clips vidéo (les personnages bougent vraiment)

Depuis le 2 décembre 2026, une image peut avoir un vrai clip vidéo, tourné à partir d'elle par un générateur de vidéo (hors VPS, payant) :
`medias/<série>/clips/<nom de l'image>_01.mp4` (puis `_02`, `_03`…). Aucun autre réglage : le studio reconnaît le clip à son nom, pour
n'importe quelle série qui a ses images. Le VPS ne fabrique pas de clip, il les monte.

- Quand le montage appelle l'image, il montre le clip à la place de la photo animée, avec la même pellicule (vignettage, grain), les mêmes
  coupes, les mêmes sous-titres.
- **Jamais deux fois le même passage** : chaque apparition prend la suite du clip (un clip de 8 s tient deux ou trois plans). Quand il est
  épuisé, la photo animée revient. Un passage un peu court est ralenti (jamais sous 0,8), puis sa dernière image tient.
- **Un clip n'est pas haché** : le plan qui en reçoit un garde toute la phrase, et la phrase suivante si elle parle de la même image
  (5,5 s au plus), au lieu d'être coupé toutes les deux secondes comme une photo.
- Clip absent ou illisible : la photo animée reprend sa place, l'épisode sort quand même, et le journal le dit.
- `STUDIO_CLIPS=0` revient aux photos animées partout. `python3 revenus/tiktok/studio.py test` affiche les clips reconnus.

- **Pas les mêmes secondes chaque soir** : d'un épisode à l'autre, un clip ne part pas du même endroit (décalage selon le numéro de
  l'épisode, propre à chaque clip) ; arrivé au bout, il reprend à son début. Seul le clip de l'image d'ouverture part toujours de son début.
- **Montage vif** : un plan en clip dure moins de 5 s et n'avale pas le plan suivant quand celui-ci a son propre clip à montrer
  (sauf l'accroche, qui reste entière sur son image).

En place pour la ligne 13 (dix clips, 78 s de vraie vidéo, les images qui reviennent le plus souvent) :
`femme_01` (la femme du quai marche le long de la rame, lève la main, sourit), `visage_01` (Malik en gros plan, les lumières du tunnel
passent, il tourne la tête), `cabine_01` (Malik conduit, le tunnel défile, il se retourne), `micro_01` (Malik parle à la radio),
`tunnel_01` (vue du conducteur, la rame ralentit, des lampes chaudes approchent ; 6 s), `quai_01` (le quai de Sainte-Blaise, la poussière
dans les phares), `radio_01` (le pupitre radio, le voyant qui bat, le tunnel qui défile), `lanterne_01` (la femme tend la lanterne, la
flamme tremble), `carnet_01` (la main de Malik écrit dans le carnet), `horloge_01` (l'horloge reste sur 02:14, les lampes défilent).
Mesuré sur le rendu de l'épisode 17 (42 s) : 13 plans sur 15 en vraie vidéo. Quatorze images de la ligne 13 restent des photos
animées (les moins fréquentes) ; `lettres2043` et `sept_b` n'ont encore ni images ni clips.

#### Les clips en boucle du « Frigo » et de « Jour 1 » (16 décembre 2026)

Les deux séries ont un vrai clip par image : 17 pour « Le Frigo », 18 pour « Jour 1 » (35 clips, 24 Mo), tournés à partir des
dessins de la série par un générateur de vidéo (hors VPS, payant), sans son, en 720×1280 à 24 images par seconde.

- **La boucle** : `"animation": {…, "clips": "boucle"}` dans `bible.json`. Un clip arrivé au bout, ou trop entamé pour tenir le
  plan, repart de son début autant de fois qu'il le faut : chaque apparition d'une image est un vrai clip, la photo animée ne
  revient pas. La ligne 13 n'a pas ce réglage et garde sa règle (jamais deux fois le même passage).
- **Aller puis retour** : les clips générés durent 4 s. Ceux où le mouvement se lit dans les deux sens (un personnage qui parle,
  qui attend, un rideau) sont montés à l'endroit puis à l'envers : 6 à 8 s qui tournent sans saut. Ceux où l'envers se verrait
  (la Main qui descend, Léa qui marche, la craie qui trace, les gouttes dans les flaques) restent en aller simple de 4 s.
- **Celui qui parle reste à l'image** : pour une série dont les personnages jouent, les clips sont attribués après le choix de
  qui l'on montre (`studio.py`), et un clip n'avale pas le plan qui montre celui qui parle.
- **Ce qui a été corrigé sans rien régénérer** : `gaby` coupé à 3,0 s (une seconde paire de lunettes apparaissait), `conseil`
  coupé à 2,6 s et le bas de l'image remplacé par le dessin fixe (deux personnages inconnus entraient sur l'étagère du bas),
  `liste` réduit à 1,5 s (le bas du papier se détachait), `dehors` coupé à 3,3 s, `reveil` à 3,4 s (le réveil passait à 06:43),
  `emile` à 3,1 s (la porte se refermait sur lui), `visage` à 3,4 s, `foule` avec le ciel du dessin fixe (un nuage sortait de la tour).
- **Trois images de « Jour 1 » sans clip** : `pied_tour` (une ombre géante traversait la place), `porte` (la porte s'ouvrait
  toute seule) et `visages` (un battant de fenêtre traversait le cadre). Refaits depuis (voir « Plusieurs angles par scène »).
- **Limite** : dans un clip, les lèvres bougent mais ne suivent pas la voix (le jeu calculé de `jeu.py`, lui, cale la bouche
  sur la voix, mais il ne s'applique pas à un plan en clip). `STUDIO_CLIPS=0` revient aux images animées par `jeu.py`.

#### Plusieurs angles par scène (16 décembre 2026)

Une même image peut avoir plusieurs clips : `<image>_01.mp4`, `_02`, `_03`, `_04`. Les suivants sont d'autres plans de la même
scène (gros plan, contre-plongée, vue de dos, vue du dessus), dessinés puis animés hors VPS (payant) ; le VPS ne fait que les monter.

- **Ils tournent** : dans une série en boucle, chaque apparition de l'image prend le clip le moins montré de l'épisode, jamais
  celui du plan précédent, et l'ordre de départ change avec le numéro d'épisode. Deux phrases de suite sur la même scène donnent
  deux angles (champ, contrechamp) au lieu d'un long plan ; la seconde garde la scène dont elle parle. Avec un seul clip,
  rien ne change.
- **Ce qui est installé** : 57 clips de plus. « Le Frigo » : 24 (`frigo` 2, `rosie` 3, `marcel` 3, `main` 3, et un second angle
  pour les 13 autres images), soit 41 clips. « Jour 1 » : 33 (`lea` 3, `rue` 3, `regards` 3, `foule` 3, `emile` 3, `visage` 3,
  un second angle pour les 12 autres images, et les trois clips écartés la première fois, refaits : `pied_tour_01`, `porte_01`,
  `visages_01`), soit 51 clips : chaque image de la série a maintenant au moins un clip.
- **Coupés au montage, sans rien régénérer** : `frigo_03` à 1,6 s et `main_02` à 1,8 s (Kiki changeait d'aspect), `marcel_02` à
  1,5 s et `gaby_02` à 1,9 s (ils ôtaient leurs lunettes), `bord_02` à 1,1 s (le Doyen tombait de l'étagère), `moitie_02` à 2,5 s,
  `rosie_03` à 3,3 s, `rosie_04` à 2,9 s, `bac_02` à 3,3 s, `chuchote_02` à 3,2 s, `conseil_02` avec le bas du dessin fixe (des
  personnages inconnus y entraient) ; `lea_02` à 2,9 s (elle ouvrait la bouche), `regards_03` à 1,8 s et `regards_04` à 1,5 s (un
  passant figé bougeait), `emile_02` à 2,7 s, `emile_04` à 3,2 s.
- **Écarté** : `frigo_02` (un personnage inconnu apparaissait dès la première seconde).
- **Second lot de « Jour 1 »** (18 clips, générés après les autres) : `visage_02` commence à 1,0 s (l'homme figé clignait de
  l'œil), `visage_04` coupé à 3,0 s, `mere_02` à 2,8 s (une silhouette entrait par la droite), `radio_02` à 3,3 s. Les textes à
  l'écran ont été relus en gros plan sur huit images réparties sur la durée : « 06:42 » (`reveil_02`) et « NE LES RÉVEILLE PAS » (`mur_02`) ne changent pas.

`STUDIO_SOUS_TITRES=0` retire les sous-titres mot à mot (la phrase d'ouverture et la carte de fin restent).

## Le mode viral (montage par défaut depuis le 15 décembre 2026)

Le montage reprend ce qui revient dans les histoires les plus regardées sur TikTok en 2026 : une accroche immédiate, une image qui change
toutes les une à trois secondes, des sous-titres de un à trois mots, des images de la suite montrées en éclair, une question à deux réponses
pour finir. Tout est fabriqué sur le serveur (`viral.py`), sans clé, sans téléchargement, sans dépense.

- **Aperçu éclair** : trois images de la suite passent en six dixièmes de seconde au tout début (la dernière est celle du suspens), puis
  l'image d'ouverture reprend. La phrase choc et la pastille « ÉPISODE N » sont à l'écran dès la première image. `STUDIO_APERCU=0` le retire.
- **Gros sous-titres** : un à trois mots à la fois, en capitales grasses (police Montserrat Black, fournie dans `polices/`, licence OFL),
  qui arrivent d'un bloc avec un rebond ; le mot en cours passe au jaune, le mot fort (chiffre, « fantôme », « disparue »…) est rouge,
  seul ou en fin de groupe, et tremble un instant. Un groupe ne finit jamais sur un petit mot (« ce que la »).
- **Plans plus courts** : 2,4 s au plus pour les séries en images (3,4 s avant ; `STUDIO_PLAN_MAXI` reste prioritaire), 3,8 s au plus pour
  les décors dessinés (5,8 s avant). Mesuré sur l'épisode 10 de la ligne 13 (40 s) : 19 plans au lieu de 12, dont 14 en vraie vidéo.
- **Coups de zoom** : sur chaque mot fort (une seconde d'écart au moins), la caméra serre d'un coup et tremble une demi-seconde.
- **Bruitages** : un souffle à chaque coupe, un claquement sur les images éclair, un impact sur les mots forts, une montée d'une seconde
  et demie avant la dernière phrase, des battements de cœur pendant le suspens (calés sur le zoom), un coup grave quand la carte de fin
  arrive. Ils sont calculés pour chaque épisode et mélangés sous la voix. `STUDIO_BRUITAGES` règle leur volume (1 par défaut, 0 = aucun).
- **Carte de fin en dilemme** : la question de l'épisode en grand, puis deux réponses « A » et « B » à écrire en commentaire. « La rame ou
  la lanterne ? » donne LA RAME / LA LANTERNE ; une question fermée (« Tu ouvres les portes ? ») donne OUI / NON ; une question ouverte
  (« Qui a écrit ces trois mots ? ») n'affiche que « Réponds en commentaire ». Pour imposer deux réponses : `"choix": ["Je reste", "Je pars"]`
  dans l'épisode, dans `bible.json`. Un épisode sans question garde la carte « LA SUITE / DEMAIN À 20 H ».

`STUDIO_STYLE=classique` dans le `.env` remet le montage d'avant, à l'identique (sous-titres mot à mot surlignés, plans de 3,4 s, aucun
bruitage, ancienne carte de fin). Les voix, les images, les clips et les textes ne changent pas d'un mode à l'autre.

## Les trois nouvelles séries (15 décembre 2026)

Trois histoires neuves, une saison de 12 épisodes de 40 secondes chacune, écrites en entier (`textes/<série>/court/ep01…12.txt`) :

| Série | Identifiant | Forme | Images |
|---|---|---|---|
| Numéro inconnu | `inconnu` | une conversation par messages, vue sur l'écran du téléphone | aucune : tout est dessiné par `telephone.py` |
| Jour 1 | `jour1` | survie, journal filmé à la première personne | 21 photographies dans `medias/jour1/` |
| Le Frigo | `frigo` | des aliments qui parlent, comédie à suspens | 17 photographies dans `medias/frigo/` |

### Le programme

`bible.json`, clé `programme` : `{"series": ["inconnu", "jour1", "frigo"], "rotation": "alternance"}`. Ces séries passent d'abord, tant qu'il
leur reste des épisodes ; en `alternance`, une série différente chaque jour, à tour de rôle (la carte de fin annonce alors « LA SUITE DANS
3 JOURS », le vrai délai, au lieu de « DEMAIN À 20 H »). Quand le programme est fini, les anciennes séries reprennent où elles en étaient.

- `STUDIO_ROTATION=suite` dans `.env` : une série du programme jusqu'au bout, puis la suivante (la suite revient chaque soir).
- `STUDIO_SERIES=frigo,jour1` : un autre programme, sans toucher au fichier. `STUDIO_SERIES=ligne13` remet la ligne 13 en tête.
- `python3 revenus/tiktok/studio.py episode ligne13` fabrique un épisode d'une ancienne série sans déranger le tour de rôle.
- `"saison_unique": true` dans une série : l'histoire a une vraie fin, Ollama n'écrit pas de saison suivante.
- `python3 revenus/tiktok/studio.py test` affiche le programme et le prochain épisode.

### L'écran de téléphone (« Numéro inconnu »)

`"animation": {"telephone": true, …}` dans la série : chaque plan devient l'écran du téléphone de Sarah (`telephone.py`).
Le texte dit tout, l'écran le montre :

- « Il écrit : … » → bulle grise à gauche, lue par la voix d'homme, précédée des trois points « en train d'écrire », avec une vibration
  et deux notes à la réception ;
- « J'écris : … », « Je réponds : … », « Je tape : … », « J'envoie : … » → le message se tape lettre à lettre dans la barre de saisie
  (un petit clic par mot), puis part en bulle verte à droite ;
- « Je lis : … » → des messages déjà dans la conversation (à droite : ce sont les siens) ; à l'épisode du réglage `brouillon`, le texte
  reste dans la barre, pas encore envoyé ;
- une heure dite par le récit (« 22 h 50 ») → écran verrouillé avec l'heure en grand, et la notification du message qui arrive ;
- l'heure sous les bulles : celle du récit, avec `avance` minutes de plus pour l'inconnu (10 : ses messages viennent du futur — l'indice
  est à l'écran dès l'épisode 1, l'histoire ne le dit qu'à l'épisode 4) ;
- `expediteurs` (`{"soeur": "Lina", "karim": "Karim"}`) : « Ma sœur écrit : … » affiche le prénom au-dessus de la bulle ;
- `fissure` (4) : l'écran se fissure à l'épisode 4, au mot « fissure », et le reste jusqu'à la fin de la saison.

Pendant qu'un message est dit, les gros sous-titres se taisent : on lit la bulle. Si le texte et le minutage ne se recouvrent pas, le
montage habituel reprend et le journal le dit (« Écran de téléphone indisponible »).

### Les images de « Jour 1 » et du « Frigo »

Mêmes fiches que la ligne 13 (`medias/<série>/plans.json`). Deux réglages comptent pour ne rien dévoiler trop tôt :
`depuis` (l'image n'existe pas avant cet épisode : la tour à partir du 2, la chambre au 10, la vraie liste au 12) et `jusqua`
(elle disparaît ensuite : le premier trait de craie ne sert qu'à l'épisode 2). Chaque image a sa carte de profondeur (`_prof.png`) :
sans elle, l'image reste fixe au lieu de bouger en relief.

### Le jeu des personnages (16 décembre 2026)

Dans « Le Frigo » et « Jour 1 », les personnages bougent sur leur image, sans clip vidéo et sans rien générer : tout est calculé au
rendu par `jeu.py` (pillow + numpy), à partir de l'image de la série et de sa carte de profondeur. Depuis l'arrivée des clips en
boucle (plus haut), ce jeu sert aux images sans clip, et partout quand `STUDIO_CLIPS=0`.

- Le style (16 décembre, deuxième passe) : les 38 images des deux séries sont redessinées en dessin animé japonais (traits nets,
  aplats, grands yeux), mêmes personnages, mêmes poses, mêmes cadrages, mêmes textes dans l'image. Leurs cartes de profondeur ont
  été recalculées sur les nouveaux dessins, et les yeux et les bouches repérés à nouveau.
- Le corps : respiration, et surtout des attitudes tenues — le personnage garde une pose trois à cinq secondes (tête tournée,
  inclinée, menton levé ou baissé), puis en change en une demi-seconde, au lieu de se balancer sans arrêt. La tête tourne vraiment :
  la carte de profondeur fait avancer le nez plus que les joues, et le haut du corps suit avec un léger retard. Celui qui parle se
  redresse et hoche sur les syllabes ; ceux qui écoutent se tournent vers lui. La carte de profondeur détache le personnage du
  décor : le fond ne bouge pas.
- Le visage : le regard se pose deux à quatre secondes, puis saute ailleurs en un dixième de seconde (l'iris glisse dans l'œil, le
  contour de l'œil ne bouge pas) ; celui qui écoute regarde celui qui parle. Les paupières se ferment comme on les dessine : une
  paupière de la couleur de la peau descend sur l'œil, soulignée d'un trait de cils (un battement toutes les trois secondes
  environ, parfois double, souvent au moment où le regard change). La bouche suit la voix (une bouche ouverte se resserre et
  s'élargit, une bouche fermée s'ouvre).
- Les gestes (`geste` dans la fiche) : `descend` (la Main), `tremble` (la peur), `marche`, `agite` (une main devant un visage),
  `trace` (la craie), `guette`, `dort`, `fige` (ne bouge jamais). Sans geste, le personnage respire.
- Qui parle quand : le narrateur de la série (`"animation": {"jeu": "dessin", "moi": "rosie"}` dans `bible.json`) parle pendant le
  récit ; « Marcel dit : … » fait parler Marcel, et le premier plan de sa phrase le montre (on le voit la dire).
- Deux styles : `dessin` (« Le Frigo » : ampleur franche, bouches animées) et `photo` (« Jour 1 » : mouvements plus retenus,
  regard, paupières et gestes seulement, aucune bouche animée sur ces visages réalistes ; les passants figés par l'histoire ne
  sont pas déclarés, ils restent immobiles).

Déclarer un personnage sur une image, dans `medias/<série>/plans.json` (fractions de l'image, 0 à 1) :

```json
"acteurs": [{"nom": "marcel", "boite": [0.2, 0.15, 0.8, 0.9],
             "yeux": [[0.41, 0.36, 0.05, 0.03], [0.6, 0.36, 0.05, 0.03]],
             "bouche": {"c": [0.5, 0.5, 0.09, 0.02], "type": "fermee", "angle": 0}, "geste": "respire"}]
```

`yeux` et `bouche` sont facultatifs (un personnage vu de loin respire et change de pose, sans regard ni battement de paupières).
Les ellipses des yeux doivent serrer l'œil de près : le regard ne modifie que leur intérieur, la paupière les recouvre. Limites :
c'est une animation de marionnette sur image fixe ; les bras et les jambes ne se plient pas comme dans un vrai clip. Le calcul allonge le rendu
d'environ 15 %. « Numéro inconnu » n'est pas concerné : son écran de téléphone est déjà animé. `STUDIO_JEU=0` coupe tout.

## La voix (ce qui fait rester)

`voix.py` fait parler deux voix naturelles, calculées sur le VPS, sans clé :

| Qui | Moteur | Séries |
|---|---|---|
| la narratrice | Kokoro, voix `ff_siwis` (modèle Apache 2.0, 354 Mo) | Lettres de 2043 (Claire), 7B (Nour) |
| le narrateur | Supertonic 3, voix `M2` (code MIT, modèle OpenRAIL-M, 400 Mo) | Le Veilleur de la ligne 13 (Malik) |

Le choix se fait dans `bible.json`, série par série : `"voix": "homme"` ou `"femme"`. Une nouvelle série sans cette ligne est dite par la narratrice.

- **Chacun sa voix** : quand le texte dit clairement qui parle, la parole rapportée change de voix. « Une voix de femme annonce : Prochain arrêt,
  Sainte-Blaise » : Malik dit le début, une femme dit l'annonce. Les prénoms listés dans `voix_personnages` comptent aussi (« Josiane sourit : … »).
  `voix_radio` fixe la voix des annonces radio de la série. Dans le doute, et chaque fois que le narrateur rapporte ses propres mots
  (« je lui demande : … »), la voix ne change pas.
- **Une phrase = une prise** : la voix est synthétisée phrase par phrase, puis montée. Le début et la fin de chaque phrase sont donc connus
  exactement, et les sous-titres n'ont plus rien à deviner.
- **Un rythme de conteur** : accroche plus franche, silence après l'accroche, phrases courtes posées, long silence puis diction ralentie sur la
  phrase de suspens. Les silences suivent la ponctuation (point, point d'interrogation, points de suspension) et ne sont jamais identiques.
- **Les paroles de la radio** (« Prochain arrêt, Sainte-Blaise ») sortent d'un haut-parleur de cabine : bande étroite, légère saturation, souffle,
  ouverture et relâchement de la fréquence. Vaut pour toute parole annoncée par radio, téléphone, interphone ou répondeur.
- **Ce qui est dit n'est pas ce qui est écrit** : « 2 h 14 » est prononcé « deux heures quatorze », « 20 km/h » « vingt kilomètres heure »,
  « 7B » « sept B » ; les sous-titres gardent l'écriture d'origine. Le narrateur reçoit en plus ses nombres en toutes lettres, parce que son moteur lit mal les chiffres,
  et dans une écriture « à l'oreille » : écrits comme dans le dictionnaire, 71, 78 ou 98 sortaient en deux nombres (« soixante… et onze »,
  « quatre-vingt… dix-huit »). Il reçoit donc « soissantéonze », « soissante-dizuit », « quatre-vingt-dizuit », « siz ans », « sept bé ».
  Une hésitation au milieu d'un nombre long est retirée du son (`STUDIO_RESSERRER=0` pour l'entendre telle quelle) ; les pauses des virgules restent.
  Le sous-titre d'un nombre reste affiché le temps qu'il soit dit en entier.
- **Un son fini** : coupe-bas, un peu de chaleur et d'air, compression douce, limiteur sans écrêtage,
  niveau constant (environ −16,5 LUFS). Les deux voix sont ramenées à la même qualité (44,1 kHz) avant le montage.
- **Une diction nette sur téléphone** : la voix grave du narrateur perd son coffre sur un haut-parleur de téléphone (rien ne sort sous 300 à 400 Hz)
  et ses consonnes s'y noient. Sa finition lui laisse donc moins de chaleur, creuse le bas-médium (270 Hz) et ajoute de la présence autour de 3 kHz,
  là où s'entendent les consonnes. Mesuré par transcription automatique sur tous les textes de la ligne 13, haut-parleur de téléphone et bruit de fond
  simulés : 23 % de mots mal compris avant, 15,5 % après dans un bruit fort ; 8,8 % puis 6,3 % dans un bruit modéré. `STUDIO_NETTETE=0` revient à l'ancienne finition, plus ronde. Essayés et écartés, parce qu'ils ne font rien gagner ou font perdre :
  un débit plus lent ou plus rapide que 0.86, davantage de passes de synthèse (`STUDIO_PAS_HOMME`), des prises coupées aux virgules.
  Quelques mots que le narrateur disait de travers lui sont écrits comme ils se disent (`_MOTS_OREILLE` dans `voix.py` : « terminus » sortait
  « terminu », « parpaing » « parpaigne ») ; quand un mot revient mal dit dans une série, c'est là qu'on l'ajoute. Les sous-titres ne changent pas.

Les deux moteurs ont besoin d'un numpy récent : ils sont installés à part dans `revenus/donnees/tiktok/venv_voix`, sans toucher aux paquets
Python du serveur (le bot de trading n'est pas concerné). Les modèles sont téléchargés une fois, à une version figée, et refusés si leur
empreinte diffère. Si une voix manque, l'autre la remplace ; si aucune ne répond, le studio retombe tout seul sur Piper. Dans les deux cas,
c'est écrit dans `studio.log`. Calcul : environ 40 s pour un épisode de 85 s.

Licence de la voix d'homme (OpenRAIL-M) : usage commercial permis, à deux conditions qui rejoignent la règle de TikTok. Le contenu doit être
signalé comme généré par une machine (case « Contenu généré par IA », voir la routine ci-dessous) et la voix ne doit pas servir à se faire
passer pour une personne réelle.

## Routine iPhone (2 minutes, à 20 h)

1. Telegram → la vidéo du jour → partager → Enregistrer la vidéo.
2. TikTok → + → importer la vidéo → Suivant.
3. Coller la légende (le bot l'envoie en message séparé : appui long → Copier).
4. Activer « Contenu généré par IA » (la voix est synthétique, les images de la ligne 13 aussi) → Publier.
5. Répondre aux premiers commentaires dans l'heure : ça pèse dans la distribution.

## Ce que TikTok exige pour payer (France)

- Programme Récompenses Créateurs : 18 ans, compte personnel, 10 000 abonnés, 100 000 vues sur 30 jours, vidéos de plus d'une minute, contenu original.
- TikTok exclut explicitement des récompenses les vidéos « uniquement des superpositions de texte » et « une ou plusieurs photos » : d'où les décors animés, la voix et les sous-titres synchronisés, jamais un diaporama.
  Les plans photographiques sont en mouvement permanent (relief, caméra, lumières), mais ils partent d'images fixes : c'est le point à surveiller, et la raison pour laquelle de vrais clips vidéo restent l'étape suivante.
- Une vue compte à partir de 5 secondes ; une vidéo doit atteindre 1 000 vues « Pour toi » pour être prise en compte.
- Sources : https://support.tiktok.com/pl/business-and-creator/creator-rewards-program/creator-rewards-program ,
  https://newsroom.tiktok.com/introducing-the-new-creator-rewards-program/?lang=en

## Pourquoi le bot ne publie pas lui-même

L'API « Content Posting » de TikTok met les vidéos en **privé** tant que l'application n'est pas auditée par TikTok (et limite à 5 comptes) :
https://developers.tiktok.com/docs/en/content-sharing-guidelines/ . Il faut créer une app développeur, passer l'audit, puis autoriser le compte.
Possible plus tard si tu le veux ; d'ici là, le bouton « Publier », c'est toi.

## Des épisodes écrits pour être regardés jusqu'au bout

Les épisodes 4 à 12 de la ligne 13 sont écrits d'avance dans `textes/ligne13/epNN.txt` ; le studio les prend avant Ollama
(`STUDIO_TEXTES=0` pour revenir à Ollama). Chaque texte suit les mêmes règles, vérifiées par les tests :

- **une phrase choc dès la première image** (`choc` dans `bible.json`, dix mots au plus, les mots entre astérisques en couleur) : elle
  est entière à l'écran dès la première image, à la place du grand titre, sur l'image la plus intrigante de l'épisode (`ouverture`), en
  pleine lumière. Elle reste le temps que la voix dise l'accroche (sept secondes au plus), puis les sous-titres reprennent. Les courbes de TikTok montraient que
  la plupart des spectateurs partaient à la première seconde, devant le titre. `STUDIO_CHOC=0` revient à l'ancien titre d'ouverture ;
  un épisode sans `choc` garde aussi le titre ;
- **l'accroche d'abord**, mot pour mot celle de la légende, puis **un rappel en une phrase** (métro de nuit, ligne 13, station fantôme) :
  celui qui tombe sur l'épisode 7 sans avoir vu les autres comprend en dix secondes, et les mots que les gens cherchent sont dits tôt ;
- **80 à 98 mots en format court** (`textes/ligne13/court/`, 38 à 41 secondes mesurées avec la vraie voix, carte de fin comprise), **150 à 170 mots en format long**
  (`textes/ligne13/`, 65 à 75 secondes) ; phrases de 19 mots au plus, une information par phrase ; les deux versions ont la même accroche et la même dernière phrase ;
- **une image par révélation** : les mots du texte appellent les plans (le mur, le journal, la lanterne, la photo), et rien n'est montré avant
  que Malik le voie (la femme du quai n'apparaît qu'à la dernière phrase de l'épisode 4) ;
- **le suspens coupé juste avant la réponse**, et la phrase qui l'annonce nomme celui qui parle pour que la bonne voix la dise ;
- **une question courte** (`question` dans `bible.json`) posée sur la carte de fin et dans la légende : « Tu la prends, la lanterne ? ».

Pour écrire les tiens : un fichier `textes/<serie>/epNN.txt`, une seule ligne ou plusieurs, sans guillemets ; la première phrase doit être
l'`accroche` de `bible.json`. `python3 -m pytest tests/test_revenus.py -q` dit ce qui cloche.

## Ajouter ou corriger des histoires

`bible.json` : chaque série a `titre`, `palette` (3 couleurs), `ambiance`, `narrateur`, `univers`, `hashtags`, `episodes` (liste de `accroche`, `beats`, `suspens`, `question` si tu veux une question sur la carte de fin, `choc` et `ouverture` pour la phrase et l'image de la première seconde).
Quand les 12 épisodes d'une série sont épuisés, Ollama écrit une saison suivante dans `revenus/donnees/tiktok/saisons.json` (2 épisodes avant la fin, puis à la demande), sauf pour les séries marquées `"saison_unique": true`.
Un épisode de cette saison écrite par Ollama peut être repris à la main : `"reecrits": {"17": {...}}` dans la série (mêmes champs qu'un
épisode) remplace la graine d'Ollama au même numéro, et `textes/<série>/ep17.txt` (long) et `court/ep17.txt` (40 s) donnent le texte dit.
L'épisode 17 de la ligne 13 est repris ainsi (il ouvre sur le clip de la femme du quai).
## Si un épisode sort avec la mauvaise voix ou sans les images

Le timer fabrique l'épisode avec le code présent sur le serveur à 17:30 UTC. Si le serveur n'a pas reçu la dernière version,
l'épisode sort avec les anciens décors dessinés ; si la voix d'homme n'a pas été installée (`studio.py voix`), une voix de femme la remplace.
Quand cela arrive avec une version à jour, le bot le dit dans un message Telegram « à corriger avant de publier », juste après la vidéo.

Remettre le serveur d'aplomb et refaire l'épisode, sans en sauter un :

```
cd ~/agent-ia && curl -sL https://github.com/2v5smkg85n-debug/agent-ia/archive/refs/heads/main.tar.gz | tar xz --strip-components=1 agent-ia-main/revenus/tiktok agent-ia-main/tests/test_revenus.py && python3 revenus/tiktok/studio.py voix && python3 revenus/tiktok/studio.py test && python3 revenus/tiktok/studio.py refaire
```

Sur le serveur, le studio se met à jour par cette archive et non par `git pull` : le dossier `~/agent-ia` contient le bot de trading avec des fichiers
modifiés sur place, que git refuserait de fusionner. La ligne ci-dessus ne remplace que `revenus/tiktok` et `tests/test_revenus.py` ; elle ne touche
ni au bot, ni à `revenus/donnees` (état des séries, voix installées, vidéos).

`test` doit afficher `OK voix du narrateur (Supertonic)` et `OK plans photographiques de « Le Veilleur de la ligne 13 » : 24 images`.

Si Ollama est indisponible, l'épisode du jour est un « texte de secours » court (accroche + étapes + suspens), signalé dans la légende : à republier plus tard si tu veux la version longue.
