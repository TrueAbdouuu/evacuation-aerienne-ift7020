#!/usr/bin/env python3
"""Approche 3 : modèle booléen, OR-Tools CP-SAT (problème déterministe d'un scénario).

Une rotation f = (a, r) est la r-ième rotation de l'aéronef a.
Variables par rotation : x[f] (effectuée), z[f,k] (communauté), w[f,c] (ville d'accueil), sig[f] (début de
l'embarquement), ménages à bord, L[f,c] (personnes déposées en c), e[f] (le vol décolle avant l'échéance).

Variantes comparées (expériences de l'approche 3)
  --menages types       un compteur entier par type de ménage et par rotation (agrégé)
  --menages individuels un booléen par ménage et par rotation (affectation ménage-vol de la proposition)
  --piste natif         capacité de piste par AddCumulative (intervalles optionnels, un par communauté)
  --piste creneaux      un booléen par rotation, communauté et créneau de début (créneaux de piste)
  --sans-symetries      retire les bris de symétrie (aéronefs identiques, vols vides, ménages identiques)
  --sans-glouton        pas de solution de départ (AddHint) tirée de l'heuristique gloutonne
  --fils N              nombre de fils CP-SAT (portefeuille)

Objectif lexicographique en deux phases : (1) max v, les personnes en sécurité dans le scénario ;
(2) min W sous v >= v*, en partant de la solution de la phase 1.
Chaque plan passe par le vérificateur indépendant (solveur.evaluer).

  python cpsat.py P1
  python cpsat.py M3 --menages individuels --piste creneaux --t1 60 --t2 60 --fils 1
  python cpsat.py P2 --scenario 0          # scénario 0 traité comme une instance déterministe
"""
import argparse, csv, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortools.sat.python import cp_model  # noqa: E402
from solveur import evaluer  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def charger(nom):
    chemin = nom if nom.endswith(".json") else os.path.join(ROOT, "instances", f"{nom}.json")
    return json.load(open(chemin))


def donnees_scenario(inst, s):
    sc = inst["scenarios"][s]
    return sc["menace"], sc["D"]


def glouton(inst, s):
    """Plan glouton au format du vérificateur : l'aéronef qui peut embarquer le plus tôt part, vers la communauté
    menacée dont l'échéance est encore tenable (la plus proche d'abord), puis vers les autres ; on remplit l'aéronef
    par priorité médicale puis par taille décroissante ; ville d'accueil la plus proche qui a encore des lits."""
    A, K, C = len(inst["avions"]), len(inst["communautes"]), len(inst["hotes"])
    H, g, u, types = inst["H"], inst["g"], inst["u"], inst["types"]
    TY = range(len(types))
    menace, D = donnees_scenario(inst, s)
    reste = [t["n"] for t in types]
    lits = list(inst["B"])
    occ = [[0] * (H + 2) for _ in range(K)]
    pret = [inst["avions"][a]["dispo"] for a in range(A)]
    pos = [None] * A
    seq = [[] for _ in range(A)]
    actif = [inst["maxR"][a] > 0 for a in range(A)]
    while any(actif):
        meilleur = None
        for a in range(A):
            if not actif[a] or len(seq[a]) >= inst["maxR"][a]:
                actif[a] = False
                continue
            for k in range(K):
                if not inst["compat"][a][k] or not any(reste[t] and types[t]["k"] - 1 == k for t in TY):
                    continue
                s0 = pret[a] + (inst["t0"][a][k] if pos[a] is None else inst["tCK"][a][pos[a]][k])
                while s0 + g[a] <= H and any(occ[k][t] >= inst["Rk"][k] for t in range(s0, s0 + g[a])):
                    s0 += 1
                if s0 + g[a] > H:
                    continue
                urgent = menace[k] and s0 + g[a] <= D[a][k]
                cle = (0 if urgent else 1, D[a][k] if urgent else 0, s0, a)
                if meilleur is None or cle < meilleur[0]:
                    meilleur = (cle, a, k, s0)
        if meilleur is None:
            break
        _, a, k, s0 = meilleur
        villes = [c for c in range(C) if lits[c] > 0]
        if not villes:
            break
        c = min(villes, key=lambda c: inst["tKC"][a][k][c])
        cap = min(inst["avions"][a]["Q"], lits[c])
        y = [0] * len(types)
        ordre = sorted((t for t in TY if types[t]["k"] - 1 == k), key=lambda t: (-types[t]["w"], -types[t]["taille"]))
        for t in ordre:
            while reste[t] and types[t]["taille"] <= cap:
                y[t] += 1
                reste[t] -= 1
                cap -= types[t]["taille"]
        L = sum(y[t] * types[t]["taille"] for t in TY)
        if L == 0:
            actif[a] = False
            continue
        lits[c] -= L
        for t in range(s0, s0 + g[a]):
            occ[k][t] += 1
        seq[a].append((k, c, s0, y))
        pret[a] = s0 + g[a] + inst["tKC"][a][k][c] + u[a]
        pos[a] = c
    return vers_sol(inst, seq)


