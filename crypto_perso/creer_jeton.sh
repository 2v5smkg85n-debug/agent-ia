#!/usr/bin/env bash
# creer_jeton.sh — cree un jeton (une « crypto » a soi) sur le reseau Solana, depuis le VPS.
#
#   bash crypto_perso/creer_jeton.sh adresse essai|reel                      prepare les outils et le portefeuille, donne l'adresse a alimenter
#   bash crypto_perso/creer_jeton.sh creer essai|reel "Nom" SYMBOLE QUANTITE [LIEN]   cree le jeton
#   bash crypto_perso/creer_jeton.sh etat                                    rappelle les jetons deja crees
#   bash crypto_perso/creer_jeton.sh lien essai|reel SYMBOLE LIEN            inscrit dans le jeton le lien vers sa fiche (logo, description)
#   bash crypto_perso/creer_jeton.sh envoyer essai|reel SYMBOLE ADRESSE QUANTITE|tout   envoie des jetons vers un autre portefeuille
#   bash crypto_perso/creer_jeton.sh tamponner essai|reel SYMBOLE FICHIER_OU_LIEN ["Titre"]   tampon de date : depense 1 jeton pour prouver qu'un fichier existait
#   bash crypto_perso/creer_jeton.sh verifier essai|reel FICHIER_OU_LIEN [REFERENCE]   reverifie un tampon (lecture seule, sans portefeuille)
#   bash crypto_perso/creer_jeton.sh tampons                                 liste les tampons poses
#
# essai = reseau de test de Solana (devnet) : gratuit, sans valeur. reel = reseau principal : coute quelques centimes de SOL.
# Le jeton est au standard Token-2022 : nom et symbole inscrits dans le jeton, 6 decimales, quantite FIXE (la creation
# de nouvelles unites est desactivee apres l'emission ; aucun pouvoir de geler les comptes).
# La cle du portefeuille reste dans crypto_perso/donnees/portefeuille.json : ce script ne l'affiche jamais.
# Creer un jeton ne lui donne aucune valeur ; le vendre au public en Europe est encadre (reglement MiCA).
set -u
ICI="$(cd "$(dirname "$0")" && pwd)"
DONNEES="${JETON_DOSSIER:-$ICI/donnees}"
CLE="$DONNEES/portefeuille.json"
CONFIG="$DONNEES/config.yml"
REGISTRE="$DONNEES/jetons.jsonl"
MINIMUM="0.02"
export PATH="$HOME/.local/share/solana/install/active_release/bin:$PATH"

dire() { printf '%s\n' "$*"; }
echec() { dire "ARRET : $*"; exit 1; }

mode="${1:-}"
reseau="${2:-}"

reseau_url() {
    case "$reseau" in
        essai) URL="${JETON_URL:-https://api.devnet.solana.com}"; GRAPPE="?cluster=devnet" ;;
        reel) URL="${JETON_URL:-https://api.mainnet-beta.solana.com}"; GRAPPE="" ;;
        *) echec "indiquer le reseau : essai (gratuit, sans valeur) ou reel" ;;
    esac
}

preparer() {
    mkdir -p "$DONNEES" && chmod 700 "$DONNEES"
    if ! command -v solana >/dev/null 2>&1 || ! command -v spl-token >/dev/null 2>&1; then
        libre=$(df -Pm "$HOME" | awk 'NR==2 {print $4}')
        [ "${libre:-0}" -ge 600 ] || echec "il faut 600 Mo libres pour les outils Solana (libre : ${libre:-?} Mo)"
        dire "Installation des outils Solana (environ 250 Mo, une minute)..."
        sh -c "$(curl -sSfL https://release.anza.xyz/stable/install)" >/dev/null 2>&1
        command -v solana >/dev/null 2>&1 && command -v spl-token >/dev/null 2>&1 || echec "l'installation des outils Solana a echoue"
    fi
    if [ ! -s "$CLE" ]; then
        solana-keygen new --no-bip39-passphrase --silent -o "$CLE" >/dev/null 2>&1 || echec "creation du portefeuille impossible"
        chmod 600 "$CLE"
        dire "Portefeuille cree. Sa cle est le fichier crypto_perso/donnees/portefeuille.json : ne jamais le montrer ni l'envoyer."
    fi
    solana config set --config "$CONFIG" --url "$URL" --keypair "$CLE" >/dev/null 2>&1 || echec "reglage du reseau impossible"
    ADRESSE=$(solana address --config "$CONFIG") || echec "adresse illisible"
}

