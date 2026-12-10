#!/usr/bin/env python3
"""Analyse : lit resultats/final/*.json, produit rapport/tableaux/*.tex, figures/*.pdf|png et resultats/synthese.json.
Tous les nombres cités dans le rapport viennent de synthese.json (voir gen_texte.py)."""
import json, os, glob, statistics as st
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.lines import Line2D

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "resultats")
V2 = os.environ.get("RESULTATS_DIR") or os.environ.get("RESULTATS_V2") or os.path.join(RES, "final")
FIG = os.path.join(ROOT, "figures")
TAB = os.path.join(ROOT, "rapport", "tableaux")
os.makedirs(TAB, exist_ok=True)
os.makedirs(FIG, exist_ok=True)
BLEU, ORANGE, AQUA, JAUNE, ROSE, VERT, TXT, TXT2 = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17",
                                                     "#191919", "#666666")
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.5, "axes.edgecolor": "#bbbbbb",
                     "axes.labelcolor": TXT, "xtick.color": TXT2, "ytick.color": TXT2, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": "#ececec", "grid.linewidth": 0.6,
                     "axes.axisbelow": True, "legend.frameon": False})
NOMS = {"P1": "P1", "P2": "P2", "P2pannes": "P2-pannes", "M2": "M2", "M3": "M3", "G6": "G6"}


def fr(x, nd=0):
    if x is None:
        return "--"
    return f"{x:,.{nd}f}".replace(",", "\\,").replace(".", ",")


def inst(n):
    return json.load(open(os.path.join(ROOT, "instances", f"{n}.json")))


def charger():
    J = {}
    for f in glob.glob(os.path.join(V2, "*.json")):
        d = json.load(open(f, encoding="utf-8"))
        if "id" in d:                    # ignore machine_*.json
            J[d["id"]] = d
    return J


def prim_reel(d):
    """Critère principal du plan réellement retenu (évalué ménages compris) ; phase1["prim"] est celui du modèle de
    flot, qui peut différer quand la recherche locale a fourni le plan."""
    from experiences import valeurs
    r = d["resultat"]
    return valeurs(inst(d["inst"]), r["eval"], d["scen"], d["prim"], d["sec"])[0]


def plans_de(J, n):
    return {d["plan"]: d["resultat"] for d in J.values() if d.get("type") == "plan" and d["inst"] == n
            and d["groupe"] in ("E123", "E3r")}


def prouve(r):
    p = r.get("phase1", {})
    rs = r.get("restriction") or {}
    if rs.get("pas", 1) != 1 or rs.get("hotes_max"):
        return False                       # la borne ne vaut que pour le réseau restreint
    if r.get("perte_menages", 0):
        return False                       # la réaffectation des ménages a perdu des personnes
    return p.get("statut") == "OPTIMAL_SOLUTION" or (p.get("borne_prim") is not None and p.get("borne_prim") == p.get("prim"))


def restreint(r):
    rs = r.get("restriction") or {}
    return rs.get("pas", 1) != 1 or bool(rs.get("hotes_max"))


