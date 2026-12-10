#!/usr/bin/env python3
"""Tableaux et figure de l'approche 1, générés à partir de resultats/approche1/*.json.

Aucun chiffre n'est recopié à la main : tout vient des fichiers de résultats (plans déjà vérifiés).
Sorties :
  rapport/approche1_tableaux.tex   (tableaux utilisés par les rapports de l'approche 1 et de l'équipe)
  figures/approche1_laissees.pdf   (personnes laissées sur place par configuration)
  resultats/approche1/synthese.json
"""
import glob, json, os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "resultats", "approche1")
RAP = os.path.join(ROOT, "rapport", "approche1")
FIG = os.path.join(ROOT, "figures")
ORDRE = ["P1", "P2", "P2pannes", "M2", "M3", "G6"]
ETIQ = {"P1": "P1", "P2": "P2", "P2pannes": "P2-pannes", "M2": "M2", "M3": "M3", "G6": "G6"}

# configuration -> (clé de fichier, libellé)
CONFIG = {
    "A1": (("compteurs", "dedie", "chuffed", False), "A1 compteurs, Chuffed"),
    "A2": (("bp", "dedie", "chuffed", False), "A2 bin\\_packing, Chuffed"),
    "A3": (("compteurs", "libre", "chuffed", False), "A3 recherche libre"),
    "A4": (("compteurs", "dedie", "gecode", False), "A4 Gecode"),
    "A5": (("compteurs", "dedie", "chuffed", True), "A5 contraintes décomposées"),
}


def charger():
    """Toutes les résolutions, indexées par (instance, représentation, recherche, solveur, décomposition, t1)."""
    R = {}
    for f in glob.glob(os.path.join(RES, "*.json")):
        if os.path.basename(f) in ("machine.json", "synthese.json"):
            continue
        r = json.load(open(f, encoding="utf-8"))
        cle = (r["instance"], r["rep"], r["recherche"], r["solveur"], bool(r.get("decomp")), r["t1"])
        for ph in ("phase1", "phase2"):
            if ph in r and r[ph].get("statut") == "INCONNU":
                r[ph]["statut"] = "TEMPS_ECOULE"       # même convention que ppc.py (statut absent = temps écoulé)
        R[cle] = r
    return R


def fmt(x, dec=0):
    """Nombre au format français (espace fine comme séparateur de milliers)."""
    if x is None:
        return "--"
    s = f"{x:,.{dec}f}".replace(",", "\\,").replace(".", ",")
    return s


