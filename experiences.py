#!/usr/bin/env python3
"""Protocole expérimental de l'approche (4), version 2.

Chaque job (un plan sur une instance, ou une résolution de l'étude de passage à l'échelle) écrit son propre
fichier resultats/final/<id>.json ; un job déjà fait est sauté : on peut interrompre puis relancer.

  E1  une communauté, heure d'arrivée du feu incertaine (P1, P2)
  E2  pannes d'aéronef, niveau de protection Gamma = 1 ou 2 (P2pannes)
  E3  heure d'arrivée dépendant de la direction du vent (M2, M3, G6) et niveaux de protection
  E3r réplications (6 foyers tirés au hasard pour M2 et M3)
  E4  passage à l'échelle en nombre de scénarios, avec et sans élagage des scénarios dominés (M3d16)
  E5  solveurs (CP-SAT, Chuffed, Gecode) sur le modèle robuste
  E7  agrégation des ménages par types contre bin_packing (une variable par ménage)
  E8  prix de la robustesse en aéronefs : flotte de base + 0 à 6 aéronefs (M2, M3)

Plans :  WS_s  information parfaite (scénario s seul)        DET   optimal nominal, puis W
         DET*  optimal nominal, puis meilleur pire cas, puis W  ROB   meilleur pire cas, puis nominal, puis W
         MOY   meilleure espérance                            ROB_Lx / ROB_G1 : robuste sur un sous-ensemble
"""
import json, os, sys, time, argparse, traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
import solveur
from solveur import resoudre, evaluer, bp_vers_y, ignorer_ctrl_c
from gen_instances import non_domines

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELE = os.environ.get("MODELE_EVAC", "flot")          # "flot" (méthode finale, défaut) ou "rotations" (premier modèle)
OUT = (os.environ.get("RESULTATS_DIR") or os.environ.get("RESULTATS_V2")
       or os.path.join(ROOT, "resultats", "final" if MODELE == "flot" else "rotations"))
os.makedirs(OUT, exist_ok=True)
BP = os.path.join(ROOT, "modeles", "evac_binpacking.mzn")
LOURDES = {"G6"}


def charger(nom):
    return json.load(open(os.path.join(ROOT, "instances", f"{nom}.json")))


