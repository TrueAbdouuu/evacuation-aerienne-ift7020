#!/usr/bin/env python3
"""Modèle final : flot espace-temps (modeles/evac_flot.mzn).

  reseau()      construit le réseau (arcs aller à heure fixe, retours, attentes, départs) par classe
                d'aéronefs identiques, et les ensembles d'arcs comptés dans chaque scénario ;
  resoudre_flot() écrit les données, appelle MiniZinc (CP-SAT ou HiGHS) et lit la solution ;
  decoder()     décompose le flot en rotations par aéronef, puis réaffecte des ménages ENTIERS à chaque vol
                (somme exacte par sous-ensemble, ménages prioritaires d'abord, premiers vols d'abord) ;
  plan_flot()   enchaîne les phases lexicographiques, décode, et fait vérifier le plan par solveur.evaluer
                (contrôle indépendant de toutes les contraintes du problème initial).
Le modèle compte des personnes : c'est une relaxation du problème à ménages entiers. Si la réaffectation
ne perd personne et que le solveur prouve l'optimum, le plan est optimal pour le problème initial.
"""
import json, os, subprocess, tempfile, time
import solveur
from solveur import evaluer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELE_FLOT = os.path.join(ROOT, "modeles", "evac_flot.mzn")
SOLV_FLOT = {"cpsat": ["--solver", "cp-sat", "-f"], "highs": ["--solver", "highs"], "cbc": ["--solver", "coin-bc"]}


# ------------------------------------------------------------------ réseau
def classes(inst):
    """Aéronefs interchangeables : même type, base, disponibilité, compatibilités et échéances."""
    A, S = inst["avions"], inst["scenarios"]
    cles, cl = {}, []
    for a in range(len(A)):
        cle = (A[a]["type"], A[a]["base"], A[a]["dispo"], tuple(inst["compat"][a]),
               tuple(tuple(s["D"][a]) for s in S))
        if cle not in cles:
            cles[cle] = len(cl)
            cl.append([])
        cl[cles[cle]].append(a)
    return cl


