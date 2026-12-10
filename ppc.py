#!/usr/bin/env python3
"""Approche 1 : programmation par contraintes (MiniZinc) sur le problème déterministe (scénario nominal).

Modèles : modeles/approche1/ppc_{bp,compteurs}[_libre].mzn
  bp        une variable par ménage, contrainte globale bin_packing_load (méthode de la proposition)
  compteurs nombre de ménages par type et par vol (même optimum, plus compact)
  _libre    même modèle avec la recherche par défaut du solveur (témoin de l'heuristique dédiée)

Deux phases, comme pour les autres approches :
  phase 1  max v (personnes en sécurité)
  phase 2  min W sous v >= v de la phase 1 (priorité médicale)

Chaque plan est recontrôlé par le vérificateur commun (solveur.verifier / evaluer). Le résultat de
MiniZinc doit être égal à celui du vérificateur, sinon le job échoue.

Ordres de numérotation (pour la recherche dédiée) : les aéronefs sont numérotés par disponibilité croissante,
les types de ménages par urgence de leur communauté puis par priorité. Les résultats sont rendus dans l'ordre
d'origine des aéronefs et des types avant vérification.

Usage :  python ppc.py INSTANCE[,INSTANCE...] [--rep bp|compteurs] [--recherche dedie|libre]
                       [--solveur chuffed|gecode] [--t1 60] [--t2 60] [--sans-phase2] [--sortie DIR]
Variable d'environnement MINIZINC : chemin vers l'exécutable minizinc (sinon « minizinc » du PATH).
"""
import argparse, json, os, subprocess, tempfile, time

from solveur import verifier, evaluer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELES = os.path.join(ROOT, "modeles", "approche1")
INSTANCES = os.path.join(ROOT, "instances")
SORTIE = os.path.join(ROOT, "resultats", "approche1")
MZN = os.environ.get("MINIZINC", "minizinc")


def charger(nom):
    return json.load(open(os.path.join(INSTANCES, f"{nom}.json"), encoding="utf-8"))



def ordre_avions(inst):
    """Aéronefs triés par disponibilité croissante (puis type) : les premières rotations numérotées sont celles
    qui peuvent partir le plus tôt. Retourne pa : pa[i_trie] = indice de l'aéronef dans inst["avions"]."""
    AV = inst["avions"]
    return sorted(range(len(AV)), key=lambda a: (AV[a]["dispo"], AV[a]["Q"] * -1, a))


def permuter_avions(inst, pa):
    """Instance dont les aéronefs sont réordonnés selon pa (données et scénarios)."""
    q = json.loads(json.dumps(inst))           # copie profonde
    AV = [inst["avions"][a] for a in pa]
    q["avions"] = AV
    q["maxR"] = [inst["maxR"][a] for a in pa]
    q["g"] = [inst["g"][a] for a in pa]
    q["u"] = [inst["u"][a] for a in pa]
    q["t0"] = [inst["t0"][a] for a in pa]
    q["tKC"] = [inst["tKC"][a] for a in pa]
    q["tCK"] = [inst["tCK"][a] for a in pa]
    q["compat"] = [inst["compat"][a] for a in pa]
    for sc in q["scenarios"]:
        sc["D"] = [sc["D"][a] for a in pa]
    # aéronefs identiques (même type, base, disponibilité) : symprev = premier identique précédent (1-based)
    sym = []
    for i, av in enumerate(AV):
        j = next((jj for jj in range(i) if AV[jj]["type"] == av["type"] and AV[jj]["base"] == av["base"]
                  and AV[jj]["dispo"] == av["dispo"]), None)
        sym.append(0 if j is None else j + 1)
    q["symprev"] = sym
    return q


def depermuter(sol, pa):
    """Ramène une solution (aéronefs réordonnés) à l'ordre d'origine des aéronefs."""
    A = len(pa)
    out = dict(sol)
    for cle in ("x", "kap", "gam", "sig", "y"):
        arr = [None] * A
        for i, a in enumerate(pa):
            arr[a] = sol[cle][i]
        out[cle] = arr
    return out