def synthese_instance(J, n):
    I = inst(n)
    P = sum(c["pop"] for c in I["communautes"])
    S = len(I["scenarios"])
    nomi = I["nominal"]
    pl = plans_de(J, n)
    if "ROB" not in pl or "DET" not in pl:
        return None
    probas = [s["p"] for s in I["scenarios"]]
    ws = []
    for s in range(S):
        r = pl.get(f"WS{s}")
        ws.append(r["phase1"].get("prim") if r and "phase1" in r else None)
    # meilleure valeur connue par scénario : max(WS, tous les plans évalués)
    vstar = []
    for s in range(S):
        cands = [r["eval"]["safe"][s] for r in pl.values() if "eval" in r]
        vstar.append(max([v for v in [ws[s]] + cands if v is not None]))
    out = dict(instance=n, P=P, S=S, nominal=nomi, scenarios=[s["nom"] for s in I["scenarios"]],
               vstar=vstar, ws_prouves=sum(1 for s in range(S) if pl.get(f"WS{s}") and (prouve(pl[f"WS{s}"]) or ws[s] == P)),
               plans={})
    for lab, r in pl.items():
        if lab.startswith("WS") or "eval" not in r:
            continue
        safe = r["eval"]["safe"]
        out["plans"][lab] = dict(
            safe=safe, pire=min(safe), laisses_pire=P - min(safe), nominal=safe[nomi],
            prix=vstar[nomi] - safe[nomi], prix_pct=100 * (vstar[nomi] - safe[nomi]) / vstar[nomi],
            esperance=sum(p * v for p, v in zip(probas, safe)), regret=max(v - x for v, x in zip(vstar, safe)),
            W=r["eval"]["W"], prouve=prouve(r), prim=prim_reel(J[f"{n}__{lab}"]), borne=r["phase1"].get("borne_prim"),
            temps_sol=r["phase1"].get("temps_sol"), nS=len(next(d for d in J.values() if d.get("inst") == n
                                                               and d.get("plan") == lab and d["groupe"] in ("E123", "E3r"))["scen"]),
            phase2=r.get("phase2", {}).get("statut"), restreint=restreint(r), modele=r.get("modele"),
            rl_depart_vide=("recherche_locale" in r and r["recherche_locale"].get("valeurs_flot") is None))
    # ROB retenu = meilleure solution connue du problème robuste (pire cas, puis nominal) parmi tous les plans
    # calculés : DET* et les niveaux de protection sont des solutions réalisables du même problème.
    P_ = out["plans"]
    if "ROB" in P_:
        direct = dict(P_["ROB"])
        cands = [k for k in ("ROB", "DETs", "ROB_L45", "ROB_L90", "ROB_L135", "ROB_G1") if k in P_]
        best = max(cands, key=lambda k: (P_[k]["pire"], P_[k]["nominal"], k == "ROB"))
        P_["ROB_direct"] = direct
        if best != "ROB":
            nouv = dict(P_[best])
            nouv["borne"] = None if direct.get("restreint") else direct["borne"]
            nouv["restreint"] = direct.get("restreint")
            nouv["prouve"] = nouv["borne"] is not None and nouv["borne"] <= nouv["pire"]
            nouv["nS"] = direct["nS"]
            P_["ROB"] = nouv
        P_["ROB"]["source"] = best
    # Même règle pour DET* (nominal, puis pire cas) : un autre plan calculé peut avoir le même nominal et un meilleur
    # pire cas quand la résolution directe n'est pas prouvée (G6).
    if "DETs" in P_:
        directd = dict(P_["DETs"])
        cands = [k for k in ("DETs", "DET", "ROB_direct", "ROB_L45", "ROB_L90", "ROB_L135", "ROB_G1", "MOY") if k in P_]
        best = max(cands, key=lambda k: (P_[k]["nominal"], P_[k]["pire"], k == "DETs"))
        if best != "DETs":
            nouv = dict(P_[best])
            nouv["prouve"] = False
            nouv["borne"] = None
            nouv["nS"] = directd["nS"]
            P_["DETs_direct"] = directd
            P_["DETs"] = nouv
        P_["DETs"]["source"] = best
    return out


# ------------------------------------------------------------------ tableaux
def tab_principal(Syn):
    L = []
    for n in ("P1", "P2", "P2pannes", "M2", "M3", "G6"):
        d = Syn.get(n)
        if not d:
            continue
        p = d["plans"]
        rob = p["ROB"]
        preuve = ("opt." if rob["prouve"] else "heur." if rob.get("restreint") else "--" if rob["borne"] is None
                  else f"$\\ge${fr(d['P'] - rob['borne'])}")
        marque = "" if rob.get("source", "ROB") == "ROB" else "$^{\\ddagger}$"
        marqued = "" if p["DETs"].get("source", "DETs") == "DETs" else "$^{\\ddagger}$"
        L.append(f"{NOMS[n]} & {fr(d['P'])} & {d['S']} ({rob['nS']}) & {fr(p['DET']['laisses_pire'])} & "
                 f"{fr(p['DETs']['laisses_pire'])}{marqued} & {fr(rob['laisses_pire'])}{marque} & {fr(p['MOY']['laisses_pire'])} & "
                 f"{fr(rob['prix'])} ({fr(rob['prix_pct'], 1)}\\,\\%) & {fr(p['MOY']['prix'])} & {preuve} \\\\")
    open(os.path.join(TAB, "principal.tex"), "w").write("\n".join(L) + "\n")


