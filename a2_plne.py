#!/usr/bin/env python3
"""APPROCHE 2 (Abderrahmane El Felsoufi) : PLNE exacte sur un réseau espace-temps, résolue par HiGHS.

Différences avec le modèle de flot de l'approche 4 (modeles/evac_flot.mzn) :
  * un réseau PAR AÉRONEF (pas de classes d'aéronefs identiques) ;
  * les ménages ENTIERS sont des variables du modèle (n[a,k,t,type]) : pas de réaffectation après coup,
    donc pas de personnes perdues à la réaffectation, et l'optimum prouvé l'est pour le problème initial ;
  * la phase 2 minimise le vrai critère W (avec les poids de priorité médicale w_t).

Réseau de l'aéronef a (temps en unités de 10 min, comme les instances) :
  nœud (k, t)   : a est à la communauté k, prêt à embarquer au temps t ;
  nœud (c, t)   : a a déposé ses passagers à la ville c et refait le plein ; prêt à repartir à t ;
  arc départ    : base -> (k, alpha_a + tau0_{a,k}) ;
  arc attente   : (k, t) -> (k, t+1) ;
  arc aller     : (k, t) -> (c, t + g_a + tau_{a,k,c} + u_a)  : embarquement à t, décollage à t + g_a ;
  arc retour    : (c, t) -> (k', t + tau_{a,c,k'}).
Comme l'approche 4, on ne crée que les vols qui décollent avant l'échéance D_{a,k} du scénario étudié
(les autres ne sauvent personne) et on retire les communautés non menacées (leurs habitants sont en sécurité).

Usage
  python a2_plne.py M2                          # scénario nominal, variante de base, 300 s
  python a2_plne.py M3 --sym --coupes --limite 120
  python a2_plne.py P1 --relaxation             # borne de la relaxation linéaire seulement
"""
import argparse
import json
import os
import sys
import time

import numpy as np
import highspy

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
from solveur import evaluer  # noqa: E402  (vérificateur indépendant commun aux quatre approches)

ROOT = os.path.dirname(ICI)
INF = highspy.kHighsInf


def charger(nom):
    chemin = nom if nom.endswith(".json") else os.path.join(ROOT, "instances", nom + ".json")
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def avec_scenario_union(inst):
    """Ajoute un scénario de stress « tout menacé » : chaque communauté menacée dans au moins un scénario
    l'est, avec la plus courte de ses échéances. Retourne (instance, indice du nouveau scénario)."""
    sc = inst["scenarios"]
    A, K = len(inst["avions"]), len(inst["communautes"])
    menace = [any(s["menace"][k] for s in sc) for k in range(K)]
    D = [[min([s["D"][a][k] for s in sc if s["menace"][k]] or [inst["H"]]) for k in range(K)] for a in range(A)]
    inst = dict(inst)
    inst["scenarios"] = sc + [dict(nom="tout menacé", menace=menace, D=D, p=0.0)]
    return inst, len(sc)


# ----------------------------------------------------------------------------- petit constructeur de PLNE
class PLNE:
    def __init__(self):
        self.lb, self.ub, self.ent, self.obj = [], [], [], []
        self.deb, self.idx, self.val, self.rlo, self.rhi = [0], [], [], [], []

    def var(self, lb=0.0, ub=1.0, entier=True):
        self.lb.append(lb); self.ub.append(ub); self.ent.append(entier); self.obj.append(0.0)
        return len(self.lb) - 1

    def ligne(self, termes, lo, hi):
        acc = {}
        for j, c in termes:
            acc[j] = acc.get(j, 0.0) + c
        for j, c in acc.items():
            if c:
                self.idx.append(j); self.val.append(float(c))
        self.deb.append(len(self.idx)); self.rlo.append(lo); self.rhi.append(hi)

    def inf(self, termes, b):
        self.ligne(termes, -INF, b)

    def egal(self, termes, b):
        self.ligne(termes, b, b)

    def highs(self, relaxation=False, journal=False):
        h = highspy.Highs()
        h.setOptionValue("output_flag", journal)
        lp = highspy.HighsLp()
        lp.num_col_, lp.num_row_ = len(self.lb), len(self.rlo)
        lp.col_cost_ = np.array(self.obj)
        lp.col_lower_ = np.array(self.lb)
        lp.col_upper_ = np.array(self.ub)
        lp.row_lower_ = np.array(self.rlo)
        lp.row_upper_ = np.array(self.rhi)
        lp.a_matrix_.format_ = highspy.MatrixFormat.kRowwise
        lp.a_matrix_.start_ = np.array(self.deb, dtype=np.int32)
        lp.a_matrix_.index_ = np.array(self.idx, dtype=np.int32)
        lp.a_matrix_.value_ = np.array(self.val)
        if not relaxation:
            lp.integrality_ = [highspy.HighsVarType.kInteger if e else highspy.HighsVarType.kContinuous
                               for e in self.ent]
        h.passModel(lp)
        return h


