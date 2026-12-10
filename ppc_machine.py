#!/usr/bin/env python3
"""Enregistre la machine et les versions des logiciels de la campagne de l'approche 1."""
import json, os, platform, subprocess, sys
from ppc import MZN, SORTIE

def sortie(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception as e:  # noqa: BLE001
        return f"indisponible ({e})"

info = dict(
    systeme=platform.platform(), processeur=platform.processor() or platform.machine(),
    coeurs_logiques=os.cpu_count(), python=sys.version.split()[0],
    minizinc=sortie([MZN, "--version"]).splitlines()[0] if sortie([MZN, "--version"]) else "indisponible",
    solveurs=[l.strip() for l in sortie([MZN, "--solvers"]).splitlines()
              if any(k in l for k in ("Chuffed", "Gecode", "CP-SAT")) and "Gist" not in l],
    fils_par_resolution=1,
)
os.makedirs(SORTIE, exist_ok=True)
json.dump(info, open(os.path.join(SORTIE, "machine.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(json.dumps(info, ensure_ascii=False, indent=1))
