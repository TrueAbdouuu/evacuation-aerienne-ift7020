#!/usr/bin/env python3
"""APPROCHE 2 : tableaux et figures du rapport à partir de resultats/a2/a2_*.csv.

  python a2_figures.py
Sorties dans rapport/tableaux/ (a2_principal.tex, a2_binpacking.tex, a2_reseau.tex) et figures/ (a2_limites.pdf),
plus un résumé chiffré à l'écran (colonne Approche 2 du tableau commun, gains, etc.).
"""
import csv
import glob
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
ROOT = os.path.dirname(ICI)
RES = os.path.join(ROOT, "resultats", "a2")
FIG = os.path.join(ROOT, "figures")
TAB = os.path.join(ROOT, "rapport", "tableaux")
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                     "axes.axisbelow": True, "grid.color": "#dddddd", "grid.linewidth": 0.6, "legend.frameon": False,
                     "lines.linewidth": 1.6, "savefig.bbox": "tight", "figure.dpi": 150})
BLEU, ORANGE, VERT = "#2a78d6", "#eb6834", "#1baf7a"


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def fr(x, nd=1):
    return "--" if x is None else f"{x:.{nd}f}".replace(".", "{,}")


def ent(x):
    return "--" if x is None else f"{int(round(x)):,}".replace(",", "\\,")


def lire(exp):
    f = os.path.join(RES, f"a2_{exp}.csv")
    return list(csv.DictReader(open(f, encoding="utf-8"))) if os.path.exists(f) else []


def cpsat_meilleur():
    """Meilleur W de l'approche 3 (CP-SAT) par instance, et s'il est prouvé optimal."""
    f = os.path.join(ROOT, "resultats", "cpsat", "det.csv")
    out = {}
    if os.path.exists(f):
        for l in csv.DictReader(open(f, encoding="utf-8")):
            W = num(l.get("W"))
            if W is not None and (l["inst"] not in out or W < out[l["inst"]][0]):
                out[l["inst"]] = (W, l.get("statut2") == "OPTIMAL")
    return out


def ecrire(nom, lignes):
    os.makedirs(TAB, exist_ok=True)
    open(os.path.join(TAB, nom), "w", encoding="utf-8").write("\n".join(lignes) + "\n")
    print("  tableau", nom)


def ecart(val, borne):
    if val is None or borne is None or val == 0:
        return None
    return 100 * abs(val - borne) / abs(val)


