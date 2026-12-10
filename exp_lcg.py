#!/usr/bin/env python3
"""Approche 3 : effet de l'apprentissage de clauses. Chuffed (avec apprentissage) contre Gecode (sans) sur le même
modèle de PPC (evac_robuste.mzn, scénario nominal seul, critère v), avec la même heuristique de recherche dédiée.
Chaque plan passe par le vérificateur. Résultats : resultats/cpsat/lcg.csv.

  MINIZINC=/snap/bin/minizinc python exp_lcg.py --limite 60 --paralleles 4
"""
import argparse, csv, json, os
from concurrent.futures import ProcessPoolExecutor
from solveur import resoudre, evaluer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTANCES = ["P1", "P2", "P2pannes", "M2", "M3", "G6"]
CHAMPS = ["inst", "solveur", "statut", "v", "borne", "laissees", "temps_sol", "temps", "echecs", "valide"]


def lancer(job):
    nom, solv, limite = job
    inst = json.load(open(os.path.join(ROOT, "instances", f"{nom}.json")))
    s = inst["nominal"]
    r = resoudre(inst, scen=[s], prim=2, sec=0, phase=1, solveur=solv, limite_s=limite)
    P = sum(c["pop"] for c in inst["communautes"])
    ligne = dict(inst=nom, solveur=solv, statut=r["statut"], temps=round(r["temps"], 2), temps_sol=r["temps_sol"],
                 echecs=r["stats"].get("failures"), borne=r["stats"].get("objectiveBound"), valide=0)
    if r["sol"] is not None:
        ev = evaluer(inst, r["sol"])
        ligne.update(v=ev["safe"][s], laissees=P - ev["safe"][s], valide=1)
    return ligne


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limite", type=float, default=60)
    ap.add_argument("--paralleles", type=int, default=4)
    a = ap.parse_args()
    jobs = [(i, s, a.limite) for i in INSTANCES for s in ("chuffed", "gecode")]
    sortie = os.path.join(ROOT, "resultats", "cpsat", "lcg.csv")
    os.makedirs(os.path.dirname(sortie), exist_ok=True)
    with ProcessPoolExecutor(a.paralleles) as ex, open(sortie, "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=CHAMPS)
        wr.writeheader()
        for ligne in ex.map(lancer, jobs):
            wr.writerow(ligne)
            fh.flush()
            print(ligne, flush=True)


if __name__ == "__main__":
    main()