def main():
    R = charger()
    os.makedirs(RAP, exist_ok=True)
    os.makedirs(FIG, exist_ok=True)
    syn = {}
    lignes = []
    # --------------------------------------------- tableau principal (A1 : phases 1 et 2)
    lignes.append("% Généré par scripts/ppc_analyse.py : ne pas modifier à la main.")
    lignes.append("\\begin{tabular}{lrrrrrrrr}")
    lignes.append("\\toprule")
    lignes.append("Instance & $P$ & $|A|$ & $|T|$ & $v$ (meilleur plan) & laissées & $t_1$ (s) & $W$ (phase 2) & $t_2$ (s)\\\\")
    lignes.append("\\midrule")
    for nom in ORDRE:
        r = R.get((nom, "compteurs", "dedie", "chuffed", False, 60))
        if r is None:
            lignes.append(f"{ETIQ[nom]} & \\multicolumn{{8}}{{l}}{{non calculé}}\\\\")
            continue
        p1, p2 = r["phase1"], r.get("phase2", {})
        ok1 = p1["statut"] == "OPTIMAL_SOLUTION"
        # v et laissées viennent du même plan (le meilleur trouvé, phase 2 incluse)
        v = r["plan"]["v"] if r.get("plan") else p1.get("v")
        lais = r["plan"]["perdus"] if r.get("plan") else None
        t1 = fmt(p1.get("temps_sol") or 0, 1) + ("" if ok1 else "$^{*}$")
        W = r["plan"]["W"] if r.get("plan") else None
        ok2 = p2.get("statut") == "OPTIMAL_SOLUTION"
        t2 = fmt(p2.get("temps_sol") or 0, 1) + ("" if ok2 else "$^{*}$") if p2 else "--"
        lignes.append(f"{ETIQ[nom]} & {fmt(r['P'])} & {r['nA']} & {r['nT']} & {fmt(v)} & {fmt(lais)}"
                      f"{' (opt.)' if ok1 else ''} & {t1} & {fmt(W)} & {t2}\\\\")
        syn[nom] = dict(P=r["P"], v=v, perdus=lais, t1_meilleure=p1.get("temps_sol"), opt_phase1=ok1,
                        W=W, opt_phase2=ok2, t2_meilleure=p2.get("temps_sol"))
    lignes.append("\\bottomrule")
    lignes.append("\\end{tabular}")
    principal = "\n".join(lignes) + "\n"

    # --------------------------------------------- sensibilité : 60 s contre 300 s (phase 1, A1)
    sens = ["\\begin{tabular}{lrrrrrr}", "\\toprule",
            "Instance & \\multicolumn{3}{c}{60 s} & \\multicolumn{3}{c}{300 s}\\\\",
            "& $v$ & statut & $t$ (s) & $v$ & statut & $t$ (s)\\\\", "\\midrule"]
    for nom in ORDRE:
        a = R.get((nom, "compteurs", "dedie", "chuffed", False, 60))
        b = R.get((nom, "compteurs", "dedie", "chuffed", False, 300))
        if b is None:
            continue
        def cel(r):
            if r is None or r.get("plan") is None:
                return "--", "--", "--"
            p1 = r["phase1"]
            st = "prouvé" if p1["statut"] == "OPTIMAL_SOLUTION" else "non prouvé"
            return fmt(p1.get("v")), st, fmt(p1.get("temps_sol") or 0, 1)
        sens.append(f"{ETIQ[nom]} & " + " & ".join(cel(a)) + " & " + " & ".join(cel(b)) + "\\\\")
    sens += ["\\bottomrule", "\\end{tabular}"]
    sensibilite = "\n".join(sens) + "\n"
    open(os.path.join(RAP, "tableau_sensibilite.tex"), "w", encoding="utf-8").write(sensibilite)

    # --------------------------------------------- tableau des variantes (phase 1)
    v = []
    v.append("% Généré par scripts/ppc_analyse.py : ne pas modifier à la main.")
    v.append("\\begin{tabular}{l" + "r" * len(CONFIG) + "}")
    v.append("\\toprule")
    v.append("Instance & " + " & ".join(lbl for _, lbl in CONFIG.values()) + "\\\\")
    v.append("\\midrule")
    for nom in ORDRE:
        cases = []
        for cle, (conf, _) in CONFIG.items():
            r = R.get((nom,) + conf + (60,))
            if r is None:
                cases.append("--")
                continue
            p1 = r["phase1"]
            if r.get("plan") is None:
                cases.append("$\\times$")
                continue
            lais = r["plan"]["perdus"]
            marque = "" if p1["statut"] == "OPTIMAL_SOLUTION" else "$^{*}$"
            cases.append(f"{fmt(lais)}{marque} ({fmt(p1['temps_sol'] or 0, 1)})")
            syn.setdefault(nom, {})[f"{cle}_perdus"] = lais
            syn[nom][f"{cle}_opt"] = p1["statut"] == "OPTIMAL_SOLUTION"
            syn[nom][f"{cle}_tsol"] = p1["temps_sol"]
        v.append(f"{ETIQ[nom]} & " + " & ".join(cases) + "\\\\")
    v.append("\\bottomrule")
    v.append("\\end{tabular}")
    variantes = "\n".join(v) + "\n"

    open(os.path.join(RAP, "tableau_principal.tex"), "w", encoding="utf-8").write(principal)
    open(os.path.join(RAP, "tableau_variantes.tex"), "w", encoding="utf-8").write(variantes)
    json.dump(syn, open(os.path.join(RES, "synthese.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # --------------------------------------------- figure : personnes laissées par configuration
    fig, ax = plt.subplots(figsize=(7.2, 3.2))
    largeur = 0.16
    xs = list(range(len(ORDRE)))
    for i, (cle, (conf, lbl)) in enumerate(CONFIG.items()):
        ys = []
        for nom in ORDRE:
            r = R.get((nom,) + conf + (60,))
            ys.append(r["plan"]["perdus"] if (r and r.get("plan")) else float("nan"))
        ax.bar([x + (i - 2) * largeur for x in xs], ys, largeur, label=cle)
    ax.set_xticks(xs)
    ax.set_xticklabels([ETIQ[n] for n in ORDRE])
    ax.set_ylabel("personnes laissées sur place")
    ax.set_title("Approche 1 : personnes laissées (scénario nominal, 60 s par phase, un fil)", fontsize=9)
    ax.legend(ncol=5, fontsize=7, loc="upper left", frameon=False)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "approche1_laissees.pdf"))
    print(principal)
    print(variantes)
    print("synthese :", json.dumps(syn, ensure_ascii=False)[:800])


if __name__ == "__main__":
    main()