def tab_esperance(Syn):
    L = []
    for n in ("P2pannes", "M2", "M3", "G6"):
        d = Syn.get(n)
        if not d:
            continue
        p = d["plans"]
        L.append(f"{NOMS[n]} & " + " & ".join(fr(p[k]["esperance"]) for k in ("DET", "DETs", "ROB", "MOY")) + " & "
                 + " & ".join(fr(p[k]["regret"]) for k in ("DET", "DETs", "ROB", "MOY")) + " \\\\")
    open(os.path.join(TAB, "esperance.tex"), "w").write("\n".join(L) + "\n")


def tab_replications(Syn):
    out = {}
    L = []
    for base in ("M2", "M3"):
        reps = [Syn[k] for k in sorted(Syn) if k.startswith(base + "r") and Syn[k]]
        if not reps:
            continue
        def col(plan, cle):
            return [r["plans"][plan][cle] for r in reps if plan in r["plans"]]
        m = {}
        for plan in ("DET", "DETs", "ROB"):
            m[plan] = col(plan, "laisses_pire")
        gain_det = [a - b for a, b in zip(m["DET"], m["ROB"])]
        gain_dets = [a - b for a, b in zip(m["DETs"], m["ROB"])]
        prix = col("ROB", "prix_pct")
        nprouve = sum(1 for r in reps if r["plans"]["ROB"]["prouve"])
        ms = lambda v: f"{fr(st.mean(v))} $\\pm$ {fr(st.pstdev(v))}"
        L.append(f"{base} & {len(reps)} & {ms(m['DET'])} & {ms(m['DETs'])} & {ms(m['ROB'])} & "
                 f"{fr(st.mean(prix), 1)} $\\pm$ {fr(st.pstdev(prix), 1)} & {fr(min(prix), 1)}--{fr(max(prix), 1)} & {nprouve}/{len(reps)} \\\\")
        out[base] = dict(n=len(reps), det=m["DET"], dets=m["DETs"], rob=m["ROB"], prix_pct=prix, prouves=nprouve,
                         gain_det=gain_det, gain_dets=gain_dets,
                         rob_mieux_que_det=sum(1 for g in gain_det if g > 0), rob_mieux_que_dets=sum(1 for g in gain_dets if g > 0))
    open(os.path.join(TAB, "replications.tex"), "w").write("\n".join(L) + "\n")
    return out


def tab_e4(J):
    E = [d for d in J.values() if d["groupe"] == "E4"]
    if not E:
        return {}
    ks = sorted(set(d["k"] for d in E))
    out = {}
    L = []
    for k in ks:
        def get(el, sv):
            x = [d for d in E if d["k"] == k and d["elague"] == el and d["solveur"] == sv]
            return x[0] if x else None
        sv = next((d["solveur"] for d in E if d["k"] == k), "cpsat-libre")
        b, e, c = get(False, sv), get(True, sv), get(False, "chuffed-libre")
        def desc(d):
            if d is None or "z" not in d["resultat"]:
                return "--", "--"
            r = d["resultat"]
            t = fr(r["temps_sol"], 1) + ("" if r["statut"] == "OPTIMAL_SOLUTION" else "$^{\\dagger}$")
            return fr(r["z"]), t
        zb, tb = desc(b)
        ze, te = desc(e)
        zc, _ = desc(c)
        nv = lambda d: fr((d["resultat"]["stats"].get("flatIntVars") or 0) + (d["resultat"]["stats"].get("flatBoolVars") or 0)) if d else "--"
        L.append(f"{k} & {len(e['scen']) if e else '--'} & {zb} & {tb} & {nv(b)} & {ze} & {te} & {nv(e)} \\\\")
        out[k] = dict(brut=b["resultat"] if b else None, elague=e["resultat"] if e else None, nS_elague=len(e["scen"]) if e else None,
                      chuffed=c["resultat"] if c else None)
    open(os.path.join(TAB, "e4.tex"), "w").write("\n".join(L) + "\n")
    return out


SOLV_E5 = ("flot-highs", "flot-cpsat", "flot-cbc", "portefeuille")