def ordre_types(inst):
    """Types triés par urgence de leur communauté (échéance la plus proche d'abord ; communautés non menacées
    en dernier), puis par priorité décroissante (w * taille), puis communauté, puis taille.

    Les ménages identiques deviennent consécutifs (symétrie) et la recherche remplit d'abord les vols des
    communautés menacées. Retourne perm : perm[i_trie] = indice du type dans inst["types"]."""
    T = inst["types"]
    sc = inst["scenarios"][inst["nominal"]]
    H = inst["H"]
    echeance = {}
    for k in range(len(inst["communautes"])):
        if sc["menace"][k]:
            echeance[k + 1] = min(sc["D"][a][k] for a in range(len(inst["avions"])))
        else:
            echeance[k + 1] = H + 1
    return sorted(range(len(T)), key=lambda i: (echeance[T[i]["k"]], -T[i]["w"] * T[i]["taille"],
                                                T[i]["k"], -T[i]["taille"]))


def ecrire_dzn(inst, chemin, perm, phase=1, vstar=0):
    """Écrit les données du modèle (scénario nominal seul)."""
    nom = inst["nominal"]
    sc = inst["scenarios"][nom]
    nA, nK, nC = len(inst["avions"]), len(inst["communautes"]), len(inst["hotes"])
    T = [inst["types"][i] for i in perm]
    nT = len(T)
    nR = max(inst["maxR"])
    b = lambda x: "true" if x else "false"
    L = []
    w = L.append
    w(f"nK = {nK}; nC = {nC}; nA = {nA}; nT = {nT}; nR = {nR}; H = {inst['H']};")
    w(f"maxR = {inst['maxR']};")
    w(f"Pk = {[c['pop'] for c in inst['communautes']]};")
    w(f"tk = {[t['k'] for t in T]};")
    w(f"tp = {[t['taille'] for t in T]};")
    w(f"tw = {[t['w'] for t in T]};")
    w(f"tn = {[t['n'] for t in T]};")
    w(f"Q = {[a['Q'] for a in inst['avions']]};")
    w(f"g = {inst['g']}; u = {inst['u']};")
    w(f"rho = {[a['dispo'] for a in inst['avions']]};")
    w(f"symprev = {inst['symprev']};")
    w("t0 = array2d(1..nA, 1..nK, " + str(sum(inst["t0"], [])) + ");")
    w("tKC = array3d(1..nA, 1..nK, 1..nC, " + str([x for a in inst["tKC"] for k in a for x in k]) + ");")
    w("tCK = array3d(1..nA, 1..nC, 1..nK, " + str([x for a in inst["tCK"] for c in a for x in c]) + ");")
    w("compat = array2d(1..nA, 1..nK, [" + ",".join(b(x) for r in inst["compat"] for x in r) + "]);")
    w(f"Rk = {inst['Rk']}; B = {inst['B']};")
    w("thr = [" + ",".join(b(x) for x in sc["menace"]) + "];")
    w("D = array2d(1..nA, 1..nK, " + str([x for a in sc["D"] for x in a]) + ");")
    w(f"phase = {phase}; vstar = {vstar};")
    open(chemin, "w", encoding="utf-8").write("\n".join(L) + "\n")


