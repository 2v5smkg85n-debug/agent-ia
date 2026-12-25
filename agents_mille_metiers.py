#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agents_mille_metiers.py — le catalogue des 1000 metiers et la mesure propre a chacun (6/12/2026).

Un agent = un metier = une question. Aucun n'appelle de modele d'IA : chaque metier est un calcul sur les bougies
publiques de Kraken (ou, pour les controleurs du bot, sur le journal du bot lu en lecture seule).
Les familles ne servent qu'au rangement. `catalogue()` rend les 1000 fiches ; `mesurer()` rend les cas d'un agent
(un cas = une situation passee ou la question s'est posee, avec son resultat chiffre).
Ce fichier ne lit aucun fichier du bot en ecriture et ne contacte aucun serveur.
"""
import calendar
import hashlib
import json
import os
import random
import re
import time

import agents_mille_calculs as K

# Cryptos du bot (MARCHES_PAPER de paper_trading.py) negociables sur Revolut X (prix_revolut.negociable) et cotees en
# dollars chez Kraken. Liste figee ici pour ne pas importer le bot ; un test verifie qu'elle suit le depot.
PAIRES = [
    ("BTCUSDT", "Bitcoin"), ("ETHUSDT", "Ethereum"), ("SOLUSDT", "Solana"), ("BNBUSDT", "BNB"), ("XRPUSDT", "XRP"),
    ("LDOUSDT", "Lido DAO"), ("AAVEUSDT", "Aave"), ("UNIUSDT", "Uniswap"), ("PENDLEUSDT", "Pendle"),
    ("ARBUSDT", "Arbitrum"), ("DOGEUSDT", "Dogecoin"), ("AVAXUSDT", "Avalanche"), ("LINKUSDT", "Chainlink"),
    ("OPUSDT", "Optimism"), ("INJUSDT", "Injective"), ("NEARUSDT", "NEAR Protocol"), ("FETUSDT", "Fetch.ai"),
    ("RNDRUSDT", "Render"), ("SUIUSDT", "Sui"), ("APTUSDT", "Aptos"), ("SEIUSDT", "Sei"), ("TIAUSDT", "Celestia"),
    ("WIFUSDT", "dogwifhat"), ("ATOMUSDT", "Cosmos"), ("DOTUSDT", "Polkadot"), ("ADAUSDT", "Cardano"),
    ("TRXUSDT", "TRON"), ("LTCUSDT", "Litecoin"), ("ALGOUSDT", "Algorand"), ("ICPUSDT", "Internet Computer"),
    ("ETCUSDT", "Ethereum Classic"), ("XLMUSDT", "Stellar"),
]
NOMS = dict(PAIRES)
BTC, ETH = "BTCUSDT", "ETHUSDT"
INTERVALLES = {60: "1h", 240: "4h", 1440: "1d"}
NOM_ITV = {60: "1 heure", 240: "4 heures", 1440: "1 jour"}

FAMILLES = [
    ("crypto", "Spécialistes d'une crypto"),
    ("indicateur", "Gardiens d'un indicateur"),
    ("bougie", "Lecteurs d'une figure de bougies"),
    ("horloge", "Horlogers"),
    ("lien", "Veilleurs d'un lien entre cryptos"),
    ("risque", "Régleurs de risque"),
    ("bot", "Contrôleurs du bot"),
    ("meteo", "Météo du marché"),
    ("scenario", "Scénaristes"),
    ("bureau", "Bureau des réunions"),
]
NOM_FAMILLE = dict(FAMILLES)
EFFECTIFS = {"crypto": 160, "indicateur": 100, "bougie": 100, "horloge": 50, "lien": 90, "risque": 100, "bot": 80,
             "meteo": 40, "scenario": 240, "bureau": 40}

# Point connu a etudier : part des sorties par stop avant le 11/11/2026 et depuis le 26/11/2026.
DATE_AVANT = calendar.timegm((2026, 11, 11, 0, 0, 0))
DATE_DEPUIS = calendar.timegm((2026, 11, 26, 0, 0, 0))


def duree(bougies, itv):
    minutes = bougies * itv
    if minutes % 1440 == 0:
        j = minutes // 1440
        return "1 jour" if j == 1 else f"{j} jours"
    h = minutes // 60
    return "1 heure" if h == 1 else f"{h} heures"


def _pct(x):
    return (f"{x:g}").replace(".", ",")


# ------------------------------------------------------------------ definitions par famille
INDICATEURS = [
    ("rsi14_sous_30", "RSI 14 sous 30", "le RSI 14 passe sous 30", "achat"),
    ("rsi14_sur_70", "RSI 14 au-dessus de 70", "le RSI 14 passe au-dessus de 70", "eviter"),
    ("rsi7_sous_20", "RSI 7 sous 20", "le RSI 7 passe sous 20", "achat"),
    ("rsi14_ressort_30", "RSI 14 qui ressort de la zone basse", "le RSI 14 repasse au-dessus de 30", "achat"),
    ("macd_haussier", "croisement haussier du MACD", "le MACD croise à la hausse", "achat"),
    ("macd_baissier", "croisement baissier du MACD", "le MACD croise à la baisse", "eviter"),
    ("prix_sur_sma20", "prix qui repasse au-dessus de sa moyenne 20", "le prix repasse au-dessus de sa moyenne 20", "achat"),
    ("croix_doree", "croix dorée", "la moyenne 20 passe au-dessus de la moyenne 50", "achat"),
    ("croix_mort", "croix de la mort", "la moyenne 20 passe sous la moyenne 50", "eviter"),
    ("ema9_sur_ema21", "croisement des moyennes rapides 9 et 21", "la moyenne rapide 9 passe au-dessus de la moyenne rapide 21", "achat"),
    ("boll_sous_basse", "bande basse de Bollinger", "le prix clôture sous la bande basse de Bollinger", "achat"),
    ("boll_sur_haute", "bande haute de Bollinger", "le prix clôture au-dessus de la bande haute de Bollinger", "eviter"),
    ("stoch_ressort_20", "stochastique qui ressort de la zone basse", "le stochastique repasse au-dessus de 20", "achat"),
    ("cci_sous_100", "CCI sous −100", "le CCI passe sous −100", "achat"),
    ("cci_sur_100", "CCI au-dessus de +100", "le CCI passe au-dessus de +100", "eviter"),
    ("adx_fort_haussier", "ADX fort en tendance haussière", "l'ADX passe au-dessus de 25 en tendance haussière", "achat"),
    ("donchian_haut_20", "cassure du plus haut de 20 bougies", "le prix clôture au-dessus du plus haut des 20 bougies précédentes", "achat"),
    ("donchian_bas_20", "cassure du plus bas de 20 bougies", "le prix clôture sous le plus bas des 20 bougies précédentes", "eviter"),
    ("mfi_sous_20", "indice des flux d'argent sous 20", "l'indice des flux d'argent (MFI) passe sous 20", "achat"),
    ("boll_compression", "resserrement des bandes de Bollinger", "les bandes de Bollinger sont au plus serré depuis 100 bougies", "achat"),
]
HORIZONS_IND = [(60, 4), (60, 12), (60, 24), (240, 12), (1440, 5)]
# 13/12/2026 : pour les indicateurs d'achat, les trois horizons en bougies d'une heure (aucune regle d'achat d'une
# heure ne couvre les frais : mouvement median proche de zero) laissent la place a trois tenues en bougies d'un jour.
HORIZONS_IND_ACHAT = [(1440, 7), (1440, 14), (1440, 28), (240, 12), (1440, 5)]

FIGURES = [
    ("marteau", "du marteau", "marteau", "achat"),
    ("marteau_inverse", "du marteau inversé", "marteau inversé", "achat"),
    ("doji", "du doji", "doji", "neutre"),
    ("doji_libellule", "du doji libellule", "doji libellule", "achat"),
    ("doji_tombale", "du doji pierre tombale", "doji pierre tombale", "eviter"),
    ("toupie", "de la toupie", "toupie", "neutre"),
    ("marubozu_vert", "du marubozu vert", "marubozu vert", "achat"),
    ("marubozu_rouge", "du marubozu rouge", "marubozu rouge", "eviter"),
    ("avalement_haussier", "de l'avalement haussier", "avalement haussier", "achat"),
    ("avalement_baissier", "de l'avalement baissier", "avalement baissier", "eviter"),
    ("harami_haussier", "du harami haussier", "harami haussier", "achat"),
    ("harami_baissier", "du harami baissier", "harami baissier", "eviter"),
    ("ligne_percante", "de la ligne perçante", "ligne perçante", "achat"),
    ("nuage_noir", "du nuage noir", "nuage noir", "eviter"),
    ("etoile_matin", "de l'étoile du matin", "étoile du matin", "achat"),
    ("etoile_soir", "de l'étoile du soir", "étoile du soir", "eviter"),
    ("trois_soldats", "des trois soldats blancs", "trois soldats blancs", "achat"),
    ("trois_corbeaux", "des trois corbeaux noirs", "trois corbeaux noirs", "eviter"),
    ("pince_basse", "de la pince basse", "pince basse", "achat"),
    ("pince_haute", "de la pince haute", "pince haute", "eviter"),
    ("bougie_interieure", "de la bougie intérieure", "bougie intérieure", "neutre"),
    ("exterieure_verte", "de la bougie englobante verte", "bougie englobante verte", "achat"),
    ("exterieure_rouge", "de la bougie englobante rouge", "bougie englobante rouge", "eviter"),
    ("grande_verte", "de la grande bougie verte", "grande bougie verte", "achat"),
    ("grande_rouge", "de la grande bougie rouge", "grande bougie rouge", "eviter"),
]
HORIZONS_FIG = [(60, 12), (240, 6)]
HORIZONS_FIG_ACHAT = [(1440, 7), (240, 6)]      # 13/12/2026 : meme raison que pour les indicateurs

# (code, nom pour l'intitule, « apres ... », source, parametres)
SCENARIOS_1H = [
    ("chute_3_1h", "la chute de 3 % en 1 heure", "une chute d'au moins 3 % en 1 heure", "scn", {"ev": "chute", "a": 3, "b": 1}),
    ("chute_5_4h", "la chute de 5 % en 4 heures", "une chute d'au moins 5 % en 4 heures", "scn", {"ev": "chute", "a": 5, "b": 4}),
    ("chute_8_24h", "la chute de 8 % en 24 heures", "une chute d'au moins 8 % en 24 heures", "scn", {"ev": "chute", "a": 8, "b": 24}),
    ("chute_12_72h", "la chute de 12 % en 3 jours", "une chute d'au moins 12 % en 3 jours", "scn", {"ev": "chute", "a": 12, "b": 72}),
    ("hausse_3_1h", "la hausse de 3 % en 1 heure", "une hausse d'au moins 3 % en 1 heure", "scn", {"ev": "hausse", "a": 3, "b": 1}),
    ("hausse_5_4h", "la hausse de 5 % en 4 heures", "une hausse d'au moins 5 % en 4 heures", "scn", {"ev": "hausse", "a": 5, "b": 4}),
    ("hausse_8_24h", "la hausse de 8 % en 24 heures", "une hausse d'au moins 8 % en 24 heures", "scn", {"ev": "hausse", "a": 8, "b": 24}),
    ("hausse_12_72h", "la hausse de 12 % en 3 jours", "une hausse d'au moins 12 % en 3 jours", "scn", {"ev": "hausse", "a": 12, "b": 72}),
    ("rouges_3", "trois heures rouges de suite", "trois bougies rouges d'une heure de suite", "scn", {"ev": "rouges", "a": 3}),
    ("rouges_5", "cinq heures rouges de suite", "cinq bougies rouges d'une heure de suite", "scn", {"ev": "rouges", "a": 5}),
    ("vertes_3", "trois heures vertes de suite", "trois bougies vertes d'une heure de suite", "scn", {"ev": "vertes", "a": 3}),
    ("vertes_5", "cinq heures vertes de suite", "cinq bougies vertes d'une heure de suite", "scn", {"ev": "vertes", "a": 5}),
    ("haut_24h", "le nouveau plus haut de 24 heures", "un nouveau plus haut de 24 heures", "scn", {"ev": "plus_haut", "a": 24}),
    ("haut_7j", "le nouveau plus haut de 7 jours", "un nouveau plus haut de 7 jours", "scn", {"ev": "plus_haut", "a": 168}),
    ("haut_20j", "le nouveau plus haut de 20 jours", "un nouveau plus haut de 20 jours", "scn", {"ev": "plus_haut", "a": 480}),
    ("bas_24h", "le nouveau plus bas de 24 heures", "un nouveau plus bas de 24 heures", "scn", {"ev": "plus_bas", "a": 24}),
    ("bas_7j", "le nouveau plus bas de 7 jours", "un nouveau plus bas de 7 jours", "scn", {"ev": "plus_bas", "a": 168}),
    ("bas_20j", "le nouveau plus bas de 20 jours", "un nouveau plus bas de 20 jours", "scn", {"ev": "plus_bas", "a": 480}),
    ("volume_vert_x3", "le gros volume acheteur", "une heure verte avec un volume au moins 3 fois plus fort que d'habitude", "scn", {"ev": "volume_vert", "a": 3}),
    ("volume_rouge_x3", "le gros volume vendeur", "une heure rouge avec un volume au moins 3 fois plus fort que d'habitude", "scn", {"ev": "volume_rouge", "a": 3}),
    ("volume_x5", "le volume exceptionnel", "une heure avec un volume au moins 5 fois plus fort que d'habitude", "scn", {"ev": "volume_fort", "a": 5}),
    ("volume_calme", "le calme plat", "une heure avec un volume tombé sous 30 % de l'habitude", "scn", {"ev": "volume_calme", "a": 0.3}),
    ("geante_verte", "la bougie géante verte", "une heure verte au moins 3 fois plus ample que d'habitude", "scn", {"ev": "bougie_geante_verte", "a": 3}),
    ("geante_rouge", "la bougie géante rouge", "une heure rouge au moins 3 fois plus ample que d'habitude", "scn", {"ev": "bougie_geante_rouge", "a": 3}),
    ("compression_12h", "la compression", "les 12 heures les plus étroites depuis 7 jours", "scn", {"ev": "compression", "a": 12, "b": 168}),
    ("meche_basse_2", "le rejet par le bas", "une bougie avec une mèche basse d'au moins 2 %", "scn", {"ev": "meche_basse", "a": 2}),
    ("meche_haute_2", "le rejet par le haut", "une bougie avec une mèche haute d'au moins 2 %", "scn", {"ev": "meche_haute", "a": 2}),
    ("reprise_v", "la reprise en V", "une chute d'au moins 4 % dont la moitié est reprise en 3 heures", "scn", {"ev": "reprise_en_v", "a": 4}),
    ("fausse_haut", "la fausse cassure par le haut", "un plus haut de 24 heures dépassé puis reperdu en moins de 3 heures", "scn", {"ev": "fausse_cassure_haut", "a": 24}),
    ("fausse_bas", "la fausse cassure par le bas", "un plus bas de 24 heures enfoncé puis repris en moins de 3 heures", "scn", {"ev": "fausse_cassure_bas", "a": 24}),
    ("sortie_range", "la sortie de couloir", "la sortie par le haut d'un couloir de 24 heures large de moins de 3 %", "scn", {"ev": "sortie_de_range", "a": 24, "b": 3}),
    ("repli_moyenne", "le repli sur la moyenne", "un repli jusqu'à la moyenne 20 dans une tendance haussière", "scn", {"ev": "repli_sur_moyenne"}),
    ("chute_generale", "la chute générale", "une heure où au moins 8 cryptos sur 10 perdent 1 % ou plus", "mar", {"ev": "chute_generale"}),
    ("hausse_generale", "la hausse générale", "une heure où au moins 8 cryptos sur 10 gagnent 1 % ou plus", "mar", {"ev": "hausse_generale"}),
    ("btc_chute_2", "la glissade de Bitcoin", "une chute de Bitcoin d'au moins 2 % en 1 heure (achat des autres cryptos)", "mar", {"ev": "btc_chute", "a": 2}),
    ("btc_haut_7j", "le sommet de Bitcoin", "un nouveau plus haut de 7 jours de Bitcoin (achat des autres cryptos)", "mar", {"ev": "btc_plus_haut", "a": 168}),
    ("decrochage_btc", "le décrochage face à Bitcoin", "24 heures où la crypto fait au moins 5 points de moins que Bitcoin", "rel", {"a": -5, "b": 24}),
    ("avance_btc", "l'avance sur Bitcoin", "24 heures où la crypto fait au moins 5 points de mieux que Bitcoin", "rel", {"a": 5, "b": 24}),
    ("gap_weekend", "le week-end en baisse", "un week-end en baisse d'au moins 3 % (achat le dimanche à 22 h UTC)", "scn", {"ev": "gap_weekend", "a": 3}),
    ("rsi_creux_tendance", "le creux dans une tendance", "un RSI 14 passé sous 25 alors que le prix reste au-dessus de sa moyenne 200", "scn", {"ev": "rsi_bas_en_tendance", "a": 25, "b": 200}),
]
SCENARIOS_1J = [
    ("jour_chute_7", "la journée à −7 %", "une journée en baisse d'au moins 7 %", "scn", {"ev": "chute", "a": 7, "b": 1}),
    ("jour_chute_12", "la journée à −12 %", "une journée en baisse d'au moins 12 %", "scn", {"ev": "chute", "a": 12, "b": 1}),
    ("jour_hausse_7", "la journée à +7 %", "une journée en hausse d'au moins 7 %", "scn", {"ev": "hausse", "a": 7, "b": 1}),
    ("jour_hausse_12", "la journée à +12 %", "une journée en hausse d'au moins 12 %", "scn", {"ev": "hausse", "a": 12, "b": 1}),
    ("jours_rouges_3", "trois jours rouges de suite", "trois jours rouges de suite", "scn", {"ev": "rouges", "a": 3}),
    ("jours_rouges_5", "cinq jours rouges de suite", "cinq jours rouges de suite", "scn", {"ev": "rouges", "a": 5}),
    ("jours_verts_3", "trois jours verts de suite", "trois jours verts de suite", "scn", {"ev": "vertes", "a": 3}),
    ("jours_verts_5", "cinq jours verts de suite", "cinq jours verts de suite", "scn", {"ev": "vertes", "a": 5}),
    ("haut_30j", "le nouveau plus haut de 30 jours", "un nouveau plus haut de 30 jours", "scn", {"ev": "plus_haut", "a": 30}),
    ("haut_90j", "le nouveau plus haut de 90 jours", "un nouveau plus haut de 90 jours", "scn", {"ev": "plus_haut", "a": 90}),
    ("bas_30j", "le nouveau plus bas de 30 jours", "un nouveau plus bas de 30 jours", "scn", {"ev": "plus_bas", "a": 30}),
    ("bas_90j", "le nouveau plus bas de 90 jours", "un nouveau plus bas de 90 jours", "scn", {"ev": "plus_bas", "a": 90}),
    ("jour_volume_x3", "la journée de gros volume", "une journée avec un volume au moins 3 fois plus fort que d'habitude", "scn", {"ev": "volume_fort", "a": 3, "b": 20}),
    ("semaine_chute_20", "la semaine à −20 %", "une baisse d'au moins 20 % en 7 jours", "scn", {"ev": "chute", "a": 20, "b": 7}),
    ("semaine_hausse_20", "la semaine à +20 %", "une hausse d'au moins 20 % en 7 jours", "scn", {"ev": "hausse", "a": 20, "b": 7}),
    ("mois_chute_35", "le mois à −35 %", "une baisse d'au moins 35 % en 30 jours", "scn", {"ev": "chute", "a": 35, "b": 30}),
    # 13/12/2026 : la regle « hausse_hebdo » du bot, toutes cryptos reunies, prend la place du « mois a +50 % »
    # (sa version extreme, trop rare pour etre jugee).
    ("hausse_28j", "la hausse sur 28 jours", "une clôture journalière au-dessus de celle d'il y a 28 jours (la règle « hausse_hebdo » du bot, sans son stop)", "scn", {"ev": "en_hausse", "a": 0, "b": 28}),
    ("retour_sur_ma50", "le retour au-dessus de la moyenne 50 jours", "une clôture repassée au-dessus de la moyenne 50 jours", "scn", {"ev": "prix_sur_moyenne", "a": 50}),
    ("passage_sous_ma50", "le passage sous la moyenne 50 jours", "une clôture passée sous la moyenne 50 jours", "scn", {"ev": "prix_sous_moyenne", "a": 50}),
    ("rsi_jour_30", "le RSI journalier sous 30", "un RSI 14 journalier passé sous 30", "scn", {"ev": "rsi_sous", "a": 30}),
]
HORIZONS_SCN_1H = [4, 12, 24, 48]
HORIZONS_SCN_1J = [1, 3, 7, 14]

# ---------------------------------------------------------------- 13/12/2026 : les 160 scenaristes d'une heure remplaces
# Mesure sur huit ans : 289 regles d'achat en bougies d'une heure, mouvement median avant frais proche de zero, une seule
# positive apres 1,60 % de frais. Leurs 160 places de scenaristes vont a des questions qui peuvent couvrir les frais :
# tenues longues en bougies d'un jour, achat par ordre limite, accord de plusieurs signaux, donnees des contrats a terme,
# classement dans un univers large (cryptos retirees de la cote comprises).
HORIZON_LONG_1J = 28
SCENARIOS_1J_NOUVEAUX = [
    ("haut_180j", "le nouveau plus haut de 180 jours", "un nouveau plus haut de 180 jours", "scn", {"ev": "plus_haut", "a": 180}),
    ("haut_365j", "le nouveau plus haut d'un an", "un nouveau plus haut de 365 jours", "scn", {"ev": "plus_haut", "a": 365}),
    ("haut_55j", "le nouveau plus haut de 55 jours", "un nouveau plus haut de 55 jours", "scn", {"ev": "plus_haut", "a": 55}),
    ("hausse_14j", "la hausse sur 14 jours", "une clôture journalière au-dessus de celle d'il y a 14 jours", "scn", {"ev": "en_hausse", "a": 0, "b": 14}),
    ("hausse_60j", "la hausse sur 60 jours", "une clôture journalière au-dessus de celle d'il y a 60 jours", "scn", {"ev": "en_hausse", "a": 0, "b": 60}),
    ("hausse_90j", "la hausse sur 90 jours", "une clôture journalière au-dessus de celle d'il y a 90 jours", "scn", {"ev": "en_hausse", "a": 0, "b": 90}),
    ("hausse_28j_forte", "la forte hausse sur 28 jours", "une clôture journalière au moins 20 % au-dessus de celle d'il y a 28 jours", "scn", {"ev": "en_hausse", "a": 20, "b": 28}),
    ("double_hausse", "la double hausse", "une clôture journalière au-dessus de celle d'il y a 7 jours et de celle d'il y a 28 jours", "scn", {"ev": "double_hausse", "a": 7, "b": 28}),
    ("sur_ma200", "la tendance longue", "une clôture journalière au-dessus de la moyenne 200 jours", "scn", {"ev": "sur_moyenne", "a": 200}),
    ("retour_sur_ma200", "le retour au-dessus de la moyenne 200 jours", "une clôture repassée au-dessus de la moyenne 200 jours", "scn", {"ev": "prix_sur_moyenne", "a": 200}),
    ("croix_50_200", "la croix dorée longue", "le passage de la moyenne 50 jours au-dessus de la moyenne 200 jours", "scn", {"ev": "croix_moyennes", "a": 50, "b": 200}),
    ("bas_180j", "le nouveau plus bas de 180 jours", "un nouveau plus bas de 180 jours", "scn", {"ev": "plus_bas", "a": 180}),
]
HORIZONS_SCN_NOUVEAUX = [3, 7, 14, 28]
# Regles rejouees avec un achat par ordre limite (frais 1,20 % au lieu de 1,60 %, mais l'ordre n'est pas toujours servi)
REGLES_LIMITE = [
    ("hausse_28j", "la hausse sur 28 jours", "une clôture journalière au-dessus de celle d'il y a 28 jours", {"ev": "en_hausse", "a": 0, "b": 28}),
    ("hausse_60j", "la hausse sur 60 jours", "une clôture journalière au-dessus de celle d'il y a 60 jours", {"ev": "en_hausse", "a": 0, "b": 60}),
    ("haut_30j", "le nouveau plus haut de 30 jours", "un nouveau plus haut de 30 jours", {"ev": "plus_haut", "a": 30}),
    ("haut_90j", "le nouveau plus haut de 90 jours", "un nouveau plus haut de 90 jours", {"ev": "plus_haut", "a": 90}),
    ("haut_180j", "le nouveau plus haut de 180 jours", "un nouveau plus haut de 180 jours", {"ev": "plus_haut", "a": 180}),
    ("retour_sur_ma50", "le retour au-dessus de la moyenne 50 jours", "une clôture repassée au-dessus de la moyenne 50 jours", {"ev": "prix_sur_moyenne", "a": 50}),
    ("semaine_hausse_20", "la semaine à +20 %", "une hausse d'au moins 20 % en 7 jours", {"ev": "hausse", "a": 20, "b": 7}),
    ("jour_chute_7", "la journée à −7 %", "une journée en baisse d'au moins 7 %", {"ev": "chute", "a": 7, "b": 1}),
]
DECOTES_LIMITE = [0, 1, 2]
HORIZONS_LIMITE = [7, 14]
ACCORDS = [(3, 7), (3, 14), (4, 7), (4, 14), (4, 28), (5, 7), (5, 14), (5, 28)]       # (signaux sur 5, jours de tenue)
# Contrats a terme de Kraken (Bitcoin) : positions ouvertes (depuis mars 2023) et financement (un an d'historique).
# (code, nom, « quand ... », parametres, cibles, horizons, sens)
EXTERNES = [
    ("oi_hausse_0", "la hausse des positions ouvertes", "les positions ouvertes sur le contrat Bitcoin de Kraken ont monté en 7 jours",
     {"ev": "oi_var", "a": 0, "b": 7}, ("btc", "panier"), (3, 7, 14), "achat"),
    ("oi_hausse_5", "la hausse de 5 % des positions ouvertes", "les positions ouvertes sur le contrat Bitcoin de Kraken ont monté d'au moins 5 % en 7 jours",
     {"ev": "oi_var", "a": 5, "b": 7}, ("btc", "panier"), (3, 7, 14), "achat"),
    ("oi_hausse_10", "la hausse de 10 % des positions ouvertes", "les positions ouvertes sur le contrat Bitcoin de Kraken ont monté d'au moins 10 % en 7 jours",
     {"ev": "oi_var", "a": 10, "b": 7}, ("btc", "panier"), (3, 7, 14), "achat"),
    ("oi_baisse_5", "la baisse de 5 % des positions ouvertes", "les positions ouvertes sur le contrat Bitcoin de Kraken ont baissé d'au moins 5 % en 7 jours",
     {"ev": "oi_var", "a": -5, "b": 7}, ("panier",), (7, 14), "eviter"),
    ("fin_negatif", "le financement négatif", "le financement moyen du contrat Bitcoin de Kraken est négatif sur 7 jours (les vendeurs paient)",
     {"ev": "fin_moy", "a": 0, "b": 7}, ("panier",), (3, 7), "achat"),
    ("fin_eleve", "le financement élevé", "le financement moyen du contrat Bitcoin de Kraken dépasse 0,001 % par heure sur 7 jours (les acheteurs paient cher)",
     {"ev": "fin_moy", "a": 0.001, "b": 7}, ("panier",), (7, 14), "eviter"),
]
# Classements : (critere, nom, « les N cryptos ... », jours)
CRITERES_RANG = {
    "elan": ("l'élan", "les plus fortes"),
    "elan_saute": ("l'élan sans la dernière semaine", "les plus fortes en ignorant les 7 derniers jours"),
    "pres_sommet": ("la proximité du sommet", "les plus proches de leur plus haut"),
    "volume_monte": ("le volume qui monte", "celles dont le volume de 7 jours a le plus monté par rapport à l'habitude"),
    "calme": ("le calme", "les moins agitées"),
}
RANGS_32 = ([("elan", L, N, h) for L in (7, 14, 28, 60, 90) for N in (3, 5) for h in (7, 14)]
            + [(c, L, N, 7) for c, L in (("elan_saute", 28), ("pres_sommet", 90), ("volume_monte", 28), ("calme", 28)) for N in (3, 5)])
UNIVERS_LARGE = 50          # les 50 cryptos les plus echangees chez Kraken a la date du classement
RANGS_LARGES = [(L, N) for L in (7, 28, 90) for N in (5, 10)]

PAIRES_COUSINES = [
    (ETH, "SOLUSDT"), (ETH, "LDOUSDT"), (ETH, "ARBUSDT"), (ETH, "OPUSDT"), (ETH, "ETCUSDT"), (ETH, "LINKUSDT"),
    (ETH, "AAVEUSDT"), (ETH, "UNIUSDT"), (ETH, "PENDLEUSDT"), ("SOLUSDT", "WIFUSDT"), ("SOLUSDT", "SUIUSDT"),
    ("SOLUSDT", "APTUSDT"), ("SOLUSDT", "SEIUSDT"), ("SOLUSDT", "AVAXUSDT"), ("SOLUSDT", "NEARUSDT"),
    ("SUIUSDT", "APTUSDT"), ("ARBUSDT", "OPUSDT"), ("OPUSDT", "ARBUSDT"), ("AAVEUSDT", "UNIUSDT"),
    ("UNIUSDT", "AAVEUSDT"), ("XRPUSDT", "XLMUSDT"), ("XLMUSDT", "XRPUSDT"), ("ADAUSDT", "DOTUSDT"),
    ("DOTUSDT", "ADAUSDT"), ("LTCUSDT", "ETCUSDT"), ("ATOMUSDT", "TIAUSDT"), ("FETUSDT", "RNDRUSDT"),
    ("DOGEUSDT", "WIFUSDT"),
]

# Aucune session ne dure 4 heures : elle ferait double emploi avec l'horloger de son heure de depart.
SESSIONS = [("asie", "la session d'Asie", 0, 8), ("europe", "la matinée d'Europe", 8, 5),
            ("chevauchement", "le chevauchement Europe–États-Unis", 13, 3),
            ("etats_unis", "l'après-midi des États-Unis", 16, 5), ("soiree", "la soirée", 21, 3)]
JOURS = ["dimanche", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi"]

# Couches de l'entonnoir du bot (vetos de paper_trading.py + couches protegees de entonnoir.py + modules).
COUCHES = ["volatilite", "tradingview", "trader_pro", "sous_agents", "social_gate", "sentiment_gate", "score_min",
           "resistance", "professeurs", "poids_strat", "ml_filtre", "meta_ia_correlation", "meta_ia_confiance",
           "meta_ia", "maitres", "macro_gate", "intel_diversification", "correlation", "cooldown_sl", "cooldown",
           "confluence_htf", "bougies", "apprentissage", "anti_corr", "agents_consensus", "plugin", "plafond_creux",
           "liquidite_plancher", "flash", "circuit_breaker", "max_positions", "blacklist", "registre", "revolut_x",
           "casier", "porte", "protection_capital", "stagger", "montant_min", "anti_gap"]
STRATEGIES = ["ia_autonome", "rsi_oversold", "pattern_reversal", "volume_spike", "bollinger_bounce", "divergence_rsi",
              "macd_cross", "vwap_bounce", "momentum", "breakout", "hausse_hebdo", "technique", "donchian_breakout",
              "tsmom", "essai_bougies", "scanner_etoile", "consensus_reversion", "backtest-gagnant",
              "ouverture_ia_chat", "manuel"]
# 13/12/2026 : « hausse_hebdo » (la strategie qui ouvre depuis le 10/12) prend la place de « sma_trend », interdite
# d'ouverture par la liste noire de paper_trading.py : son controleur ne pouvait plus recevoir de nouveau trade.
# (code, nom, debuts possibles de la raison de fermeture ecrite par paper_trading.py)
SORTIES = [
    ("sl_exec", "stop exécuté", ("SL-EXEC", "STOP-LOSS", "STOP-FIXE")),
    ("sl_urgence", "stop d'urgence", ("SL-URGENCE",)),
    ("tp", "objectif atteint", ("TP (", "TAKE-PROFIT")),
    ("tp_suivi", "objectif puis stop suiveur", ("TP-SUIVI",)),
    ("tp_conviction", "objectif de haute conviction", ("TP-HAUTE-CONVICTION",)),
    ("barriere_temps", "barrière de temps", ("BARRIERE-TEMPS",)),
    ("sortie_tendance", "sortie de tendance", ("SORTIE-TENDANCE",)),
    ("live_exit", "sortie décidée en cours de route", ("LIVE-EXIT",)),
    ("stop_suiveur", "stop suiveur", ("STOP-SUIVEUR",)),
    ("pattern_sortie", "sortie sur figure de bougies", ("PATTERN-SORTIE",)),
    ("smart_exit", "sortie intelligente", ("SMART-EXIT",)),
    ("cut_stagnation", "coupe pour stagnation", ("CUT-STAGNATION",)),
    ("temps_stale", "sortie au temps sans gain", ("TEMPS-stale",)),
    ("temps_benefice", "sortie au temps avec gain", ("TEMPS+benefice",)),
    ("manuelle", "fermeture manuelle", ("FERMETURE MANUELLE",)),
]
SORTIES_STOP = ("sl_exec", "sl_urgence")

# (code, intitule, condition en clair, cible, jours, sens, fin de question)
METEO = [
    ("btc_sur_ma50", "Bitcoin au-dessus de sa moyenne 50 jours", "Bitcoin est au-dessus de sa moyenne 50 jours", "rend", 7, 1),
    ("btc_sous_ma50", "Bitcoin sous sa moyenne 50 jours", "Bitcoin est sous sa moyenne 50 jours", "rend", 7, -1),
    ("btc_sur_ma200", "Bitcoin au-dessus de sa moyenne 200 jours", "Bitcoin est au-dessus de sa moyenne 200 jours", "rend", 7, 1),
    ("btc_sous_ma200", "Bitcoin sous sa moyenne 200 jours", "Bitcoin est sous sa moyenne 200 jours", "rend", 7, -1),
    ("ma20_monte", "moyenne 20 jours de Bitcoin en hausse", "la moyenne 20 jours de Bitcoin monte depuis 5 jours", "rend", 3, 1),
    ("ma20_baisse", "moyenne 20 jours de Bitcoin en baisse", "la moyenne 20 jours de Bitcoin baisse depuis 5 jours", "rend", 3, -1),
    ("adx_fort", "tendance forte", "l'ADX journalier de Bitcoin dépasse 25", "ampl", 7, 1),
    ("adx_faible", "absence de tendance", "l'ADX journalier de Bitcoin est sous 15", "ampl", 7, -1),
    ("pres_du_sommet", "proximité du sommet de 90 jours", "Bitcoin est à moins de 5 % de son plus haut de 90 jours", "rend", 7, 1),
    ("loin_du_sommet", "éloignement du sommet de 90 jours", "Bitcoin est à plus de 20 % sous son plus haut de 90 jours", "rend", 7, 1),
    ("vol_haute", "volatilité haute", "la volatilité de Bitcoin dépasse 1,5 fois sa moyenne de 100 jours", "agit", 3, 1),
    ("vol_basse", "volatilité basse", "la volatilité de Bitcoin est sous 0,7 fois sa moyenne de 100 jours", "agit", 3, -1),
    ("vol_monte", "volatilité qui monte", "la volatilité de Bitcoin sur 7 jours dépasse 1,5 fois celle sur 28 jours", "rend", 3, -1),
    ("vol_retombe", "volatilité qui retombe", "la volatilité de Bitcoin sur 7 jours est sous 0,7 fois celle sur 28 jours", "ampl", 3, 1),
    ("jour_de_choc", "jour de choc", "le panier de cryptos perd 5 % ou plus dans la journée", "rend", 1, 1),
    ("jour_d_euphorie", "jour d'euphorie", "le panier de cryptos gagne 5 % ou plus dans la journée", "rend", 1, 1),
    ("couloir_etroit", "couloir étroit", "Bitcoin a tenu 7 jours dans un couloir de moins de 6 %", "ampl", 7, 1),
    ("couloir_large", "couloir large", "Bitcoin a parcouru plus de 20 % en 7 jours", "rend", 7, -1),
    ("largeur_forte", "largeur forte", "plus de 7 cryptos sur 10 sont au-dessus de leur moyenne 20 jours", "rend", 7, 1),
    ("largeur_faible", "largeur faible", "moins de 3 cryptos sur 10 sont au-dessus de leur moyenne 20 jours", "rend", 7, 1),
    ("jour_tout_vert", "journée presque toute verte", "plus de 8 cryptos sur 10 montent dans la journée", "rend", 1, 1),
    ("jour_tout_rouge", "journée presque toute rouge", "plus de 8 cryptos sur 10 baissent dans la journée", "rend", 1, 1),
    ("sommets_nombreux", "sommets nombreux", "plus de la moitié des cryptos font un plus haut de 20 jours", "rend", 7, 1),
    ("creux_nombreux", "creux nombreux", "plus de la moitié des cryptos font un plus bas de 20 jours", "rend", 7, 1),
    ("largeur_s_ameliore", "largeur qui s'améliore", "la part des cryptos au-dessus de leur moyenne 20 jours a gagné 30 points en 5 jours", "rend", 7, 1),
    ("largeur_se_degrade", "largeur qui se dégrade", "la part des cryptos au-dessus de leur moyenne 20 jours a perdu 30 points en 5 jours", "rend", 7, -1),
    ("dispersion_forte", "dispersion forte", "les cryptos s'écartent beaucoup les unes des autres dans la journée", "agit", 1, 1),
    ("dispersion_faible", "dispersion faible", "les cryptos bougent presque toutes pareil dans la journée", "agit", 1, -1),
    ("correlation_forte", "corrélation forte à Bitcoin", "les cryptos suivent Bitcoin de très près depuis 20 jours", "rend", 7, -1),
    ("correlation_faible", "corrélation faible à Bitcoin", "les cryptos suivent peu Bitcoin depuis 20 jours", "rend", 7, 1),
    ("btc_devant", "Bitcoin devant les autres", "Bitcoin a fait au moins 5 points de mieux que les autres cryptos en 7 jours", "alts", 7, 1),
    ("autres_devant", "les autres devant Bitcoin", "les autres cryptos ont fait au moins 5 points de mieux que Bitcoin en 7 jours", "alts", 7, 1),
    ("eth_devant", "Ethereum devant Bitcoin", "Ethereum a fait au moins 3 points de mieux que Bitcoin en 7 jours", "rend", 7, 1),
    ("eth_derriere", "Ethereum derrière Bitcoin", "Ethereum a fait au moins 3 points de moins que Bitcoin en 7 jours", "rend", 7, -1),
    ("trois_jours_rouges", "trois jours rouges du marché", "le panier de cryptos vient de baisser 3 jours de suite", "rend", 1, 1),
    ("trois_jours_verts", "trois jours verts du marché", "le panier de cryptos vient de monter 3 jours de suite", "rend", 1, 1),
    ("volume_fort", "volume fort du marché", "le volume du marché dépasse 2 fois sa moyenne de 20 jours", "agit", 1, 1),
    ("volume_faible", "volume faible du marché", "le volume du marché est sous 0,6 fois sa moyenne de 20 jours", "agit", 1, -1),
    ("semaine_euphorique", "semaine de forte hausse", "le panier de cryptos a gagné plus de 15 % en 7 jours", "rend", 7, 1),
    ("semaine_noire", "semaine de forte baisse", "le panier de cryptos a perdu plus de 15 % en 7 jours", "rend", 7, 1),
]
FIN_METEO = {("rend", 1): "le panier de cryptos fait-il mieux que d'habitude", ("rend", -1): "le panier de cryptos fait-il pire que d'habitude",
             ("ampl", 1): "le mouvement du panier est-il plus ample que d'habitude", ("ampl", -1): "le mouvement du panier est-il moins ample que d'habitude",
             ("agit", 1): "les journées sont-elles plus agitées que d'habitude", ("agit", -1): "les journées sont-elles plus calmes que d'habitude",
             ("alts", 1): "les autres cryptos font-elles mieux que Bitcoin"}

# Bureau : (role, controle, intitule, question)
CONTRADICTEURS = [
    ("frais", "Contradicteur des frais", "Chaque proposition gagne-t-elle encore avec des frais majorés d'un quart et un glissement de 0,1 % par ordre ?"),
    ("concentration", "Contradicteur de la crypto unique", "Chaque proposition gagne-t-elle encore quand on retire la crypto qui lui rapporte le plus ?"),
    ("meilleur_jour", "Contradicteur du meilleur jour", "Chaque proposition gagne-t-elle encore quand on retire sa meilleure journée ?"),
    ("extremes", "Contradicteur des coups d'éclat", "Chaque proposition gagne-t-elle encore sans ses 5 % de meilleurs cas ?"),
    ("recent", "Contradicteur du passé récent", "Chaque proposition gagne-t-elle encore sur le dernier tiers de la période ?"),
    ("temoin", "Contradicteur du témoin", "Chaque proposition fait-elle mieux qu'un achat fait n'importe quand ?"),
    ("maree", "Contradicteur de la marée", "Chaque proposition tient-elle encore quand on retire le mouvement de Bitcoin sur la même période ?"),
    ("retard", "Contradicteur du retard", "Chaque proposition gagne-t-elle encore si l'achat est passé une bougie plus tard ?"),
    ("doublon", "Contradicteur des doublons", "Les propositions retenues sont-elles toutes différentes les unes des autres ?"),
    ("liquidite", "Contradicteur des petites cryptos", "Chaque proposition gagne-t-elle encore sur la moitié des cryptos les plus échangées ?"),
]
AUDITEURS = [
    ("nombre_de_cas", "Auditeur du nombre de cas", "Les agents testables ont-ils tous assez de cas en découverte et en validation ?"),
    ("jours_distincts", "Auditeur des jours distincts", "Les cas des agents testables sont-ils étalés sur assez de jours différents ?"),
    ("benjamini_hochberg", "Auditeur des tests multiples", "Reste-t-il des résultats en découverte après la correction de Benjamini-Hochberg ?"),
    ("validation", "Auditeur de la validation", "Les résultats trouvés en découverte se confirment-ils sur la période de validation ?"),
    ("permutations", "Auditeur des tirages au sort", "Chaque proposition bat-elle 95 % des tirages au sort faits sur ses propres journées ?"),
    ("bonferroni", "Auditeur de la correction la plus sévère", "Chaque proposition passe-t-elle aussi la correction de Bonferroni ?"),
    ("persistance", "Auditeur de la persistance", "Chaque proposition a-t-elle été vue positive sur assez de jours différents ?"),
    ("jumeau_aleatoire", "Auditeur du jumeau aléatoire", "Chaque proposition fait-elle mieux que le même nombre d'achats placés au hasard ?"),
    ("fraicheur", "Auditeur de la fraîcheur des données", "Les bougies utilisées sont-elles récentes et complètes pour toutes les cryptos ?"),
    ("suivi", "Auditeur du suivi", "Les propositions déjà transmises tiennent-elles sur les cas arrivés depuis leur transmission ?"),
]
FAMILLES_REUNIES = [f for f, _ in FAMILLES if f != "bureau"]


# ------------------------------------------------------------------ construction du catalogue
def _francais(texte):
    """Contractions et elisions : « de le » devient « du », « de Ethereum » devient « d'Ethereum »."""
    texte = texte.replace(" de les ", " des ").replace(" de le ", " du ").replace(" à les ", " aux ").replace(" à le ", " au ")
    return re.sub(r"\b(d|qu)e (?=[AEIOUÉ])", r"\1'", texte)


def _fiche(liste, famille, intitule, question, genre, nature, **p):
    liste.append({"famille": famille, "intitule": _francais(intitule), "question": _francais(question), "type": genre,
                  "nature": nature, "p": p})


def _q_achat(quand, cible, itv, h):
    return f"Acheter {cible} juste après {quand}, puis revendre {duree(h, itv)} plus tard, rapporte-t-il une fois les frais déduits ?"


# ------------------------------------------------------------------ l'equipe « hausse_hebdo » (25/12/2026)
# Demande : des agents consacres a la seule regle du bot qui gagne au banc. 55 regleurs dont le travail etait fini
# (achats de creux et de cassure d'une heure, frequence des stops courts, achat retarde) changent de metier. Ils rejouent
# la regle exacte du bot sur les bougies d'un jour : cloture au-dessus de celle d'il y a 28 jours, achat a l'ouverture
# suivante, stop a 2 fois l'ecart habituel de 14 jours borne entre 3 % et 30 %, revente apres 7 jours, un essai par
# crypto par 7 jours. Chaque agent change UNE chose (ou regarde UNE condition). Observation seule : aucun droit d'ouvrir.
HEBDO_REF = {"L": 28, "h": 7, "k": 2.0, "atr_n": 14, "sl_min": 3.0, "sl_max": 30.0, "pause": 7}
HEBDO_EMA_J = 84                 # la moyenne lente du bitcoin que regarde la garde de baisse du bot
HEBDO_BASE_STOP = 1.0 / 3.0      # « le stop est-il touche plus d'une fois sur trois ? »
HEBDO_PHRASE = ("la règle « hausse_hebdo » du bot (clôture journalière au-dessus de celle d'il y a 28 jours, achat à l'ouverture "
                "suivante, stop à 2 fois l'écart habituel de 14 jours borné entre 3 % et 30 %, revente après 7 jours)")


def _equipe_hebdo():
    """Les 55 metiers de l'equipe : [(intitule, question, nature, parametres)]. L'ordre ne doit pas changer (un agent
    garde son numero)."""
    E = []
    R = HEBDO_PHRASE

    def gain(nom, quand, v=None, filtre=None):
        E.append((f"Régleur de hausse_hebdo : {nom}",
                  f"Les achats de {R} {quand} rapportent-ils une fois les frais déduits ?" if quand else
                  f"Les achats de {R} rapportent-ils une fois les frais déduits ?",
                  "entree", {"mode": "gain", "v": v or {}, "filtre": filtre or {}}))

    def compare(nom, question, filtre, autre=None, sens=1):
        E.append((f"Régleur de hausse_hebdo : {nom}", question, "constat",
                  {"mode": "compare", "v": {}, "filtre": filtre, "autre": autre or {}, "sens": sens}))

    def paire(nom, changement, v):
        E.append((f"Régleur de hausse_hebdo : {nom}",
                  f"Pour les achats de la règle « hausse_hebdo » du bot, {changement} donne-t-il un meilleur résultat net que "
                  "son réglage actuel (stop à 2 fois l'écart habituel de 14 jours borné entre 3 % et 30 %, revente après 7 jours) ?",
                  "constat", {"mode": "paire", "v": v, "filtre": {}}))

    # --- le bitcoin (9)
    for cote, nom in (("bas", "sous"), ("haut", "au-dessus de")):
        for h in (7, 14):
            gain(f"bitcoin {nom} sa moyenne de {HEBDO_EMA_J} jours, tenue {h} jours",
                 f"faits quand le bitcoin est {nom} sa moyenne de {HEBDO_EMA_J} jours" + ("" if h == 7 else f", tenus {h} jours au lieu de 7,"),
                 {"h": h} if h != 7 else None, {"btc": cote})
    compare(f"sous ou au-dessus de la moyenne de {HEBDO_EMA_J} jours du bitcoin",
            f"Les achats de {R} faits quand le bitcoin est sous sa moyenne de {HEBDO_EMA_J} jours finissent-ils moins bien que ceux "
            "faits quand il est au-dessus ?", {"btc": "bas"}, {"btc": "haut"}, sens=-1)
    gain("bitcoin en hausse sur 28 jours", "faits quand le bitcoin est lui-même en hausse sur 28 jours", None, {"btc_var": "hausse"})
    gain("bitcoin en baisse sur 28 jours", "faits quand le bitcoin est en baisse sur 28 jours", None, {"btc_var": "baisse"})
    gain("bitcoin sous sa moyenne, crypto au-dessus de la sienne",
         f"faits quand le bitcoin est sous sa moyenne de {HEBDO_EMA_J} jours mais que la crypto achetée est au-dessus de la sienne",
         None, {"btc": "bas", "propre": "haut"})
    gain("bitcoin sous sa moyenne, crypto sous la sienne",
         f"faits quand le bitcoin et la crypto achetée sont tous les deux sous leur moyenne de {HEBDO_EMA_J} jours",
         None, {"btc": "bas", "propre": "bas"})
    # --- la duree de tenue (7)
    gain("la règle exacte du bot", "")
    for h in (14, 21, 28):
        gain(f"tenue {h} jours", f"tenus {h} jours au lieu de 7", {"h": h})
    for h in (3, 14, 21):
        paire(f"revente après {h} jours au lieu de 7", f"revendre après {h} jours au lieu de 7", {"h": h})
    # --- le stop (11)
    for k in (1, 1.5, 3, 4):
        paire(f"stop à {_pct(k)} fois l'écart habituel au lieu de 2", f"un stop à {_pct(k)} fois l'écart habituel au lieu de 2", {"k": k})
    paire("sans aucun stop", "ne mettre aucun stop", {"k": None})
    for s in (5, 8):
        paire(f"stop jamais plus près que {s} %", f"un stop jamais plus près que {s} % (au lieu de 3 %)", {"sl_min": float(s)})
    paire("stop jamais plus loin que 20 %", "un stop jamais plus loin que 20 % (au lieu de 30 %)", {"sl_max": 20.0})
    paire("écart habituel mesuré sur 28 jours", "mesurer l'écart habituel sur 28 jours au lieu de 14", {"atr_n": 28})
    paire("stop jugé à la clôture du jour", "un stop qui n'agit que sur une clôture de journée (et non sur une simple mèche)", {"cloture": True})
    paire("stop remonté au prix d'achat", "remonter le stop au prix d'achat dès que le gain atteint une fois le stop", {"be": 1.0})
    # --- la frequence du stop large (4)
    for k in (1, 1.5, 2, 3):
        E.append((f"Régleur de hausse_hebdo : fréquence du stop à {_pct(k)} fois l'écart habituel",
                  f"Pour les achats de la règle « hausse_hebdo » du bot, un stop à {_pct(k)} fois l'écart habituel de 14 jours (borné entre "
                  "3 % et 30 %) est-il touché avant la fin des 7 jours plus d'une fois sur trois ?",
                  "constat", {"mode": "touche", "v": {"k": k}, "filtre": {}}))
    # --- prendre son gain (4)
    for g in (10, 20, 30):
        paire(f"vente dès {g} % de gain", f"vendre dès que le gain atteint {g} %", {"objectif": float(g)})
    paire("stop suiveur à 2 fois l'écart habituel", "un stop qui suit le prix à 2 fois l'écart habituel", {"suiveur": 2.0})
    # --- la force de la hausse (8)
    for a, b in ((0, 10), (10, 25), (25, 50), (50, None)):
        nom = f"hausse de plus de {a} % sur 28 jours" if b is None else f"hausse de {a} à {b} % sur 28 jours"
        gain(nom, f"faits quand la crypto a monté de {'plus de %d' % a if b is None else '%d à %d' % (a, b)} % sur 28 jours", None, {"force": [a, b]})
    for n in (3, 5, 10):
        compare(f"les {n} plus fortes des 32 cryptos",
                f"Parmi les achats de {R}, ceux faits sur une des {n} cryptos du bot les plus fortes sur 28 jours finissent-ils mieux que les autres ?",
                {"rang": n})
    compare("crypto encore en hausse sur 7 jours",
            f"Parmi les achats de {R}, ceux faits quand la crypto monte aussi sur les 7 derniers jours finissent-ils mieux que ceux "
            "faits quand elle recule sur 7 jours ?", {"court": "hausse"}, {"court": "recul"})
    # --- la largeur du marche (5)
    for a, b, nom in ((0, 25, "moins d'un quart"), (25, 50, "entre un quart et la moitié"), (50, 75, "entre la moitié et les trois quarts"),
                      (75, None, "plus des trois quarts")):
        gain(f"{nom} des cryptos en hausse", f"faits quand {nom} des 32 cryptos du bot sont en hausse sur 28 jours", None, {"largeur": [a, b]})
    compare("marché étroit ou marché large",
            f"Les achats de {R} faits quand moins d'un tiers des 32 cryptos du bot sont en hausse sur 28 jours finissent-ils moins bien "
            "que les autres ?", {"largeur": [0, 100.0 / 3.0]}, sens=-1)
    # --- la longueur de la hausse regardee (3)
    for L in (14, 42, 56):
        gain(f"hausse regardée sur {L} jours", f"quand la hausse est regardée sur {L} jours au lieu de 28", {"L": L})
    compare("volume de la semaine au-dessus de l'habitude",
            f"Parmi les achats de {R}, ceux faits quand le volume des 7 derniers jours dépasse celui des 28 derniers jours (en moyenne "
            "par jour) finissent-ils mieux que les autres ?", {"volume": "fort"})
    # --- 52 : fin du premier bloc. Les trois derniers prennent la place des regleurs de l'achat retarde.
    gain("stop calculé sous 8 %", "faits sur une crypto calme (stop calculé sous 8 %)", None, {"stop": [0, 8]})
    gain("stop calculé au-dessus de 15 %", "faits sur une crypto agitée (stop calculé au-dessus de 15 %)", None, {"stop": [15, None]})
    compare("essai qui suit un stop touché",
            f"Un achat de {R} fait sur une crypto dont l'essai précédent a fini par un stop touché finit-il moins bien que les autres ?",
            {"apres_stop": True}, sens=-1)
    assert len(E) == 55, len(E)
    return E


def _construire():
    L = []
    # --- 160 specialistes d'une crypto
    for sym, nom in PAIRES:
        ref = ETH if sym == BTC else BTC
        _fiche(L, "crypto", f"Spécialiste du creux de {nom}",
               f"Acheter {nom} après une chute d'au moins 2 fois son écart habituel en 24 heures, puis revendre 24 heures plus tard, rapporte-t-il une fois les frais déduits ?",
               "evt", "entree", sym=sym, src="scn", ev="chute_atr", a=2, b=6, itv=240, h=6, sens="achat")
        _fiche(L, "crypto", f"Spécialiste de l'élan de {nom}",
               f"Acheter {nom} après une hausse d'au moins 2 fois son écart habituel en 24 heures, puis revendre 24 heures plus tard, rapporte-t-il une fois les frais déduits ?",
               "evt", "entree", sym=sym, src="scn", ev="hausse_atr", a=2, b=6, itv=240, h=6, sens="achat")
        # 13/12/2026 : la regle « hausse_hebdo » du bot, crypto par crypto, a la place de la cassure de 7 jours
        # (que les scenaristes des plus hauts testent deja sur toutes les cryptos).
        _fiche(L, "crypto", f"Spécialiste de la hausse hebdomadaire de {nom}",
               f"Acheter {nom} quand sa clôture journalière est au-dessus de celle d'il y a 28 jours, puis revendre 7 jours plus tard "
               "(la règle « hausse_hebdo » du bot, sans son stop), rapporte-t-il une fois les frais déduits ?",
               "evt", "entree", sym=sym, src="scn", ev="en_hausse", a=0, b=28, itv=1440, h=7, sens="achat")
        # 13/12/2026 : le rang de la crypto parmi les 32 prend la place du volume d'une heure (aucune regle d'achat
        # d'une heure ne couvre les frais).
        _fiche(L, "crypto", f"Spécialiste du rang de {nom}",
               f"Acheter {nom} quand il fait partie des 5 cryptos du bot les plus fortes sur 28 jours, puis revendre 7 jours plus tard, "
               "rapporte-t-il une fois les frais déduits ?",
               "rang", "entree", sym=sym, critere="elan", L=28, N=5, h=7, cote="fort", univers="bot", itv=1440)
        _fiche(L, "crypto", f"Spécialiste de la force de {nom} face à {NOMS[ref]}",
               f"Quand {nom} fait au moins 2 points de mieux que {NOMS[ref]} sur une journée, fait-il encore mieux que {NOMS[ref]} le lendemain ?",
               "force", "constat", sym=sym, ref=ref, seuil=2)
    # --- 100 gardiens d'un indicateur
    for code, nom, quand, sens in INDICATEURS:
        for itv, h in (HORIZONS_IND_ACHAT if sens == "achat" else HORIZONS_IND):
            if sens == "achat":
                q = (f"Acheter une crypto quand {quand} (bougies de {NOM_ITV[itv]}), puis revendre {duree(h, itv)} plus tard, "
                     "rapporte-t-il une fois les frais déduits ?")
            else:
                q = f"Quand {quand} (bougies de {NOM_ITV[itv]}), la période de {duree(h, itv)} qui suit est-elle pire que d'habitude ?"
            _fiche(L, "indicateur", f"Gardien de l'indicateur « {nom} », bougies de {NOM_ITV[itv]}, horizon {duree(h, itv)}", q,
                   "evt", "entree" if sens == "achat" else "constat", src="ind", ev=code, itv=itv, h=h, sens=sens)
    # --- 100 lecteurs d'une figure de bougies
    for code, nom, article, sens in FIGURES:
        for k in range(len(HORIZONS_FIG)):
            for ctx in ("baisse", "hausse"):
                s = sens if sens != "neutre" else ("achat" if ctx == "baisse" else "eviter")
                itv, h = (HORIZONS_FIG_ACHAT if s == "achat" else HORIZONS_FIG)[k]
                if s == "achat":
                    q = (f"Acheter une crypto quand la figure « {article} » apparaît après une {ctx} (bougies de {NOM_ITV[itv]}), "
                         f"puis revendre {duree(h, itv)} plus tard, rapporte-t-il une fois les frais déduits ?")
                else:
                    q = (f"Quand la figure « {article} » apparaît après une {ctx} (bougies de {NOM_ITV[itv]}), la période de "
                         f"{duree(h, itv)} qui suit est-elle pire que d'habitude ?")
                _fiche(L, "bougie", f"Lecteur {nom} après une {ctx}, bougies de {NOM_ITV[itv]}", q,
                       "evt", "entree" if s == "achat" else "constat", src="fig", ev=code, ctx=ctx, itv=itv, h=h, sens=s)
    # --- 50 horlogers
    for heure in range(24):
        _fiche(L, "horloge", f"Horloger de {heure} h UTC",
               f"Acheter à {heure} h UTC et revendre 4 heures plus tard rapporte-t-il plus qu'aux autres heures ?",
               "horloge", "constat", quoi="heure", heure=heure, h=4)
    for j, nom in enumerate(JOURS):
        _fiche(L, "horloge", f"Horloger du {nom}",
               f"Une crypto achetée le {nom} à 0 h UTC et revendue le soir même rapporte-t-elle plus que les autres jours ?",
               "horloge", "constat", quoi="jour", jour=j)
    for j, nom in enumerate(JOURS):
        _fiche(L, "horloge", f"Horloger de l'agitation du {nom}",
               f"Les cryptos sont-elles plus agitées le {nom} que les autres jours ?",
               "horloge", "constat", quoi="jour_agitation", jour=j)
    for code, nom, debut, longueur in SESSIONS:
        _fiche(L, "horloge", f"Horloger de {nom}",
               f"Acheter au début de {nom} ({debut} h UTC) et revendre à sa fin ({debut + longueur} h UTC) rapporte-t-il plus "
               "qu'une période de même durée prise à un autre moment ?",
               "horloge", "constat", quoi="session", session=code, debut=debut, h=longueur)
    for code, nom, debut, longueur in SESSIONS:
        _fiche(L, "horloge", f"Horloger de l'agitation pendant {nom}",
               f"Les cryptos sont-elles plus agitées pendant {nom} ({debut} h à {debut + longueur} h UTC) que le reste de la journée ?",
               "horloge", "constat", quoi="session_agitation", session=code, debut=debut, h=longueur)
    _fiche(L, "horloge", "Horloger du début de mois",
           "Les trois premiers jours du mois rapportent-ils plus que les autres jours ?", "horloge", "constat", quoi="mois", partie="debut")
    _fiche(L, "horloge", "Horloger de la fin de mois",
           "Les jours à partir du 28 du mois rapportent-ils plus que les autres jours ?", "horloge", "constat", quoi="mois", partie="fin")
    # --- 90 veilleurs d'un lien entre cryptos
    for sym, nom in PAIRES:
        if sym == BTC:
            continue
        _fiche(L, "lien", f"Veilleur de {nom} dans le sillage de Bitcoin",
               f"Quand Bitcoin gagne au moins 0,8 % sur une bougie de 4 heures, acheter {nom} à la bougie suivante et revendre "
               "12 heures plus tard rapporte-t-il une fois les frais déduits ?",
               "lien", "entree", quoi="sillage", sym=sym, seuil=0.8, itv=240, h=3)
    for sym, nom in PAIRES:
        if sym == BTC:
            continue
        _fiche(L, "lien", f"Veilleur du retard de {nom} sur Bitcoin",
               f"Quand {nom} a pris au moins 2 points de retard sur Bitcoin en 24 heures, rattrape-t-il Bitcoin dans les 24 heures qui suivent ?",
               "lien", "constat", quoi="retard", sym=sym, seuil=2, itv=240, b=6, h=6)
    # 13/12/2026 : les 28 liens « cousines » en bougies d'une heure laissent la place au classement entre les cryptos du
    # bot (le lien le mieux documente entre cryptos : celles qui ont le plus monte continuent-elles ?).
    for critere, jours, n, h in RANGS_32:
        nom, lesquelles = CRITERES_RANG[critere]
        _fiche(L, "lien", f"Veilleur du classement par {nom} sur {jours} jours, {n} premières, tenue {h} jours",
               f"Acheter les {n} cryptos du bot {lesquelles} sur {jours} jours, puis revendre {h} jours plus tard, "
               "rapporte-t-il une fois les frais déduits ?",
               "rang", "entree", critere=critere, L=jours, N=n, h=h, cote="fort", univers="bot", itv=1440)
    # --- 100 regleurs de risque
    genres = [("sys", "un achat fait toutes les 8 heures"), ("creux", "un achat fait après une chute de 5 % en 24 heures"),
              ("cassure", "un achat fait sur un nouveau plus haut de 7 jours")]
    court = {"sys": "achats réguliers", "creux": "achats de creux", "cassure": "achats de cassure"}
    base = "le réglage actuel du bot (stop à 2 fois l'écart habituel, objectif à 2 fois le stop, 24 heures au plus)"
    equipe = _equipe_hebdo()                # 25/12/2026 : 55 regleurs changent de metier (voir _equipe_hebdo)
    for g, phrase in genres[:1]:
        for k in (1, 1.5, 2.5, 3):
            _fiche(L, "risque", f"Régleur du stop à {_pct(k)} fois l'écart habituel, {court[g]}",
                   f"Pour {phrase}, un stop à {_pct(k)} fois l'écart habituel donne-t-il un meilleur résultat net que {base} ?",
                   "risque", "constat", entrees=g, v={"k": k})
        for r in (1, 1.5, 3):
            _fiche(L, "risque", f"Régleur de l'objectif à {_pct(r)} fois le stop, {court[g]}",
                   f"Pour {phrase}, un objectif à {_pct(r)} fois le stop donne-t-il un meilleur résultat net que {base} ?",
                   "risque", "constat", entrees=g, v={"ratio": r})
        for d in (8, 12, 48):
            _fiche(L, "risque", f"Régleur de la durée de {d} heures, {court[g]}",
                   f"Pour {phrase}, tenir {d} heures au plus donne-t-il un meilleur résultat net que {base} ?",
                   "risque", "constat", entrees=g, v={"duree": d})
        for s in (1.5, 2, 3):
            _fiche(L, "risque", f"Régleur du stop suiveur à {_pct(s)} fois l'écart habituel, {court[g]}",
                   f"Pour {phrase}, un stop qui suit le prix à {_pct(s)} fois l'écart habituel donne-t-il un meilleur résultat net que {base} ?",
                   "risque", "constat", entrees=g, v={"suiveur": s})
        for b in (0.5, 1, 1.5):
            _fiche(L, "risque", f"Régleur du stop remonté au prix d'achat après un gain de {_pct(b)} fois le stop, {court[g]}",
                   f"Pour {phrase}, remonter le stop au prix d'achat dès que le gain atteint {_pct(b)} fois le stop donne-t-il un meilleur résultat net que {base} ?",
                   "risque", "constat", entrees=g, v={"be": b})
        for b in (0.5, 1, 1.5):
            _fiche(L, "risque", f"Régleur de la vente de la moitié à {_pct(b)} fois le stop, {court[g]}",
                   f"Pour {phrase}, vendre la moitié dès que le gain atteint {_pct(b)} fois le stop donne-t-il un meilleur résultat net que {base} ?",
                   "risque", "constat", entrees=g, v={"partiel": b})
    # 25/12/2026 : a la place des regleurs des achats de creux et de cassure (38) et de la frequence des stops courts (14)
    for intitule, question, nature, prm in equipe[:52]:
        _fiche(L, "risque", intitule, question, "hebdo", nature, **prm)
    for code, nom, debut, longueur in (SESSIONS[0], SESSIONS[1], ("etats_unis_large", "la session des États-Unis", 13, 4)):  # 13-17 h : stop_atr.SESSION_US
        _fiche(L, "risque", f"Régleur du stop élargi pendant {nom}",
               f"Pour un achat fait pendant {nom} ({debut} h à {debut + longueur} h UTC), un stop à 2,5 fois l'écart habituel donne-t-il un meilleur résultat net qu'un stop à 2 fois ?",
               "risque", "constat", entrees="sys", filtre={"heures": [debut, debut + longueur]}, v={"k": 2.5})
    for regime, nom in (("agite", "marché agité"), ("calme", "marché calme")):
        for k in (1.5, 3):
            _fiche(L, "risque", f"Régleur du stop à {_pct(k)} fois l'écart habituel en {nom}",
                   f"Quand le marché est {nom.split()[1]}, un stop à {_pct(k)} fois l'écart habituel donne-t-il un meilleur résultat net qu'un stop à 2 fois ?",
                   "risque", "constat", entrees="sys", filtre={"regime": regime}, v={"k": k})
    for groupe, nom in (("grandes", "Bitcoin et Ethereum"), ("autres", "les autres cryptos")):
        _fiche(L, "risque", f"Régleur du stop large pour {nom}",
               f"Pour {nom}, un stop à 3 fois l'écart habituel donne-t-il un meilleur résultat net qu'un stop à 2 fois ?",
               "risque", "constat", entrees="sys", filtre={"groupe": groupe}, v={"k": 3})
        _fiche(L, "risque", f"Régleur de l'objectif lointain pour {nom}",
               f"Pour {nom}, un objectif à 3 fois le stop donne-t-il un meilleur résultat net qu'un objectif à 2 fois ?",
               "risque", "constat", entrees="sys", filtre={"groupe": groupe}, v={"ratio": 3})
    for n in (7, 21, 28):
        _fiche(L, "risque", f"Régleur de l'écart habituel mesuré sur {n} bougies",
               f"Mesurer l'écart habituel sur {n} bougies au lieu de 14 pour placer le stop donne-t-il un meilleur résultat net ?",
               "risque", "constat", entrees="sys", v={"atr_n": n})
    for k in (1, 1.5, 2):
        _fiche(L, "risque", f"Régleur du stop jugé à la clôture, à {_pct(k)} fois l'écart habituel",
               f"Un stop à {_pct(k)} fois l'écart habituel qui n'agit que sur une clôture d'heure donne-t-il un meilleur résultat net que le même stop déclenché par une simple mèche ?",
               "risque", "constat", entrees="sys", v={"k": k, "cloture": True}, ref={"k": k})
    for intitule, question, nature, prm in equipe[52:]:           # 25/12/2026 : a la place de l'achat retarde (3)
        _fiche(L, "risque", intitule, question, "hebdo", nature, **prm)
    for s in (3, 6, 12):
        _fiche(L, "risque", f"Régleur de la sortie pour stagnation après {s} heures",
               f"Sortir quand l'achat n'est pas en gain après {s} heures donne-t-il un meilleur résultat net que {base} ?",
               "risque", "constat", entrees="sys", v={"stagnation": s})
    for d in (2, 6, 24):
        _fiche(L, "risque", f"Régleur de la pause de {d} heures après un stop",
               f"Un achat fait sur la même crypto moins de {d} heures après un stop touché finit-il moins bien que les autres achats ?",
               "risque", "constat", entrees="sys2", pause=d, v={})
    _fiche(L, "risque", "Régleur du plancher de stop à 0,8 %",
           "Laisser le stop descendre sous 0,8 % quand le marché est calme donne-t-il un meilleur résultat net que le plancher actuel ?",
           "risque", "constat", entrees="sys", v={"sans_plancher": True})
    _fiche(L, "risque", "Régleur du plafond de stop à 3 %",
           "Laisser le stop dépasser 3 % quand le marché est agité donne-t-il un meilleur résultat net que le plafond actuel ?",
           "risque", "constat", entrees="sys", v={"sans_plafond": True})
    _fiche(L, "risque", "Régleur de l'objectif fixe à 1,5 %",
           f"Un objectif fixe à 1,5 % donne-t-il un meilleur résultat net que {base} ?",
           "risque", "constat", entrees="sys", v={"obj_fixe": 1.5})
    # --- 80 controleurs du bot
    for c in COUCHES:
        _fiche(L, "bot", f"Contrôleur du filtre « {c} »",
               f"Le filtre « {c} » du bot a-t-il eu raison de refuser : les signaux qu'il a refusés auraient-ils perdu, "
               "selon le juge du bot corrigé (8 heures suivantes, avant frais) ?",
               "bot", "bot", quoi="filtre", couche=c)
    for s in STRATEGIES:
        _fiche(L, "bot", f"Contrôleur de la stratégie « {s} »",
               f"La stratégie « {s} » du bot gagne-t-elle sur ses trades fermés, une fois les frais déduits ?",
               "bot", "bot", quoi="strategie", strategie=s)
    for code, nom, _ in SORTIES:
        _fiche(L, "bot", f"Contrôleur des sorties « {nom} »",
               f"Les trades du bot fermés par « {nom} » finissent-ils en gain, une fois les frais déduits ?",
               "bot", "bot", quoi="sortie", sortie=code)
    _fiche(L, "bot", "Contrôleur de la part des sorties par stop",
           "Depuis le 26/11, le bot sort-il par un stop plus souvent qu'avant le 11/11 ?", "bot", "bot", quoi="part_stops")
    _fiche(L, "bot", "Contrôleur de la distance des stops",
           "Depuis le 26/11, les stops du bot sont-ils posés plus près du prix d'achat qu'avant le 11/11 ?", "bot", "bot", quoi="distance_stops")
    _fiche(L, "bot", "Contrôleur des stops trop serrés",
           "Après une sortie par stop, le prix remonte-t-il au-dessus du prix d'achat dans les 24 heures plus d'une fois sur deux ?",
           "bot", "bot", quoi="stops_serres")
    _fiche(L, "bot", "Contrôleur du lien entre stop serré et sortie par stop",
           "Les trades sortis par un stop avaient-ils un stop posé plus près que les autres trades ?", "bot", "bot", quoi="stop_vs_autres")
    _fiche(L, "bot", "Contrôleur des ouvertures de l'après-midi",
           "Les trades ouverts entre 13 h et 17 h (heure du serveur) finissent-ils moins bien que les autres ?", "bot", "bot", quoi="ouvertures_apres_midi")
    # --- 40 meteo du marche
    for code, nom, cond, cible, jours, sens in METEO:
        _fiche(L, "meteo", f"Météo : {nom}",
               f"Quand {cond}, {FIN_METEO[(cible, sens)]} sur {'le jour suivant' if jours == 1 else f'les {jours} jours suivants'} ?",
               "meteo", "constat", regime=code, cible=cible, jours=jours, sens=sens)
    # --- 240 scenaristes
    # 13/12/2026 : 160 nouvelles questions a la place des scenaristes d'une heure (voir SCENARIOS_1J_NOUVEAUX)
    itv = 1440
    for code, nom, apres, src, prm in SCENARIOS_1J:                                    # 20 : les memes, tenues 28 jours
        _fiche(L, "scenario", f"Scénariste de {nom}, suite à {duree(HORIZON_LONG_1J, itv)}", _q_achat(apres, "une crypto", itv, HORIZON_LONG_1J),
               "evt", "entree", src=src, code=code, itv=itv, h=HORIZON_LONG_1J, sens="achat", **prm)
    for code, nom, apres, src, prm in SCENARIOS_1J_NOUVEAUX:                           # 48
        for h in HORIZONS_SCN_NOUVEAUX:
            _fiche(L, "scenario", f"Scénariste de {nom}, suite à {duree(h, itv)}", _q_achat(apres, "une crypto", itv, h),
                   "evt", "entree", src=src, code=code, itv=itv, h=h, sens="achat", **prm)
    for code, nom, apres, prm in REGLES_LIMITE:                                        # 48
        for d in DECOTES_LIMITE:
            ou = "à la clôture" if d == 0 else f"{d} % sous la clôture"
            for h in HORIZONS_LIMITE:
                _fiche(L, "scenario", f"Scénariste de {nom}, achat par ordre limite {ou}, suite à {duree(h, itv)}",
                       f"Après {apres}, poser un ordre d'achat limite {ou} (valable un jour), puis revendre {duree(h, itv)} après le signal, "
                       "rapporte-t-il une fois les frais déduits, en ne comptant que les ordres servis ?",
                       "evt", "entree", src="scn", code=code + "_limite", itv=itv, h=h, sens="achat", limite=d, **prm)
    for k, h in ACCORDS:                                                               # 8
        _fiche(L, "scenario", f"Scénariste de l'accord de {k} signaux de tendance sur 5, suite à {duree(h, itv)}",
               f"Acheter une crypto quand au moins {k} de ces 5 signaux journaliers sont allumés (clôture au-dessus de celle d'il y a 28 jours, "
               "au-dessus de la moyenne 50 jours, au-dessus de la moyenne 200 jours, moyenne 50 au-dessus de la moyenne 200, RSI 14 au-dessus de 50), "
               f"puis revendre {duree(h, itv)} plus tard, rapporte-t-il une fois les frais déduits ?",
               "evt", "entree", src="scn", code=f"accord_{k}", ev="accord", a=k, itv=itv, h=h, sens="achat")
    for code, nom, quand, prm, cibles, horizons, sens in EXTERNES:                     # 24
        for cible in cibles:
            quoi = "Bitcoin" if cible == "btc" else "une crypto du bot"
            for h in horizons:
                if sens == "achat":
                    q = f"Quand {quand}, acheter {quoi} puis revendre {duree(h, itv)} plus tard rapporte-t-il une fois les frais déduits ?"
                else:
                    q = f"Quand {quand}, la période de {duree(h, itv)} qui suit est-elle pire que d'habitude pour {quoi} ?"
                plus = {"sym": BTC} if cible == "btc" else {}
                _fiche(L, "scenario", f"Scénariste de {nom}, {'Bitcoin' if cible == 'btc' else 'toutes les cryptos'}, suite à {duree(h, itv)}", q,
                       "evt", "entree" if sens == "achat" else "constat", src="ext", code=code, itv=itv, h=h, sens=sens, **plus, **prm)
    for jours, n in RANGS_LARGES:                                                      # 12
        _fiche(L, "scenario", f"Scénariste du classement large : les {n} plus fortes sur {jours} jours",
               f"Parmi les {UNIVERS_LARGE} cryptos les plus échangées chez Kraken ce jour-là (celles retirées de la cote depuis comprises), acheter les "
               f"{n} plus fortes sur {jours} jours puis revendre 7 jours plus tard rapporte-t-il une fois les frais déduits ?",
               "rang", "entree", critere="elan", L=jours, N=n, h=7, cote="fort", univers="large", itv=1440)
        _fiche(L, "scenario", f"Scénariste du classement large : les {n} plus faibles sur {jours} jours",
               f"Parmi les {UNIVERS_LARGE} cryptos les plus échangées chez Kraken ce jour-là (celles retirées de la cote depuis comprises), les "
               f"{n} plus faibles sur {jours} jours font-elles pire que les autres pendant les 7 jours qui suivent ?",
               "rang", "constat", critere="elan", L=jours, N=n, h=7, cote="faible", univers="large", itv=1440)
    for code, nom, apres, src, prm in SCENARIOS_1J:                                    # 80 : inchanges
        for h in HORIZONS_SCN_1J:
            _fiche(L, "scenario", f"Scénariste de {nom}, suite à {duree(h, itv)}", _q_achat(apres, "une crypto", itv, h),
                   "evt", "entree", src=src, code=code, itv=itv, h=h, sens="achat", **prm)
    # --- 40 bureau des reunions
    _fiche(L, "bureau", "Président de la réunion générale",
           "Au moins une proposition a-t-elle traversé toutes les objections de la dernière réunion générale ?", "bureau", "bureau", role="president_general")
    _fiche(L, "bureau", "Secrétaire de la réunion générale",
           "Le dernier compte rendu contient-il bien les 1000 verdicts et les réunions de toutes les familles ?", "bureau", "bureau", role="secretaire_general")
    for f in FAMILLES_REUNIES:
        _fiche(L, "bureau", f"Président de la réunion « {NOM_FAMILLE[f]} »",
               f"La famille « {NOM_FAMILLE[f]} » a-t-elle au moins une proposition encore debout après sa réunion ?",
               "bureau", "bureau", role="president", reunion=f)
    for f in FAMILLES_REUNIES:
        _fiche(L, "bureau", f"Secrétaire de la réunion « {NOM_FAMILLE[f]} »",
               f"Tous les agents de la famille « {NOM_FAMILLE[f]} » ont-ils rendu leur verdict sans erreur de calcul au dernier tour ?",
               "bureau", "bureau", role="secretaire", reunion=f)
    for code, nom, q in CONTRADICTEURS:
        _fiche(L, "bureau", nom, q, "bureau", "bureau", role="contradicteur", controle=code)
    for code, nom, q in AUDITEURS:
        _fiche(L, "bureau", nom, q, "bureau", "bureau", role="auditeur", controle=code)
    for i, a in enumerate(L, 1):
        a["id"] = i
        a["signature"] = json.dumps([a["type"], a["p"]], sort_keys=True, ensure_ascii=False)
        a["code"] = a["famille"] + "-" + hashlib.sha1(a["signature"].encode("utf-8")).hexdigest()[:10]
    return L


_CATALOGUE = []


def catalogue():
    """Les 1000 fiches : id, code, famille, intitule, question, type, nature, p (parametres), signature."""
    if not _CATALOGUE:
        _CATALOGUE.extend(_construire())
    return _CATALOGUE


# ------------------------------------------------------------------ marche : les bougies en memoire
class Marche:
    def __init__(self, series, large=None, externes=None):
        self.s = series                      # {(symbole, minutes): Serie}
        self.paires = [s for s, _ in PAIRES]
        self._c = {}
        # 13/12/2026 : donnees hors des 32 cryptos, chargees seulement si un agent les demande.
        self.charger_large = large           # fonction -> {crypto: Feuille} (univers large, bougies d'un jour)
        self.charger_externes = externes     # fonction -> {"oi": [[jour, valeur]], "fin": [[heure, taux]]}
        self._large = self._externes = None
        # Ce qu'un agent a lu pendant sa mesure : {60, 240, 1440, "large", "ext", "journal"}. Le tour s'en sert pour
        # ne recalculer un agent que si une de ses sources a change (voir agents_mille.tour).
        self.vus = set()

    def serie(self, sym, itv):
        self.vus.add(itv)
        S = self.s.get((sym, itv))
        return S if S is not None and len(S) >= 60 else None

    def oublier(self):
        """Vide les calculs intermediaires (ils se refont a la demande). Appele entre deux familles d'agents pour que
        la memoire reste petite avec des annees de bougies : aucun resultat n'en depend."""
        self._c.clear()
        for S in self.s.values():
            S._m.clear()

    def memo(self, cle, calcul):
        """Un calcul partage entre agents, fait une fois. Les sources lues pendant ce calcul sont gardees avec lui :
        l'agent qui le reprend tout fait les compte aussi parmi les siennes."""
        if cle not in self._c:
            avant, self.vus = self.vus, set()
            try:
                valeur = calcul()
            finally:
                lues, self.vus = self.vus, avant | self.vus
            self._c[cle] = (valeur, lues)
        valeur, lues = self._c[cle]
        self.vus |= lues
        return valeur

    def periode(self, itv):
        def calcul():
            self.vus.add(itv)
            ss = [S for (sym, i), S in self.s.items() if i == itv and len(S) >= 60]
            return (min(S.t[0] for S in ss), max(S.t[-1] for S in ss) + itv * 60) if ss else None
        return self.memo(("periode", itv), calcul)

    def large(self):
        """{crypto: Feuille} de l'univers large, ou {} s'il n'a pas ete pose."""
        self.vus.add("large")
        if self._large is None:
            try:
                self._large = (self.charger_large() if self.charger_large else None) or {}
            except Exception:
                self._large = {}
        return self._large

    def externes(self):
        self.vus.add("ext")
        if self._externes is None:
            try:
                self._externes = (self.charger_externes() if self.charger_externes else None) or {}
            except Exception:
                self._externes = {}
        return self._externes

    def jours_externes(self, ev, a, b):
        """(jours ou la condition est vraie, premier jour connu) pour une donnee des contrats a terme. Un jour est
        le debut de sa bougie journaliere ; la condition n'utilise que ce qui est connu a la cloture de ce jour."""
        def calcul():
            E = self.externes()
            if ev == "oi_var":                 # variation en % des positions ouvertes sur b jours
                x = {int(t): float(v) for t, v in E.get("oi") or [] if v}
                jours = set()
                for t, v in x.items():
                    w = x.get(t - b * 86400)
                    if w and w > 0:
                        var = (v / w - 1.0) * 100.0
                        if (var <= a) if a < 0 else (var > a if a == 0 else var >= a):
                            jours.add(t)
                return jours, (min(x) + b * 86400 if x else None)
            if ev == "fin_moy":                # financement horaire moyen sur b jours, en % par heure
                par_jour = {}
                for t, v in E.get("fin") or []:
                    j = int(t) // 86400 * 86400
                    c = par_jour.setdefault(j, [0.0, 0])
                    c[0] += float(v) * 100.0
                    c[1] += 1
                jours = set()
                for j in par_jour:
                    fen = [par_jour.get(j - k * 86400) for k in range(b)]
                    if any(f is None or f[1] < 20 for f in fen):          # jour incomplet : pas de moyenne
                        continue
                    moy = sum(f[0] for f in fen) / sum(f[1] for f in fen)
                    if (moy < 0) if a == 0 else (moy >= a):
                        jours.add(j)
                complets = sorted(j for j, f in par_jour.items() if f[1] >= 20)
                return jours, (complets[0] + b * 86400 if complets else None)
            raise KeyError(ev)
        return self.memo(("externes", ev, a, b), calcul)

    def rangs(self, univers, critere, L):
        """{crypto: {jour: (rang, nombre de classees)}} pour un classement (voir K.classement)."""
        def calcul():
            if univers == "large":
                return K.classement(list(self.large().values()), critere, L, univers=UNIVERS_LARGE, minimum=20)
            feuilles = [S for S in (self.serie(sym, 1440) for sym in self.paires) if S]
            return K.classement(feuilles, critere, L, minimum=10)
        return self.memo(("rangs", univers, critere, L), calcul)

    def index(self, sym, itv):
        return self.memo(("index", sym, itv), lambda: (lambda S: {t: i for i, t in enumerate(S.t)} if S else {})(self.serie(sym, itv)))

    def instants(self, ev, itv, a=None):
        """Instants (debut de bougie) d'un evenement qui concerne tout le marche."""
        def calcul():
            if ev in ("chute_generale", "hausse_generale"):
                compte = {}
                for sym in self.paires:
                    S = self.serie(sym, itv)
                    if not S:
                        continue
                    v = S.ind("var", 1)
                    for i, t in enumerate(S.t):
                        if v[i] is None:
                            continue
                        c = compte.setdefault(t, [0, 0, 0])
                        c[0] += 1
                        c[1] += v[i] <= -1.0
                        c[2] += v[i] >= 1.0
                k = 1 if ev == "chute_generale" else 2
                return {t for t, c in compte.items() if c[0] >= 10 and c[k] >= 0.8 * c[0]}
            S = self.serie(BTC, itv)
            if not S:
                return set()
            if ev == "btc_chute":
                return {S.t[i] for i in K.ev_scenario(S, "chute", a, 1)}
            if ev == "btc_plus_haut":
                return {S.t[i] for i in K.ev_scenario(S, "plus_haut", a)}
            if ev == "btc_hausse":
                v = S.ind("var", 1)
                return {S.t[i] for i in range(len(S)) if v[i] is not None and v[i] >= a}
            raise KeyError(ev)
        return self.memo(("instants", ev, itv, a), calcul)


# ------------------------------------------------------------------ journal du bot (lecture seule)
def _instant(texte):
    for fmt, n in (("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return calendar.timegm(time.strptime(str(texte)[:n], fmt))
        except Exception:
            continue
    return None


def categorie_sortie(raison):
    r = str(raison or "")
    for code, _, debuts in SORTIES:
        if any(r.startswith(d) for d in debuts):
            return code
    return None


JUGE_MIN = 2      # version du juge des refus a partir de laquelle un jugement compte (entonnoir.py, champ "juge")


class Journal:
    """Trades fermes du bot et vetos juges de l'entonnoir. Tout est lu, rien n'est ecrit. Fichier absent ou abime :
    listes vides, sans erreur."""

    def __init__(self, trades=None, vetos=None, anciens=0):
        self.trades = trades or []
        self.vetos = vetos or []
        self.anciens = int(anciens or 0)     # jugements de l'ancien juge (sans champ "juge") : comptes, jamais utilises

    @staticmethod
    def charger(racine):
        trades, vetos = [], []
        bruts = []
        for nom, cle in (("trades_archive.json", "trades"), ("paper_trading.json", "trades_fermes")):
            try:
                with open(os.path.join(racine, nom), encoding="utf-8") as f:
                    d = json.load(f)
                bruts += [t for t in (d.get(cle) or []) if isinstance(t, dict)]
            except Exception:
                continue
        vus = set()
        for t in bruts:
            try:
                montant = float(t.get("montant_eur") or 0)
                ouverture, fermeture = _instant(t.get("date_ouverture")), _instant(t.get("date_fermeture"))
                cle = (t.get("symbole"), t.get("date_ouverture"), t.get("date_fermeture"), t.get("gain_eur"))
                if montant <= 0 or ouverture is None or fermeture is None or cle in vus:
                    continue
                vus.add(cle)
                net_papier = float(t.get("gain_eur") or 0) / montant * 100.0
                sl = t.get("sl_risque")
                trades.append({"ouverture": ouverture, "fermeture": fermeture, "sym": str(t.get("symbole") or "").upper(),
                               "brut": net_papier + K.FRAIS_PAPIER, "raison": str(t.get("raison") or ""),
                               "sortie": categorie_sortie(t.get("raison")),
                               "strategie": str(t.get("strategie") or t.get("source") or ""),
                               "prix_entree": float(t.get("prix_entree") or 0),
                               "sl": float(sl) if sl not in (None, "") else None})
            except Exception:
                continue
        trades.sort(key=lambda x: x["fermeture"])
        try:
            with open(os.path.join(racine, "entonnoir_eval.jsonl"), encoding="utf-8") as f:
                lignes = f.readlines()[-40000:]
        except Exception:
            lignes = []
        anciens = 0
        for ligne in lignes:
            try:
                e = json.loads(ligne)
                if e.get("resultat") not in ("tp", "sl", "neutre"):
                    continue
                # 6/12/2026 : l'ancien juge comparait un prix en euros a des bougies en dollars (presque tout sortait
                # « tp »). Seuls les jugements du juge corrige, marques "juge": 2 ou plus, sont des preuves.
                try:
                    version = int(e.get("juge") or 0)
                except Exception:
                    version = 0
                if version < JUGE_MIN:
                    anciens += 1
                    continue
                t = _instant(e.get("date"))
                if t is None:
                    continue
                vetos.append({"t": t, "couche": str(e.get("couche")), "r": float(e.get("r") or 0), "sym": str(e.get("sym") or "")})
            except Exception:
                continue
        return Journal(trades, vetos, anciens)


# ------------------------------------------------------------------ mesures
def _mesure(cas, bloc_s, periode, temoins=None, fk=0.0, fp=0.0, unite="%", **plus):
    m = {"cas": cas, "temoins": temoins, "bloc_s": int(bloc_s), "periode": periode, "fk": fk, "fp": fp, "unite": unite,
         "frais_cas": None, "periode_temoins": None, "horizon_s": None, "retardable": False, "hasard": False,
         "base": 0.0, "detail": None, "actif": None, "itv": None}
    m.update(plus)
    return m


def _vide(raison):
    m = _mesure([], 86400, None)
    m["detail"] = raison
    return m


def _indices(S, p, M):
    src = p["src"]
    if src == "ind":
        return K.ev_indicateur(S, p["ev"])
    if src == "fig":
        return K.filtre_contexte(S, K.ev_figure(S, p["ev"]), p["ctx"])
    if src == "scn":
        return K.ev_scenario(S, p["ev"], p.get("a"), p.get("b"))
    if src == "mar":
        if p["ev"].startswith("btc") and S.sym == BTC:
            return []
        inst = M.instants(p["ev"], S.itv, p.get("a"))
        return [i for i, t in enumerate(S.t) if t in inst]
    if src == "rel":
        if S.sym == BTC:
            return []
        B, ib = M.serie(BTC, S.itv), M.index(BTC, S.itv)
        if not B:
            return []
        vb, vs, a = B.ind("var", p["b"]), S.ind("var", p["b"]), p["a"]
        ecart = []
        for i, t in enumerate(S.t):
            j = ib.get(t)
            ecart.append(None if j is None or vs[i] is None or vb[j] is None else vs[i] - vb[j])
        fort = [e is not None and (e <= a if a < 0 else e >= a) for e in ecart]
        return [i for i in range(1, len(fort)) if fort[i] and not fort[i - 1]]
    if src == "ext":
        jours, _ = M.jours_externes(p["ev"], p["a"], p["b"])
        return [i for i, t in enumerate(S.t) if t in jours]
    raise KeyError(src)


def _mes_evt(ag, M, retard, hasard):
    p = ag["p"]
    itv, h = p["itv"], p["h"]
    cas, tem = [], []
    limite, tentes = p.get("limite"), 0
    debut = None
    if p["src"] == "ext":                                # la mesure ne commence qu'avec la donnee externe
        _, debut = M.jours_externes(p["ev"], p["a"], p["b"])
        if debut is None:
            m = _vide("données des contrats à terme pas encore relevées")
            m["itv"] = itv
            return m
    for sym in ([p["sym"]] if p.get("sym") else M.paires):
        S = M.serie(sym, itv)
        if not S:
            continue
        idx = _indices(S, p, M)
        if hasard is not None:
            possibles = [i for i in range(30, max(31, len(S) - h - 1)) if debut is None or S.t[i] >= debut]
            idx = sorted(hasard.sample(possibles, min(len(idx), len(possibles))))
        if limite is None:
            cas += K.cas_apres(S, idx, h, retard)
        else:
            servis, n = K.cas_limite(S, idx, h, limite, retard)
            cas += servis
            tentes += n
        tem += K.cas_temoins(S, h) if debut is None else [x for x in K.cas_temoins(S, h) if x[0] >= debut]
    per = M.periode(itv)
    if per is None:
        return _vide("bougies indisponibles")
    if debut is not None:
        per = (max(per[0], debut), per[1])
    bloc = max(86400, h * itv * 60)
    commun = {"horizon_s": h * itv * 60, "retardable": True, "hasard": True, "itv": itv}
    if limite is not None:
        commun["detail"] = f"{len(cas)} ordres servis sur {tentes} posés" if tentes else None
        return _mesure(cas, bloc, per, fk=K.FRAIS_K_ACHAT_LIMITE, fp=K.FRAIS_PAPIER, reserve=tem, **commun)
    if p["sens"] == "achat":
        return _mesure(cas, bloc, per, fk=K.FRAIS_K_MARCHE, fp=K.FRAIS_PAPIER, reserve=tem, **commun)
    return _mesure([(t, -x, s) for t, x, s in cas], bloc, per, temoins=[(t, -x, s) for t, x, s in tem], **commun)


def _mes_rang(ag, M, retard, hasard):
    """Classement entre cryptos : achat des N premieres (ou constat sur les N dernieres), une position a la fois par
    crypto, comme pour les autres regles d'achat. `reserve` : les memes achats faits sur n'importe quelle crypto
    classee ce jour-la, a n'importe quel rang."""
    p = ag["p"]
    h, n_top, large = p["h"], p["N"], p["univers"] == "large"
    if large:
        feuilles = M.large()
        if not feuilles:
            m = _vide("univers large pas encore posé")
            m["itv"] = 1440
            return m
    else:
        feuilles = {sym: S for sym, S in ((sym, M.serie(sym, 1440)) for sym in M.paires) if S}
    rangs = M.rangs(p["univers"], p["critere"], p["L"])
    cas, tem, debut, fin = [], [], None, None
    for sym in ([p["sym"]] if p.get("sym") else sorted(rangs)):
        F, r = feuilles.get(sym), rangs.get(sym)
        if not F or not r:
            continue
        classes = [i for i, t in enumerate(F.t) if t in r]
        if p["cote"] == "fort":
            idx = [i for i in classes if r[F.t[i]][0] <= n_top]
        else:
            idx = [i for i in classes if r[F.t[i]][0] > r[F.t[i]][1] - n_top]
        if hasard is not None:
            idx = sorted(hasard.sample(classes, min(len(idx), len(classes))))
        cas += K.cas_apres(F, idx, h, retard, pas=86400)
        tem += K.cas_apres(F, classes, h, 0, pas=86400)
        if classes:
            debut = F.t[classes[0]] if debut is None else min(debut, F.t[classes[0]])
            fin = F.t[-1] if fin is None else max(fin, F.t[-1])
    if debut is None:
        m = _vide("classement impossible : trop peu de cryptos avec assez de jours")
        m["itv"] = 1440
        return m
    per, bloc = (debut, fin + 86400), max(86400, h * 86400)
    commun = {"horizon_s": h * 86400, "retardable": True, "hasard": True, "itv": 1440}
    if p["cote"] == "fort":
        return _mesure(cas, bloc, per, fk=K.FRAIS_K_MARCHE, fp=K.FRAIS_PAPIER, reserve=tem, **commun)
    return _mesure([(t, -x, s) for t, x, s in cas], bloc, per, temoins=[(t, -x, s) for t, x, s in tem], **commun)


def _mes_force(ag, M):
    p = ag["p"]
    S, R = M.serie(p["sym"], 1440), M.serie(p["ref"], 1440)
    if not S or not R:
        return _vide("bougies indisponibles")
    ir, vs, vr = M.index(p["ref"], 1440), S.ind("var", 1), R.ind("var", 1)
    d = []
    for i, t in enumerate(S.t):
        j = ir.get(t)
        d.append(None if j is None or vs[i] is None or vr[j] is None else vs[i] - vr[j])
    cas = [(S.t[i + 1], d[i + 1], S.sym) for i in range(len(d) - 1) if d[i] is not None and d[i] >= p["seuil"] and d[i + 1] is not None]
    return _mesure(cas, 86400, (S.t[0], S.t[-1] + 86400), unite="pt", itv=1440)


def _fenetres(M, longueur):
    """Par heure de depart : [(instant, variation % de l'ouverture a la cloture `longueur` heures plus tard, crypto)]."""
    def calcul():
        par_heure = {h: [] for h in range(24)}
        for sym in M.paires:
            S = M.serie(sym, 60)
            if not S:
                continue
            o, c, t = S.o, S.c, S.t
            for i in range(len(S) - longueur + 1):
                if o[i] > 0 and t[i + longueur - 1] - t[i] == (longueur - 1) * 3600:
                    par_heure[(t[i] % 86400) // 3600].append((t[i], (c[i + longueur - 1] / o[i] - 1.0) * 100.0, sym))
        return par_heure
    return M.memo(("fenetres", longueur), calcul)


def _jours(M):
    def calcul():
        out = []
        for sym in M.paires:
            S = M.serie(sym, 1440)
            if not S:
                continue
            for i in range(len(S)):
                if S.o[i] > 0:
                    out.append((S.t[i], (S.c[i] / S.o[i] - 1.0) * 100.0, (S.h[i] - S.l[i]) / S.o[i] * 100.0, sym))
        return out
    return M.memo("jours", calcul)


def _mes_horloge(ag, M):
    p = ag["p"]
    quoi = p["quoi"]
    if quoi in ("heure", "session"):
        debut = p["heure"] if quoi == "heure" else p["debut"]
        f = _fenetres(M, p["h"])
        per = M.periode(60)
        if per is None:
            return _vide("bougies indisponibles")
        tem = [x for h in range(24) if h != debut for x in f[h]]
        return _mesure(f[debut], 86400, per, temoins=tem, itv=60)
    if quoi == "session_agitation":
        per = M.periode(60)
        if per is None:
            return _vide("bougies indisponibles")
        dedans, dehors = [], []
        for sym in M.paires:
            S = M.serie(sym, 60)
            if not S:
                continue
            for i in range(len(S)):
                if S.o[i] > 0:
                    h = (S.t[i] % 86400) // 3600
                    (dedans if p["debut"] <= h < p["debut"] + p["h"] else dehors).append((S.t[i], (S.h[i] - S.l[i]) / S.o[i] * 100.0, sym))
        return _mesure(dedans, 86400, per, temoins=dehors, itv=60)
    per = M.periode(1440)
    if per is None:
        return _vide("bougies indisponibles")
    cas, tem = [], []
    for t, rend, etendue, sym in _jours(M):
        if quoi in ("jour", "jour_agitation"):
            dedans = (t // 86400 + 4) % 7 == p["jour"]
        else:
            jour_du_mois = time.gmtime(t).tm_mday
            dedans = jour_du_mois <= 3 if p["partie"] == "debut" else jour_du_mois >= 28
        (cas if dedans else tem).append((t, etendue if quoi == "jour_agitation" else rend, sym))
    return _mesure(cas, 86400, per, temoins=tem, itv=1440)


def _mes_lien(ag, M, retard, hasard):
    p = ag["p"]
    itv, h = p["itv"], p["h"]
    S, per = M.serie(p["sym"], itv), M.periode(itv)
    if not S or per is None:
        return _vide("bougies indisponibles")
    if p["quoi"] == "retard":
        B, ib = M.serie(BTC, itv), M.index(BTC, itv)
        if not B:
            return _vide("bougies de Bitcoin indisponibles")
        vb, vs = B.ind("var", p["b"]), S.ind("var", p["b"])
        ecart = []
        for i, t in enumerate(S.t):
            j = ib.get(t)
            ecart.append(None if j is None or vs[i] is None or vb[j] is None else vs[i] - vb[j])
        fort = [e is not None and e <= -p["seuil"] for e in ecart]
        cas, libre = [], -1
        for i in range(1, len(S) - h):
            if not (fort[i] and not fort[i - 1]) or i < libre:
                continue
            j = ib.get(S.t[i])
            if j is None or j + h >= len(B) or B.t[j + h] != S.t[i + h] or S.o[i + 1] <= 0 or B.o[j + 1] <= 0:
                continue
            cas.append((S.t[i + 1], (S.c[i + h] / S.o[i + 1] - B.c[j + h] / B.o[j + 1]) * 100.0, S.sym))
            libre = i + h
        return _mesure(cas, max(86400, h * itv * 60), per, unite="pt", itv=itv)
    meneur = BTC if p["quoi"] == "sillage" else p["meneur"]
    A, ia = M.serie(meneur, itv), M.index(meneur, itv)
    if not A:
        return _vide("bougies du meneur indisponibles")
    va, vs = A.ind("var", 1), S.ind("var", 1)
    idx = []
    for i, t in enumerate(S.t):
        j = ia.get(t)
        if j is None or va[j] is None or va[j] < p["seuil"]:
            continue
        if p["quoi"] == "cousine" and (vs[i] is None or vs[i] >= p["suivi"]):
            continue
        idx.append(i)
    if hasard is not None:
        possibles = range(30, max(31, len(S) - h - 1))
        idx = sorted(hasard.sample(possibles, min(len(idx), len(possibles))))
    return _mesure(K.cas_apres(S, idx, h, retard), max(86400, h * itv * 60), per, fk=K.FRAIS_K_MARCHE, fp=K.FRAIS_PAPIER,
                   reserve=K.cas_temoins(S, h), horizon_s=h * itv * 60, retardable=True, hasard=True, itv=itv)


# --- regleurs de risque
REGLAGE_BOT = {"k": 2.0, "ratio": 2.0, "duree": 24}


def _entrees(M, genre):
    def calcul():
        out = []
        for sym in M.paires:
            S = M.serie(sym, 60)
            if not S:
                continue
            if genre in ("sys", "sys2"):
                pas = 8 if genre == "sys" else 2
                out += [(S, i) for i in range(40, len(S)) if (S.t[i] // 3600) % pas == 0]
            elif genre == "creux":
                out += [(S, i + 1) for i in K.ev_scenario(S, "chute", 5, 24) if 40 <= i + 1 < len(S)]
            else:
                out += [(S, i + 1) for i in K.ev_scenario(S, "plus_haut", 168) if 40 <= i + 1 < len(S)]
        return out
    return M.memo(("entrees", genre), calcul)


def _jouer(S, i, v):
    """Joue un achat a la bougie i avec le reglage v. Rend (net Kraken %, stop touche, bougies tenues) ou None."""
    at = S.ind("atr", v.get("atr_n", 14))[i - 1]
    if at is None:
        return None
    stop = v.get("k", 2.0) * at
    if not v.get("sans_plancher"):
        stop = max(0.8, stop)
    if not v.get("sans_plafond"):
        stop = min(3.0, stop)
    if "stop_fixe" in v:
        stop = v["stop_fixe"]
    objectif = v.get("obj_fixe") or v.get("ratio", 2.0) * stop
    if v.get("sans_objectif"):
        objectif = 1e9
    suiveur = max(0.8, min(3.0, v["suiveur"] * at)) if "suiveur" in v else None
    r = K.simuler(S, i, stop, objectif, v.get("duree", 24), suiveur=suiveur, be=v.get("be"), partiel=v.get("partiel"),
                  stop_cloture=bool(v.get("cloture")), stagnation=v.get("stagnation"))
    if r is None:
        return None
    return r[0] - r[1], r[2], r[3]


def _garde(S, i, filtre):
    if not filtre:
        return True
    if "heures" in filtre:
        h = (S.t[i] % 86400) // 3600
        return filtre["heures"][0] <= h < filtre["heures"][1]
    if "groupe" in filtre:
        return (S.sym in (BTC, ETH)) == (filtre["groupe"] == "grandes")
    if "regime" in filtre:
        court, long_ = S.ind("atr", 14)[i - 1], S.ind("atr", 100)[i - 1]
        if court is None or long_ is None or long_ <= 0:
            return False
        return court > 1.3 * long_ if filtre["regime"] == "agite" else court < 0.75 * long_
    return True


def _mes_risque(ag, M):
    p = ag["p"]
    per = M.periode(60)
    if per is None:
        return _vide("bougies indisponibles")
    entrees = _entrees(M, p["entrees"])
    v = dict(REGLAGE_BOT)
    v.update(p["v"])
    ref = dict(REGLAGE_BOT)
    ref.update(p.get("ref") or {})
    cle_ref = ("ref", p["entrees"], json.dumps(ref, sort_keys=True))
    refs = M.memo(cle_ref, lambda: {(S.sym, i): _jouer(S, i, ref) for S, i in entrees})
    if p.get("touche"):
        cas = []
        for S, i in entrees:
            r = _jouer(S, i, v)
            if r is not None:
                cas.append((S.t[i], 1.0 if r[1] else 0.0, S.sym))
        return _mesure(cas, 86400, per, unite="part", base=0.5, itv=60)
    if p.get("pause"):
        apres, autres, stops = [], [], {}
        for S, i in entrees:
            r = refs.get((S.sym, i))
            if r is None:
                continue
            t = S.t[i]
            # seuls comptent les stops deja touches au moment de l'achat (jamais un stop qui arrivera plus tard)
            recent = any(0 <= t - s < p["pause"] * 3600 for s in stops.get(S.sym, ())[-40:])
            (apres if recent else autres).append((t, -r[0], S.sym))
            if r[1]:
                stops.setdefault(S.sym, []).append(t + r[2] * 3600)
        return _mesure(apres, 86400, per, temoins=autres, itv=60)
    cas, somme_v, somme_r, n = [], 0.0, 0.0, 0
    attente = p.get("attente", 0)
    for S, i in entrees:
        if not _garde(S, i, p.get("filtre")):
            continue
        r0 = refs.get((S.sym, i))
        if r0 is None or i + attente >= len(S):
            continue
        r1 = _jouer(S, i + attente, v)
        if r1 is None:
            continue
        cas.append((S.t[i], r1[0] - r0[0], S.sym))
        somme_v += r1[0]
        somme_r += r0[0]
        n += 1
    detail = (f"variante {somme_v / n:+.2f} % net par achat, référence {somme_r / n:+.2f} % net" if n else None)
    return _mesure(cas, 86400, per, detail=detail, itv=60)


# --- l'equipe « hausse_hebdo » (25/12/2026) : la regle exacte du bot, rejouee sur les bougies d'un jour
def _hebdo_reglage(v):
    r = dict(HEBDO_REF)
    r.update(v or {})
    return r


def _hebdo_ecart(S, n):
    """Par jour : moyenne des amplitudes vraies des n derniers jours termines, en % de la cloture du jour (le calcul de
    strategies_tendance._stop_large_pct : moyenne simple, pas de lissage). None tant que n jours ne sont pas la."""
    cle = ("hebdo_ecart", n)
    r = S._m.get(cle)
    if r is None:
        tr, c = S.ind("tr"), S.c
        r, somme = [None] * len(c), 0.0
        for i in range(1, len(c)):
            somme += tr[i] or 0.0
            if i > n:
                somme -= tr[i - n] or 0.0
            if i >= n and c[i] > 0:
                r[i] = somme / n / c[i] * 100.0
        S._m[cle] = r
    return r


def _hebdo_stop(S, i, v):
    """Le stop en % que le bot poserait apres la cloture du jour i (None si incalculable ; tres grand s'il n'y en a pas)."""
    if v.get("k") is None:
        return 1e9
    e = _hebdo_ecart(S, v["atr_n"])[i]
    if e is None:
        return None
    return round(min(v["sl_max"], max(v["sl_min"], v["k"] * e)), 2)


def _hebdo_signaux(S, L):
    """Jours ou la regle dit « oui » a la cloture : au-dessus de la cloture d'il y a L jours, et du volume au moins
    6 jours sur les 7 derniers (comme strategies_tendance.hausse_hebdo)."""
    cle = ("hebdo_signaux", L)
    r = S._m.get(cle)
    if r is None:
        var, vol, t = S.ind("var", L), S.v, S.t
        du_volume = any(x > 0 for x in vol)
        r = S._m[cle] = [i for i in range(max(L, 30), len(S.c))
                         if var[i] is not None and var[i] > 0 and t[i] - t[i - L] == L * 86400
                         and (not du_volume or sum(1 for x in vol[i - 6:i + 1] if x > 0) >= 6)]
    return r


def _hebdo_jouer(S, i, v, retard=0):
    """Signal a la cloture du jour i, achat a l'ouverture du jour suivant (+ retard), sortie selon le reglage v.
    Rend (variation brute %, frais Kraken %, stop touche, jours tenus) ou None s'il manque des bougies."""
    stop = _hebdo_stop(S, i, v)
    if stop is None:
        return None
    e, h = i + 1 + retard, v["h"]
    if e + h > len(S.c) or S.t[e + h - 1] - S.t[i] != (e + h - 1 - i) * 86400:
        return None
    suiveur = None
    if "suiveur" in v:
        ecart = _hebdo_ecart(S, v["atr_n"])[i]
        if ecart is None:
            return None
        suiveur = min(v["sl_max"], max(v["sl_min"], v["suiveur"] * ecart))
    return K.simuler(S, e, stop, v.get("objectif") or 1e9, h, suiveur=suiveur, be=v.get("be"), stop_cloture=bool(v.get("cloture")))


def _hebdo_chaine(M, v, retard=0, hasard=None):
    """Tous les achats de la regle reglee par v, crypto par crypto : un seul a la fois, et un essai par crypto par
    `pause` jours (comme le bot). Rend [(Serie, jour du signal, resultat de _hebdo_jouer, l'essai d'avant a-t-il fini
    par un stop touche)]."""
    def calcul():
        out = []
        for sym in M.paires:
            S = M.serie(sym, 1440)
            if not S:
                continue
            idx = _hebdo_signaux(S, v["L"])
            if hasard is not None:
                possibles = list(range(max(v["L"], 30), max(max(v["L"], 30) + 1, len(S) - v["h"] - 1)))
                idx = sorted(hasard.sample(possibles, min(len(idx), len(possibles))))
            libre, avant = -1, None
            for i in idx:
                if i < libre:
                    continue
                r = _hebdo_jouer(S, i, v, retard)
                if r is None:
                    continue
                out.append((S, i, r, avant))
                avant = bool(r[2])
                libre = i + retard + max(r[3], v.get("pause") or 0)
        return out
    if hasard is not None:
        return calcul()
    return M.memo(("hebdo_chaine", json.dumps(v, sort_keys=True), retard), calcul)


def hebdo_largeur(M, L=28):
    """{jour: part (0 a 100) des cryptos du bot dont la cloture est au-dessus de celle d'il y a L jours}. Un jour ou
    moins de 10 cryptos ont une reponse n'est pas note."""
    def calcul():
        compte = {}
        for sym in M.paires:
            S = M.serie(sym, 1440)
            if not S:
                continue
            var = S.ind("var", L)
            for i, t in enumerate(S.t):
                if var[i] is None:
                    continue
                c = compte.setdefault(t, [0, 0])
                c[0] += 1
                c[1] += var[i] > 0
        return {t: 100.0 * c[1] / c[0] for t, c in compte.items() if c[0] >= 10}
    return M.memo(("hebdo_largeur", L), calcul)


def hebdo_btc(M, t):
    """« haut » si la cloture journaliere du bitcoin du jour t est au-dessus de sa moyenne de HEBDO_EMA_J jours,
    « bas » si elle est en dessous, None si on ne sait pas."""
    B = M.serie(BTC, 1440)
    j = M.index(BTC, 1440).get(t) if B else None
    if j is None:
        return None
    e = B.ind("ema", HEBDO_EMA_J)[j]
    return None if e is None else ("haut" if B.c[j] > e else "bas")


def _dans(x, bornes):
    return x is not None and x >= bornes[0] and (bornes[1] is None or x < bornes[1])


def _hebdo_marche(M, t, f, L):
    """Les conditions qui portent sur tout le marche, au jour t : True, False, ou None si on ne sait pas."""
    if "btc" in f:
        r = hebdo_btc(M, t)
        if r is None:
            return None
        if r != f["btc"]:
            return False
    if "btc_var" in f:
        B = M.serie(BTC, 1440)
        j = M.index(BTC, 1440).get(t) if B else None
        x = B.ind("var", 28)[j] if j is not None else None
        if x is None:
            return None
        if (x > 0) != (f["btc_var"] == "hausse"):
            return False
    if "largeur" in f:
        x = hebdo_largeur(M, L).get(t)
        if x is None:
            return None
        if not _dans(x, f["largeur"]):
            return False
    return True


def _hebdo_filtre(M, S, i, f, v, avant=None):
    """Toutes les conditions de f au jour du signal : True, False, ou None si on ne sait pas (le cas est alors laisse
    de cote des deux groupes). Rien n'utilise une bougie posterieure a la cloture du jour i."""
    if not f:
        return True
    r = _hebdo_marche(M, S.t[i], f, v["L"])
    if not r:
        return r
    if "propre" in f:
        e = S.ind("ema", HEBDO_EMA_J)[i]
        if e is None:
            return None
        if (S.c[i] > e) != (f["propre"] == "haut"):
            return False
    if "force" in f:
        if not _dans(S.ind("var", v["L"])[i], f["force"]):
            return False
    if "rang" in f:
        r = (M.rangs("bot", "elan", 28).get(S.sym) or {}).get(S.t[i])
        if r is None:
            return None
        if r[0] > f["rang"]:
            return False
    if "court" in f:
        x = S.ind("var", 7)[i]
        if x is None:
            return None
        if (x > 0) != (f["court"] == "hausse"):
            return False
    if "stop" in f:
        if not _dans(_hebdo_stop(S, i, v), f["stop"]):
            return False
    if "volume" in f:
        if i < 28:
            return None
        court, long_ = sum(S.v[i - 6:i + 1]) / 7.0, sum(S.v[i - 27:i + 1]) / 28.0
        if long_ <= 0:
            return None
        if (court > long_) != (f["volume"] == "fort"):
            return False
    if "apres_stop" in f:
        if avant is None:
            return None
        if avant != bool(f["apres_stop"]):
            return False
    return True


def _mes_hebdo(ag, M, retard=0, hasard=None):
    p = ag["p"]
    per = M.periode(1440)
    if per is None:
        m = _vide("bougies indisponibles")
        m["itv"] = 1440
        return m
    v, ref, f, mode = _hebdo_reglage(p.get("v")), _hebdo_reglage(None), p.get("filtre") or {}, p["mode"]
    if mode == "gain":
        cas, tem = [], []
        for S, i, r, avant in _hebdo_chaine(M, v, retard, hasard):
            if _hebdo_filtre(M, S, i, f, v, avant):
                cas.append((S.t[i + 1 + retard], r[0], S.sym))
        marche = {k: f[k] for k in ("btc", "btc_var", "largeur") if k in f}
        for sym in M.paires:                 # le temoin : un achat fait n'importe quand, dans le meme etat du marche
            S = M.serie(sym, 1440)
            if S:
                tem += [x for x in K.cas_temoins(S, v["h"]) if not marche or _hebdo_marche(M, x[0] - 86400, marche, v["L"])]
        return _mesure(cas, v["h"] * 86400, per, fk=K.FRAIS_K_MARCHE, fp=K.FRAIS_PAPIER, reserve=tem, horizon_s=v["h"] * 86400,
                       retardable=True, hasard=True, itv=1440)
    chaine = _hebdo_chaine(M, ref)
    commun = {"horizon_s": max(v["h"], ref["h"]) * 86400, "itv": 1440}
    bloc = max(v["h"], ref["h"]) * 86400
    if mode == "touche":
        cas = []
        for S, i, _r, _a in chaine:
            r = _hebdo_jouer(S, i, v)
            if r is not None:
                cas.append((S.t[i + 1], 1.0 if r[2] else 0.0, S.sym))
        return _mesure(cas, bloc, per, unite="part", base=HEBDO_BASE_STOP, **commun)
    if mode == "paire":
        cas, somme_v, somme_r = [], 0.0, 0.0
        for S, i, r0, _a in chaine:
            r1 = _hebdo_jouer(S, i, v)
            if r1 is None:
                continue
            cas.append((S.t[i + 1], (r1[0] - r1[1]) - (r0[0] - r0[1]), S.sym))
            somme_v += r1[0] - r1[1]
            somme_r += r0[0] - r0[1]
        n = len(cas)
        detail = f"variante {somme_v / n:+.2f} % net par achat, règle du bot {somme_r / n:+.2f} % net" if n else None
        return _mesure(cas, bloc, per, detail=detail, **commun)
    if mode == "compare":
        sens, autre = p.get("sens") or 1, p.get("autre") or {}
        cas, tem = [], []
        for S, i, r, avant in chaine:
            a = _hebdo_filtre(M, S, i, f, ref, avant)
            if a is None:
                continue
            x = (S.t[i + 1], sens * r[0], S.sym)
            if a:
                cas.append(x)
            elif not autre or _hebdo_filtre(M, S, i, autre, ref, avant):
                tem.append(x)
        return _mesure(cas, bloc, per, temoins=tem, **commun)
    raise KeyError(mode)


# --- controleurs du bot
def _mes_bot(ag, M, J):
    p = ag["p"]
    quoi = p["quoi"]
    if quoi == "filtre":
        v = [x for x in (J.vetos if J is not None else []) if x["couche"] == p["couche"]]
        if not v:
            anciens = getattr(J, "anciens", 0) if J is not None else 0
            if anciens:
                return _vide("aucun refus de ce filtre jugé par le juge corrigé pour l'instant ; "
                             f"les {anciens} anciens jugements, faussés par la devise, sont ignorés")
            return _vide("aucun refus de ce filtre jugé par le juge corrigé pour l'instant")
    if J is None or (not J.trades and not J.vetos):
        return _vide("journal du bot absent ou vide")
    jour = 86400
    if quoi == "filtre":
        tous = [x["t"] for x in J.vetos]
        return _mesure([(x["t"], -x["r"], x["sym"]) for x in v], jour, (min(tous), max(tous) + 1), unite="R")
    tr = J.trades
    if not tr:
        return _vide("aucun trade fermé dans le journal")
    per = (tr[0]["fermeture"], tr[-1]["fermeture"] + 1)

    def frais(t):
        return (K.FRAIS_K_LIMITE if t["sortie"] in ("tp", "tp_suivi", "tp_conviction") else K.FRAIS_K_MARCHE, K.FRAIS_PAPIER)
    if quoi in ("strategie", "sortie"):
        if quoi == "strategie":
            choix = [t for t in tr if t["strategie"].lower() == p["strategie"].lower()]
        else:
            choix = [t for t in tr if t["sortie"] == p["sortie"]]
        if not choix:
            return _vide("aucun trade de ce genre dans le journal")
        return _mesure([(t["fermeture"], t["brut"], t["sym"]) for t in choix], jour, per, frais_cas=[frais(t) for t in choix])
    if quoi in ("part_stops", "distance_stops"):
        depuis = [t for t in tr if t["fermeture"] >= DATE_DEPUIS]
        avant = [t for t in tr if t["fermeture"] < DATE_AVANT]
        if quoi == "part_stops":
            cas = [(t["fermeture"], 1.0 if t["sortie"] in SORTIES_STOP else 0.0, t["sym"]) for t in depuis]
            tem = [(t["fermeture"], 1.0 if t["sortie"] in SORTIES_STOP else 0.0, t["sym"]) for t in avant]
            unite = "part"
        else:
            cas = [(t["fermeture"], -t["sl"], t["sym"]) for t in depuis if t["sl"]]
            tem = [(t["fermeture"], -t["sl"], t["sym"]) for t in avant if t["sl"]]
            unite = "%"
        if not cas or not tem:
            return _vide("pas de trades des deux côtés des dates du 11/11 et du 26/11")
        detail = None
        if quoi == "part_stops":
            detail = (f"part des stops : {100 * sum(x[1] for x in tem) / len(tem):.0f} % avant le 11/11 ({len(tem)} trades), "
                      f"{100 * sum(x[1] for x in cas) / len(cas):.0f} % depuis le 26/11 ({len(cas)} trades)")
        else:
            detail = (f"stop moyen : {-sum(x[1] for x in tem) / len(tem):.2f} % avant le 11/11 ({len(tem)} trades), "
                      f"{-sum(x[1] for x in cas) / len(cas):.2f} % depuis le 26/11 ({len(cas)} trades)")
        return _mesure(cas, jour, (cas[0][0], cas[-1][0] + 1), temoins=tem, periode_temoins=(tem[0][0], tem[-1][0] + 1),
                       unite=unite, detail=detail)
    if quoi == "stops_serres":
        cas = []
        for t in tr:
            if t["sortie"] not in SORTIES_STOP or t["prix_entree"] <= 0:
                continue
            S = M.serie(t["sym"], 60) if M else None
            if not S:
                continue
            i = next((k for k in range(len(S)) if S.t[k] >= t["fermeture"]), None)
            if i is None or i + 24 > len(S) or S.t[i] - t["fermeture"] > 7200:
                continue
            # Le journal est en euros, les bougies en dollars : on compare des variations, pas des prix.
            reference = S.o[i]
            perte = t["brut"] / 100.0
            seuil = reference / (1.0 + perte) if perte > -0.9 else None
            if not seuil:
                continue
            cas.append((t["fermeture"], 1.0 if max(S.c[i:i + 24]) > seuil else 0.0, t["sym"]))
        if not cas:
            return _vide("aucune sortie par stop couverte par les bougies gardées")
        return _mesure(cas, jour, per, unite="part", base=0.5)
    if quoi == "stop_vs_autres":
        cas = [(t["fermeture"], -t["sl"], t["sym"]) for t in tr if t["sl"] and t["sortie"] in SORTIES_STOP]
        tem = [(t["fermeture"], -t["sl"], t["sym"]) for t in tr if t["sl"] and t["sortie"] not in SORTIES_STOP]
        if not cas or not tem:
            return _vide("distance de stop absente du journal")
        return _mesure(cas, jour, per, temoins=tem)
    if quoi == "ouvertures_apres_midi":
        cas = [(t["fermeture"], -(t["brut"] - K.FRAIS_PAPIER), t["sym"]) for t in tr if 13 <= (t["ouverture"] % 86400) // 3600 < 17]
        tem = [(t["fermeture"], -(t["brut"] - K.FRAIS_PAPIER), t["sym"]) for t in tr if not 13 <= (t["ouverture"] % 86400) // 3600 < 17]
        if not cas or not tem:
            return _vide("pas de trades des deux côtés")
        return _mesure(cas, jour, per, temoins=tem)
    raise KeyError(quoi)


# --- meteo du marche
def _panier(M):
    def calcul():
        B = M.serie(BTC, 1440)
        if not B:
            return None
        n = len(B)
        idx = {sym: M.index(sym, 1440) for sym in M.paires}
        ser = {sym: M.serie(sym, 1440) for sym in M.paires}
        r, etendue, larg, vert, rouge, haut, bas, disp, alts, volume = ([None] * n for _ in range(10))
        rend_par = {sym: [None] * n for sym in M.paires}
        for d, t in enumerate(B.t):
            rs, es, n_dessus, n_haut, n_bas, n_ma, vol = [], [], 0, 0, 0, 0, 0.0
            for sym in M.paires:
                S = ser[sym]
                i = idx[sym].get(t) if S else None
                if i is None or i < 1 or S.c[i - 1] <= 0:
                    continue
                x = (S.c[i] / S.c[i - 1] - 1.0) * 100.0
                rend_par[sym][d] = x
                rs.append((sym, x))
                es.append((S.h[i] - S.l[i]) / S.c[i - 1] * 100.0)
                vol += S.v[i] * S.c[i]
                m = S.ind("sma", 20)[i]
                if m is not None:
                    n_ma += 1
                    n_dessus += S.c[i] > m
                hh, ll = S.ind("haut_avant", 20)[i], S.ind("bas_avant", 20)[i]
                if hh is not None:
                    n_haut += S.c[i] > hh
                    n_bas += S.c[i] < ll
            if len(rs) < 8:
                continue
            xs = [x for _, x in rs]
            moy = sum(xs) / len(xs)
            r[d], etendue[d] = moy, sum(es) / len(es)
            vert[d], rouge[d] = sum(x > 0 for x in xs) / len(xs), sum(x < 0 for x in xs) / len(xs)
            disp[d] = (sum((x - moy) ** 2 for x in xs) / len(xs)) ** 0.5
            autres = [x for s, x in rs if s != BTC]
            alts[d] = sum(autres) / len(autres) if autres else None
            volume[d] = vol
            if n_ma >= 8:
                larg[d], haut[d], bas[d] = n_dessus / n_ma, n_haut / n_ma, n_bas / n_ma
        # correlation moyenne des cryptos a Bitcoin sur 20 jours
        corr = [None] * n
        rb = rend_par[BTC]
        for d in range(20, n):
            fb = rb[d - 19:d + 1]
            if None in fb:
                continue
            mb = sum(fb) / 20
            vb = sum((x - mb) ** 2 for x in fb)
            cs = []
            for sym in M.paires:
                if sym == BTC:
                    continue
                fs = rend_par[sym][d - 19:d + 1]
                if None in fs:
                    continue
                ms = sum(fs) / 20
                vs = sum((x - ms) ** 2 for x in fs)
                if vb > 0 and vs > 0:
                    cs.append(sum((a - mb) * (b - ms) for a, b in zip(fb, fs)) / (vb * vs) ** 0.5)
            if len(cs) >= 8:
                corr[d] = sum(cs) / len(cs)
        E = M.serie(ETH, 1440)
        ie = M.index(ETH, 1440)
        eth7 = [None] * n
        if E:
            ve = E.ind("var", 7)
            for d, t in enumerate(B.t):
                j = ie.get(t)
                eth7[d] = ve[j] if j is not None else None
        return {"B": B, "n": n, "r": r, "etendue": etendue, "larg": larg, "vert": vert, "rouge": rouge, "haut": haut,
                "bas": bas, "disp": disp, "alts": alts, "volume": volume, "corr": corr, "eth7": eth7, "btc": rb}
    return M.memo("panier", calcul)


def _somme(x, d, k):
    """Somme des k valeurs qui se terminent au jour d (None s'il en manque)."""
    if d - k + 1 < 0:
        return None
    f = x[d - k + 1:d + 1]
    return None if None in f else sum(f)


def _quantile(x, d, q, recul=250):
    f = sorted(v for v in x[max(0, d - recul):d] if v is not None)
    return f[int(q * (len(f) - 1))] if len(f) >= 60 else None


def _regime(P, code, d):
    """True / False / None (inconnu) : le regime est-il present a la cloture du jour d ?"""
    B = P["B"]
    c = B.c

    def v(nom, *a):
        return B.ind(nom, *a)[d]
    if code in ("btc_sur_ma50", "btc_sous_ma50"):
        m = v("sma", 50)
        return None if m is None else (c[d] > m) == (code == "btc_sur_ma50")
    if code in ("btc_sur_ma200", "btc_sous_ma200"):
        m = v("sma", 200)
        return None if m is None else (c[d] > m) == (code == "btc_sur_ma200")
    if code in ("ma20_monte", "ma20_baisse"):
        m = B.ind("sma", 20)
        if d < 5 or m[d - 5] is None:
            return None
        return (m[d] > m[d - 5]) == (code == "ma20_monte")
    if code in ("adx_fort", "adx_faible"):
        a = B.ind("adx", 14)[0][d]
        return None if a is None else (a > 25 if code == "adx_fort" else a < 15)
    if code in ("pres_du_sommet", "loin_du_sommet"):
        hh = v("max_h", 90)
        return None if hh is None else (c[d] >= 0.95 * hh if code == "pres_du_sommet" else c[d] <= 0.80 * hh)
    if code in ("vol_haute", "vol_basse"):
        a, b = v("atr", 14), v("atr", 100)
        return None if a is None or b is None else (a > 1.5 * b if code == "vol_haute" else a < 0.7 * b)
    if code in ("vol_monte", "vol_retombe"):
        a, b = v("atr", 7), v("atr", 28)
        return None if a is None or b is None else (a > 1.5 * b if code == "vol_monte" else a < 0.7 * b)
    if code in ("jour_de_choc", "jour_d_euphorie"):
        x = P["r"][d]
        return None if x is None else (x <= -5 if code == "jour_de_choc" else x >= 5)
    if code in ("couloir_etroit", "couloir_large"):
        hh, ll = v("max_h", 7), v("min_l", 7)
        if hh is None or ll <= 0:
            return None
        e = (hh / ll - 1) * 100
        return e < 6 if code == "couloir_etroit" else e > 20
    if code in ("largeur_forte", "largeur_faible"):
        x = P["larg"][d]
        return None if x is None else (x > 0.7 if code == "largeur_forte" else x < 0.3)
    if code == "jour_tout_vert":
        return None if P["vert"][d] is None else P["vert"][d] > 0.8
    if code == "jour_tout_rouge":
        return None if P["rouge"][d] is None else P["rouge"][d] > 0.8
    if code == "sommets_nombreux":
        return None if P["haut"][d] is None else P["haut"][d] > 0.5
    if code == "creux_nombreux":
        return None if P["bas"][d] is None else P["bas"][d] > 0.5
    if code in ("largeur_s_ameliore", "largeur_se_degrade"):
        if d < 5 or P["larg"][d] is None or P["larg"][d - 5] is None:
            return None
        e = P["larg"][d] - P["larg"][d - 5]
        return e >= 0.3 if code == "largeur_s_ameliore" else e <= -0.3
    if code in ("dispersion_forte", "dispersion_faible"):
        x = P["disp"][d]
        q = _quantile(P["disp"], d, 0.75 if code == "dispersion_forte" else 0.25)
        return None if x is None or q is None else (x > q if code == "dispersion_forte" else x < q)
    if code in ("correlation_forte", "correlation_faible"):
        x = P["corr"][d]
        return None if x is None else (x > 0.8 if code == "correlation_forte" else x < 0.5)
    if code in ("btc_devant", "autres_devant"):
        a, b = _somme(P["btc"], d, 7), _somme(P["alts"], d, 7)
        return None if a is None or b is None else (a - b >= 5 if code == "btc_devant" else b - a >= 5)
    if code in ("eth_devant", "eth_derriere"):
        a, b = P["eth7"][d], v("var", 7)
        return None if a is None or b is None else (a - b >= 3 if code == "eth_devant" else a - b <= -3)
    if code in ("trois_jours_rouges", "trois_jours_verts"):
        f = P["r"][d - 2:d + 1] if d >= 2 else [None]
        if None in f or len(f) < 3:
            return None
        return all(x < 0 for x in f) if code == "trois_jours_rouges" else all(x > 0 for x in f)
    if code in ("volume_fort", "volume_faible"):
        f = [x for x in P["volume"][max(0, d - 20):d] if x is not None]
        if len(f) < 15 or P["volume"][d] is None:
            return None
        m = sum(f) / len(f)
        return P["volume"][d] > 2 * m if code == "volume_fort" else P["volume"][d] < 0.6 * m
    if code in ("semaine_euphorique", "semaine_noire"):
        s = _somme(P["r"], d, 7)
        return None if s is None else (s > 15 if code == "semaine_euphorique" else s < -15)
    raise KeyError(code)


def _mes_meteo(ag, M):
    p = ag["p"]
    P = _panier(M)
    if P is None:
        return _vide("bougies journalières indisponibles")
    n, B, k = P["n"], P["B"], p["jours"]
    cas, tem, actif = [], [], None
    for d in range(n):
        etat = _regime(P, p["regime"], d)
        if d == n - 1:
            actif = etat
        if etat is None or d + k >= n:
            continue
        if p["cible"] == "rend":
            x = _somme(P["r"], d + k, k)
        elif p["cible"] == "ampl":
            x = _somme(P["r"], d + k, k)
            x = None if x is None else abs(x)
        elif p["cible"] == "agit":
            x = _somme(P["etendue"], d + k, k)
            x = None if x is None else x / k
        else:
            a, b = _somme(P["alts"], d + k, k), _somme(P["btc"], d + k, k)
            x = None if a is None or b is None else a - b
        if x is None:
            continue
        (cas if etat else tem).append((B.t[d + 1], p["sens"] * x, "MARCHE"))
    if p["cible"] == "alts":
        tem = None
    return _mesure(cas, max(86400, k * 86400), (B.t[0], B.t[-1] + 86400), temoins=tem, unite="pt", actif=actif, itv=1440)


def mesurer(ag, M, J=None, retard=0, hasard=None):
    """Les cas de l'agent. Rend un dictionnaire :
    cas [(instant, valeur brute, etiquette)], temoins (ou None), bloc_s (largeur d'une grappe), periode (debut, fin),
    fk / fp (frais Kraken et frais du bot a blanc a deduire de chaque cas ; frais_cas si les frais varient),
    reserve (achats « n'importe quand », pour le contradicteur du temoin), detail, actif (meteo : regime present).
    `retard` : achat une bougie plus tard ; `hasard` : generateur aleatoire pour placer les achats au hasard."""
    genre = ag["type"]
    if genre == "evt":
        return _mes_evt(ag, M, retard, hasard)
    if genre == "force":
        return _mes_force(ag, M)
    if genre == "horloge":
        return _mes_horloge(ag, M)
    if genre == "lien":
        return _mes_lien(ag, M, retard, hasard)
    if genre == "rang":
        return _mes_rang(ag, M, retard, hasard)
    if genre == "risque":
        return _mes_risque(ag, M)
    if genre == "hebdo":
        return _mes_hebdo(ag, M, retard, hasard)
    if genre == "bot":
        M.vus.add("journal")
        return _mes_bot(ag, M, J)
    if genre == "meteo":
        return _mes_meteo(ag, M)
    raise KeyError(genre)


def generateur(graine):
    return random.Random(graine)