def borne_prim(inst, b, sec, scen):
    """Borne sur le critère principal tirée de la borne de l'objectif combiné M*prim + sec."""
    if b is None:
        return None
    P = sum(c["pop"] for c in inst["communautes"])
    if sec == 0:
        return int(b)
    M = (100 * P if sec == 3 else P) + 1
    return int(b // M)


def valeurs(inst, ev, scen, prim, sec):
    """(critère principal, critère secondaire) d'un plan évalué, sur les scénarios du modèle."""
    ps = [inst["scenarios"][s]["p"] for s in scen]
    def crit(c):
        if c == 1:
            return min(ev["safe"][s] for s in scen)
        if c == 2:
            return ev["safe"][inst["nominal"]]
        if c == 3:
            return sum(p * ev["safe"][s] for p, s in zip(ps, scen)) / sum(ps)
        return 0
    return crit(prim), crit(sec)


# Méthode finale : le modèle de flot (PLNE, COIN-BC) donne un plan, une borne et prouve l'optimum des petites
# instances ; s'il ne prouve pas, une recherche locale (heuristique.py, recuit simulé sur les séquences de vols)
# part de son plan pendant t_ls secondes. On garde le meilleur plan vérifié ; la borne reste celle du flot.
RECHERCHE_LOCALE = os.environ.get("RECHERCHE_LOCALE", "1") == "1"


def plan(inst, scen, prim, sec, t1, t2, fils, modele=None, phase2=True, t_ls=None):
    if MODELE == "flot" and modele is None:
        import flot, heuristique
        P = sum(c["pop"] for c in inst["communautes"])
        t_ls = t2 if t_ls is None else t_ls
        rf = flot.plan_flot(inst, scen, prim, sec, t1=t1, t2=t2, fils=1, phase2=phase2,
                            solveur_=os.environ.get("SOLVEUR_FLOT", "auto"))
        if not RECHERCHE_LOCALE or t_ls <= 0 or rf["phase1"]["statut"] == "OPTIMAL_SOLUTION":
            return rf
        sol, ev, st = heuristique.ameliorer(inst, scen, prim, sec, rf.get("sol"), t_ls)
        vf = valeurs(inst, rf["eval"], scen, prim, sec) if "eval" in rf else None
        vl = valeurs(inst, ev, scen, prim, sec)
        st["valeurs"] = vl
        st["valeurs_flot"] = vf
        if vf is None or vl > vf:
            out = dict(rf)
            out["modele"] = "flot+recherche_locale"
            out["sol"] = sol
            out["eval"] = {k: v for k, v in ev.items() if k != "vols"}
            out["perte_menages"] = st["perte_menages"]
            out["phase1"] = dict(rf["phase1"])
            out["phase1"]["temps_sol"] = round(rf["phase1"]["temps"] + st["temps"], 2)
            out.pop("phase2", None)
        else:
            out = dict(rf)
            out["phase1"] = dict(rf["phase1"])
        out["phase1"]["temps"] = round(rf["phase1"]["temps"] + st["temps"], 2)
        out["recherche_locale"] = st
        best = valeurs(inst, out["eval"], scen, prim, sec)
        b = out["phase1"].get("borne_prim")
        b = P if b is None and prim in (1, 2) else b
        out["phase1"]["borne_prim"] = b
        if b is not None and best[0] >= b and (sec == 0 or best[1] >= P):
            out["phase1"]["statut"] = "OPTIMAL_SOLUTION"
        return out
    r1 = resoudre(inst, scen=scen, prim=prim, sec=sec, phase=1, solveur="cpsat-libre", limite_s=t1, modele=modele, fils=fils)
    out = dict(phase1=dict(statut=r1["statut"], temps=round(r1["temps"], 2), temps_sol=r1["temps_sol"],
                           stats={k: r1["stats"].get(k) for k in ("flatTime", "flatIntVars", "flatBoolVars", "failures",
                                                                  "objectiveBound", "objective")}))
    if r1["sol"] is None:
        return out
    sol = r1["sol"]
    out["phase1"].update(prim=sol["vprim"], sec=sol["vsec"],
                         borne_prim=borne_prim(inst, r1["stats"].get("objectiveBound"), sec, scen))
    if phase2 and t2 > 0:
        r2 = resoudre(inst, scen=scen, prim=prim, sec=sec, phase=2, lb1=sol["vprim"], lb2=sol["vsec"],
                      solveur="cpsat-libre", limite_s=t2, modele=modele, fils=fils)
        out["phase2"] = dict(statut=r2["statut"], temps=round(r2["temps"], 2), temps_sol=r2["temps_sol"])
        if r2["sol"] is not None:
            sol = r2["sol"]
    if modele == BP:
        sol = bp_vers_y(inst, sol)
    out["sol"] = {k: sol[k] for k in ("x", "kap", "gam", "sig", "y")}
    out["eval"] = {k: v for k, v in evaluer(inst, sol).items() if k != "vols"}
    return out


def specs_instance(nom, inst, replication=False):
    S = list(range(len(inst["scenarios"])))
    nomi = inst["nominal"]
    nd = non_domines(inst, S, garder=[nomi])
    sp = [(f"WS{s}", dict(scen=[s], prim=1, sec=0, phase2=False, ws=True)) for s in S]
    sp.append(("DET", dict(scen=[nomi], prim=2, sec=0)))
    sp.append(("DETs", dict(scen=nd, prim=2, sec=1, phase2=not replication)))
    sp.append(("ROB", dict(scen=nd, prim=1, sec=2, phase2=not replication)))
    if replication:
        return sp
    sp.append(("MOY", dict(scen=S, prim=3, sec=0, phase2=False)))
    if "cap" in inst["scenarios"][0]:
        for L in (45, 90, 135):
            sub = [s for s in S if inst["scenarios"][s]["ecart"] <= L]
            if len(sub) < len(S):
                sp.append((f"ROB_L{L}", dict(scen=non_domines(inst, sub, garder=[nomi]), prim=1, sec=2, phase2=False)))
    if any(s.get("gamma", 0) == 2 for s in inst["scenarios"]):
        sub = [s for s in S if inst["scenarios"][s]["gamma"] <= 1]
        sp.append(("ROB_G1", dict(scen=non_domines(inst, sub, garder=[nomi]), prim=1, sec=2, phase2=False)))
    return sp


def job_plan(j):
    inst = charger(j["inst"])
    lourd = j["inst"] in LOURDES
    t1 = j["t1"] * (2 if lourd and MODELE == "flot" else 1)
    t2 = j["t2"] * (2 if lourd else 1)
    if j.get("ws"):
        t1 = j["tws"] * (2 if lourd else 1)
    res = dict(j)
    if j["groupe"] == "E7":      # E7 compare deux variantes du premier modèle (rotations), quel que soit MODELE
        modele = BP if j.get("bp") else solveur.MODELE
    else:
        modele = None
    res["resultat"] = plan(inst, j["scen"], j["prim"], j["sec"], t1, t2, j["fils"],
                           modele=modele, phase2=j.get("phase2", True))
    return res


def job_resolution(j):
    """E4 / E5 : une seule résolution (phase 1), éventuellement sur un sous-ensemble de scénarios."""
    inst = charger(j["inst"])
    if j["solveur"] == "portefeuille":
        # même budget total que les autres : moitié flot (COIN-BC), moitié recherche locale si le flot ne prouve pas
        r = plan(inst, j["scen"], 1, 0, j["t1"] // 2, 0, j["fils"], phase2=False, t_ls=j["t1"] // 2)
        res = dict(j)
        p1 = r["phase1"]
        d = dict(statut=p1["statut"], temps=p1["temps"], temps_sol=p1["temps_sol"], modele=r.get("modele"),
                 recherche_locale=r.get("recherche_locale"))
        if "eval" in r:
            d["z"] = min(r["eval"]["safe"][s] for s in j["scen"])
            d["borne"] = p1.get("borne_prim")
            d["pire_sur_tous"] = r["eval"]["pire"]
            d["pire_sur_sous_ensemble"] = d["z"]
            d["perte_menages"] = r.get("perte_menages", 0)
        res["resultat"] = d
        return res
    if j["solveur"].startswith("flot-"):
        import flot
        r = flot.plan_flot(inst, j["scen"], 1, 0, t1=j["t1"], t2=0, fils=j["fils"], phase2=False,
                           solveur_=j["solveur"][5:])
        res = dict(j)
        p1 = r["phase1"]
        d = dict(statut=p1["statut"], temps=p1["temps"], temps_sol=p1["temps_sol"], stats=p1["stats"],
                 arcs=p1.get("arcs"))
        if "eval" in r:
            d["z"] = p1["prim"]
            d["borne"] = p1.get("borne_prim")
            d["pire_sur_tous"] = r["eval"]["pire"]
            d["pire_sur_sous_ensemble"] = min(r["eval"]["safe"][s] for s in j["scen"])
            d["perte_menages"] = r["perte_menages"]
        res["resultat"] = d
        return res
    r = resoudre(inst, scen=j["scen"], prim=1, sec=0, phase=1, solveur=j["solveur"], limite_s=j["t1"], fils=j["fils"])
    res = dict(j)
    d = dict(statut=r["statut"], temps=round(r["temps"], 2), temps_sol=r["temps_sol"],
             stats={k: r["stats"].get(k) for k in ("flatTime", "flatIntVars", "flatBoolVars", "failures", "nodes",
                                                    "objectiveBound")})
    if r["sol"]:
        d["z"] = r["sol"]["z"]
        d["borne"] = None if r["stats"].get("objectiveBound") is None else int(r["stats"]["objectiveBound"])
        ev = evaluer(inst, r["sol"])
        d["pire_sur_tous"] = ev["pire"]
        d["pire_sur_sous_ensemble"] = min(ev["safe"][s] for s in j["scen"])
    res["resultat"] = d
    return res


def executer(j):
    f = os.path.join(OUT, j["id"] + ".json")
    if os.path.exists(f):
        return j["id"], "déjà fait", 0
    t0 = time.time()
    try:
        res = job_resolution(j) if j["type"] == "resolution" else job_plan(j)
        json.dump(res, open(f, "w"))
        return j["id"], "ok", round(time.time() - t0, 1)
    except Exception:
        open(os.path.join(OUT, j["id"] + ".erreur.txt"), "w").write(traceback.format_exc())
        return j["id"], "ERREUR", round(time.time() - t0, 1)


def construire_jobs(groupes, a):
    commun = dict(t1=a.t1, t2=a.t2, tws=a.tws, fils=a.fils)
    J = []
    if "E123" in groupes:
        for n in ("G6", "M3", "M2", "P2pannes", "P2", "P1"):
            for lab, sp in specs_instance(n, charger(n)):
                J.append(dict(id=f"{n}__{lab}", type="plan", inst=n, plan=lab, groupe="E123", **sp, **commun))
    if "E7" in groupes:
        for n in ("P1", "P2", "M2"):
            inst = charger(n)
            nd = non_domines(inst, range(len(inst["scenarios"])), garder=[inst["nominal"]])
            for bp in (False, True):
                for lab, sc, pr in (("DET", [inst["nominal"]], 2), ("ROB", nd, 1)):
                    J.append(dict(id=f"E7__{n}__{lab}__{'bp' if bp else 'agr'}", type="plan", inst=n, plan=lab,
                                  groupe="E7", scen=sc, prim=pr, sec=0, phase2=False, bp=bp, **commun))
    if "E5" in groupes:
        for n in ("M2", "M3", "G6"):
            inst = charger(n)
            nd = non_domines(inst, range(len(inst["scenarios"])), garder=[inst["nominal"]])
            solveurs_e5 = (("flot-highs", "flot-cpsat", "flot-cbc", "portefeuille") if MODELE == "flot"
                           else ("cpsat-libre", "chuffed-libre", "chuffed", "gecode"))
            for s in solveurs_e5:
                J.append(dict(id=f"E5__{n}__{s}", type="resolution", inst=n, groupe="E5", scen=nd, solveur=s, **commun))
    if "E4" in groupes:
        inst = charger("M3d16")
        ordre = sorted(range(len(inst["scenarios"])), key=lambda s: (inst["scenarios"][s]["ecart"], s))
        for k in (1, 2, 4, 8, len(ordre)):
            Sk = ordre[:k]
            Sp = non_domines(inst, Sk, garder=[inst["nominal"]])
            sv = "flot-auto" if MODELE == "flot" else "cpsat-libre"
            J.append(dict(id=f"E4__brut__{k}__cpsat", type="resolution", inst="M3d16", groupe="E4", k=k, elague=False,
                          scen=Sk, solveur=sv, **commun))
            J.append(dict(id=f"E4__elague__{k}__cpsat", type="resolution", inst="M3d16", groupe="E4", k=k, elague=True,
                          scen=Sp, solveur=sv, **commun))
            if k in (1, 4, len(ordre)) and MODELE != "flot":
                J.append(dict(id=f"E4__brut__{k}__chuffed-libre", type="resolution", inst="M3d16", groupe="E4", k=k,
                              elague=False, scen=Sk, solveur="chuffed-libre", **commun))
    if "E8" in groupes:
        for base in ("M2", "M3"):
            for n in range(0, 7):
                nm = f"{base}f{n}"
                inst = charger(nm)
                nd = non_domines(inst, range(len(inst["scenarios"])), garder=[inst["nominal"]])
                J.append(dict(id=f"E8__{nm}__DET", type="plan", inst=nm, plan="DET", groupe="E8", scen=[inst["nominal"]],
                              prim=2, sec=0, phase2=False, **commun))
                J.append(dict(id=f"E8__{nm}__ROB", type="plan", inst=nm, plan="ROB", groupe="E8", scen=nd,
                              prim=1, sec=0, phase2=False, **commun))
    if "E3r" in groupes:
        for base in ("M2", "M3"):
            for r in range(1, 7):
                n = f"{base}r{r}"
                for lab, sp in specs_instance(n, charger(n), replication=True):
                    J.append(dict(id=f"{n}__{lab}", type="plan", inst=n, plan=lab, groupe="E3r", **sp, **commun))
    return J


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("groupes", nargs="*", default=["E123", "E7", "E5", "E4", "E3r", "E8"])
    ap.add_argument("--t1", type=int, default=60, help="limite (s) de la phase 1 (doublée pour G6 en phase 2 et WS)")
    ap.add_argument("--t2", type=int, default=30, help="limite (s) de la phase 2 (critère W)")
    ap.add_argument("--tws", type=int, default=30, help="limite (s) des plans à information parfaite")
    ap.add_argument("--fils", type=int, default=1, help="fils d'exécution de CP-SAT par résolution")
    ap.add_argument("--j", type=int, default=2, help="résolutions menées en parallèle")
    ap.add_argument("--filtre", default=None, help="expression régulière sur l'identifiant des jobs (ex. '^(M3|G6)__')")
    a = ap.parse_args()
    J = construire_jobs(a.groupes, a)
    if a.filtre:
        import re
        J = [j for j in J if re.search(a.filtre, j["id"])]
    print(f"{len(J)} jobs", flush=True)
    # machine et versions, pour le rapport
    import platform, subprocess as sp_
    try:
        vmzn = sp_.run([solveur.MZN, "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception as ex_:
        vmzn = repr(ex_)
    json.dump(dict(plateforme=platform.platform(), processeur=platform.processor(), coeurs_logiques=os.cpu_count(),
                   python=platform.python_version(), minizinc=vmzn, jobs_paralleles=a.j, t1=a.t1, t2=a.t2, tws=a.tws,
                   groupes=a.groupes, date=time.strftime("%Y-%m-%d %H:%M")),
              open(os.path.join(OUT, f"machine_{'_'.join(a.groupes)}.json"), "w", encoding="utf-8"), indent=1)
    ignorer_ctrl_c()   # Windows : pour arrêter, fermer la fenêtre (les jobs terminés sont conservés)
    with ProcessPoolExecutor(a.j, initializer=ignorer_ctrl_c) as ex:
        futs = [ex.submit(executer, j) for j in J]
        for k, f in enumerate(as_completed(futs), 1):
            print(k, *f.result(), flush=True)