jeton_de() { grep "\"reseau\": \"$reseau\", \"symbole\": \"$1\"" "$REGISTRE" 2>/dev/null | tail -1 | sed -n 's/.*"jeton": "\([^"]*\)".*/\1/p'; }

solde() { solana balance --config "$CONFIG" 2>/dev/null | awk '{print $1}'; }

montrer_adresse() {
    S=$(solde)
    dire "Reseau  : $reseau"
    dire "Adresse : $ADRESSE"
    dire "Solde   : ${S:-illisible} SOL (il en faut $MINIMUM pour creer un jeton)"
    if [ "$reseau" = "essai" ]; then
        dire "SOL d'essai gratuits : ouvrir https://faucet.solana.com dans Safari, coller l'adresse, choisir devnet."
    else
        dire "Pour alimenter : envoyer un peu de SOL (0,05 suffit largement) a cette adresse, reseau Solana."
    fi
}

case "$mode" in
adresse)
    reseau_url; preparer; montrer_adresse
    ;;
creer)
    reseau_url
    NOM="${3:-}"; SYMBOLE="${4:-}"; QUANTITE="${5:-}"; LIEN="${6:-}"
    [ -n "$NOM" ] && [ "${#NOM}" -le 32 ] || echec "le nom doit faire de 1 a 32 caracteres"
    printf '%s' "$SYMBOLE" | grep -Eq '^[A-Z0-9]{2,10}$' || echec "le symbole doit faire de 2 a 10 lettres majuscules ou chiffres (exemple : ABC)"
    printf '%s' "$QUANTITE" | grep -Eq '^[1-9][0-9]{0,12}$' || echec "la quantite doit etre un nombre entier (au plus 9 999 999 999 999)"
    preparer
    S=$(solde)
    if ! awk -v s="${S:-0}" -v m="$MINIMUM" 'BEGIN {exit !(s + 0 >= m + 0)}'; then
        montrer_adresse
        echec "pas assez de SOL sur le portefeuille : rien n'a ete cree"
    fi
    if [ -s "$REGISTRE" ] && grep -q "\"reseau\": \"$reseau\", \"symbole\": \"$SYMBOLE\"" "$REGISTRE" && [ "${JETON_REFAIRE:-0}" != "1" ]; then
        echec "un jeton $SYMBOLE existe deja sur le reseau $reseau (bash crypto_perso/creer_jeton.sh etat)"
    fi
    FRAPPE="$DONNEES/frappe.$$.json"
    solana-keygen new --no-bip39-passphrase --silent -o "$FRAPPE" >/dev/null 2>&1 || echec "preparation du jeton impossible"
    JETON=$(solana-keygen pubkey "$FRAPPE")
    T="spl-token --config $CONFIG --program-2022"
    dire "1/5 creation du jeton $JETON"
    $T create-token --decimals 6 --enable-metadata "$FRAPPE" >/dev/null 2>"$DONNEES/erreur.log" || { rm -f "$FRAPPE"; echec "creation refusee : $(tail -1 "$DONNEES/erreur.log")"; }
    rm -f "$FRAPPE"
    dire "2/5 inscription du nom et du symbole"
    $T initialize-metadata "$JETON" "$NOM" "$SYMBOLE" "$LIEN" >/dev/null 2>"$DONNEES/erreur.log" || echec "nom refuse : $(tail -1 "$DONNEES/erreur.log")"
    dire "3/5 ouverture du compte qui recoit les jetons"
    $T create-account "$JETON" >/dev/null 2>"$DONNEES/erreur.log" || echec "compte refuse : $(tail -1 "$DONNEES/erreur.log")"
    dire "4/5 emission de $QUANTITE $SYMBOLE"
    $T mint "$JETON" "$QUANTITE" >/dev/null 2>"$DONNEES/erreur.log" || echec "emission refusee : $(tail -1 "$DONNEES/erreur.log")"
    dire "5/5 quantite fixee pour toujours (plus aucune creation possible)"
    $T authorize "$JETON" mint --disable >/dev/null 2>"$DONNEES/erreur.log" || echec "verrouillage refuse : $(tail -1 "$DONNEES/erreur.log")"
    printf '{"date": "%s", "reseau": "%s", "symbole": "%s", "nom": "%s", "quantite": %s, "jeton": "%s", "detenteur": "%s"}\n' \
        "$(date -u +%Y-%m-%dT%H:%MZ)" "$reseau" "$SYMBOLE" "$(printf '%s' "$NOM" | sed 's/[\\"]/ /g')" "$QUANTITE" "$JETON" "$ADRESSE" >> "$REGISTRE"
    dire ""
    dire "JETON_CREE  $NOM ($SYMBOLE)  reseau $reseau"
    dire "Adresse du jeton : $JETON"
    dire "Quantite : $QUANTITE, toute sur ton portefeuille $ADRESSE"
    dire "Le voir : https://explorer.solana.com/address/$JETON$GRAPPE"
    dire "Solde restant : $(solde) SOL"
    ;;
