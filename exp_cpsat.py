#!/usr/bin/env python3
"""Campagne de l'approche 3 (CP-SAT). Chaque exécution ajoute une ligne à resultats/cpsat/<campagne>.csv et
enregistre son plan vérifié dans resultats/cpsat/<campagne>/ ; une exécution déjà faite est sautée.

  det        les six instances, scénario nominal : modèle compact (1 fil, 8 fils) et modèle booléen (1 fil)
  ablation   variantes sur P2, M2, M3, G6 : ménages, piste, symétries, solution de départ
  scenarios  chaque scénario de P1, P2, P2pannes traité comme une instance déterministe

  python exp_cpsat.py det ablation scenarios --t1 60 --t2 60 --paralleles 6
"""
import argparse, csv, json, os, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

ICI = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(ICI)
INSTANCES = ["P1", "P2", "P2pannes", "M2", "M3", "G6"]
COMPACT = ["--menages", "types", "--piste", "natif"]
BOOLEEN = ["--menages", "individuels", "--piste", "creneaux"]


def jobs(campagne):
    if campagne == "det":
        for i in INSTANCES:
            yield i, COMPACT + ["--fils", "1"]
            yield i, COMPACT + ["--fils", "8"]
            yield i, BOOLEEN + ["--fils", "1"]
    elif campagne == "ablation":
        variantes = [COMPACT, BOOLEEN, ["--menages", "individuels", "--piste", "natif"],
                     ["--menages", "types", "--piste", "creneaux"], COMPACT + ["--sans-symetries"],
                     COMPACT + ["--sans-glouton"], BOOLEEN + ["--sans-symetries"]]
        for i in ["P2", "M2", "M3", "G6"]:
            for v in variantes:
                yield i, v + ["--fils", "1"]
    elif campagne == "scenarios":
        for i in ["P1", "P2", "P2pannes"]:
            inst = json.load(open(os.path.join(ROOT, "instances", f"{i}.json")))
            for s in range(len(inst["scenarios"])):
                yield i, COMPACT + ["--fils", "1", "--scenario", str(s)]


def fils(args):
    return int(args[args.index("--fils") + 1]) if "--fils" in args else 1


def executer(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def afficher(r):
    print(r.stdout.strip() or r.stderr[-500:], flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("campagnes", nargs="+", choices=["det", "ablation", "scenarios"])
    ap.add_argument("--t1", type=float, default=60)
    ap.add_argument("--t2", type=float, default=60)
    ap.add_argument("--paralleles", type=int, default=max(1, (os.cpu_count() or 2) // 2 - 1))
    a = ap.parse_args()
    for camp in a.campagnes:
        dossier = os.path.join(ROOT, "resultats", "cpsat", camp)
        fichier = os.path.join(ROOT, "resultats", "cpsat", f"{camp}.csv")
        faits = set()
        if os.path.exists(fichier):
            with open(fichier) as fh:
                faits = {r["id"] for r in csv.DictReader(fh)}
        cmds = []
        for inst, args in jobs(camp):
            cmd = [sys.executable, os.path.join(ICI, "cpsat.py"), inst, *args, "--t1", str(a.t1), "--t2", str(a.t2),
                   "--sortie", dossier, "--csv", fichier]
            ident = executer(cmd + ["--id-seulement"]).stdout.strip()
            if ident not in faits:
                cmds.append((fils(args), cmd))
        # Les exécutions à plusieurs fils passent seules pour ne pas fausser les temps.
        seuls = [c for n, c in cmds if n > 1]
        lot = [c for n, c in cmds if n == 1]
        print(f"{camp} : {len(cmds)} exécutions ({len(faits)} déjà faites)", flush=True)
        with ThreadPoolExecutor(a.paralleles) as ex:
            for r in ex.map(executer, lot):
                afficher(r)
        for c in seuls:
            afficher(executer(c))


if __name__ == "__main__":
    main()