def reseau(inst, sel=None, hotes_max=None, pas=1):
    """Réseau complet (sel=None) ou réduit aux vols utiles pour les scénarios sel : depuis la communauté k,
    un vol n'est créé que s'il peut décoller avant la plus tardive des échéances de k dans sel ; les
    communautés que sel ne menace jamais sont retirées. La réduction ne change pas l'optimum des critères
    pire cas, nominal et espérance (les vols retirés ne sauvent personne dans sel).
    Réseau restreint (grandes instances, heuristique) : hotes_max garde pour chaque communauté les villes
    d'accueil les plus proches ; pas > 1 n'autorise un embarquement qu'aux instants multiples de pas. Les
    plans restent valides (vérifiés), mais la borne du solveur ne vaut alors que pour le réseau restreint."""
    H = inst["H"]
    K, C = len(inst["communautes"]), len(inst["hotes"])
    cls = classes(inst)
    nodes = {}
    arcIn, arcOut = [], []

    def nd(cle):
        if cle not in nodes:
            nodes[cle] = len(arcIn)
            arcIn.append([])
            arcOut.append([])
        return nodes[cle]

    aller, autres = [], []        # aller : (q, k, t, c, tete) ; autres : (type, q, queue, tete)
    for q, membres in enumerate(cls):
        a = membres[0]
        g, u = inst["g"][a], inst["u"][a]
        comp = [k for k in range(K) if inst["compat"][a][k]]
        if sel is None:
            lim = {k: H - g for k in comp}             # dernier début d'embarquement depuis k
        else:
            lim = {}
            for k in comp:
                ds = [inst["scenarios"][s]["D"][a][k] for s in sel if inst["scenarios"][s]["menace"][k]]
                if ds:
                    lim[k] = min(H, max(ds)) - g
            comp = [k for k in comp if k in lim]
        tmax = max(lim.values()) if lim else -1
        e = {k: inst["avions"][a]["dispo"] + inst["t0"][a][k] for k in comp}
        tot = {k: e[k] for k in comp}                  # instant d'arrivée au plus tôt (point fixe)
        chg = True
        while chg:
            chg = False
            for k in comp:
                for k2 in comp:
                    for c in range(C):
                        t = tot[k] + g + inst["tKC"][a][k][c] + u + inst["tCK"][a][c][k2]
                        if t < tot[k2]:
                            tot[k2], chg = t, True
        for k in comp:
            villes = sorted(range(C), key=lambda c: inst["tKC"][a][k][c])[:hotes_max] if hotes_max else range(C)
            for t in range(tot[k], lim[k] + 1):
                if t % pas:
                    continue
                for c in villes:
                    th = t + g + inst["tKC"][a][k][c] + u
                    aller.append((q, k, t, c, ("h", q, c, th)))
        for k in comp:
            if e[k] <= lim[k]:
                autres.append(("depart", q, None, ("k", q, k, e[k])))
            for t in range(tot[k], lim[k]):
                autres.append(("attente", q, ("k", q, k, t), ("k", q, k, t + 1)))
        hotes_t = sorted(set(x[4] for x in aller if x[0] == q))
        for (_, _, c, th) in hotes_t:
            for k2 in comp:
                ta = th + inst["tCK"][a][c][k2]
                if ta <= lim[k2]:
                    autres.append(("retour", q, ("h", q, c, th), ("k", q, k2, ta)))
    # numérotation : arcs aller d'abord (indices 1..nO), puis les autres
    arcs = []
    for (q, k, t, c, tete) in aller:
        i = len(arcs) + 1
        arcs.append(dict(type="aller", q=q, k=k, t=t, c=c))
        arcOut[nd(("k", q, k, t))].append(i)
        arcIn[nd(tete)].append(i)
    depart = [[] for _ in cls]
    for (ty, q, queue, tete) in autres:
        i = len(arcs) + 1
        arcs.append(dict(type=ty, q=q, queue=queue, tete=tete))
        if queue is not None:
            arcOut[nd(queue)].append(i)
        else:
            depart[q].append(i)
        arcIn[nd(tete)].append(i)
    return dict(cls=cls, arcs=arcs, nO=len(aller), arcIn=arcIn, arcOut=arcOut, depart=depart, nodes=nodes)


