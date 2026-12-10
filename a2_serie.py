#!/usr/bin/env python3
"""Série synthétique de tailles croissantes (« tester les limites des modèles », proposition et rencontre avec
le professeur). Utilisable par les quatre approches : mêmes JSON que les autres instances.

Base : la grappe G6 (6 communautés réelles du Nord-Ouest ontarien, mêmes aéroports, mêmes 8 directions de vent).
Facteur f : populations, places d'hébergement et flotte multipliées par f (la flotte grandit avec la réserve
d'aéronefs POOL_SUPPL). Instances écrites dans instances/ : S05, S10, S15, S20, S30, S40 (f = 0,5 ... 4).

  python a2_serie.py
"""
import json
import math
import os
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import gen_instances as G  # noqa: E402

FACTEURS = [0.5, 1.0, 1.5, 2.0, 3.0, 4.0]


def flotte(f):
    base = list(G.FLOTTE_G6)
    n = max(1, round(len(base) * f))
    if n <= len(base):
        return base[:n]
    out, i = list(base), 0
    while len(out) < n:
        out.append(G.POOL_SUPPL[i % len(G.POOL_SUPPL)])
        i += 1
    return out


def serie():
    I = {}
    for f in FACTEURS:
        nom = f"S{int(round(10 * f)):02d}"
        pops = [max(50, int(round(p * f / 10)) * 10) for p in G.POP6]
        hotes = [(code, int(math.ceil(cap * f))) for code, cap in G.HOTES_NW]
        I[nom] = G.multi(f"Serie-x{f}", G.K6, pops, hotes, flotte(f), 7, nominal="feu->E")
        I[nom]["serie_facteur"] = f
    return I


if __name__ == "__main__":
    dossier = os.path.join(os.path.dirname(ICI), "instances")
    for nom, inst in serie().items():
        json.dump(inst, open(os.path.join(dossier, nom + ".json"), "w"), ensure_ascii=False)
        P = sum(c["pop"] for c in inst["communautes"])
        sc = inst["scenarios"][inst["nominal"]]
        print(f"{nom}: {P} personnes, {len(inst['types'])} types de ménages, {len(inst['avions'])} aéronefs, "
              f"{len(inst['hotes'])} villes, H={inst['H']}, menacées (nominal) : {sum(sc['menace'])}/{len(sc['menace'])}")