lien)
    reseau_url
    SYMBOLE="${3:-}"; LIEN="${4:-}"
    JETON=$(jeton_de "$SYMBOLE")
    [ -n "$JETON" ] || echec "aucun jeton $SYMBOLE cree sur le reseau $reseau (bash crypto_perso/creer_jeton.sh etat)"
    printf '%s' "$LIEN" | grep -Eq '^https://[A-Za-z0-9._~:/?#@!$&()*+,;=%-]{4,190}$' || echec "le lien doit commencer par https:// et faire moins de 200 caracteres"
    preparer
    spl-token --config "$CONFIG" --program-2022 update-metadata "$JETON" uri "$LIEN" >/dev/null 2>"$DONNEES/erreur.log" || echec "lien refuse : $(tail -1 "$DONNEES/erreur.log")"
    dire "LIEN_INSCRIT  $SYMBOLE  reseau $reseau"
    dire "Fiche : $LIEN"
    dire "Le voir : https://explorer.solana.com/address/$JETON$GRAPPE"
    dire "Solde restant : $(solde) SOL"
    ;;
envoyer)
    reseau_url
    SYMBOLE="${3:-}"; DEST="${4:-}"; QUANTITE="${5:-}"
    JETON=$(jeton_de "$SYMBOLE")
    [ -n "$JETON" ] || echec "aucun jeton $SYMBOLE cree sur le reseau $reseau (bash crypto_perso/creer_jeton.sh etat)"
    printf '%s' "$DEST" | grep -Eq '^[1-9A-HJ-NP-Za-km-z]{32,44}$' || echec "l'adresse du destinataire n'a pas la forme d'une adresse Solana"
    [ "$DEST" != "$JETON" ] || echec "c'est l'adresse du jeton, pas celle d'un portefeuille"
    if [ "$QUANTITE" = "tout" ]; then MONTANT="ALL"; else
        printf '%s' "$QUANTITE" | grep -Eq '^[1-9][0-9]{0,12}$' || echec "la quantite doit etre un nombre entier, ou le mot tout"
        MONTANT="$QUANTITE"
    fi
    preparer
    [ "$DEST" != "$ADRESSE" ] || echec "c'est deja l'adresse de ce portefeuille"
    S=$(solde)
    awk -v s="${S:-0}" 'BEGIN {exit !(s + 0 >= 0.004)}' || echec "il faut au moins 0,004 SOL sur ce portefeuille pour ouvrir le compte du destinataire (solde : ${S:-?})"
    AVOIR=$(spl-token --config "$CONFIG" --program-2022 balance "$JETON" 2>/dev/null)
    awk -v a="${AVOIR:-0}" 'BEGIN {exit !(a + 0 > 0)}' || echec "ce portefeuille n'a plus de $SYMBOLE a envoyer"
    dire "Envoi de $QUANTITE $SYMBOLE vers $DEST"
    spl-token --config "$CONFIG" --program-2022 transfer "$JETON" "$MONTANT" "$DEST" --fund-recipient --allow-unfunded-recipient >/dev/null 2>"$DONNEES/erreur.log" || echec "envoi refuse : $(tail -1 "$DONNEES/erreur.log")"
    RESTE=$(spl-token --config "$CONFIG" --program-2022 balance "$JETON" 2>/dev/null)
    RECU=$(spl-token --config "$CONFIG" --program-2022 balance "$JETON" --owner "$DEST" 2>/dev/null)
    dire "ENVOI_FAIT  $SYMBOLE  reseau $reseau"
    dire "Chez le destinataire : ${RECU:-illisible} $SYMBOLE"
    dire "Reste sur ce portefeuille : ${RESTE:-0} $SYMBOLE et $(solde) SOL"
    ;;