def resoudre(inst, perm, rep, recherche, solveur, phase, vstar, limite_s, decomp=False):
    """Lance MiniZinc et renvoie le dernier plan trouvé, le statut et les statistiques.

    decomp=True remplace les contraintes globales (cumulative, bin_packing_load) par leur décomposition
    de la bibliothèque std de MiniZinc : c'est l'expérience A5 (effet de la contrainte globale)."""
    nom_modele = f"ppc_{rep}.mzn" if recherche == "dedie" else f"ppc_{rep}_libre.mzn"
    with tempfile.TemporaryDirectory() as d:
        dzn = os.path.join(d, "inst.dzn")
        ecrire_dzn(inst, dzn, perm, phase=phase, vstar=vstar)
        cmd = [MZN, "--solver", solveur, "--json-stream", "--output-mode", "json", "--output-objective",
               "--output-time", "-s", "--intermediate", "--time-limit", str(int(limite_s * 1000))]
        if decomp:
            cmd += ["-G", "std"]
        cmd += [os.path.join(MODELES, nom_modele), dzn]
        t0 = time.time()
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=limite_s + 300)
        dt = time.time() - t0
    sol, statut, stats, tsol, obj, nsol, temps_limite = None, "INCONNU", {}, None, None, 0, False
    for ligne in p.stdout.splitlines():
        try:
            m = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        if m.get("type") == "solution":
            sol = m["output"]["json"]
            obj = m["output"]["json"].get("_objective", obj)
            tsol = m.get("time", 0) / 1000
            nsol += 1
        elif m.get("type") == "status":
            statut = m["status"]
        elif m.get("type") == "comment" and "Time limit exceeded" in m.get("comment", ""):
            temps_limite = True
        elif m.get("type") == "statistics":
            stats.update(m.get("statistics", {}))
        elif m.get("type") == "error":
            raise RuntimeError(json.dumps(m)[:2000])
    if p.returncode != 0 and statut == "INCONNU" and not temps_limite:
        raise RuntimeError(p.stderr[-3000:])
    if statut == "INCONNU":
        # Pas de message de statut : la limite de temps a été atteinte (Chuffed l'annonce ; Gecode ne dit rien).
        statut = "TEMPS_ECOULE"
    return dict(sol=sol, statut=statut, temps=dt, temps_sol=tsol, nsol=nsol, objectif=obj, stats=stats)


def plan_depuis_sortie(inst, perm, rep, sol):
    """Convertit la sortie MiniZinc (types triés, classe FF pour les non-évacués) en compteurs par type."""
    A = len(inst["avions"])
    nR = len(sol["x"][0])
    nT = len(inst["types"])
    y = [[[0] * nT for _ in range(nR)] for _ in range(A)]
    if rep == "bp":
        htype = [i for i in range(len(perm)) for _ in range(inst["types"][perm[i]]["n"])]
        F = A * nR
        for h, f in enumerate(sol["fl"]):
            if f <= F:
                a, r = (f - 1) % A, (f - 1) // A          # vols numérotés par rotation : f = (r-1)*nA + a
                y[a][r][perm[htype[h]]] += 1
    else:
        for a in range(A):
            for r in range(nR):
                for i, t in enumerate(perm):
                    y[a][r][t] = sol["y"][a][r][i]
    return dict(x=sol["x"], kap=sol["kap"], gam=sol["gam"], sig=sol["sig"], y=y)


