#!/usr/bin/env python3
"""Avant une relance : met de côté (resultats/premier_passage) les plans dont l'optimum n'est pas prouvé et toutes les
résolutions de E5, pour qu'elles soient recalculées ; les plans prouvés optimaux sont conservés tels quels."""
import glob, json, os, shutil
from experiences import OUT
dest = os.path.join(os.path.dirname(OUT), "premier_passage")
os.makedirs(dest, exist_ok=True)
n = 0
for f in glob.glob(os.path.join(OUT, "*.json")):
    d = json.load(open(f, encoding="utf-8"))
    r = d.get("resultat")
    if "id" not in d or not isinstance(r, dict):
        continue
    if d.get("groupe") == "E5" or (d.get("type") == "plan" and d.get("groupe") in ("E123", "E3r", "E8")
                                   and r.get("phase1", {}).get("statut") != "OPTIMAL_SOLUTION"):
        shutil.move(f, os.path.join(dest, os.path.basename(f)))
        n += 1
print(f"{n} résultats mis de côté dans {dest} ; ils seront recalculés.")