def ecrire_dzn_flot(inst, R, chemin, sel, prim, sec, phase=1, lb1=0, lb2=0, nomlb=0, fixf=None, objlb=0):
    H = inst["H"]
    K, C = len(inst["communautes"]), len(inst["hotes"])
    cls, arcs, nO = R["cls"], R["arcs"], R["nO"]
    S = [inst["scenarios"][i] for i in sel]
    nomidx = sel.index(inst["nominal"]) + 1 if inst["nominal"] in sel else 0
    Pk = [c["pop"] for c in inst["communautes"]]
    rep = [m[0] for m in cls]
    g = [inst["g"][rep[a["q"]]] for a in arcs[:nO]]
    # aire de trafic : embarquements en cours à (k, tau), contrainte gardée seulement si elle peut lier
    rw = {}
    for i, a in enumerate(arcs[:nO], 1):
        for tau in range(a["t"], a["t"] + g[i - 1]):
            rw.setdefault((a["k"], tau), []).append(i)
    rwS, rwC = [], []
    for (k, tau), lst in sorted(rw.items()):
        if sum(len(cls[arcs[i - 1]["q"]]) for i in lst) > inst["Rk"][k]:
            rwS.append(lst)
            rwC.append(inst["Rk"][k])
    cnt = []
    for s in S:
        cnt.append([i for i, a in enumerate(arcs[:nO], 1)
                    if s["menace"][a["k"]] and a["t"] + g[i - 1] <= s["D"][rep[a["q"]]][a["k"]]])
    safe0 = [sum(Pk[k] for k in range(K) if not s["menace"][k]) for s in S]
    ps = [s["p"] for s in S]
    pw = [int(round(100 * p / sum(ps))) for p in ps]
    pw[max(range(len(pw)), key=lambda i: ps[i])] += 100 - sum(pw)
    st = lambda v: "{" + ",".join(map(str, v)) + "}"
    L = [f"nK = {K}; nC = {C}; nCl = {len(cls)}; mult = {[len(m) for m in cls]};",
         f"nArc = {len(arcs)}; nO = {nO}; H = {H};",
         "acl = [" + ",".join(str(a["q"] + 1) for a in arcs) + "];",
         "oQ = [" + ",".join(str(inst["avions"][rep[a["q"]]]["Q"]) for a in arcs[:nO]) + "];",
         "oK = [" + ",".join(str(a["k"] + 1) for a in arcs[:nO]) + "];",
         "oC = [" + ",".join(str(a["c"] + 1) for a in arcs[:nO]) + "];",
         "oDep = [" + ",".join(str(a["t"] + g[i]) for i, a in enumerate(arcs[:nO])) + "];",
         f"nNode = {len(R['arcIn'])};",
         "arcIn = [" + ",".join(st(x) for x in R["arcIn"]) + "];",
         "arcOut = [" + ",".join(st(x) for x in R["arcOut"]) + "];",
         "arcStart = [" + ",".join(st(x) for x in R["depart"]) + "];",
         f"nRw = {len(rwS)};", "rwSet = [" + ",".join(st(x) for x in rwS) + "];", f"rwCap = {rwC};",
         f"Pk = {Pk}; B = {inst['B']};",
         f"nS = {len(S)};", "cnt = [" + ",".join(st(x) for x in cnt) + "];",
         f"safe0 = {safe0}; pw = {pw}; nomidx = {nomidx};",
         f"prim = {prim}; sec = {sec}; nomlb = {nomlb}; phase = {phase}; lb1 = {lb1}; lb2 = {lb2};",
         "fixf = [" + ",".join(map(str, fixf or [])) + f"]; objlb = {objlb};"]
    open(chemin, "w", encoding="utf-8").write("\n".join(L) + "\n")


def resoudre_flot(inst, R, sel, prim, sec, phase=1, lb1=0, lb2=0, nomlb=0, solveur_="cpsat", limite_s=60, fils=1,
                  fixf=None, objlb=0):
    with tempfile.TemporaryDirectory() as d:
        dzn = os.path.join(d, "flot.dzn")
        ecrire_dzn_flot(inst, R, dzn, sel, prim, sec, phase, lb1, lb2, nomlb, fixf, objlb)
        opts = list(SOLV_FLOT[solveur_])
        if fils != 1:
            opts += ["-p", str(fils)]
        cmd = [solveur.MZN] + opts + ["--json-stream", "--output-mode", "json", "--output-objective", "-s",
                                      "--intermediate", "--output-time", "--time-limit", str(int(limite_s * 1000)),
                                      MODELE_FLOT, dzn]
        env = dict(os.environ)
        env["LD_LIBRARY_PATH"] = os.path.join(os.path.dirname(os.path.dirname(solveur.MZN)), "lib") + ":" + env.get("LD_LIBRARY_PATH", "")
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        t0 = time.time()
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=limite_s + 300, env=env, creationflags=flags)
        dt = time.time() - t0
    sol, statut, stats, tsol = None, "INCONNU", {}, None
    for ligne in p.stdout.splitlines():
        try:
            m = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        if m.get("type") == "solution":
            sol, tsol = m["output"]["json"], m.get("time", 0) / 1000
        elif m.get("type") == "status":
            statut = m["status"]
        elif m.get("type") == "statistics":
            stats.update(m.get("statistics", {}))
        elif m.get("type") == "error":
            raise RuntimeError(json.dumps(m)[:2000])
    if sol is None and p.returncode != 0:
        raise RuntimeError(p.stderr[-3000:] + p.stdout[-3000:])
    if sol is not None and statut == "INCONNU":
        statut = "SATISFIED"
    return dict(sol=sol, statut=statut, temps=dt, temps_sol=tsol, stats=stats)