def main():
    A, R, N, B, L, U, S = (lire(e) for e in "ARNBLUS")
    sat = cpsat_meilleur()

    # ------------------------------------------------ tableau principal
    if A:
        t = ["\\begin{tabular}{lr rr rrr}", "\\toprule",
             "& & \\multicolumn{2}{c}{Approche 2} & \\multicolumn{3}{c}{$W$ (plus petit = ménages prioritaires partis plus tôt)}\\\\",
             "\\cmidrule(lr){3-4}\\cmidrule(lr){5-7}",
             "Instance & $P$ & laissées & temps (s) & A2 [écart] & A3 (CP-SAT) & A4 (flot)\\\\", "\\midrule"]
        print("\nColonne Approche 2 du tableau commun :")
        for l in A:
            v_ok = num(l["borne_v"]) is not None and num(l["v"]) == num(l["borne_v"])
            lais = f"{l['laissees']}" + (" (opt.)" if v_ok else "")
            W, bW = num(l["W"]), num(l["borne_W"])
            e = ecart(W, bW)
            w2 = ent(W) + (" (opt.)" if l["statut"] == "OPTIMAL" else (f" [{fr(e)}\\,\\%]" if e is not None else " [--]"))
            s3 = sat.get(l["instance"])
            w3 = (ent(s3[0]) + (" (opt.)" if s3[1] else "")) if s3 else "--"
            t.append(f"{l['instance']} & {ent(num(l['personnes']))} & {lais} & {fr(num(l['temps']))} & {w2} & {w3} & "
                     f"{ent(num(l['louis_W']))}\\\\")
            print(f"  {l['instance']:9s} laissées = {lais:9s} temps = {fr(num(l['temps']))}")
        t += ["\\bottomrule", "\\end{tabular}"]
        ecrire("a2_principal.tex", t)
    if R:
        g4 = [100 * (num(l["louis_W"]) - num(l["W"])) / num(l["louis_W"]) for l in R if num(l["louis_W"])]
        g3 = [100 * (sat[l["instance"]][0] - num(l["W"])) / sat[l["instance"]][0] for l in R if l["instance"] in sat]
        print(f"\nRéplications ({len(R)}) : laissées max = {max(num(l['laissees']) for l in R)}, "
              f"W plus bas que A4 de {min(g4):.1f} à {max(g4):.1f} % (moyenne {sum(g4)/len(g4):.1f} %)" if g4 else "")
        if g3:
            print(f"  par rapport à CP-SAT : de {min(g3):.1f} à {max(g3):.1f} %")
        e = [ecart(num(l["W"]), num(l["borne_W"])) for l in R]
        e = [x for x in e if x is not None]
        if e:
            print(f"  écart de W à la borne : {min(e):.2f} à {max(e):.2f} %")

    # ------------------------------------------------ BinPacking : trois encodages
    if B or A:
        par = {}
        for l in B + A:
            par.setdefault(l["instance"], {})[l["variante"]] = l
        t = ["\\begin{tabular}{l rrr rrr rr}", "\\toprule",
             "& \\multicolumn{3}{c}{Personnes (relaxation)} & \\multicolumn{3}{c}{Types (entiers)} "
             "& \\multicolumn{2}{c}{Individuels (booléens)}\\\\",
             "\\cmidrule(lr){2-4}\\cmidrule(lr){5-7}\\cmidrule(lr){8-9}",
             "Instance & var. & $W$ & temps & var. & $W$ [écart] & temps & var. & $W$ [écart]\\\\", "\\midrule"]
        for nom in ["P1", "P2", "M2", "M3", "G6"]:
            d = par.get(nom, {})
            cel = []
            p = d.get("personnes")
            cel.append(f"{ent(num(p['variables']))} & {ent(num(p['W']))} & {fr(num(p['temps']))}" if p else "-- & -- & --")
            for v, avec_t in (("types", True), ("individuels", False)):
                x = d.get(v)
                if x and num(x.get("W")) is not None:
                    e = ecart(num(x["W"]), num(x["borne_W"]))
                    tag = " (opt.)" if x["statut"] == "OPTIMAL" else (f" [{fr(e)}\\,\\%]" if e is not None else " [--]")
                    ref = num(d["types"]["laissees"]) if "types" in d else 0
                    lais = "" if num(x["laissees"]) is None or num(x["laissees"]) <= (ref or 0) else f", {x['laissees']} l."
                    cel.append(f"{ent(num(x['variables']))} & {ent(num(x['W']))}{tag}{lais}" + (f" & {fr(num(x['temps']))}" if avec_t else ""))
                elif x:
                    cel.append(f"{ent(num(x['variables']))} & aucun plan" + (" & --" if avec_t else ""))
                else:
                    cel.append("-- & --" + (" & --" if avec_t else ""))
            t.append(f"{nom} & " + " & ".join(cel) + "\\\\")
        t += ["\\bottomrule", "\\end{tabular}"]
        ecrire("a2_binpacking.tex", t)

    # ------------------------------------------------ réseau réduit / une passe / deux réseaux
    if N and A:
        par = {}
        for l in N + A:
            par.setdefault(l["instance"], {})[l["variante"]] = l
        t = ["\\begin{tabular}{l rr rr rr}", "\\toprule",
             "& \\multicolumn{2}{c}{Réseau réduit (A4)} & \\multicolumn{2}{c}{Complet, une passe} "
             "& \\multicolumn{2}{c}{Deux réseaux}\\\\",
             "\\cmidrule(lr){2-3}\\cmidrule(lr){4-5}\\cmidrule(lr){6-7}",
             "Instance & $W$ & temps & $W$ & temps & $W$ & temps\\\\", "\\midrule"]
        for nom, d in par.items():
            cel = []
            for v in ("reduit", "complet-1-passe", "types"):
                x = d.get(v)
                if x and num(x.get("W")) is not None:
                    cel.append(f"{ent(num(x['W']))}{' (opt.)' if x['statut'] == 'OPTIMAL' else ''} & {fr(num(x['temps']))}")
                else:
                    cel.append("aucun plan & --" if x else "-- & --")
            t.append(f"{nom} & " + " & ".join(cel) + "\\\\")
        t += ["\\bottomrule", "\\end{tabular}"]
        ecrire("a2_reseau.tex", t)

    if L:
        print("\nRelaxation linéaire de la phase 1 (borne de v) :",
              ", ".join(f"{l['instance']} {fr(num(l['borne_v']))}" for l in L))

    # ------------------------------------------------ limites : série S (tableau)
    if S:
        par = {}
        for l in S:
            par.setdefault(l["instance"], {})[l["scenario"]] = l
        t = ["\\begin{tabular}{lrrr rr rr}", "\\toprule",
             "& & & & \\multicolumn{2}{c}{Nominal} & \\multicolumn{2}{c}{Tout menacé}\\\\",
             "\\cmidrule(lr){5-6}\\cmidrule(lr){7-8}",
             "Série & $P$ & $|A|$ & variables & laissées & écart $W$ & laissées & borne $v$\\\\", "\\midrule"]
        for nom in sorted(par):
            d = par[nom]
            x0 = next(iter(d.values()))
            var = next((num(l["variables"]) for l in d.values() if num(l["variables"])), None)
            cel = []
            for scen in ("nominal", "tout-menace"):
                l = d.get(scen)
                if l is None:
                    cel.append("-- & --")
                elif l["statut"] == "MEMOIRE":
                    cel.append("\\multicolumn{2}{c}{mémoire dépassée}")
                elif scen == "nominal":
                    e = ecart(num(l["W"]), num(l["borne_W"]))
                    cel.append(f"{ent(num(l['laissees']))} & " + (f"{fr(e)}\\,\\%" if e is not None else "pas de borne"))
                else:
                    b = num(l["borne_v"])
                    cel.append(f"{ent(num(l['laissees']))} & " + (ent(b) if b is not None else "aucune"))
            t.append(f"{nom} & {ent(num(x0['personnes']))} & {x0['nb_avions']} & {ent(var)} & " + " & ".join(cel) + "\\\\")
        t += ["\\bottomrule", "\\end{tabular}"]
        ecrire("a2_limites.tex", t)
    if U:
        print("\nStress tout menacé :")
        for l in U:
            print(f"  {l['instance']} v={l['v']} borne_v={l['borne_v']} laissées={l['laissees']} {l['statut']} {l['temps']} s")


if __name__ == "__main__":
    main()