def tab_e5(J):
    E = [d for d in J.values() if d["groupe"] == "E5"]
    out = {}
    L = []
    for n in ("M2", "M3", "G6"):
        row = [NOMS[n]]
        bornes = []
        for s in SOLV_E5:
            x = [d for d in E if d["inst"] == n and d["solveur"] == s]
            if not x or "z" not in x[0]["resultat"]:
                if x:
                    out.setdefault(n, {})[s] = dict(z=None, opt=False, t=None, borne=None)
                row.append("--")
                continue
            r = x[0]["resultat"]
            out.setdefault(n, {})[s] = dict(z=r["z"], opt=r["statut"] == "OPTIMAL_SOLUTION", t=r.get("temps_sol"),
                                            borne=r.get("borne"), arcs_aller=None)
            if r.get("borne") is not None:
                bornes.append(r["borne"])
            row.append(fr(r["z"]) + ("$^{*}$" if r["statut"] == "OPTIMAL_SOLUTION" else ""))
        row.append(fr(min(bornes)) if bornes else "--")
        L.append(" & ".join(row) + " \\\\")
    open(os.path.join(TAB, "e5.tex"), "w").write("\n".join(L) + "\n")
    return out


def tab_e7(J):
    E = [d for d in J.values() if d["groupe"] == "E7"]
    out = {}
    L = []
    for n in ("P1", "P2", "M2"):
        row = [NOMS[n]]
        for lab in ("DET", "ROB"):
            for bp in (False, True):
                x = [d for d in E if d["inst"] == n and d["plan"] == lab and d["bp"] == bp]
                if not x or "eval" not in x[0]["resultat"]:
                    row += ["--"]
                    continue
                r = x[0]["resultat"]
                v = r["phase1"]["prim"]
                t = r["phase1"]["temps_sol"]
                ok = r["phase1"]["statut"] == "OPTIMAL_SOLUTION"
                row.append(f"{fr(v)} ({fr(t, 1)}\\,s{'' if ok else ', lim.'})")
                out.setdefault(n, {})[f"{lab}_{'bp' if bp else 'agr'}"] = dict(v=v, t=t, opt=ok,
                    nvar=(r["phase1"]["stats"].get("flatIntVars") or 0) + (r["phase1"]["stats"].get("flatBoolVars") or 0))
        L.append(" & ".join(row) + " \\\\")
    open(os.path.join(TAB, "e7.tex"), "w").write("\n".join(L) + "\n")
    return out


# ------------------------------------------------------------------ figures
def fig_protection(Syn):
    """Prix de la robustesse (perte nominale) contre pire cas, selon le niveau de protection."""
    series = []
    for n, col in (("M2", BLEU), ("M3", ORANGE), ("G6", AQUA)):
        d = Syn.get(n)
        if not d:
            continue
        p = d["plans"]
        pts = [("DET", 0)] + [(f"ROB_L{L}", L) for L in (45, 90, 135) if f"ROB_L{L}" in p] + [("ROB", 180)]
        series.append((n, col, [(p[k]["prix_pct"], p[k]["laisses_pire"], lv) for k, lv in pts if k in p],
                       (p["DETs"]["prix_pct"], p["DETs"]["laisses_pire"])))
    d = Syn.get("P2pannes")
    if d:
        p = d["plans"]
        series.append(("P2-pannes", JAUNE, [(p[k]["prix_pct"], p[k]["laisses_pire"], g) for k, g in
                                            (("DET", 0), ("ROB_G1", 1), ("ROB", 2)) if k in p],
                       (p["DETs"]["prix_pct"], p["DETs"]["laisses_pire"])))
    fig, ax = plt.subplots(figsize=(5.6, 3.3))
    for n, col, pts, dets in series:
        ax.plot([x for x, _, _ in pts], [y for _, y, _ in pts], marker="o", ms=4.5, lw=1.8, color=col, label=n)
        groupes = {}
        for x, y, lv in pts:
            groupes.setdefault((round(x, 3), y), []).append(lv)
        for (x, y), lvs in groupes.items():
            lab = ("Γ=" + ",".join(str(v) for v in lvs)) if n == "P2-pannes" else ", ".join(f"{v}°" for v in lvs)
            dy = {"M2": -10, "P2-pannes": -10}.get(n, 3)
            ax.annotate(lab, (x, y), textcoords="offset points", xytext=(5, dy), fontsize=6.5, color=TXT2)
        ax.plot([dets[0]], [dets[1]], marker="s", ms=5.5, color=col, mfc="white", mew=1.5, ls="none")
    ax.set_xlabel("prix de la robustesse : perte dans le scénario nominal (%)")
    ax.set_ylabel("personnes laissées sur place,\npire scénario de l'instance")
    ax.set_ylim(bottom=0)
    h, l = ax.get_legend_handles_labels()
    h.append(Line2D([], [], marker="s", color=TXT2, mfc="white", ls="none"))
    l.append("DET* (optimal nominal, meilleur pire cas)")
    ax.legend(h, l, fontsize=7, loc="upper right")
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "protection.pdf"))
    fig.savefig(os.path.join(FIG, "protection.png"), dpi=200)
    plt.close(fig)


