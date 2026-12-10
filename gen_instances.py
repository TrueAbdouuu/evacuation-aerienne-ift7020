#!/usr/bin/env python3
"""Génération des instances du modèle robuste (approche 4).

Données réelles : coordonnées et pistes des aéroports (OurAirports, data/airports_subset.json).
Hypothèses (à remplacer par les données de l'équipe si disponibles) : populations,
répartition des tailles de ménage, priorités médicales, flotte, capacités d'hébergement.

Unité de temps : 10 minutes.
"""
import json, math, random, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AIR = json.load(open(os.path.join(ROOT, "data", "airports_subset.json")))
DT = 10  # minutes par unité de temps

# ---------------------------------------------------------------- aéronefs
# Q : sièges ; v : vitesse de croisière (km/h) ; g : embarquement (min) ;
# u : débarquement + avitaillement (min) ; piste : longueur minimale (m) ; gravier : piste non revêtue acceptée
TYPES_AVION = {
    "CC130J": dict(nom="CC-130J Hercules", Q=90, v=600, g=30, u=30, piste=950, gravier=True),
    "DH8":    dict(nom="Dash 8-100 (kit gravier)", Q=37, v=450, g=20, u=20, piste=1000, gravier=True),
    "ATR42":  dict(nom="ATR 42-300 (kit gravier)", Q=46, v=480, g=20, u=25, piste=1050, gravier=True),
    "DHC6":   dict(nom="DHC-6 Twin Otter", Q=19, v=280, g=15, u=15, piste=450, gravier=True),
}

# Répartition des tailles de ménage (1..7) : hypothèse, moyenne ~3,8 personnes
TAILLES = [1, 2, 3, 4, 5, 6, 7]
P_TAILLE = [0.14, 0.18, 0.16, 0.16, 0.13, 0.11, 0.12]
P_PRIO = 0.15   # proportion de ménages avec priorité médicale
W_PRIO = {0: 1, 1: 5}   # poids de priorité (normal, médical)


