#!/usr/bin/env python3
"""Appel de MiniZinc + vérificateur indépendant des solutions.

Le vérificateur ne fait pas confiance au solveur : il recontrôle toutes les contraintes
du problème (section 2 du rapport) et recalcule, pour chaque scénario de l'instance,
le nombre de personnes en sécurité. Un plan calculé sur un sous-ensemble de scénarios
(ex. le plan déterministe) est ainsi évalué sur tous les scénarios.
"""
import json, os, signal, subprocess, tempfile, time
from gen_instances import ecrire_dzn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MZN = os.environ.get("MINIZINC", "/home/claude/tools/MiniZincIDE-2.9.4-bundle-linux-x86_64/bin/minizinc")
MODELE = os.path.join(ROOT, "modeles", "evac_robuste.mzn")
SOLVEURS = {"cpsat-libre": ["--solver", "cp-sat", "-f", "-p", "1"],
            "chuffed": ["--solver", "chuffed"],
            "chuffed-libre": ["--solver", "chuffed", "-f"],
            "cpsat": ["--solver", "cp-sat", "-p", "1"],
            "gecode": ["--solver", "gecode"]}


def resoudre(inst, scen=None, prim=1, sec=0, phase=1, lb1=0, lb2=0, nomlb=0, solveur="cpsat-libre", limite_s=60,
             modele=None, fils=1):
    """Retourne dict(sol, statut, temps, temps_sol, stats)."""
    with tempfile.TemporaryDirectory() as d:
        dzn = os.path.join(d, "inst.dzn")
        ecrire_dzn(inst, dzn, sel_scen=scen, prim=prim, sec=sec, phase=phase, lb1=lb1, lb2=lb2, nomlb=nomlb)
        opts = list(SOLVEURS[solveur])
        if solveur.startswith("cpsat") and fils != 1:
            opts = [o for o in opts if o not in ("-p", "1")] + ["-p", str(fils)]
        cmd = [MZN] + opts + ["--json-stream", "--output-mode", "json", "--output-objective",
                                          "-s", "--intermediate", "--output-time", "--time-limit", str(int(limite_s * 1000)),
                                          modele or MODELE, dzn]
        t0 = time.time()
        env = dict(os.environ)
        env["LD_LIBRARY_PATH"] = os.path.join(os.path.dirname(os.path.dirname(MZN)), "lib") + ":" + env.get("LD_LIBRARY_PATH", "")
        # Sous Windows, MiniZinc arrête le solveur à la limite de temps par un Ctrl+C envoyé à toute la console,
        # ce qui interrompait aussi Python (KeyboardInterrupt). On lui donne donc sa propre console, invisible.
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=limite_s + 120, env=env, creationflags=flags)
        dt = time.time() - t0
    sol, statut, stats, tsol, nsol = None, "INCONNU", {}, None, 0
    for ligne in p.stdout.splitlines():
        try:
            m = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        if m.get("type") == "solution":
            sol = m["output"]["json"]
            tsol = m.get("time", 0) / 1000
            nsol += 1
        elif m.get("type") == "status":
            statut = m["status"]
        elif m.get("type") == "statistics":
            stats.update(m.get("statistics", {}))
        elif m.get("type") == "error":
            raise RuntimeError(json.dumps(m)[:2000])
    if sol is None and statut == "INCONNU":
        statut = "AUCUNE_SOLUTION" if p.returncode == 0 else "ERREUR"
        if p.returncode != 0:
            raise RuntimeError(p.stderr[-3000:] + p.stdout[-3000:])
    if sol is not None and statut == "INCONNU":
        statut = "SATISFIED"
    return dict(sol=sol, statut=statut, temps=dt, temps_sol=tsol, nsol=nsol, stats=stats)


def ignorer_ctrl_c():
    """Sous Windows, les processus de calcul ignorent les Ctrl+C de la console (voir resoudre)."""
    if os.name == "nt":
        signal.signal(signal.SIGINT, signal.SIG_IGN)