def fig_scenarios(Syn):
    noms = [n for n in ("P2pannes", "M2", "M3", "G6") if n in Syn]
    if not noms:
        return
    fig, axes = plt.subplots(1, len(noms), figsize=(7.2, 2.6), gridspec_kw=dict(width_ratios=[Syn[n]["S"] for n in noms]))
    for ax, n in zip(axes, noms):
        d = Syn[n]
        S = d["S"]
        w = 0.27
        for j, (k, col) in enumerate((("DET", ORANGE), ("DETs", JAUNE), ("ROB", BLEU))):
            perd = [d["P"] - v for v in d["plans"][k]["safe"]]
            ax.bar([i + (j - 1) * (w + 0.02) for i in range(S)], perd, width=w, color=col, edgecolor="white", linewidth=0.5)
        ax.set_xticks(range(S))
        ax.set_xticklabels([s.replace("feu->", "→").replace("panne-", "") for s in d["scenarios"]], rotation=65,
                           ha="right", fontsize=6.5)
        ax.get_xticklabels()[d["nominal"]].set_fontweight("bold")
        ax.set_title(NOMS[n], fontsize=8.5, color=TXT)
    axes[0].set_ylabel("personnes laissées sur place")
    fig.legend(handles=[Patch(color=ORANGE, label="DET"), Patch(color=JAUNE, label="DET*"), Patch(color=BLEU, label="ROB")],
               loc="upper center", ncol=3, fontsize=7.5, bbox_to_anchor=(0.5, 1.02))
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.savefig(os.path.join(FIG, "perdus_par_scenario.pdf"))
    fig.savefig(os.path.join(FIG, "perdus_par_scenario.png"), dpi=200)
    plt.close(fig)


def fig_gantt(J, n="M2"):
    I = inst(n)
    plans = {d["plan"]: d["resultat"] for d in J.values() if d.get("inst") == n and d["groupe"] == "E123"}
    if "DET" not in plans or "ROB" not in plans:
        return
    cols = [BLEU, ORANGE, AQUA, JAUNE, ROSE, VERT]
    fig, axes = plt.subplots(2, 1, figsize=(7.2, 3.2), sharex=True)
    for ax, k in zip(axes, ("DET", "ROB")):
        sol = plans[k]["sol"]
        for a in range(len(I["avions"])):
            for r, used in enumerate(sol["x"][a]):
                if not used:
                    continue
                kk, c, s = sol["kap"][a][r] - 1, sol["gam"][a][r] - 1, sol["sig"][a][r]
                if sum(sol["y"][a][r]) == 0:
                    continue
                fin = s + I["g"][a] + I["tKC"][a][kk][c]
                ax.barh(a, (fin - s) / 6, left=s / 6, height=0.62, color=cols[kk], edgecolor="white", linewidth=0.6)
        for sc in I["scenarios"]:
            for kk in range(len(I["communautes"])):
                if sc["menace"][kk]:
                    ax.axvline(sc["D"][0][kk] / 6, color=cols[kk], lw=0.7, ls=(0, (2, 2)))
        ax.set_yticks(range(len(I["avions"])))
        ax.set_yticklabels([a["nom"].split(" (")[0] for a in I["avions"]], fontsize=7)
        ax.invert_yaxis()
        ax.set_title({"DET": "DET : plan déterministe (scénario nominal)", "ROB": "ROB : plan robuste"}[k],
                     fontsize=8.5, color=TXT, loc="left")
        ax.grid(axis="y", visible=False)
    axes[-1].set_xlabel("heures depuis l'ordre d'évacuation")
    hand = [Patch(color=cols[i], label=f"vol depuis {c['nom']}") for i, c in enumerate(I["communautes"])]
    hand.append(Line2D([], [], color=TXT2, lw=0.7, ls=(0, (2, 2)), label="échéances possibles"))
    fig.legend(handles=hand, loc="upper center", ncol=3, fontsize=7.5, bbox_to_anchor=(0.5, 1.0))
    fig.tight_layout(rect=(0, 0, 1, 0.92))
    fig.savefig(os.path.join(FIG, f"gantt_{n}.pdf"))
    fig.savefig(os.path.join(FIG, f"gantt_{n}.png"), dpi=200)
    plt.close(fig)