tamponner)
    reseau_url
    SYMBOLE="${3:-}"; SOURCE="${4:-}"; TITRE="${5:-}"
    JETON=$(jeton_de "$SYMBOLE")
    [ -n "$JETON" ] || echec "aucun jeton $SYMBOLE cree sur le reseau $reseau (bash crypto_perso/creer_jeton.sh etat)"
    case "$SOURCE" in
        https://*|sha256:*) ;;
        *) [ -f "$SOURCE" ] || echec "fichier introuvable : indiquer un fichier du VPS ou un lien https://" ;;
    esac
    preparer
    ENVOI="--telegram"; [ "${TAMPON_TELEGRAM:-oui}" = "non" ] && ENVOI=""        # le bot Telegram repond lui-meme
    exec python3 "$ICI/tampon.py" tamponner --donnees "$DONNEES" --reseau "$reseau" --url "$URL" --config "$CONFIG" --adresse "$ADRESSE" --jeton "$JETON" --symbole "$SYMBOLE" --source "$SOURCE" --titre "$TITRE" $ENVOI
    ;;
verifier)
    reseau_url
    SOURCE="${3:-}"; REFERENCE="${4:-}"
    case "$SOURCE" in
        https://*|sha256:*) ;;
        *) [ -f "$SOURCE" ] || echec "fichier introuvable : indiquer un fichier du VPS ou un lien https://" ;;
    esac
    exec python3 "$ICI/tampon.py" verifier --donnees "$DONNEES" --reseau "$reseau" --url "$URL" --source "$SOURCE" --signature "$REFERENCE"
    ;;
tampons)
    exec python3 "$ICI/tampon.py" tampons --donnees "$DONNEES"
    ;;
etat)
    if [ -s "$REGISTRE" ]; then cat "$REGISTRE"; else dire "Aucun jeton cree pour l'instant."; fi
    ;;
*)
    dire "Usage : bash crypto_perso/creer_jeton.sh adresse essai|reel"
    dire "        bash crypto_perso/creer_jeton.sh creer essai|reel \"Nom\" SYMBOLE QUANTITE"
    dire "        bash crypto_perso/creer_jeton.sh lien essai|reel SYMBOLE LIEN"
    dire "        bash crypto_perso/creer_jeton.sh envoyer essai|reel SYMBOLE ADRESSE QUANTITE|tout"
    dire "        bash crypto_perso/creer_jeton.sh tamponner essai|reel SYMBOLE FICHIER_OU_LIEN [\"Titre\"]"
    dire "        bash crypto_perso/creer_jeton.sh verifier essai|reel FICHIER_OU_LIEN [REFERENCE]"
    dire "        bash crypto_perso/creer_jeton.sh tampons"
    dire "        bash crypto_perso/creer_jeton.sh etat"
    exit 1
    ;;
esac