def vers_sol(inst, seq):
    """Liste de rotations par aéronef [(k, c, sig, y)] -> format x, kap, gam, sig, y du vérificateur."""
    T = len(inst["types"])
    sol = dict(x=[], kap=[], gam=[], sig=[], y=[])
    for a, rots in enumerate(seq):
        n = max(1, inst["maxR"][a])
        sol["x"].append([r < len(rots) for r in range(n)])
        sol["kap"].append([rots[r][0] + 1 if r < len(rots) else 1 for r in range(n)])
        sol["gam"].append([rots[r][1] + 1 if r < len(rots) else 1 for r in range(n)])
        sol["sig"].append([rots[r][2] if r < len(rots) else 0 for r in range(n)])
        sol["y"].append([list(rots[r][3]) if r < len(rots) else [0] * T for r in range(n)])
    return sol


class Modele:
    def __init__(self, inst, s, menages="types", piste="natif", symetries=True):
        self.inst, self.s = inst, s
        self.menages, self.piste = menages, piste
        A, K, C = len(inst["avions"]), len(inst["communautes"]), len(inst["hotes"])
        H, g, u, types = inst["H"], inst["g"], inst["u"], inst["types"]
        TY = range(len(types))
        menace, D = donnees_scenario(inst, s)
        Pk = [c["pop"] for c in inst["communautes"]]
        self.safe0 = sum(Pk[k] for k in range(K) if not menace[k])
        m = self.m = cp_model.CpModel()

        self.men = [t for t in TY for _ in range(types[t]["n"])]          # type de chaque ménage
        self.men_par_type = {t: [h for h, tt in enumerate(self.men) if tt == t] for t in TY}
        self.Ka = {a: [k for k in range(K) if inst["compat"][a][k]] for a in range(A)}
        self.F = []
        self.x, self.z, self.w, self.sig, self.load, self.cnt = {}, {}, {}, {}, {}, {}
        self.b, self.st, self.e, self.EL, self.Lc, self.WL = {}, {}, {}, {}, {}, {}
        self.b_rot, self.st_rot = {}, {}            # par rotation : [(h, b)] et [(k, th, st)]
        borne_cnt = {t: 0 for t in TY}              # somme des bornes de cnt[., t]
        for a in range(A):
            Q = inst["avions"][a]["Q"]
            Ka = self.Ka[a]
            if not Ka:
                continue
            premier = inst["avions"][a]["dispo"] + min(inst["t0"][a][k] for k in Ka)
            cyc = g[a] + u[a] + min(inst["tKC"][a][k][c] for k in Ka for c in range(C)) \
                + min(inst["tCK"][a][c][k] for c in range(C) for k in Ka)
            for r in range(inst["maxR"][a]):
                lb = premier + r * cyc
                if lb + g[a] > H:
                    break
                f = (a, r)
                self.F.append(f)
                x = self.x[f] = m.NewBoolVar(f"x{a}_{r}")
                sig = self.sig[f] = m.NewIntVar(lb, H - g[a], f"sig{a}_{r}")
                m.Add(sig == lb).OnlyEnforceIf(x.Not())                  # valeur canonique d'une rotation vide
                for k in Ka:
                    self.z[f, k] = m.NewBoolVar(f"z{a}_{r}_{k}")
                m.AddExactlyOne([self.z[f, k] for k in Ka] + [x.Not()])
                for c in range(C):
                    self.w[f, c] = m.NewBoolVar(f"w{a}_{r}_{c}")
                m.AddExactlyOne([self.w[f, c] for c in range(C)] + [x.Not()])
                # termes[t] : nombre de ménages de type t à bord
                if menages == "types":
                    for t in TY:
                        k = types[t]["k"] - 1
                        U = min(types[t]["n"], Q // types[t]["taille"])
                        if k in Ka and U > 0:
                            v = self.cnt[f, t] = m.NewIntVar(0, U, f"n{a}_{r}_{t}")
                            m.Add(v <= U * self.z[f, k])
                            borne_cnt[t] += U
                    termes = {t: self.cnt[f, t] for t in TY if (f, t) in self.cnt}
                else:
                    self.b_rot[f] = []
                    for h, t in enumerate(self.men):
                        k = types[t]["k"] - 1
                        if k in Ka and types[t]["taille"] <= Q:
                            bh = self.b[f, h] = m.NewBoolVar(f"b{a}_{r}_{h}")
                            m.AddImplication(bh, self.z[f, k])
                            self.b_rot[f].append((h, bh))
                    termes = {}
                    for t in TY:
                        hs = [self.b[f, h] for h in self.men_par_type[t] if (f, h) in self.b]
                        if hs:
                            termes[t] = sum(hs)
                load = self.load[f] = m.NewIntVar(0, Q, f"L{a}_{r}")
                m.Add(load == sum(types[t]["taille"] * v for t, v in termes.items()))
                m.Add(load <= Q * x)
                if symetries:
                    m.Add(load >= 1).OnlyEnforceIf(x)                    # pas de rotation à vide
                wmax = Q * max(types[t]["w"] for t in TY)
                self.WL[f] = m.NewIntVar(0, wmax, f"WL{a}_{r}")
                m.Add(self.WL[f] == sum(types[t]["w"] * types[t]["taille"] * v for t, v in termes.items()))
                for c in range(C):
                    self.Lc[f, c] = m.NewIntVar(0, min(Q, inst["B"][c]), f"Lc{a}_{r}_{c}")
                    m.Add(self.Lc[f, c] <= min(Q, inst["B"][c]) * self.w[f, c])
                m.Add(sum(self.Lc[f, c] for c in range(C)) == load)
                # échéance : le vol sauve ses passagers s'il décolle avant D[a][k] d'une communauté menacée
                e = self.e[f] = m.NewBoolVar(f"e{a}_{r}")
                for k in Ka:
                    if not menace[k]:
                        m.AddImplication(e, self.z[f, k].Not())
                    elif D[a][k] < H:
                        m.Add(sig + g[a] <= D[a][k]).OnlyEnforceIf([e, self.z[f, k]])
                self.EL[f] = m.NewIntVar(0, Q, f"EL{a}_{r}")
                m.Add(self.EL[f] <= load)
                m.Add(self.EL[f] <= Q * e)
                # créneaux de piste : st[f,k,th] = embarquement à k qui commence au temps th
                if piste == "creneaux":
                    self.st_rot[f] = []
                    for k in Ka:
                        tmin = max(lb, inst["avions"][a]["dispo"] + inst["t0"][a][k]) if r == 0 else lb
                        creneaux = range(tmin, H - g[a] + 1)
                        for th in creneaux:
                            v = self.st[f, k, th] = m.NewBoolVar(f"st{a}_{r}_{k}_{th}")
                            self.st_rot[f].append((k, th, v))
                        m.Add(sum(self.st[f, k, th] for th in creneaux) == self.z[f, k])
                    m.Add(sig == lb + sum((th - lb) * v for _, th, v in self.st_rot[f]))
        for (a, r) in self.F:
            f, nxt = (a, r), (a, r + 1)
            Ka = self.Ka[a]
            if r == 0:
                for k in Ka:
                    m.Add(self.sig[f] >= inst["avions"][a]["dispo"] + inst["t0"][a][k]).OnlyEnforceIf(self.z[f, k])
            if nxt in self.x:
                m.AddImplication(self.x[nxt], self.x[f])
                # pret : l'aéronef est prêt à repartir de la ville c (débarqué et ravitaillé)
                pret = m.NewIntVar(0, 2 * H, f"pret{a}_{r}")
                for k in Ka:
                    for c in range(C):
                        m.Add(pret >= self.sig[f] + g[a] + inst["tKC"][a][k][c] + u[a]).OnlyEnforceIf(
                            [self.z[f, k], self.w[f, c]])
                for c in range(C):
                    for k in Ka:
                        m.Add(self.sig[nxt] >= pret + inst["tCK"][a][c][k]).OnlyEnforceIf(
                            [self.w[f, c], self.z[nxt, k]])
        # chaque ménage voyage au plus une fois (contrainte omise si les bornes la garantissent déjà)
        if menages == "types":
            for t in TY:
                if borne_cnt[t] > types[t]["n"]:
                    m.Add(sum(self.cnt[f, t] for f in self.F if (f, t) in self.cnt) <= types[t]["n"])
        else:
            for h in range(len(self.men)):
                vs = [self.b[f, h] for f in self.F if (f, h) in self.b]
                if len(vs) > 1:
                    m.AddAtMostOne(vs)
            if symetries:                                                # ménages identiques : ordre d'affectation
                idx = {f: i + 1 for i, f in enumerate(self.F)}
                rang = {}
                for h in range(len(self.men)):
                    rang[h] = m.NewIntVar(0, len(self.F), f"rang{h}")
                    m.Add(rang[h] == sum(idx[f] * self.b[f, h] for f in self.F if (f, h) in self.b))
                for h in range(len(self.men) - 1):
                    if self.men[h] == self.men[h + 1]:
                        m.Add(rang[h + 1] <= rang[h])                    # h part si h+1 part, sur une rotation d indice >= ; 0 = non transporté
        for c in range(C):
            m.Add(sum(self.Lc[f, c] for f in self.F) <= inst["B"][c])
        # capacité de piste : au plus R_k embarquements simultanés à k
        for k in range(K):
            Fk = [f for f in self.F if (f, k) in self.z]
            if len({f[0] for f in Fk}) <= inst["Rk"][k]:
                continue                                                 # un même aéronef ne se chevauche pas
            if piste == "natif":
                iv = [m.NewOptionalFixedSizeIntervalVar(self.sig[f], g[f[0]], self.z[f, k], f"I{f[0]}_{f[1]}_{k}")
                      for f in Fk]
                m.AddCumulative(iv, [1] * len(iv), inst["Rk"][k])
            else:
                for th in range(H + 1):
                    termes = [self.st[f, k, t2] for f in Fk for t2 in range(th - g[f[0]] + 1, th + 1)
                              if (f, k, t2) in self.st]
                    if len(termes) > inst["Rk"][k]:
                        m.Add(sum(termes) <= inst["Rk"][k])
        # aéronefs identiques (même type, base, disponibilité) : ordre du premier embarquement
        if symetries:
            for a, p in enumerate(inst["symprev"]):
                if p > 0 and (a, 0) in self.x and (p - 1, 0) in self.x:
                    m.AddImplication(self.x[a, 0], self.x[p - 1, 0])
                    m.Add(self.sig[p - 1, 0] <= self.sig[a, 0]).OnlyEnforceIf(self.x[a, 0])
        self.v = m.NewIntVar(self.safe0, sum(Pk), "v")
        m.Add(self.v == self.safe0 + sum(self.EL[f] for f in self.F))
        # W : les personnes non évacuées comptent comme parties à H + 1
        Wtot = sum(t["w"] * t["taille"] * t["n"] for t in types)
        prods = []
        for a, r in self.F:
            p = m.NewIntVar(0, inst["avions"][a]["Q"] * max(t["w"] for t in types) * H, f"WD{a}_{r}")
            dep = m.NewIntVar(0, H, f"dep{a}_{r}")
            m.Add(dep == self.sig[a, r] + g[a])
            m.AddMultiplicationEquality(p, [self.WL[a, r], dep])
            prods.append(p)
        self.W = m.NewIntVar(0, (H + 1) * Wtot, "W")
        m.Add(self.W == sum(prods) + (H + 1) * (Wtot - sum(self.WL[f] for f in self.F)))

    def indice(self, sol):
        """Solution de départ (AddHint) depuis un plan au format du vérificateur."""
        m, T = self.m, len(self.inst["types"])
        par_type = {}                                                    # type -> rotations qui en portent un
        for f in self.F:
            a, r = f
            ok = r < len(sol["x"][a]) and sol["x"][a][r]
            m.AddHint(self.x[f], int(ok))
            if not ok:
                continue
            k, c, sig, y = sol["kap"][a][r] - 1, sol["gam"][a][r] - 1, sol["sig"][a][r], sol["y"][a][r]
            m.AddHint(self.sig[f], sig)
            for kk in self.Ka[a]:
                m.AddHint(self.z[f, kk], int(kk == k))
            for cc in range(len(self.inst["hotes"])):
                m.AddHint(self.w[f, cc], int(cc == c))
            if self.menages == "types":
                for t in range(T):
                    if (f, t) in self.cnt:
                        m.AddHint(self.cnt[f, t], y[t])
            else:
                for t in range(T):
                    par_type.setdefault(t, []).extend([f] * y[t])
            if self.piste == "creneaux":
                for kk, th, v in self.st_rot[f]:
                    m.AddHint(v, int(kk == k and th == sig))
        if self.menages == "individuels":
            # ménages identiques : le premier part sur la rotation de plus grand indice (bris de symétrie)
            idx = {f: i for i, f in enumerate(self.F)}
            rotation_de = {}
            for t, fs in par_type.items():
                for h, f in zip(self.men_par_type[t], sorted(fs, key=lambda f: -idx[f])):
                    rotation_de[h] = f
            for f in self.F:
                for h, v in self.b_rot[f]:
                    m.AddHint(v, int(rotation_de.get(h) == f))

    def lire(self, s):
        inst, T = self.inst, len(self.inst["types"])
        seq = [[] for _ in inst["avions"]]
        for f in sorted(self.F):
            a, r = f
            if not s.Value(self.x[f]):
                continue
            k = next(kk for kk in self.Ka[a] if s.Value(self.z[f, kk]))
            c = next(cc for cc in range(len(inst["hotes"])) if s.Value(self.w[f, cc]))
            y = [0] * T
            if self.menages == "types":
                for t in range(T):
                    if (f, t) in self.cnt:
                        y[t] = s.Value(self.cnt[f, t])
            else:
                for h, v in self.b_rot[f]:
                    if s.Value(v):
                        y[self.men[h]] += 1
            seq[a].append((k, c, s.Value(self.sig[f]), y))
        return vers_sol(inst, seq)


class Suivi(cp_model.CpSolverSolutionCallback):
    def __init__(self, t0):
        super().__init__()
        self.t0, self.points = t0, []

    def on_solution_callback(self):
        self.points.append((round(time.time() - self.t0, 3), int(self.ObjectiveValue())))

    def temps_sol(self):
        """Instant de la dernière solution trouvée (0 si aucune)."""
        return self.points[-1][0] if self.points else 0.0


STATUTS = {cp_model.OPTIMAL: "OPTIMAL", cp_model.FEASIBLE: "REALISABLE", cp_model.INFEASIBLE: "INFAISABLE",
           cp_model.UNKNOWN: "INCONNU", cp_model.MODEL_INVALID: "INVALIDE"}
TROUVE = (cp_model.OPTIMAL, cp_model.FEASIBLE)


def _lancer(m, limite, fils, graine, journal):
    """Résout m ; renvoie le solveur, le statut, le suivi et un résumé de la phase."""
    t0 = time.time()
    s = cp_model.CpSolver()
    s.parameters.max_time_in_seconds = max(0.5, limite)
    s.parameters.num_workers = fils
    s.parameters.random_seed = graine
    s.parameters.log_search_progress = journal
    suivi = Suivi(t0)
    st = s.Solve(m, suivi)
    phase = dict(statut=STATUTS.get(st, str(st)), temps=round(time.time() - t0, 2),
                 conflits=s.NumConflicts(), branches=s.NumBranches())
    return s, st, suivi, phase


def resoudre(inst, s=None, menages="types", piste="natif", symetries=True, depart=True, t1=60, t2=60, fils=1,
             graine=0, journal=False):
    s = inst["nominal"] if s is None else s
    t0 = time.time()
    mod = Modele(inst, s, menages, piste, symetries)
    m = mod.m
    plan0 = None
    if depart:
        plan0 = glouton(inst, s)
        mod.indice(plan0)
    t_modele = time.time() - t0
    res = dict(modele="cpsat", menages=menages, piste=piste, symetries=symetries, depart=depart, fils=fils,
               graine=graine, scenario=s, t_modele=round(t_modele, 2),
               variables=len(m.Proto().variables), contraintes=len(m.Proto().constraints))
    if plan0 is not None:
        e0 = evaluer(inst, plan0)
        res["glouton"] = dict(safe=e0["safe"][s], W=e0["W"])
    m.Maximize(mod.v)
    s1, st1, sv1, res["phase1"] = _lancer(m, t1, fils, graine, journal)
    res["phase1"]["trajectoire"] = sv1.points
    if st1 not in TROUVE:
        res["temps_total"] = round(time.time() - t0, 2)
        return res, None
    sol = mod.lire(s1)
    # Hors optimum, EL peut rester sous la charge : le v du modèle sous-estime alors le plan, on garde le v vérifié.
    v_modele = int(s1.Value(mod.v))
    v1 = evaluer(inst, sol)["safe"][s]
    assert v_modele <= v1, f"v du modèle {v_modele} > v vérifié {v1}"
    res["phase1"].update(v=v1, borne=int(s1.BestObjectiveBound()), temps_sol=sv1.temps_sol())
    if t2 > 0:
        m.ClearHints()
        # Phase 2 part du plan de plus petit W parmi ceux qui atteignent v* : phase 1 ou glouton.
        if plan0 is not None and res["glouton"]["safe"] >= v1 and res["glouton"]["W"] < evaluer(inst, sol)["W"]:
            mod.indice(plan0)
            res["phase2_depart"] = "glouton"
        else:
            for i, val in enumerate(s1.ResponseProto().solution):
                m.AddHint(m.GetIntVarFromProtoIndex(i), val)
            res["phase2_depart"] = "phase1"
        m.Add(mod.v >= v1)
        m.ClearObjective()
        m.Minimize(mod.W)
        s2, st2, sv2, res["phase2"] = _lancer(m, t2, fils, graine, journal)
        if st2 in TROUVE:
            res["phase2"].update(W=int(s2.Value(mod.W)), borne=int(s2.BestObjectiveBound()),
                                 temps_sol=sv2.temps_sol())
            sol = mod.lire(s2)
    res["temps_total"] = round(time.time() - t0, 2)
    ev = evaluer(inst, sol)                       # vérificateur indépendant : lève AssertionError si invalide
    P = sum(c["pop"] for c in inst["communautes"])
    res["eval"] = {k: v for k, v in ev.items() if k != "vols"}
    res["laissees"] = P - ev["safe"][s]
    res["duree"] = max((f["dep"] for f in ev["vols"]), default=0)   # dernier décollage (unités de 10 min)
    assert ev["safe"][s] >= v1
    return res, sol


CHAMPS = ["id", "inst", "scenario", "menages", "piste", "symetries", "depart", "fils", "graine", "t1", "t2",
          "variables", "contraintes", "statut1", "v", "borne_v", "laissees", "temps_sol1", "temps1",
          "statut2", "W", "borne_W", "temps2", "conflits", "branches", "duree", "glouton_safe", "glouton_W",
          "temps_total"]


def ligne_csv(ident, nom, res, t1, t2):
    p1, p2 = res.get("phase1", {}), res.get("phase2", {})
    g = res.get("glouton", {})
    return dict(id=ident, inst=nom, scenario=res["scenario"], menages=res["menages"], piste=res["piste"],
                symetries=int(res["symetries"]), depart=int(res["depart"]), fils=res["fils"], graine=res["graine"],
                t1=t1, t2=t2, variables=res["variables"], contraintes=res["contraintes"],
                statut1=p1.get("statut"), v=p1.get("v"), borne_v=p1.get("borne"), laissees=res.get("laissees"),
                temps_sol1=p1.get("temps_sol"), temps1=p1.get("temps"), statut2=p2.get("statut"),
                W=p2.get("W", res.get("eval", {}).get("W")), borne_W=p2.get("borne"), temps2=p2.get("temps"),
                conflits=p1.get("conflits", 0) + p2.get("conflits", 0),
                branches=p1.get("branches", 0) + p2.get("branches", 0), duree=res.get("duree"),
                glouton_safe=g.get("safe"), glouton_W=g.get("W"), temps_total=res.get("temps_total"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("instance")
    ap.add_argument("--scenario", type=int, default=None, help="indice du scénario (défaut : nominal)")
    ap.add_argument("--menages", choices=["types", "individuels"], default="types")
    ap.add_argument("--piste", choices=["natif", "creneaux"], default="natif")
    ap.add_argument("--sans-symetries", action="store_true")
    ap.add_argument("--sans-glouton", action="store_true")
    ap.add_argument("--t1", type=float, default=60)
    ap.add_argument("--t2", type=float, default=60)
    ap.add_argument("--fils", type=int, default=1)
    ap.add_argument("--graine", type=int, default=0)
    ap.add_argument("--journal", action="store_true")
    ap.add_argument("--sortie", default=os.path.join(ROOT, "resultats", "cpsat"))
    ap.add_argument("--csv", default=None, help="ajoute une ligne de synthèse à ce fichier CSV")
    ap.add_argument("--id", default=None)
    ap.add_argument("--id-seulement", action="store_true", help="affiche l'identifiant de l'exécution et s'arrête")
    a = ap.parse_args()
    inst = charger(a.instance)
    nom = os.path.splitext(os.path.basename(a.instance))[0]
    scen = inst["nominal"] if a.scenario is None else a.scenario
    ident = a.id or "__".join([nom, f"s{scen}", a.menages, a.piste,
                               "nosym" if a.sans_symetries else "sym",
                               "nohint" if a.sans_glouton else "hint", f"p{a.fils}", f"g{a.graine}"])
    if a.id_seulement:
        print(ident)
        return
    res, sol = resoudre(inst, scen, a.menages, a.piste, not a.sans_symetries, not a.sans_glouton,
                        a.t1, a.t2, a.fils, a.graine, a.journal)
    os.makedirs(a.sortie, exist_ok=True)
    with open(os.path.join(a.sortie, ident + ".json"), "w") as fh:
        json.dump(dict(id=ident, inst=nom, resultat=res, sol=sol), fh)
    row = ligne_csv(ident, nom, res, a.t1, a.t2)
    if a.csv:
        neuf = not os.path.exists(a.csv)
        with open(a.csv, "a", newline="") as fh:
            wr = csv.DictWriter(fh, fieldnames=CHAMPS)
            if neuf:
                wr.writeheader()
            wr.writerow(row)
    print(json.dumps({k: row[k] for k in ("id", "statut1", "v", "borne_v", "laissees", "temps_sol1", "statut2",
                                          "W", "borne_W", "duree", "conflits", "variables", "temps_total")}))


if __name__ == "__main__":
    main()
