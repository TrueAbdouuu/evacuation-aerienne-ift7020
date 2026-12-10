#!/usr/bin/env python3
"""APPROCHE 2 : campagne d'expériences de la PLNE exacte. Résultats : resultats/a2/a2_<exp>.csv (reprenables).

  python a2_experiences.py                   tout (limite de 120 s par plan : environ 2 h sur un fil)
  python a2_experiences.py --exp A B         seulement certaines expériences
  python a2_experiences.py --limite 300      plus long, meilleurs résultats sur les grandes instances
Les expériences sont indépendantes : on peut en lancer plusieurs en même temps dans des terminaux différents.

Toutes portent sur le problème déterministe d'un scénario (le nominal, sauf U et S-union).
  A  Instances principales P1, P2, P2pannes, M2, M3, G6 (méthode finale : deux réseaux, ménages par types)
     -> colonne Approche 2 du tableau commun ; comparaison avec le DET de l'approche 4 et CP-SAT (approche 3).
  R  Réplications M2r1-6, M3r1-6.
  N  Réseau : réduit (approche 4), complet en une passe, deux réseaux (phase 1 réduite, phase 2 complète).
  B  BinPacking (demande du professeur) : trois encodages du chargement de chaque vol, qui est un problème de
     bin packing : « personnes » (relaxation continue : le flot de l'approche 4), « types » (compteurs entiers
     de ménages identiques) et « individuels » (un booléen par ménage et par embarquement, formulation
     d'affectation classique de Martello et Toth).
  L  Relaxation linéaire de la phase 1.
  U  Stress « tout menacé » (chaque communauté menacée au plus tôt) sur P2pannes, M2, M3, G6.
  S  Limites (demande du professeur) : série S05 ... S40 (1 500 à 12 000 personnes, 5 à 40 aéronefs ;
     python a2_serie.py pour la créer), scénario nominal et stress « tout menacé ».
Chaque plan est contrôlé par le vérificateur commun (solveur.evaluer) avant d'être enregistré.
"""
import argparse
import csv
import json
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import a2_plne  # noqa: E402
from solveur import evaluer  # noqa: E402

ROOT = os.path.dirname(ICI)
OUT = os.path.join(ROOT, "resultats", "a2")
COL = ["exp", "instance", "variante", "scenario", "statut", "laissees", "v", "borne_v", "W", "borne_W", "temps",
       "temps1", "variables", "variables_phase1", "contraintes", "entiers", "noeuds1", "noeuds2", "nvols", "valide",
       "depart_phase2", "louis_laissees", "louis_W", "nb_avions", "personnes"]
PRINC = ["P1", "P2", "P2pannes", "M2", "M3", "G6"]


def chemin(exp):
    return os.path.join(OUT, f"a2_{exp}.csv")


def faits(exp):
    f = chemin(exp)
    if not os.path.exists(f):
        return set()
    return {(l["instance"], l["variante"], l["scenario"]) for l in csv.DictReader(open(f, encoding="utf-8"))}


def ecrire(exp, ligne):
    os.makedirs(OUT, exist_ok=True)
    f = chemin(exp)
    nouveau = not os.path.exists(f)
    with open(f, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COL, extrasaction="ignore")
        if nouveau:
            w.writeheader()
        w.writerow(ligne)


def plan_louis(nom, inst):
    """Plan DET de l'approche 4, réévalué par le vérificateur : point de comparaison."""
    f = os.path.join(ROOT, "resultats", "final", f"{nom}__DET.json")
    if not os.path.exists(f):
        return None, None
    r = json.load(open(f))["resultat"]
    if not r.get("sol"):
        return None, None
    ev = evaluer(inst, r["sol"])
    return sum(c["pop"] for c in inst["communautes"]) - ev["safe"][inst["nominal"]], ev["W"]


VARIANTES = {
    "types": dict(),
    "reduit": dict(reduit=True),
    "complet-1-passe": dict(deux_reseaux=False),
    "personnes": dict(menages="personnes"),
    "individuels": dict(menages="individuels"),
    "relaxation": dict(relaxation=True),
}


def lancer(exp, nom, variante, limite, deja, union=False):
    scen = "tout-menace" if union else "nominal"
    if (nom, variante, scen) in deja:
        return
    try:
        inst = a2_plne.charger(nom)
    except FileNotFoundError:
        print(f"  instance {nom} absente (python a2_serie.py pour la série S)")
        return
    s_idx = None
    if union:
        inst, s_idx = a2_plne.avec_scenario_union(inst)
    print(f"[{exp}] {nom} / {variante} / {scen}", flush=True)
    try:
        res, sol = a2_plne.resoudre(inst, s_idx=s_idx, limite=limite, **VARIANTES[variante])
    except Exception as e:  # une exécution ratée n'arrête pas la campagne
        print("  ERREUR :", repr(e)[:300])
        return
    res.update(exp=exp, instance=nom, variante=variante, scenario=scen, nb_avions=len(inst["avions"]),
               personnes=sum(c["pop"] for c in inst["communautes"]))
    if not union and variante != "relaxation":
        res["louis_laissees"], res["louis_W"] = plan_louis(nom, inst)
    if sol:
        os.makedirs(os.path.join(OUT, "plans"), exist_ok=True)
        json.dump(sol, open(os.path.join(OUT, "plans", f"{exp}__{nom}__{variante}__{scen}.json"), "w"))
    print("  " + ", ".join(f"{k}={res.get(k)}" for k in ("statut", "laissees", "borne_v", "W", "borne_W", "temps", "valide")),
          flush=True)
    ecrire(exp, res)
    deja.add((nom, variante, scen))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exp", nargs="*", default=list("ARNBLUS"))
    ap.add_argument("--limite", type=float, default=120.0)
    a = ap.parse_args()
    for exp in a.exp:
        d = faits(exp)
        if exp == "A":
            for nom in PRINC:
                lancer("A", nom, "types", a.limite, d)
        elif exp == "R":
            for nom in [f"M{m}r{i}" for m in (2, 3) for i in range(1, 7)]:
                lancer("R", nom, "types", a.limite, d)
        elif exp == "N":
            for nom in PRINC:
                for v in ("reduit", "complet-1-passe"):
                    lancer("N", nom, v, a.limite, d)
        elif exp == "B":
            for nom in ["P1", "P2", "M2", "M3", "G6"]:
                for v in ("personnes", "individuels"):
                    lancer("B", nom, v, a.limite, d)
        elif exp == "L":
            for nom in PRINC:
                lancer("L", nom, "relaxation", a.limite, d)
        elif exp == "U":
            for nom in ["P2pannes", "M2", "M3", "G6"]:
                lancer("U", nom, "types", a.limite, d, union=True)
        elif exp == "S":
            for nom in ["S05", "S10", "S15", "S20", "S30", "S40"]:
                for union in (False, True):
                    lancer("S", nom, "types", a.limite, d, union=union)
    print("Terminé. Résultats dans", OUT)