def haversine(a, b):
    R = 6371.0
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def bearing(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    x = math.sin(lo2 - lo1) * math.cos(la2)
    y = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def duree_vol(km, v):
    """Durée d'un vol en unités de 10 min (croisière + 10 min de roulage/approche)."""
    return math.ceil((km / v * 60 + 10) / DT)


def ecart_angle(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def menages(pop, rng):
    """Tire des ménages jusqu'à atteindre exactement pop personnes."""
    out, tot = [], 0
    while tot < pop:
        s = rng.choices(TAILLES, P_TAILLE)[0]
        s = min(s, pop - tot)
        out.append((s, 1 if rng.random() < P_PRIO else 0))
        tot += s
    return out


def arrivee_feu(ign, com, cap_deg, ros_tete, lb, t_ign=0.0):
    """Modèle elliptique de Van Wagner (1969) : vitesse dans la direction du point."""
    eps = math.sqrt(1 - 1 / lb ** 2)
    d = haversine(ign, com)
    delta = math.radians(bearing(ign, com) - cap_deg)
    ros = ros_tete * (1 - eps) / (1 - eps * math.cos(delta))
    return t_ign + d / ros, d


def construire(nom, communautes, hotes, flotte, H_h, scenarios_feu, R_piste, seed,
               pannes=None, deadlines_fixes=None, marge_h=1.0, nominal=0):
    """communautes : liste (ident, population) ; hotes : liste (ident, lits) ;
    flotte : liste (type, base, dispo_h) ; scenarios_feu : liste de dict (nom, ign, cap, ros, lb)
    deadlines_fixes : liste (nom, heures) -> une seule communauté, échéance donnée
    pannes : liste (nom, indice_avion, heure_panne) ajoutés au scénario nominal."""
    rng = random.Random(seed)
    H = int(H_h * 60 / DT)
    # ordre des données utilisé par l'heuristique : communautés de la plus urgente à la moins urgente,
    # villes d'accueil de la plus proche à la plus éloignée (distance moyenne)
    if scenarios_feu:
        urg = {i: min(arrivee_feu(sc["ign"], AIR[i], sc["cap"], sc["ros"], sc["lb"])[0] for sc in scenarios_feu)
               for i, _ in communautes}
        communautes = sorted(communautes, key=lambda c: urg[c[0]])
    hotes = sorted(hotes, key=lambda h: sum(haversine(AIR[h[0]], AIR[i]) for i, _ in communautes))
    K = [dict(ident=i, pop=p, **AIR[i]) for i, p in communautes]
    C = [dict(ident=i, lits=b, **AIR[i]) for i, b in hotes]
    A = []
    for typ, base, dispo in flotte:
        t = TYPES_AVION[typ]
        A.append(dict(type=typ, base=base, dispo=int(dispo * 60 / DT), **t))

    # ménages agrégés en types (communauté, taille, priorité)
    types = {}
    for ki, k in enumerate(K):
        for s, pr in menages(k["pop"], rng):
            types[(ki, s, pr)] = types.get((ki, s, pr), 0) + 1
    # ordre : communauté, priorité décroissante, taille décroissante
    tlist = sorted(types.items(), key=lambda kv: (kv[0][0], -kv[0][2], -kv[0][1]))

    # temps de vol
    tKC = [[[duree_vol(haversine(k, c), a["v"]) for c in C] for k in K] for a in A]
    tCK = [[[duree_vol(haversine(c, k), a["v"]) for k in K] for c in C] for a in A]
    t0 = [[duree_vol(haversine(AIR[a["base"]], k), a["v"]) for k in K] for a in A]
    compat = [[(k["runway_m"] >= a["piste"]) and (a["gravier"] or "GR" not in k["surface"].upper())
               for k in K] for a in A]
    g = [math.ceil(a["g"] / DT) for a in A]
    u = [math.ceil(a["u"] / DT) for a in A]
    # borne sur le nombre de rotations par avion
    maxR = []
    for ai, a in enumerate(A):
        cyc = min(g[ai] + tKC[ai][k][c] + u[ai] + tCK[ai][c][k2]
                  for k in range(len(K)) for c in range(len(C)) for k2 in range(len(K)))
        first = a["dispo"] + min(t0[ai])
        maxR.append(max(0, (H - g[ai] - first) // cyc + 1) if first + g[ai] <= H else 0)

    # scénarios
    S = []
    if deadlines_fixes is not None:
        assert len(K) == 1
        for i, (nm, hrs) in enumerate(deadlines_fixes):
            T = int((hrs - marge_h) * 60 / DT)
            p = (0.5 if i == nominal else 0.5 / max(1, len(deadlines_fixes) - 1)) if len(deadlines_fixes) > 1 else 1.0
            S.append(dict(nom=nm, menace=[True], arrivee_h=[hrs], D=[[min(T, H)] for _ in A], gamma=0, p_brut=p))
    else:
        for sc in scenarios_feu:
            arr, menace, Dk = [], [], []
            for k in K:
                t, _ = arrivee_feu(sc["ign"], k, sc["cap"], sc["ros"], sc["lb"])
                arr.append(round(t, 2))
                m = t <= H_h
                menace.append(m)
                Dk.append(min(H, int((t - marge_h) * 60 / DT)) if m else H)
            if any(menace):   # on ne garde que les scénarios qui menacent au moins une communauté
                S.append(dict(nom=sc["nom"], cap=sc["cap"], ros=sc["ros"], menace=menace, arrivee_h=arr,
                              D=[list(Dk) for _ in A], gamma=0))
        noms = [s["nom"] for s in S]
        if nominal == "auto":   # scénario menaçant dont le cap est le plus proche de l'est (vent d'ouest dominant)
            nominal = min(range(len(S)), key=lambda i: (ecart_angle(S[i]["cap"], 90), S[i]["ros"]))
        nominal = noms.index(nominal) if isinstance(nominal, str) else nominal
        capn = S[nominal]["cap"]
        for sc_ in S:
            sc_["ecart"] = ecart_angle(sc_["cap"], capn)
            sc_["p_brut"] = math.exp(2 * math.cos(math.radians(sc_["cap"] - 90)))
    # horizon effectif : plus tardive échéance d'une communauté menacée (au-delà, aucun vol ne sauve personne)
    if deadlines_fixes is None:
        Heff = max(d for s in S for k, d in enumerate(s["D"][0]) if s["menace"][k])
        for s in S:
            s["D"] = [[min(d, Heff) for d in row] for row in s["D"]]
        H = Heff
        maxR = []
        for ai, a in enumerate(A):
            cyc = min(g[ai] + tKC[ai][k][c] + u[ai] + tCK[ai][c][k2]
                      for k in range(len(K)) for c in range(len(C)) for k2 in range(len(K)))
            first = a["dispo"] + min(t0[ai])
            maxR.append(max(0, (H - g[ai] - first) // cyc + 1) if first + g[ai] <= H else 0)
    if pannes:
        base = S[nominal]
        base["p_brut"] = 0.70
        for nm, avs, h in pannes:
            Dp = [list(row) for row in base["D"]]
            for ai in avs:
                Dp[ai] = [min(d, int(h * 60 / DT)) for d in Dp[ai]]
            S.append(dict(nom=nm, menace=list(base["menace"]), arrivee_h=list(base["arrivee_h"]), D=Dp,
                          gamma=len(avs), p_brut=0.06 if len(avs) == 1 else 0.01))

    tot = sum(sc_["p_brut"] for sc_ in S)
    for sc_ in S:
        sc_["p"] = sc_.pop("p_brut") / tot
    symprev = []
    for ai, a in enumerate(A):
        prev = [bi for bi in range(ai) if (A[bi]["type"], A[bi]["base"], A[bi]["dispo"]) == (a["type"], a["base"], a["dispo"])]
        symprev.append(prev[-1] + 1 if prev else 0)
    inst = dict(nom=nom, dt_min=DT, H=H, nominal=nominal, symprev=symprev,
                communautes=[dict(ident=k["ident"], nom=k["muni"], pop=k["pop"], lat=k["lat"], lon=k["lon"],
                                  piste_m=k["runway_m"], surface=k["surface"]) for k in K],
                hotes=[dict(ident=c["ident"], nom=c["muni"], lits=c["lits"]) for c in C],
                avions=[dict(type=a["type"], nom=a["nom"], base=a["base"], Q=a["Q"], dispo=a["dispo"]) for a in A],
                types=[dict(k=k + 1, taille=s, prio=pr, w=W_PRIO[pr], n=n) for (k, s, pr), n in tlist],
                g=g, u=u, tKC=tKC, tCK=tCK, t0=t0, compat=compat, maxR=maxR,
                Rk=[R_piste.get(k["ident"], 2) for k in K], B=[c["lits"] for c in C],
                scenarios=S)
    return inst


def ordonner_communautes(inst):
    """Renumérote les communautés par urgence (échéance minimale croissante) :
    l'heuristique de recherche essaie d'abord la plus menacée."""
    K = len(inst["communautes"])
    urg = [min(s["D"][0][k] if s["menace"][k] else 10 ** 6 for s in inst["scenarios"]) for k in range(K)]
    return urg


# ----------------------------------------------------------------- instances
def centre(ids):
    """Point d'allumage hypothétique : centre géographique de la grappe de communautés."""
    return dict(lat=sum(AIR[i]["lat"] for i in ids) / len(ids), lon=sum(AIR[i]["lon"] for i in ids) / len(ids))


NOMS_CAP = {0: "N", 22.5: "NNE", 45: "NE", 67.5: "ENE", 90: "E", 112.5: "ESE", 135: "SE", 157.5: "SSE", 180: "S",
            202.5: "SSO", 225: "SO", 247.5: "OSO", 270: "O", 292.5: "ONO", 315: "NO", 337.5: "NNO"}


def scen_vent(ids, caps, ros, lb=1.5, prefixe="", ign=None):
    ign = ign or centre(ids)
    return [dict(nom=f"{prefixe}feu->{NOMS_CAP[c]}", ign=ign, cap=c, ros=ros, lb=lb) for c in caps]


ROS, ROS_RAPIDE = 5.0, 7.5   # vitesse de tête (km/h), hypothèse
CAPS8 = [0, 45, 90, 135, 180, 225, 270, 315]
CAPS16 = [i * 22.5 for i in range(16)]
HOTES_NW = [("CYRL", 250), ("CYXL", 300), ("CYWG", 1500), ("CYQT", 800), ("CYHD", 250),
            ("CYQK", 300), ("CYAG", 200), ("CYPL", 120)]
HOTES_NE = [("CYGQ", 150), ("CYQT", 500), ("CYPL", 120), ("CYTS", 400)]
FLOTTE_P2 = [("CC130J", "CYQT", 4), ("CC130J", "CYQT", 5), ("DH8", "CYPL", 0), ("DH8", "CYQT", 1)]
K2, POP2 = ["CYPM", "CYVZ"], [700, 500]
FLOTTE_M2 = [("CC130J", "CYQT", 3), ("DH8", "CYXL", 0), ("DHC6", "CYRL", 0)]
K3, POP3 = ["CYPM", "CYVZ", "CKQ3"], [1000, 700, 300]
FLOTTE_M3 = [("CC130J", "CYQT", 3), ("CC130J", "CYQT", 4), ("DH8", "CYXL", 0), ("DH8", "CYRL", 1),
             ("ATR42", "CYQT", 2), ("DHC6", "CYRL", 0)]
K6, POP6 = ["CYPM", "CYHP", "CYVZ", "CKQ3", "CPV8", "CZSJ"], [1000, 300, 700, 300, 400, 300]
FLOTTE_G6 = [("CC130J", "CYQT", 3), ("CC130J", "CYQT", 3), ("CC130J", "CYQT", 4), ("CC130J", "CYQT", 5),
             ("DH8", "CYXL", 0), ("DH8", "CYRL", 1), ("DH8", "CYXL", 1),
             ("ATR42", "CYQT", 2), ("ATR42", "CYQT", 2), ("DHC6", "CYRL", 0)]


def multi(nom, ids, pops, hotes, flotte, seed, caps=CAPS8, ros=ROS, ign=None, nominal="feu->E", extra=None):
    sc = scen_vent(ids, caps, ros, ign=ign) + (extra or [])
    return construire(nom, list(zip(ids, pops)), hotes, flotte, H_h=24, scenarios_feu=sc, R_piste={"CYHP": 1},
                      seed=seed, nominal=nominal)


def toutes():
    I = {}
    # --- E1 : une communauté, heure d'arrivée du feu incertaine (proposition : 300 et 900 personnes)
    I["P1"] = construire("P1-PoplarHill", [("CYHP", 300)], [("CYXL", 200), ("CYRL", 150)],
                         [("DH8", "CYXL", 0), ("DHC6", "CYRL", 0)], H_h=12, scenarios_feu=None,
                         R_piste={"CYHP": 1}, seed=1,
                         deadlines_fixes=[("rapide", 7), ("nominal", 10), ("lent", 13)], nominal=1)
    I["P2"] = construire("P2-Eabametoong", [("CYFH", 900)], HOTES_NE, FLOTTE_P2,
                         H_h=16, scenarios_feu=None, R_piste={}, seed=2,
                         deadlines_fixes=[("rapide", 10), ("nominal", 13), ("lent", 16)], nominal=1)
    # --- E2 : feu nominal (13 h) et pannes à 8 h : Gamma = 1 (une panne) ou 2 (deux pannes simultanées)
    pannes = [(f"panne-av{a + 1}", [a], 8) for a in range(4)]
    pannes += [(f"panne-av{a + 1}+av{b + 1}", [a, b], 8) for a in range(4) for b in range(a + 1, 4)]
    I["P2pannes"] = construire("P2-Eabametoong-pannes", [("CYFH", 900)], HOTES_NE, FLOTTE_P2,
                               H_h=13, scenarios_feu=None, R_piste={}, seed=2,
                               deadlines_fixes=[("nominal", 13)], nominal=0, pannes=pannes)
    # --- E3 : feu dont l'heure d'arrivée dépend de la direction du vent (8 directions)
    I["M2"] = multi("M2-Pikangikum-DeerLake", K2, POP2, HOTES_NW[:3], FLOTTE_M2, 3, nominal="feu->SE")
    I["M3"] = multi("M3-NordOuest-3", K3, POP3, HOTES_NW[:5], FLOTTE_M3, 4)
    I["G6"] = multi("G6-NordOuest-grande", K6, POP6, HOTES_NW, FLOTTE_G6, 5)
    # --- E4 : passage à l'échelle en nombre de scénarios (M3, 16 directions)
    I["M3d16"] = multi("M3-NordOuest-3-16dir", K3, POP3, HOTES_NW[:5], FLOTTE_M3, 4, caps=CAPS16)
    return I


def replications(n=6):
    """Réplications de M2 et M3 : foyer tiré au hasard autour du centre de la grappe, ménages retirés."""
    I = {}
    for base, ids, pops, hotes, flotte in (("M2", K2, POP2, HOTES_NW[:3], FLOTTE_M2),
                                            ("M3", K3, POP3, HOTES_NW[:5], FLOTTE_M3)):
        for r in range(1, n + 1):
            rng = random.Random(1000 * r + len(ids))
            c = centre(ids)
            ign = dict(lat=c["lat"] + rng.uniform(-0.15, 0.15), lon=c["lon"] + rng.uniform(-0.25, 0.25))
            I[f"{base}r{r}"] = multi(f"{base}-rep{r}", ids, pops, hotes, flotte, 100 + r, ign=ign, nominal="auto")
            I[f"{base}r{r}"]["foyer"] = ign
    return I


POOL_SUPPL = [("CC130J", "CYQT", 4), ("DH8", "CYXL", 1), ("ATR42", "CYQT", 3), ("CC130J", "CYQT", 5),
              ("DH8", "CYRL", 2), ("ATR42", "CYQT", 4)]


def flottes(nmax=6):
    """E8 : prix de la robustesse en aéronefs (cf. Shahparvari et Abbasi, prix en autobus). On ajoute à la flotte de
    base de M2 et M3 jusqu'à nmax aéronefs, toutes choses égales par ailleurs (mêmes ménages, mêmes scénarios)."""
    I = {}
    for base, ids, pops, hotes, flotte, seed, nominal in (("M2", K2, POP2, HOTES_NW[:3], FLOTTE_M2, 3, "feu->SE"),
                                                          ("M3", K3, POP3, HOTES_NW[:5], FLOTTE_M3, 4, "feu->E")):
        for n in range(0, nmax + 1):
            I[f"{base}f{n}"] = multi(f"{base}-flotte+{n}", ids, pops, hotes, flotte + POOL_SUPPL[:n], seed, nominal=nominal)
    return I


def non_domines(inst, idx, garder=()):
    """Proposition 1 : retire les scénarios dominés (s est dominé par s' si s' menace au moins les mêmes
    communautés avec des échéances au plus aussi tardives). Le max-min est inchangé."""
    S = inst["scenarios"]

    def domine(sp, s):   # sp domine s
        if not all(sp["menace"][k] for k in range(len(s["menace"])) if s["menace"][k]):
            return False
        return all(sp["D"][a][k] <= s["D"][a][k] for a in range(len(s["D"])) for k in range(len(s["menace"])) if s["menace"][k])

    out = []
    for i in idx:
        dom = any(domine(S[j], S[i]) and (not domine(S[i], S[j]) or j < i) for j in idx if j != i)
        if not dom or i in garder:
            out.append(i)
    return out


def ecrire_dzn(inst, chemin, sel_scen=None, prim=1, sec=0, phase=1, lb1=0, lb2=0, nomlb=0):
    sel = list(range(len(inst["scenarios"]))) if sel_scen is None else list(sel_scen)
    S = [inst["scenarios"][i] for i in sel]
    nomidx = sel.index(inst["nominal"]) + 1 if inst["nominal"] in sel else 0
    assert nomidx > 0 or (prim != 2 and sec != 2), "critère nominal demandé sans scénario nominal"
    # probabilités renormalisées sur la sélection, en centièmes entiers (somme = 100)
    ps = [s["p"] for s in S]
    tot = sum(ps)
    pw = [int(round(100 * p / tot)) for p in ps]
    pw[max(range(len(pw)), key=lambda i: ps[i])] += 100 - sum(pw)
    nA, nK, nC, nT = len(inst["avions"]), len(inst["communautes"]), len(inst["hotes"]), len(inst["types"])
    nR = max(1, max(inst["maxR"]))
    L = []
    w = L.append
    b = lambda x: "true" if x else "false"
    w(f"nK = {nK}; nC = {nC}; nA = {nA}; nT = {nT}; nR = {nR}; H = {inst['H']};")
    w(f"maxR = {inst['maxR']};")
    w(f"tk = {[t['k'] for t in inst['types']]};")
    w(f"tp = {[t['taille'] for t in inst['types']]};")
    w(f"tw = {[t['w'] for t in inst['types']]};")
    w(f"tn = {[t['n'] for t in inst['types']]};")
    w(f"Q = {[a['Q'] for a in inst['avions']]};")
    w(f"g = {inst['g']}; u = {inst['u']};")
    w(f"rho = {[a['dispo'] for a in inst['avions']]};")
    w(f"symprev = {inst['symprev']};")
    w("t0 = array2d(1..nA, 1..nK, " + str(sum(inst['t0'], [])) + ");")
    w("tKC = array3d(1..nA, 1..nK, 1..nC, " + str([x for a in inst['tKC'] for k in a for x in k]) + ");")
    w("tCK = array3d(1..nA, 1..nC, 1..nK, " + str([x for a in inst['tCK'] for c in a for x in c]) + ");")
    w("compat = array2d(1..nA, 1..nK, [" + ",".join(b(x) for r in inst['compat'] for x in r) + "]);")
    w(f"Rk = {inst['Rk']}; B = {inst['B']};")
    w(f"nS = {len(S)};")
    w("thr = array2d(1..nS, 1..nK, [" + ",".join(b(x) for s in S for x in s['menace']) + "]);")
    w("D = array3d(1..nS, 1..nA, 1..nK, " + str([x for s in S for a in s['D'] for x in a]) + ");")
    w(f"pw = {pw}; nomidx = {nomidx};")
    w(f"prim = {prim}; sec = {sec}; phase = {phase}; lb1 = {lb1}; lb2 = {lb2}; nomlb = {nomlb};")
    open(chemin, "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    I = toutes()
    I.update(replications())
    I.update(flottes())
    for k, inst in I.items():
        json.dump(inst, open(os.path.join(ROOT, "instances", f"{k}.json"), "w"))
        P = sum(c["pop"] for c in inst["communautes"])
        nd = non_domines(inst, range(len(inst["scenarios"])), garder=[inst["nominal"]])
        print(f"{k:10s} pop={P:5d} K={len(inst['communautes'])} A={len(inst['avions'])} T={len(inst['types'])} "
              f"H={inst['H']} S={len(inst['scenarios'])} non-dominés={len(nd)} nominal={inst['scenarios'][inst['nominal']]['nom']} "
              f"sym={inst['symprev']}")
        if "-v" in sys.argv:
            for s in inst["scenarios"]:
                print("    ", s["nom"], "p=%.3f" % s["p"], "menace", s["menace"], "D", s["D"][0])