# ----------------------------------------------------------------------------- modèle
def construire(inst, s_idx=None, sym=False, coupes=False, reduit=False, menages="types"):
    """Construit le modèle pour le scénario s_idx (indice à partir de 0 ; défaut : le nominal).
    Attention : dans les instances, le champ "nominal" est déjà un indice à partir de 0.

    reduit  : réseau réduit de l'approche 4 (seulement les communautés menacées et les vols qui décollent avant
              l'échéance). Par défaut, réseau complet : un vol tardif ou une communauté non menacée ne sauve
              personne mais fait baisser W (toute personne évacuée compte pour son heure de départ).
    menages : encodage du sac-à-dos de chaque vol (un problème de bin packing) :
              "types"       compteurs entiers de ménages par type (agrégation des ménages identiques) ;
              "individuels" un booléen par ménage et par embarquement (formulation d'affectation classique) ;
              "personnes"   compteurs continus : relaxation de l'indivisibilité (le flot de l'approche 4)."""
    s_idx = inst["nominal"] if s_idx is None else s_idx
    sc = inst["scenarios"][s_idx]
    A, K, C = len(inst["avions"]), len(inst["communautes"]), len(inst["hotes"])
    if menages == "individuels":
        T = [dict(ty, n=1, orig=i) for i, ty in enumerate(inst["types"]) for _ in range(ty["n"])]
    else:
        T = [dict(ty, orig=i) for i, ty in enumerate(inst["types"])]
    entier_n = menages != "personnes"
    H, g, u = inst["H"], inst["g"], inst["u"]
    Pk = [c["pop"] for c in inst["communautes"]]
    menace = [k for k in range(K) if sc["menace"][k]]
    m = PLNE()
    V = dict(aller={}, n={}, L={}, start={}, wait={}, ret={}, s_idx=s_idx, menace=menace, T=T, menages=menages)
    noeud_in, noeud_out = {}, {}          # (a, lieu, t) -> liste de variables d'arcs

    def lien(dico, cle, j):
        dico.setdefault(cle, []).append(j)

    for a in range(A):
        comp = [k for k in (menace if reduit else range(K)) if inst["compat"][a][k]]
        lim = {k: (min(H, sc["D"][a][k]) if reduit else H) - g[a] for k in comp}   # dernier début d'embarquement
        comp = [k for k in comp if lim[k] >= 0]
        e = {k: inst["avions"][a]["dispo"] + inst["t0"][a][k] for k in comp}
        tot = dict(e)                                                  # arrivée au plus tôt (point fixe)
        chg = True
        while chg:
            chg = False
            for k in comp:
                for k2 in comp:
                    for c in range(C):
                        t = tot[k] + g[a] + inst["tKC"][a][k][c] + u[a] + inst["tCK"][a][c][k2]
                        if t < tot[k2]:
                            tot[k2], chg = t, True
        Q = inst["avions"][a]["Q"]
        tetes_h = set()
        for k in comp:
            if e[k] <= lim[k]:
                j = m.var()
                V["start"][a, k] = j
                lien(noeud_in, (a, "k", k, e[k]), j)
            for t in range(tot[k], lim[k]):
                j = m.var()
                V["wait"][a, k, t] = j
                lien(noeud_out, (a, "k", k, t), j)
                lien(noeud_in, (a, "k", k, t + 1), j)
            types_k = [i for i, ty in enumerate(T) if ty["k"] - 1 == k]
            for t in range(tot[k], lim[k] + 1):
                for c in range(C):
                    j = m.var()
                    V["aller"][a, k, t, c] = j
                    V["L"][a, k, t, c] = m.var(0.0, float(Q), entier=False)
                    th = t + g[a] + inst["tKC"][a][k][c] + u[a]
                    lien(noeud_out, (a, "k", k, t), j)
                    lien(noeud_in, (a, "h", c, th), j)
                    tetes_h.add((c, th))
                for i in types_k:
                    U = min(T[i]["n"], Q // T[i]["taille"])
                    if U > 0:
                        V["n"][a, k, t, i] = m.var(0.0, float(U), entier=entier_n)
        for (c, th) in tetes_h:
            for k2 in comp:
                ta = th + inst["tCK"][a][c][k2]
                if ta <= lim[k2]:
                    j = m.var()
                    V["ret"][a, c, th, k2] = j
                    lien(noeud_out, (a, "h", c, th), j)
                    lien(noeud_in, (a, "k", k2, ta), j)
        starts = [V["start"][a, k] for k in comp if (a, k) in V["start"]]
        if starts:
            m.inf([(j, 1) for j in starts], 1)

    # conservation du flot (un aéronef peut s'arrêter : sortie <= entrée)
    for cle, sortants in noeud_out.items():
        m.inf([(j, 1) for j in sortants] + [(j, -1) for j in noeud_in.get(cle, [])], 0)

    # capacité, chargement, villes
    emb = {}                                      # (a,k,t) -> variables aller
    for (a, k, t, c), j in V["aller"].items():
        emb.setdefault((a, k, t), []).append(j)
    ntypes = {}
    for (a, k, t, i), j in V["n"].items():
        ntypes.setdefault((a, k, t), []).append((i, j))
    for (a, k, t), allers in emb.items():
        Q = inst["avions"][a]["Q"]
        charge = [(j, T[i]["taille"]) for i, j in ntypes.get((a, k, t), [])]
        m.inf(charge + [(j, -Q) for j in allers], 0)                                   # (C1) capacité
        m.egal([(V["L"][a, k, t, c], 1) for c in range(C)] + [(j, -p) for j, p in charge], 0)
        for c in range(C):
            m.inf([(V["L"][a, k, t, c], 1), (V["aller"][a, k, t, c], -Q)], 0)
        if coupes:
            for i, j in ntypes.get((a, k, t), []):                                     # lien par type
                Ui = min(T[i]["n"], Q // T[i]["taille"])
                m.inf([(j, 1)] + [(x, -Ui) for x in allers], 0)
            pmax = max((T[i]["taille"] for i, _ in ntypes.get((a, k, t), [])), default=0)
            for q in range(2, min(pmax, Q) + 1):                                       # arrondi Chvátal-Gomory
                if Q % q:
                    t2 = [(j, T[i]["taille"] // q) for i, j in ntypes.get((a, k, t), []) if T[i]["taille"] >= q]
                    if t2:
                        m.inf(t2 + [(x, -(Q // q)) for x in allers], 0)
    for c in range(C):
        m.inf([(j, 1) for (a, k, t, cc), j in V["L"].items() if cc == c], inst["B"][c])    # (C2) hébergement
    par_type = {}
    for (a, k, t, i), j in V["n"].items():
        par_type.setdefault(i, []).append(j)
    for i, lst in par_type.items():
        m.inf([(j, 1) for j in lst], T[i]["n"])                                          # (C3) ménages
    # (C4) aire de trafic : au plus R_k embarquements simultanés à k (Cumulative en temps discret)
    occ = {}
    for (a, k, t, c), j in V["aller"].items():
        for tau in range(t, t + g[a]):
            occ.setdefault((k, tau), []).append(j)
    for (k, tau), lst in occ.items():
        m.inf([(j, 1) for j in lst], inst["Rk"][k])
    # (C5) bris de symétrie : aéronefs identiques ordonnés par leur communauté de départ et leur premier vol
    if sym:
        for a in range(A):
            b = inst["symprev"][a] - 1 if inst.get("symprev") else -1
            if b < 0:
                continue
            # a ne part que si b part (sommes des arcs de départ)
            sa = [V["start"][a, k] for k in range(K) if (a, k) in V["start"]]
            sb = [V["start"][b, k] for k in range(K) if (b, k) in V["start"]]
            if sa and sb:
                m.inf([(j, 1) for j in sa] + [(j, -1) for j in sb], 0)
            # nombre de vols de a <= nombre de vols de b
            va = [j for (aa, k, t, c), j in V["aller"].items() if aa == a]
            vb = [j for (aa, k, t, c), j in V["aller"].items() if aa == b]
            if va and vb:
                m.inf([(j, 1) for j in va] + [(j, -1) for j in vb], 0)

    # Critères : v = safe0 + personnes embarquées ; W = sum (t+g) w p n + (H+1) (poids non évacué)
    safe0 = sum(Pk[k] for k in range(K) if not sc["menace"][k])
    V["safe0"] = safe0
    # seuls les embarquements à une communauté menacée qui décollent avant l'échéance sauvent des personnes
    V["v_terms"] = [(j, T[i]["taille"]) for (a, k, t, i), j in V["n"].items()
                    if sc["menace"][k] and t + g[a] <= sc["D"][a][k]]
    V["W_terms"] = [(j, (t + g[a] - (H + 1)) * T[i]["w"] * T[i]["taille"]) for (a, k, t, i), j in V["n"].items()]
    V["W_const"] = (H + 1) * sum(ty["w"] * ty["taille"] * ty["n"] for ty in T)
    return m, V


def encoder(inst, V, sol):
    """Écrit un plan (format du vérificateur) dans les variables du modèle V : sert de solution de départ.
    Retourne None si le plan ne passe pas par les arcs de ce réseau."""
    x = {}
    g, u = inst["g"], inst["u"]
    if V["menages"] == "individuels":
        return None
    try:
        for a in range(len(inst["avions"])):
            rots = [r for r in range(len(sol["x"][a])) if sol["x"][a][r]]
            if not rots:
                continue
            k = sol["kap"][a][rots[0]] - 1
            x[V["start"][a, k]] = 1.0
            t = inst["avions"][a]["dispo"] + inst["t0"][a][k]
            for idx, r in enumerate(rots):
                k, sig, c = sol["kap"][a][r] - 1, sol["sig"][a][r], sol["gam"][a][r] - 1
                while t < sig:
                    x[V["wait"][a, k, t]] = 1.0
                    t += 1
                x[V["aller"][a, k, t, c]] = 1.0
                charge = 0
                for i, nb in enumerate(sol["y"][a][r]):
                    if nb:
                        x[V["n"][a, k, t, i]] = float(nb)
                        charge += nb * inst["types"][i]["taille"]
                x[V["L"][a, k, t, c]] = float(charge)
                th = t + g[a] + inst["tKC"][a][k][c] + u[a]
                if idx + 1 < len(rots):
                    k2 = sol["kap"][a][rots[idx + 1]] - 1
                    x[V["ret"][a, c, th, k2]] = 1.0
                    t = th + inst["tCK"][a][c][k2]
    except KeyError:
        return None
    return x


def _phase1(m, V, limite, relaxation, journal, fils):
    m.obj = [0.0] * len(m.lb)
    for j, p in V["v_terms"]:
        m.obj[j] = -float(p)
    h = m.highs(relaxation, journal)
    h.setOptionValue("time_limit", max(1.0, limite))
    h.setOptionValue("threads", fils)
    h.setOptionValue("mip_rel_gap", 0.0)
    h.run()
    return h, h.getInfo(), h.modelStatusToString(h.getModelStatus())


def resoudre(inst, s_idx=None, sym=False, coupes=False, limite=300.0, relaxation=False, journal=False, fils=1,
             reduit=False, menages="types", deux_reseaux=True):
    """Deux phases lexicographiques : (1) maximiser les personnes en sécurité v ; (2) à v fixé, minimiser W.
    deux_reseaux : la phase 1 se fait sur le réseau réduit (même optimum de v : un vol tardif ou une communauté
    non menacée ne sauve personne), puis la phase 2 sur le réseau complet, en partant du plan de la phase 1.
    Retourne un dictionnaire de résultats et le plan au format du vérificateur commun."""
    t0 = time.time()
    Ptot = sum(c["pop"] for c in inst["communautes"])
    deux = deux_reseaux and not reduit and menages != "personnes" and not relaxation
    m, V = construire(inst, s_idx, sym, coupes, reduit, menages)
    res = dict(variables=len(m.lb), contraintes=len(m.rlo), entiers=sum(m.ent), t_modele=round(time.time() - t0, 2),
               strategie="deux reseaux" if deux else ("reduit" if reduit else "complet"))

    # ---- phase 1 : max v
    if deux:
        m1, V1 = construire(inst, s_idx, sym, coupes, True, menages)
        res["variables_phase1"] = len(m1.lb)
    else:
        m1, V1 = m, V
    h, info, st1 = _phase1(m1, V1, (0.7 if not relaxation else 1.0) * limite - (time.time() - t0),
                           relaxation, journal, fils)
    res["statut1"] = st1
    res["noeuds1"] = int(getattr(info, "mip_node_count", 0) or 0)
    res["temps1"] = round(time.time() - t0, 2)
    if relaxation:
        res["borne_v"] = V1["safe0"] - info.objective_function_value if st1 == "Optimal" else None
        res["temps"] = round(time.time() - t0, 2)
        return res, None
    if info.primal_solution_status != 2:
        res.update(statut="AUCUNE", temps=round(time.time() - t0, 2))
        return res, None
    x1 = list(h.getSolution().col_value)
    v1 = V1["safe0"] + sum(p * x1[j] for j, p in V1["v_terms"])
    v1 = v1 if menages == "personnes" else round(v1)
    borne_v = V1["safe0"] - info.mip_dual_bound
    borne_v = int(np.floor(borne_v + 1e-6)) if -1e-6 <= borne_v <= Ptot + 1e-6 else None   # pas de borne trouvée
    res.update(v=v1, borne_v=borne_v, v_prouve=(st1 == "Optimal"))
    if deux:                                         # plan de départ de la phase 2, dans le réseau complet
        sol1 = decoder(inst, V1, x1)
        cands = [("phase1", sol1)]
        try:                                         # plan glouton de l'approche 3, s'il sauve au moins v1 personnes
            from cpsat import glouton
            cands.append(("glouton", glouton(inst, V["s_idx"])))
        except Exception:
            pass
        meilleur = None
        for nom, sol_c in cands:
            try:
                ev_c = evaluer(inst, sol_c)
            except Exception:
                continue
            dep_c = encoder(inst, V, sol_c)
            if dep_c is not None and ev_c["safe"][V["s_idx"]] >= v1 and (meilleur is None or ev_c["W"] < meilleur[2]):
                meilleur = (nom, dep_c, ev_c["W"])
        x1 = [0.0] * len(m.lb)
        for j, val in (meilleur[1] if meilleur else {}).items():
            x1[j] = val
        res["depart_phase2"] = meilleur[0] if meilleur else None

    # ---- phase 2 : v >= v1, min W, en partant de la solution de la phase 1
    m.ligne([(j, float(p)) for j, p in V["v_terms"]], v1 - V["safe0"] - (1e-6 if menages == "personnes" else 0), INF)
    m.obj = [0.0] * len(m.lb)
    for j, c in V["W_terms"]:
        m.obj[j] = float(c)
    h2 = m.highs(False, journal)
    h2.setOptionValue("time_limit", max(1.0, limite - (time.time() - t0)))
    h2.setOptionValue("threads", fils)
    h2.setOptionValue("mip_rel_gap", 1e-6)
    s0 = highspy.HighsSolution()
    s0.col_value = x1
    s0.value_valid = True
    h2.setSolution(s0)
    h2.run()
    info2 = h2.getInfo()
    st2 = h2.modelStatusToString(h2.getModelStatus())
    x = list(h2.getSolution().col_value) if info2.primal_solution_status == 2 else x1
    if menages == "personnes":     # ménages fractionnaires : pas de plan, seulement des bornes
        res.update(statut="OPTIMAL" if (st1 == "Optimal" and st2 == "Optimal") else "REALISABLE",
                   temps=round(time.time() - t0, 2), v=round(v1, 2), laissees=round(Ptot - v1, 2),
                   W=round(V["W_const"] + sum(c * x[j] for j, c in V["W_terms"]), 1), valide=None)
        return res, None
    res.update(statut2=st2, noeuds2=int(getattr(info2, "mip_node_count", 0) or 0),
               W_prouve=(st2 == "Optimal"),
               borne_W=round(V["W_const"] + info2.mip_dual_bound, 1) if 0 <= V["W_const"] + info2.mip_dual_bound < 1e29 else None)
    sol = decoder(inst, V, x)
    ev = evaluer(inst, sol)                      # lève une erreur si une contrainte est violée
    s = V["s_idx"]
    res.update(statut="OPTIMAL" if (res["v_prouve"] and res["W_prouve"]) else "REALISABLE",
               temps=round(time.time() - t0, 2), v_verif=ev["safe"][s], W=ev["W"], laissees=Ptot - ev["safe"][s],
               nvols=ev["nvols"], valide=True)
    if ev["safe"][s] < v1:          # la phase 2 garde v >= v1 ; elle peut trouver mieux si la phase 1 n'a pas prouvé
        res["valide"] = False
        print("  !! v du modèle", v1, "supérieur à v vérifié", ev["safe"][s])
    elif ev["safe"][s] > v1:
        res["v"] = ev["safe"][s]
        res["statut"] = "REALISABLE"
    return res, sol


def decoder(inst, V, x):
    """Suit le chemin de chaque aéronef dans son réseau et écrit le plan au format du vérificateur."""
    A, T = len(inst["avions"]), inst["types"]
    g, u = inst["g"], inst["u"]
    nR = max(inst["maxR"])
    sol = dict(x=[[0] * nR for _ in range(A)], kap=[[1] * nR for _ in range(A)], gam=[[1] * nR for _ in range(A)],
               sig=[[inst["H"]] * nR for _ in range(A)], y=[[[0] * len(T) for _ in range(nR)] for _ in range(A)])
    on = lambda j: x[j] > 0.5
    for a in range(A):
        starts = [(k, j) for (aa, k), j in V["start"].items() if aa == a and on(j)]
        if not starts:
            continue
        k = starts[0][0]
        t = inst["avions"][a]["dispo"] + inst["t0"][a][k]
        r = 0
        while True:
            allers = [c for c in range(len(inst["hotes"])) if (a, k, t, c) in V["aller"] and on(V["aller"][a, k, t, c])]
            if allers:
                c = allers[0]
                cnt = [0] * len(T)
                for i, ty in enumerate(V["T"]):                       # retour aux types de l'instance
                    if (a, k, t, i) in V["n"]:
                        cnt[ty["orig"]] += int(round(x[V["n"][a, k, t, i]]))
                if sum(cnt) > 0:
                    sol["x"][a][r], sol["kap"][a][r], sol["gam"][a][r], sol["sig"][a][r] = 1, k + 1, c + 1, t
                    sol["y"][a][r] = cnt
                    r += 1
                th = t + g[a] + inst["tKC"][a][k][c] + u[a]
                rets = [k2 for (aa, cc, tt, k2), j in V["ret"].items() if aa == a and cc == c and tt == th and on(j)]
                if not rets:
                    break
                k2 = rets[0]
                t, k = th + inst["tCK"][a][c][k2], k2
            elif (a, k, t) in V["wait"] and on(V["wait"][a, k, t]):
                t += 1
            else:
                break
    return sol


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("instance", help="nom (P1, M2, G6...) ou chemin d'un JSON")
    ap.add_argument("--scenario", type=int, help="indice du scénario (à partir de 0, comme le champ nominal) ; défaut : nominal")
    ap.add_argument("--reduit", action="store_true", help="réseau réduit de l'approche 4 (vols avant l'échéance seulement)")
    ap.add_argument("--menages", default="types", choices=["types", "individuels", "personnes"],
                    help="encodage du bin packing des ménages dans chaque vol")
    ap.add_argument("--un-reseau", action="store_true", help="phase 1 aussi sur le réseau complet (plus lent)")
    ap.add_argument("--union", action="store_true", help="scénario de stress : tout est menacé au plus tôt")
    ap.add_argument("--sym", action="store_true", help="bris de symétrie entre aéronefs identiques")
    ap.add_argument("--coupes", action="store_true", help="inégalités valides (lien par type, arrondi CG)")
    ap.add_argument("--relaxation", action="store_true", help="relaxation linéaire de la phase 1 seulement")
    ap.add_argument("--limite", type=float, default=300.0)
    ap.add_argument("--fils", type=int, default=1)
    ap.add_argument("--journal", action="store_true")
    ap.add_argument("--sol", help="écrit le plan (format du vérificateur) dans ce fichier JSON")
    a = ap.parse_args()
    inst = charger(a.instance)
    if a.union:
        inst, a.scenario = avec_scenario_union(inst)
    res, sol = resoudre(inst, a.scenario, a.sym, a.coupes, a.limite,
                        a.relaxation, a.journal, a.fils, a.reduit, a.menages, not a.un_reseau)
    print(json.dumps(res, ensure_ascii=False))
    if a.sol and sol:
        json.dump(sol, open(a.sol, "w"))