# ------------------------------------------------------------------ vérification
def verifier(inst, sol):
    """Lève AssertionError si une contrainte est violée ; retourne la liste des vols."""
    A, K, C, T = len(inst["avions"]), len(inst["communautes"]), len(inst["hotes"]), len(inst["types"])
    H, g, u = inst["H"], inst["g"], inst["u"]
    x, kap, gam, sig, y = sol["x"], sol["kap"], sol["gam"], sol["sig"], sol["y"]
    types = inst["types"]
    vols = []
    utilise_type = [0] * T
    charge_ville = [0] * C
    for a in range(A):
        Q = inst["avions"][a]["Q"]
        prev = None
        for r in range(len(x[a])):
            if not x[a][r]:
                assert all(not x[a][rr] for rr in range(r, len(x[a]))), "rotations non contiguës"
                break
            assert r < inst["maxR"][a]
            k, c, s = kap[a][r] - 1, gam[a][r] - 1, sig[a][r]
            assert inst["compat"][a][k], "piste incompatible"
            L = 0
            for t in range(T):
                n = y[a][r][t]
                if n:
                    assert types[t]["k"] - 1 == k, "ménage embarqué hors de sa communauté"
                    L += n * types[t]["taille"]
                    utilise_type[t] += n
            assert L <= Q, f"capacité dépassée {L}>{Q}"
            charge_ville[c] += L
            if prev is None:
                assert s >= inst["avions"][a]["dispo"] + inst["t0"][a][k], "premier vol trop tôt"
            else:
                pk, pc, ps = prev
                assert s >= ps + g[a] + inst["tKC"][a][pk][pc] + u[a] + inst["tCK"][a][pc][k], "enchaînement"
            assert s + g[a] <= H, "hors horizon"
            vols.append(dict(a=a, r=r, k=k, c=c, sig=s, dep=s + g[a], L=L,
                             WL=sum(y[a][r][t] * types[t]["taille"] * types[t]["w"] for t in range(T))))
            prev = (k, c, s)
    for t in range(T):
        assert utilise_type[t] <= types[t]["n"], "ménage transporté deux fois"
    for c in range(C):
        assert charge_ville[c] <= inst["B"][c], "hébergement dépassé"
    for k in range(K):
        occ = [0] * (H + 10)
        for v in vols:
            if v["k"] == k:
                for t in range(v["sig"], v["dep"]):
                    occ[t] += 1
        assert max(occ) <= inst["Rk"][k], "capacité de piste dépassée"
    return vols


def evaluer(inst, sol):
    """Vérifie le plan puis calcule personnes en sécurité / laissées sur place par scénario et W."""
    vols = verifier(inst, sol)
    Pk = [c["pop"] for c in inst["communautes"]]
    P = sum(Pk)
    safe = []
    for s in inst["scenarios"]:
        v = sum(Pk[k] for k in range(len(Pk)) if not s["menace"][k])
        v += sum(f["L"] for f in vols if s["menace"][f["k"]] and f["dep"] <= s["D"][f["a"]][f["k"]])
        safe.append(v)
    T = inst["types"]
    evac_t = sum(f["L"] for f in vols)
    W = sum(f["dep"] * f["WL"] for f in vols)
    W += (inst["H"] + 1) * (sum(t["w"] * t["taille"] * t["n"] for t in T) - sum(f["WL"] for f in vols))
    return dict(safe=safe, perdus=[P - s for s in safe], pire=min(safe), moyenne=sum(safe) / len(safe),
                W=W, nvols=len(vols), evacues=evac_t, vols=vols)


def bp_vers_y(inst, sol):
    """Convertit une solution de la variante bin_packing (fl[h]) en compteurs y[a][r][t] pour le vérificateur."""
    T = inst["types"]
    htype = [t for t in range(len(T)) for _ in range(T[t]["n"])]
    A, nR = len(inst["avions"]), len(sol["x"][0])
    y = [[[0] * len(T) for _ in range(nR)] for _ in range(A)]
    for h, f in enumerate(sol["fl"]):
        if f > 0:
            a, r = (f - 1) // nR, (f - 1) % nR
            y[a][r][htype[h]] += 1
    out = dict(sol)
    out["y"] = y
    return out
