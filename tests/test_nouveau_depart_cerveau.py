# -*- coding: utf-8 -*-
"""nouveau_depart_cerveau.py : les notes du cerveau sont archivees (rien n'est efface), le seuil repart de sa base,
et « annuler » remet les anciennes notes en y ajoutant les nouvelles. Aucun service n'est touche pendant les tests."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cerveau as CV
import nouveau_depart_cerveau as ND

# Les notes relevees sur le VPS le 10/12/2026 a 18:15 UTC
NOTES = {"<60": {"tp": 143, "sl": 193, "neutre": 73}, "60-69": {"tp": 21, "sl": 79, "neutre": 142},
         "70-79": {"tp": 45, "sl": 115, "neutre": 174}, "80-89": {"tp": 1, "sl": 1, "neutre": 2}}


def _journal():
    return {"cree_le": "2026-10-18 13:01", "seuil": 80, "manquees": 191, "calibration": json.loads(json.dumps(NOTES)),
            "decisions": [
                {"date": "2026-12-01 10:00", "action": "RIEN", "sym": "ARBUSDT", "confiance": 65, "etape": "porte", "proposition": True,
                 "modele": "gemini-2.5-flash", "evaluee": True, "resultat": "sl"},
                {"date": "2026-12-01 12:00", "action": "ACHAT", "sym": "SOLUSDT", "confiance": 72, "etape": "achat",
                 "modele": "gemini-2.5-flash", "evaluee": True, "resultat": "tp"},
                {"date": "2026-12-10 17:51", "action": "RIEN", "sym": "AAVEUSDT", "confiance": 68, "etape": "porte", "proposition": True,
                 "modele": "openai/gpt-oss-120b"},
                {"date": "2026-12-10 17:57", "action": "RIEN", "sym": "AAVEUSDT", "confiance": 0, "etape": "analyste",
                 "modele": "nvidia/nemotron-3-ultra-550b-a55b:free"}]}


@pytest.fixture
def dossier(tmp_path, monkeypatch):
    monkeypatch.setenv("SANS_REDEMARRAGE", "1")
    monkeypatch.setattr(ND, "RACINE", str(tmp_path))
    monkeypatch.setattr(ND, "FICHIER", str(tmp_path / "journal_decisions.json"))
    monkeypatch.setattr(ND, "DOSSIER_SAUVEGARDE", str(tmp_path / "sauvegardes" / "nouveau_depart_cerveau"))
    monkeypatch.setattr(ND, "_sudo", lambda *a, **k: pytest.fail("aucun service ne doit etre touche pendant les tests"))
    (tmp_path / "journal_decisions.json").write_text(json.dumps(_journal(), indent=1, ensure_ascii=False), encoding="utf-8")
    return tmp_path


def _lu(dossier):
    return json.loads((dossier / "journal_decisions.json").read_text(encoding="utf-8"))


def test_les_notes_du_vps_donnent_bien_un_seuil_de_80():
    """Le constat de depart : 21 % en 60-69 et 28 % en 70-79 poussent le seuil a 80, que 4 propositions seulement ont atteint."""
    assert CV.seuil_adaptatif(_journal()) == 80
    assert ND.seuil(_journal()) == 80
    assert ND._n(NOTES["80-89"]) + NOTES["80-89"]["neutre"] == 4


def test_installer_archive_les_notes_et_le_seuil_repart_de_la_base(dossier, capsys):
    avant = _lu(dossier)
    assert ND.installer() == 0
    sortie = capsys.readouterr().out
    assert "NOUVEAU_DEPART_CERVEAU_POSE" in sortie and "80 -> 60" in sortie and "Aucun achat n'est garanti" in sortie
    assert "gemini-2.5-flash 1 objectif(s) / 1 stop(s)" in sortie
    d = _lu(dossier)
    assert d["calibration"] == {} and d["seuil"] == CV.SEUIL_CONFIANCE_BASE == CV.seuil_adaptatif(d)
    assert d["calibration_archives"][-1]["calibration"] == NOTES and d["calibration_archives"][-1]["seuil"] == 80
    assert d[ND.MARQUE]["seuil_avant"] == 80
    assert d["decisions"] == avant["decisions"] and d["manquees"] == 191 and d["cree_le"] == avant["cree_le"]   # rien d'autre ne bouge
    garde = dossier / "sauvegardes" / "nouveau_depart_cerveau" / "journal_decisions.json"
    assert json.loads(garde.read_text(encoding="utf-8")) == avant
    assert not [f for f in os.listdir(dossier) if ".tmp" in f]


def test_installer_deux_fois_ne_change_rien(dossier, capsys):
    assert ND.installer() == 0
    une = (dossier / "journal_decisions.json").read_bytes()
    capsys.readouterr()
    assert ND.installer() == 0
    assert "deja en place" in capsys.readouterr().out
    assert (dossier / "journal_decisions.json").read_bytes() == une
    assert len(_lu(dossier)["calibration_archives"]) == 1


def test_la_suite_reste_automatique(dossier):
    """Apres le nouveau depart, le cerveau regle encore son seuil tout seul : 8 cas perdants en 60-69 le remontent a 70."""
    ND.installer()
    d = _lu(dossier)
    d["calibration"] = {"60-69": {"tp": 2, "sl": 6, "neutre": 0}}
    assert CV.seuil_adaptatif(d) == 70
    d["calibration"] = {"60-69": {"tp": 4, "sl": 4, "neutre": 0}}
    assert CV.seuil_adaptatif(d) == 60


def test_annuler_remet_les_anciennes_notes_et_ajoute_les_nouvelles(dossier, capsys):
    ND.installer()
    d = _lu(dossier)
    d["calibration"] = {"60-69": {"tp": 3, "sl": 1, "neutre": 2}, "90+": {"tp": 1, "sl": 0, "neutre": 0}}
    (dossier / "journal_decisions.json").write_text(json.dumps(d), encoding="utf-8")
    capsys.readouterr()
    assert ND.annuler() == 0
    assert "NOUVEAU_DEPART_CERVEAU_ANNULE" in capsys.readouterr().out
    d = _lu(dossier)
    assert ND.MARQUE not in d and "calibration_archives" not in d
    assert d["calibration"]["60-69"] == {"tp": 24, "sl": 80, "neutre": 144}
    assert d["calibration"]["70-79"] == NOTES["70-79"] and d["calibration"]["90+"] == {"tp": 1, "sl": 0, "neutre": 0}
    assert d["seuil"] == CV.seuil_adaptatif(d) == 80
    assert ND.annuler() == 1                                  # plus rien a annuler
    assert ND.installer() == 0                                # et on peut le reposer


def test_etat_ne_change_rien(dossier, capsys):
    brut = (dossier / "journal_decisions.json").read_bytes()
    assert ND.etat() == 1
    assert "pas pose" in capsys.readouterr().out and (dossier / "journal_decisions.json").read_bytes() == brut
    ND.installer()
    capsys.readouterr()
    assert ND.etat() == 0
    assert "Nouveau depart pose le" in capsys.readouterr().out


@pytest.mark.parametrize("contenu", ["", "pas du json", "[1, 2]", '{"decisions": "x"}'])
def test_fichier_illisible_ou_inattendu_rien_n_est_touche(dossier, capsys, contenu):
    (dossier / "journal_decisions.json").write_text(contenu, encoding="utf-8")
    assert ND.installer() == 1 and ND.annuler() == 1 and ND.etat() == 1
    assert "Rien n'a ete change" in capsys.readouterr().out
    assert (dossier / "journal_decisions.json").read_text(encoding="utf-8") == contenu
    assert not (dossier / "sauvegardes").exists()


def test_fichier_absent(dossier, capsys):
    os.remove(dossier / "journal_decisions.json")
    assert ND.installer() == 1
    assert "introuvable" in capsys.readouterr().out


def test_services_arretes_puis_relances_meme_si_l_ecriture_echoue(dossier, monkeypatch, capsys):
    monkeypatch.delenv("SANS_REDEMARRAGE")
    monkeypatch.setenv("ATTENTE_S", "0")
    appels, etat = [], {"actif": True}
    def sudo(*a, **k):
        appels.append(a)
        if a[:2] == ("systemctl", "stop"):
            etat["actif"] = False
        if a[:2] == ("systemctl", "start"):
            etat["actif"] = True
        return True
    monkeypatch.setattr(ND, "_sudo", sudo)
    monkeypatch.setattr(ND, "_actif", lambda s: etat["actif"])
    assert ND.installer() == 0
    assert [a[:2] for a in appels if a[0] == "systemctl"] == [("systemctl", "stop")] * 2 + [("systemctl", "start")] * 2
    assert _lu(dossier)["calibration"] == {}
    # l'ecriture echoue : les services repartent quand meme, et le fichier est celui d'avant
    ND.annuler()
    avant = (dossier / "journal_decisions.json").read_bytes()
    del appels[:]
    monkeypatch.setattr(ND, "_ecrire", lambda d: (_ for _ in ()).throw(OSError("disque plein")))
    capsys.readouterr()
    assert ND.installer() == 1
    assert "disque plein" in capsys.readouterr().out
    assert [a[1] for a in appels if a[0] == "systemctl"] == ["stop", "stop", "start", "start"] and etat["actif"]
    assert (dossier / "journal_decisions.json").read_bytes() == avant


def test_sudo_refuse_rien_n_est_touche(dossier, monkeypatch, capsys):
    monkeypatch.delenv("SANS_REDEMARRAGE")
    monkeypatch.setattr(ND, "_sudo", lambda *a, **k: False)
    monkeypatch.setattr(ND, "_actif", lambda s: True)
    avant = (dossier / "journal_decisions.json").read_bytes()
    assert ND.installer() == 1
    assert "Rien n'a ete change" in capsys.readouterr().out
    assert (dossier / "journal_decisions.json").read_bytes() == avant