# ------------------------------------------------------------------ décodage et ménages
def _composition(dispo, L):
    """Nombre de ménages de chaque taille (bornés par dispo[taille]) dont la somme vaut L, ou le plus près
    possible en dessous ; préfère les grands ménages (garde les petits pour compléter les vols suivants)."""
    etats = {0: {}}
    for taille in sorted(dispo, reverse=True):
        nouv = dict(etats)
        for somme, comp in etats.items():
            for j in range(1, min(dispo[taille], (L - somme) // taille) + 1):
                s2 = somme + j * taille
                if s2 not in nouv:
                    c2 = dict(comp)
                    c2[taille] = j
                    nouv[s2] = c2
        etats = nouv
    meilleur = max(etats)
    return meilleur, etats[meilleur]


def decoder(inst, R, solf):
    cls, arcs, nO = R["cls"], R["arcs"], R["nO"]
    f = list(solf["f"])
    l = list(solf["l"])
    reste = {i + 1: f[i] for i in range(len(arcs)) if f[i] > 0}
    charge = {i + 1: l[i] for i in range(nO) if l[i] > 0}
    rotations = {a: [] for a in range(len(inst["avions"]))}
    for q, membres in enumerate(cls):
        for a in membres:
            dep = [i for i in R["depart"][q] if reste.get(i, 0) > 0]
            if not dep:
                break
            i = dep[0]
            while True:
                reste[i] -= 1
                arc = arcs[i - 1]
                if arc["type"] == "aller":
                    Q = inst["avions"][a]["Q"]
                    pris = min(Q, charge.get(i, 0))
                    charge[i] = charge.get(i, 0) - pris
                    rotations[a].append(dict(k=arc["k"], c=arc["c"], t=arc["t"], L=pris))
                    tete = ("h", q, arc["c"], arc["t"] + inst["g"][a] + inst["tKC"][a][arc["k"]][arc["c"]] + inst["u"][a])
                else:
                    tete = arc["tete"]
                n = R["nodes"].get(tete)
                suivants = [j for j in R["arcOut"][n] if reste.get(j, 0) > 0] if n is not None else []
                if not suivants:
                    break
                # préfère les arcs aller (embarquer) puis les retours, puis l'attente
                suivants.sort(key=lambda j: (arcs[j - 1]["type"] != "aller", arcs[j - 1]["type"] == "attente"))
                i = suivants[0]
    return menages(inst, rotations)


def menages(inst, rotations):
    """Ménages ENTIERS pour des rotations données (rotations[a] = [dict(k, c, t, L)], t = début d'embarquement) :
    par vol, dans l'ordre de décollage, sous-ensemble de ménages de taille totale L (ou le plus près en dessous),
    prioritaires d'abord. Retourne le plan au format du vérificateur et le nombre de personnes perdues."""
    T = inst["types"]
    A = len(inst["avions"])
    nR = max(1, max(inst["maxR"]))
    y = [[[0] * len(T) for _ in range(nR)] for _ in range(A)]
    restant = {t: T[t]["n"] for t in range(len(T))}
    perte = 0
    vols = sorted(((rot["t"] + inst["g"][a], a, r) for a in rotations for r, rot in enumerate(rotations[a])))
    for _, a, r in vols:
        rot = rotations[a][r]
        types_k = [t for t in range(len(T)) if T[t]["k"] - 1 == rot["k"]]
        dispo = {}
        for t in types_k:
            dispo[T[t]["taille"]] = dispo.get(T[t]["taille"], 0) + restant[t]
        atteint, comp = _composition(dispo, rot["L"])
        perte += rot["L"] - atteint
        for taille, m in comp.items():
            for t in sorted([t for t in types_k if T[t]["taille"] == taille], key=lambda t: -T[t]["prio"]):
                pris = min(m, restant[t])
                y[a][r][t] += pris
                restant[t] -= pris
                m -= pris
                if m == 0:
                    break
    x = [[r < len(rotations[a]) for r in range(nR)] for a in range(A)]
    kap = [[rotations[a][r]["k"] + 1 if r < len(rotations[a]) else 1 for r in range(nR)] for a in range(A)]
    gam = [[rotations[a][r]["c"] + 1 if r < len(rotations[a]) else 1 for r in range(nR)] for a in range(A)]
    sig = [[rotations[a][r]["t"] if r < len(rotations[a]) else inst["H"] for r in range(nR)] for a in range(A)]
    return dict(x=x, kap=kap, gam=gam, sig=sig, y=y), perte


SEUIL_ARCS_ALLER = 12000   # au-delà, HiGHS ne trouve plus de bon plan en quelques minutes (G6 : 13 688 arcs, échec)


def plan_flot(inst, sel, prim, sec, t1=60, t2=30, fils=1, solveur_="auto", phase2=True, R=None, nomlb=0,
              hotes_max=None, pas=1):
    """solveur_ = "auto" : COIN-BC sur le réseau exact (grille de 10 min).
    Si la phase 2 ne trouve aucune solution, on garde celle de la phase 1, décodée sur son propre réseau."""
    # (pas de phase de raffinement : HiGHS partant de zéro n'y trouvait aucune solution en temps limité)
    R = R or reseau(inst, sel, hotes_max, pas)
    if solveur_ == "auto":
        # COIN-BC partout : avec HiGHS, 8 plans sur 92 (réseaux de 5 700 à 9 600 arcs aller, 90 s) n'avaient aucune
        # solution ou seulement la solution vide, et HiGHS ne trouve rien sur G6 ; COIN-BC trouve un bon plan dans
        # tous ces cas (resultats/echecs_highs.json, E5).
        solveur_ = "cbc"
    P = sum(c["pop"] for c in inst["communautes"])
    # Phase 1 : critère lexicographique pondéré M * principal + secondaire (t1 secondes).
    # Phase 2 (départs au plus tôt, t2 secondes) seulement si la phase 1 est prouvée optimale : partie de zéro,
    # elle ne trouve souvent aucune solution en temps limité sinon (les solveurs de PLNE ignorent, via MiniZinc,
    # la solution de départ). Sinon, experiences.plan confie le plan à la recherche locale (heuristique.py).
    r1 = resoudre_flot(inst, R, sel, prim, sec, 1, nomlb=nomlb, solveur_=solveur_, limite_s=t1, fils=fils)
    out = dict(modele="flot", solveur=solveur_, restriction=dict(hotes_max=hotes_max, pas=pas),
               phase1=dict(statut=r1["statut"], temps=round(r1["temps"], 2), temps_sol=r1["temps_sol"],
                           stats={k: r1["stats"].get(k) for k in ("flatTime", "flatIntVars", "flatBoolVars",
                                                                   "objectiveBound", "objective", "solveTime")},
                           arcs=len(R["arcs"]), arcs_aller=R["nO"], classes=len(R["cls"])))
    if r1["sol"] is None:
        return out
    sf = r1["sol"]
    b = r1["stats"].get("objectiveBound")
    if b is not None:
        M = (100 * P if sec == 3 else P) + 1
        bp = int(b) if sec == 0 else int(b // M)
    elif r1["statut"] == "OPTIMAL_SOLUTION":
        bp = sf["vprim"]
    else:
        bp = None
    out["phase1"].update(prim=sf["vprim"], sec=sf["vsec"], borne_prim=bp, v_modele=sf["v"])
    Rdec = R
    if phase2 and t2 > 0 and r1["statut"] == "OPTIMAL_SOLUTION":
        # Phase 2 sur le réseau de la phase 1 : on évacue au plus tôt les communautés menacées dans au moins un
        # scénario du modèle (sur le réseau complet, HiGHS ne trouvait souvent aucune solution en 60 s).
        r2 = resoudre_flot(inst, R, sel, prim, sec, 2, sf["vprim"], sf["vsec"], nomlb, solveur_, t2, fils)
        out["phase2"] = dict(statut=r2["statut"], temps=round(r2["temps"], 2), temps_sol=r2["temps_sol"])
        if r2["sol"] is not None:
            sf = r2["sol"]
    sol, perte = decoder(inst, Rdec, sf)
    out["perte_menages"] = perte
    out["sol"] = sol
    out["eval"] = {k: v for k, v in evaluer(inst, sol).items() if k != "vols"}
    return out