def fig_e4(e4):
    if not e4:
        return
    ks = sorted(e4)
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.4))
    for cle, nom, col in (("brut", "tous les scénarios", ORANGE), ("elague", "scénarios non dominés", BLEU)):
        xs, ts, gs = [], [], []
        for k in ks:
            r = e4[k][cle]
            if r is None or "z" not in r:
                continue
            xs.append(k)
            ts.append(r["temps_sol"])
            b = r["z"] if r["statut"] == "OPTIMAL_SOLUTION" else r.get("borne")
            gs.append(100 * (b - r["z"]) / b if b else 0)
        axes[0].plot(xs, ts, marker="o", ms=4, lw=1.6, color=col, label=nom)
        axes[1].plot(xs, gs, marker="o", ms=4, lw=1.6, color=col, label=nom)
    axes[0].set_ylabel("temps de la meilleure solution (s)")
    axes[1].set_ylabel("écart à la borne de CP-SAT (%)")
    for ax in axes:
        ax.set_xlabel("nombre de scénarios |S|")
        ax.set_xticks(ks)
        ax.set_ylim(bottom=0)
    axes[0].legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "e4_elagage.pdf"))
    fig.savefig(os.path.join(FIG, "e4_elagage.png"), dpi=200)
    plt.close(fig)


def tab_e8(J):
    E = [d for d in J.values() if d["groupe"] == "E8"]
    out = {}
    for d in E:
        base, n = d["inst"][:2], int(d["inst"][3:])
        r = d["resultat"]
        if "eval" not in r:
            continue
        I = inst(d["inst"])
        P = sum(c["pop"] for c in I["communautes"])
        v = prim_reel(d)
        out.setdefault(base, {}).setdefault(n, {})[d["plan"]] = dict(
            laisses=P - v, prouve=prouve(r), nA=len(I["avions"]), borne=r["phase1"].get("borne_prim"))
    L = []
    for base in sorted(out):
        for n in sorted(out[base]):
            x = out[base][n]
            cel = lambda k: (fr(x[k]["laisses"]) + ("" if x[k]["prouve"] else "$^{\\dagger}$")) if k in x else "--"
            L.append(f"{base} & +{n} & {next(iter(x.values()))['nA']} & {cel('DET')} & {cel('ROB')} \\\\")
    open(os.path.join(TAB, "e8.tex"), "w").write("\n".join(L) + "\n")
    if out:
        fig, ax = plt.subplots(figsize=(5.2, 2.8))
        for base, col in (("M2", BLEU), ("M3", ORANGE)):
            if base not in out:
                continue
            ns = sorted(out[base])
            na = [out[base][n][next(iter(out[base][n]))]["nA"] for n in ns]
            for k, ls, mk, lab in (("DET", (0, (3, 2)), "s", "scénario nominal"), ("ROB", "-", "o", "pire scénario")):
                ys = [out[base][n][k]["laisses"] if k in out[base][n] else None for n in ns]
                ax.plot(na, ys, ls=ls, marker=mk, ms=4, lw=1.6, color=col, mfc="white" if k == "DET" else col,
                        label=f"{base}, {lab}")
        ax.set_xlabel("nombre d'aéronefs")
        ax.set_ylabel("personnes laissées sur place\n(plan optimal)")
        ax.set_ylim(bottom=0)
        ax.legend(fontsize=7)
        fig.tight_layout()
        fig.savefig(os.path.join(FIG, "e8_flotte.pdf"))
        fig.savefig(os.path.join(FIG, "e8_flotte.png"), dpi=200)
        plt.close(fig)
    return out