def executer(nom, rep="bp", recherche="dedie", solveur="chuffed", t1=60, t2=60, phase2=True, decomp=False):
    inst0 = charger(nom)
    pa = ordre_avions(inst0)
    inst = permuter_avions(inst0, pa)          # le modèle numérote les aéronefs dans cet ordre
    perm = ordre_types(inst)
    nominal = inst0["nominal"]
    P = sum(c["pop"] for c in inst0["communautes"])
    res = dict(instance=nom, rep=rep, recherche=recherche, solveur=solveur, decomp=decomp, t1=t1, t2=t2, P=P,
               ordre_avions=pa,
               H=inst["H"], nH=sum(t["n"] for t in inst["types"]), nA=len(inst["avions"]),
               nK=len(inst["communautes"]), nC=len(inst["hotes"]), nT=len(inst["types"]))
    # Phase 1 : maximiser le nombre de personnes en sécurité
    r1 = resoudre(inst, perm, rep, recherche, solveur, phase=1, vstar=0, limite_s=t1, decomp=decomp)
    res["phase1"] = dict(statut=r1["statut"], temps=round(r1["temps"], 2), temps_sol=r1["temps_sol"],
                         nsol=r1["nsol"], objectif=r1["objectif"],
                         stats={k: r1["stats"].get(k) for k in ("failures", "nodes", "propagations", "flatTime",
                                                                  "solveTime", "objectiveBound", "objective",
                                                                  "flatIntVars", "flatBoolVars", "flatConstraints")})
    if r1["sol"] is None:
        res["plan"] = None
        return res
    sol1 = depermuter(plan_depuis_sortie(inst, perm, rep, r1["sol"]), pa)
    ev1 = evaluer(inst0, sol1)
    assert ev1["safe"][nominal] == r1["objectif"], (
        f"incohérence phase 1 : MiniZinc {r1['objectif']} ; vérificateur {ev1['safe'][nominal]}")
    res["phase1"]["verifie"] = True
    res["phase1"]["v"] = ev1["safe"][nominal]
    best = sol1
    best_ev = ev1
    # Phase 2 : minimiser W sous v >= v de la phase 1
    if phase2 and t2 > 0:
        v1 = ev1["safe"][nominal]
        r2 = resoudre(inst, perm, rep, recherche, solveur, phase=2, vstar=v1, limite_s=t2, decomp=decomp)
        res["phase2"] = dict(statut=r2["statut"], temps=round(r2["temps"], 2), temps_sol=r2["temps_sol"],
                             nsol=r2["nsol"], stats={k: r2["stats"].get(k) for k in ("failures", "nodes",
                                                                                      "objectiveBound")})
        if r2["sol"] is not None:
            sol2 = depermuter(plan_depuis_sortie(inst, perm, rep, r2["sol"]), pa)
            ev2 = evaluer(inst0, sol2)
            assert ev2["safe"][nominal] >= v1, "phase 2 : v inférieur à la borne de la phase 1"
            assert ev2["W"] == -r2["objectif"], (
                f"incohérence phase 2 : MiniZinc {-r2['objectif']} ; vérificateur {ev2['W']}")
            res["phase2"]["verifie"] = True
            best, best_ev = sol2, ev2
    v = best_ev["safe"][nominal]
    res["plan"] = dict(
        v=v, perdus=P - v, W=best_ev["W"], nvols=best_ev["nvols"], evacues=best_ev["evacues"],
        pire_scenario_nominal=v, safe_nominal=best_ev["safe"][nominal],
    )
    res["sol"] = {k: best[k] for k in ("x", "kap", "gam", "sig", "y")}
    res["machine"] = dict(minizinc=MZN)
    return res


def sauver(res, dossier):
    os.makedirs(dossier, exist_ok=True)
    nom = (f"{res['instance']}__{res['rep']}__{res['recherche']}__{res['solveur']}"
           f"{'__decomp' if res.get('decomp') else ''}__t{res['t1']:g}")
    chemin = os.path.join(dossier, nom + ".json")
    json.dump(res, open(chemin, "w", encoding="utf-8"), ensure_ascii=False)
    return chemin


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("instances", help="P1, P2, M2, ... séparées par des virgules")
    ap.add_argument("--rep", default="bp", choices=["bp", "compteurs"])
    ap.add_argument("--recherche", default="dedie", choices=["dedie", "libre"])
    ap.add_argument("--solveur", default="chuffed", choices=["chuffed", "gecode"])
    ap.add_argument("--t1", type=float, default=60)
    ap.add_argument("--t2", type=float, default=60)
    ap.add_argument("--sans-phase2", action="store_true")
    ap.add_argument("--decomp", action="store_true", help="décomposer les contraintes globales (std)")
    ap.add_argument("--sortie", default=SORTIE)
    a = ap.parse_args()
    for nom in a.instances.split(","):
        r = executer(nom, a.rep, a.recherche, a.solveur, a.t1, a.t2, phase2=not a.sans_phase2, decomp=a.decomp)
        chemin = sauver(r, a.sortie)
        p1 = r["phase1"]
        print(f"{nom:10s} {a.rep:9s} {a.recherche:6s} {a.solveur:8s} phase1={p1['statut']:18s} "
              f"v={p1.get('v')} t={p1['temps']}s -> {chemin}")
        if r.get("plan"):
            print(f"           plan : perdus={r['plan']['perdus']} W={r['plan']['W']} phase2={r.get('phase2', {}).get('statut')}")
