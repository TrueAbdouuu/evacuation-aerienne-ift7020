#!/usr/bin/env python3
"""Revérifie chaque plan enregistré dans le dossier de résultats avec le vérificateur indépendant : toutes les contraintes du
problème sont recontrôlées, et l'évaluation par scénario recalculée doit coïncider avec celle enregistrée."""
import json, glob, os
from solveur import evaluer
from experiences import OUT, charger
n = 0
for f in sorted(glob.glob(os.path.join(OUT, "*.json"))):
    d = json.load(open(f, encoding="utf-8"))
    r = d.get("resultat")
    if d.get("type") != "plan" or not isinstance(r, dict) or r.get("sol") is None:   # ignore machine_*.json
        continue
    ev = evaluer(charger(d["inst"]), r["sol"])      # lève AssertionError si une contrainte est violée
    assert ev["safe"] == r["eval"]["safe"] and ev["W"] == r["eval"]["W"], d["id"]
    n += 1
print(f"{n} plans revérifiés : toutes les contraintes sont respectées et les évaluations concordent.")