def charger_dossier(d):
    J = {}
    for f in glob.glob(os.path.join(d, "*.json")):
        x = json.load(open(f, encoding="utf-8"))
        if "id" in x:
            J[x["id"]] = x
    return J


def tab_e9(J3):
    """E9 : premier modèle (rotations, CP-SAT) contre méthode finale (flot + recherche locale), plans ROB et DET*."""
    sources = [("rot60", os.path.join(RES, "premier_modele", "cpsat_60s")),
               ("rot10", os.path.join(RES, "premier_modele", "cpsat_10min_8fils"))]
    JJ = {nom: charger_dossier(d) for nom, d in sources if os.path.isdir(d)}
    JJ["final"] = J3
    out = {}
    L = []
    for n in ("P1", "P2", "P2pannes", "M2", "M3", "G6"):
        I = inst(n)
        P = sum(c["pop"] for c in I["communautes"])
        for plan in ("DETs", "ROB"):
            row = {}
            for nom, J in JJ.items():
                d = J.get(f"{n}__{plan}")
                if not d or "eval" not in d["resultat"]:
                    continue
                r = d["resultat"]
                p1 = r["phase1"]
                crit = (P - r["eval"]["pire"]) if plan == "ROB" else (P - r["eval"]["pire"])
                b = p1.get("borne_prim")
                gap = None
                if plan == "ROB" and b is not None and not restreint(r):
                    gap = P - b
                row[nom] = dict(laisses=P - r["eval"]["pire"], t=p1.get("temps_sol"), prouve=prouve(r),
                                borne_laisses=gap, restreint=restreint(r), solveur=r.get("solveur", "cp-sat"),
                                fils=d.get("fils", 1), t1=d.get("t1"))
            out.setdefault(n, {})[plan] = row
            if plan != "ROB":
                continue
            def cel(x):
                if x is None:
                    return "-- & --"
                st_ = "opt." if x["prouve"] else (f"$\\ge${fr(x['borne_laisses'])}" if x.get("borne_laisses") is not None
                                                 else ("heur." if x["restreint"] else "--"))
                return f"{fr(x['laisses'])} ({st_}) & {fr(x['t'], 1) if x['t'] is not None else '--'}"
            L.append(f"{NOMS[n]} & {cel(row.get('rot60'))} & {cel(row.get('rot10'))} & {cel(row.get('final'))} \\\\")
    open(os.path.join(TAB, "e9.tex"), "w").write("\n".join(L) + "\n")
    return out


if __name__ == "__main__":
    J = charger()
    Syn = {}
    for n in ["P1", "P2", "P2pannes", "M2", "M3", "G6"] + [f"{b}r{r}" for b in ("M2", "M3") for r in range(1, 7)]:
        try:
            s = synthese_instance(J, n)
        except Exception as e:  # instance incomplète
            s = None
        if s:
            Syn[n] = s
    tab_principal(Syn)
    tab_esperance(Syn)
    rep = tab_replications(Syn)
    e4 = tab_e4(J)
    e5 = tab_e5(J)
    e7 = tab_e7(J)
    e8 = tab_e8(J)
    e9 = tab_e9(J)
    fig_protection(Syn)
    fig_scenarios(Syn)
    fig_gantt(J, "M2")
    fig_e4(e4)
    # Réaffectation des ménages entiers après le modèle de flot (personnes perdues par plan)
    pm = {k: d["resultat"]["perte_menages"] for k, d in J.items()
          if isinstance(d.get("resultat"), dict) and d["resultat"].get("perte_menages") is not None}
    men = dict(n=len(pm), n0=sum(1 for v in pm.values() if v == 0), max=max(pm.values()) if pm else 0,
               pertes={k: v for k, v in pm.items() if v > 0})
    json.dump(dict(instances=Syn, replications=rep, e4=e4, e5=e5, e7=e7, e8=e8, e9=e9, menages=men),
              open(os.path.join(RES, "synthese.json"), "w"), indent=1)
    print("instances :", sorted(Syn), "| réplications :", {k: v["n"] for k, v in rep.items()}, "| e4 :", sorted(e4),
          "| e5 :", sorted(e5), "| e7 :", sorted(e7))
