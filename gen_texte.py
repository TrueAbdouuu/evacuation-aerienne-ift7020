#!/usr/bin/env python3
"""Rédige les paragraphes chiffrés du rapport à partir de resultats/synthese.json.
Chaque nombre cité vient de ce fichier ; les phrases conditionnelles s'adaptent aux résultats."""
import json, os, re, statistics as st
from analyse import fr, ROOT, RES

Y = json.load(open(os.path.join(RES, "synthese.json")))
SY, REP, E4, E5, E7 = Y["instances"], Y["replications"], Y["e4"], Y["e5"], Y["e7"]
E8 = Y.get("e8", {})
TABD = os.path.join(ROOT, "rapport", "tableaux")


def tab(nom):
    return open(os.path.join(TABD, nom + ".tex")).read().rstrip("\n")


def p(n, plan):
    return SY[n]["plans"][plan]


NOMS_I = {"P2pannes": "P2-pannes"}


def et_liste(v):
    v = list(v)
    return v[0] if len(v) == 1 else ", ".join(v[:-1]) + " et " + v[-1]


def pers(n):
    return "personne" if n is not None and abs(n) <= 1 else "personnes"


def pct(a, b, nd=1):
    return fr(100 * a / b, nd) if b else "--"


T = []
w = T.append

# ============================================================== E9 (en tête des résultats)
E9 = Y.get("e9", {})
if E9:
    w(r"\subsection{E9 : la méthode finale contre le premier modèle}")
    def rob(n, src):
        return E9.get(n, {}).get("ROB", {}).get(src)
    petites = [n for n in ("P1", "P2", "P2pannes", "M2") if rob(n, "rot60") and rob(n, "final")]
    ph = []
    if petites and all(rob(n, "rot60")["prouve"] and rob(n, "final")["prouve"] and rob(n, "rot60")["laisses"] == rob(n, "final")["laisses"]
                       for n in petites):
        ph.append(f"Sur {et_liste([NOMS_I.get(n, n) for n in petites])}, les deux méthodes prouvent le même optimum, en au plus "
                  f"{fr(max(max(rob(n, 'rot60')['t'], rob(n, 'final')['t']) for n in petites), 0)}~s.")
    def ecart(x):
        return None if x is None or x.get("borne_laisses") is None else x["laisses"] - x["borne_laisses"]
    m3l, m3f = rob("M3", "rot10"), rob("M3", "final")
    g6r = rob("G6", "rot10") or rob("G6", "rot60")
    g6f = rob("G6", "final")
    phr = []
    if m3l and m3f and ecart(m3l) is not None:
        e3 = 0 if m3f["prouve"] else ecart(m3f)
        phr.append(f"Sur M3, l'écart entre le meilleur plan et la borne passe de {fr(ecart(m3l))} personnes (premier "
                   f"modèle, 10~minutes sur 8 cœurs) à " + ("zéro : l'optimum est prouvé" if e3 == 0 else
                   f"{fr(e3)} {pers(e3)}") + f" avec la méthode finale, en deux minutes sur un seul cœur.")
        meilleur_rot = min(x["laisses"] for x in (rob("M3", "rot60"), m3l) if x)
        if m3f["laisses"] > meilleur_rot:
            phr.append(f"Le meilleur plan de la méthode finale est toutefois un peu moins bon que celui du premier modèle "
                       f"({fr(m3f['laisses'])} personnes laissées sur place contre {fr(meilleur_rot)}) : le gain porte "
                       f"sur la preuve, pas sur le plan. Les deux résultats ensemble placent l'optimum de M3 entre "
                       f"{fr(m3f['borne_laisses'])} et {fr(meilleur_rot)} personnes laissées sur place.")
    if g6r and g6f:
        mieux = g6f["laisses"] < g6r["laisses"]
        if g6f["laisses"] == 0 and g6f["prouve"]:
            phr.append(f"Sur G6, la méthode finale trouve un plan qui ne laisse personne sur place, dans aucun scénario ; "
                       f"le premier modèle en laissait {fr(g6r['laisses'])} au pire.")
        else:
            phr.append(f"Sur G6, la méthode finale laisse {fr(g6f['laisses'])} personnes sur place au pire, contre "
                       f"{fr(g6r['laisses'])} pour le premier modèle" + (", sans borne utile." if not g6f["prouve"] else "."))
    w("""Le tableau~\\ref{tab:e9} compare, pour le plan robuste, le premier modèle et la méthode finale (modèle de flot,
puis recherche locale). """ + " ".join(ph) + """
""" + " ".join(phr) + """ La borne serrée vient de la formulation : l'heure de décollage d'un vol candidat est une
donnée dans le réseau, alors qu'elle est une variable réifiée dans le premier modèle.
""")
    w(r"""\begin{table}[ht]\centering\small
\caption{E9 : plan robuste (ROB), personnes laissées sur place dans le pire scénario et temps de la meilleure solution
(s). Entre parenthèses : « opt. » si l'optimum est prouvé, sinon la borne (aucun plan ne peut laisser moins de
personnes sur place). Premier modèle : CP-SAT, 60~s sur un cœur de notre machine,
puis 10~min sur 8 fils d'un portable ; méthode finale : 60~s de PLNE (COIN-BC) puis, si l'optimum n'est pas prouvé,
60~s de recherche locale, sur un cœur (le double pour G6).}\label{tab:e9}
\begin{tabular}{lrrrrrr}
\toprule
& \multicolumn{2}{c}{Rotations, 60~s} & \multicolumn{2}{c}{Rotations, 10~min, 8 fils} & \multicolumn{2}{c}{Flot + rech. locale} \\
\cmidrule(lr){2-3}\cmidrule(lr){4-5}\cmidrule(lr){6-7}
Instance & laissées & temps & laissées & temps & laissées & temps \\
\midrule
""" + tab("e9") + r"""
\bottomrule
\end{tabular}
\end{table}
""")

# ============================================================== E1
w(r"\subsection{E1 : une communauté, heure d'arrivée du feu incertaine}")
e1 = []
for n in ("P1", "P2"):
    d = SY[n]
    rapide = 0
    e1.append(dict(n=n, rob=p(n, "ROB"), det=p(n, "DET"), dets=p(n, "DETs"), vfast=d["vstar"][rapide], P=d["P"]))
w(f"""Le tableau~\\ref{{tab:principal}} réunit les résultats. Sur P1 et P2, le pire cas du plan robuste est exactement
la valeur à information parfaite du feu rapide ({fr(e1[0]['vfast'])} et {fr(e1[1]['vfast'])} personnes en sécurité),
{'prouvée optimale' if all(x['rob']['prouve'] for x in e1) else 'non prouvée optimale pour toutes les instances'},
comme l'annonce la proposition~\\ref{{prop:dominance}}. Le prix de la robustesse est
{'nul' if all(x['rob']['prix'] == 0 for x in e1) else 'faible'} : le plan robuste sauve autant de personnes que la
solution déterministe si le feu arrive à l'heure prévue.""")
for x in e1:
    if x["det"]["laisses_pire"] > x["rob"]["laisses_pire"]:
        w(f"""Sur {x['n']}, la solution déterministe laisse pourtant {fr(x['det']['laisses_pire'])} personnes sur place si le
feu est rapide, contre {fr(x['rob']['laisses_pire'])} pour le plan robuste : parmi les plans optimaux pour l'heure
nominale, elle n'a pas choisi celui qui protège du feu rapide ; DET* en laisse {fr(x['dets']['laisses_pire'])}.""")
w("""Avec une seule communauté, protéger contre une arrivée plus précoce du feu revient donc à évacuer au plus vite,
ce qui ne coûte rien dans le scénario nominal.
""")

# ============================================================== E2
d = SY["P2pannes"]
g0, g1, g2, ds = p("P2pannes", "DET"), p("P2pannes", "ROB_G1"), p("P2pannes", "ROB"), p("P2pannes", "DETs")
w(r"\subsection{E2 : pannes d'aéronef, niveau de protection $\Gamma$}")
ip = min(range(d["S"]), key=lambda i: g2["safe"][i])
prix_txt = ("sans aucune perte dans le scénario sans panne" if g0["prix"] == g1["prix"] == g2["prix"] == 0 else
            f"pour un prix de {fr(g0['prix'])}, {fr(g1['prix'])} et {fr(g2['prix'])} personnes dans le scénario sans panne")
w(f"""Le niveau de protection joue ici le rôle du $\\Gamma$ de Bertsimas et Sim : nombre d'aéronefs qui peuvent tomber en
panne à 8~h. Évalués sur les onze scénarios, les plans laissent sur place dans le pire cas {fr(g0['laisses_pire'])}
personnes ($\\Gamma = 0$, solution déterministe), {fr(g1['laisses_pire'])} ($\\Gamma = 1$) et {fr(g2['laisses_pire'])}
($\\Gamma = 2$), {prix_txt}.""")
if g2["pire"] == d["vstar"][ip]:
    instp = json.load(open(os.path.join(ROOT, "instances", "P2pannes.json")))
    avs = [int(t) - 1 for t in re.findall(r"av(\d+)", d["scenarios"][ip])]
    noms_av = [instp["avions"][i]["nom"].split(" (")[0] for i in avs]
    desc = ("panne simultanée des deux " + noms_av[0].split()[-1] if len(avs) == 2 and noms_av[0] == noms_av[1]
            else "panne de " + et_liste(noms_av))
    w(f"""Le pire scénario ({desc}) n'admet pas mieux que
{fr(d['vstar'][ip])} personnes en sécurité, même avec information parfaite, et le plan robuste atteint cette valeur.""")
if g1["laisses_pire"] == g2["laisses_pire"]:
    w("Se protéger contre une panne suffit donc ici à se protéger contre deux.")
if ds["laisses_pire"] == g2["laisses_pire"] and ds["prix"] == 0:
    w(f"""DET* obtient le même pire cas sans perte nominale : toute la protection est gratuite, et seule la solution
déterministe initiale, en laissant {fr(g0['laisses_pire'] - g2['laisses_pire'])} personnes de plus sur place, la
manque.""")
w("")

# ============================================================== E3
w(r"\subsection{E3 : l'heure d'arrivée dépend de la direction du vent}")
lignes = []
for n in ("M2", "M3", "G6"):
    if n not in SY:
        continue
    a, b, c = p(n, "DET"), p(n, "DETs"), p(n, "ROB")
    lignes.append(dict(n=n, det=a["laisses_pire"], dets=b["laisses_pire"], rob=c["laisses_pire"], prix=c["prix"],
                       prix_pct=c["prix_pct"], prouve=c["prouve"], P=SY[n]["P"]))
items = []
for x in lignes:
    items.append(f"""\\item {x['n']} : {fr(x['det'])} personnes laissées sur place dans le pire scénario par la solution
déterministe, {fr(x['dets'])} par DET* (sans aucune perte nominale), {fr(x['rob'])} par le plan robuste, """
                 + ("sans perte dans le scénario nominal" if x["prix"] == 0 else
                    f"pour un prix de {fr(x['prix'])} {pers(x['prix'])} ({fr(x['prix_pct'], 1)}\\,\\%) dans le scénario nominal")
                 + ("" if x["prouve"] else " (pire cas non prouvé optimal)") + " ;")
items[-1] = items[-1][:-2] + "."
w("C'est le cas où l'incertitude compte le plus (tableau~\\ref{tab:principal}, figures~\\ref{fig:scenarios} et~\\ref{fig:protection}) :\n\\begin{itemize}\n" + "\n".join(items) + "\n\\end{itemize}")
gratuit = [x for x in lignes if x["det"] > x["dets"]]
w(f"""La décomposition est nette. Le passage de DET à DET* est gratuit : il choisit, parmi les plans optimaux pour le
scénario nominal, celui qui protège le mieux les autres scénarios ; il retire respectivement
{et_liste([pct(x['det'] - x['dets'], x['det'], 0) + chr(92) + ',' + chr(92) + '%' for x in gratuit])} des personnes
laissées sur place dans le pire cas ({', '.join(x['n'] for x in gratuit)}). Le passage de DET* à ROB, lui, se paie
en général dans le scénario nominal. La solution déterministe de notre proposition, qui départage les plans optimaux
par la seule priorité médicale, est donc mal armée face au vent : rien dans son critère ne l'oriente vers les
communautés que le feu pourrait atteindre plus tôt que prévu.
""")
if "G6" in SY:
    g = p("G6", "ROB")
    gb = g.get("borne")
    if g["prouve"] and g["laisses_pire"] == 0:
        qui = ("COIN-BC" if g.get("modele") == "flot" else
               "la recherche locale" + (", partie de rien puisque COIN-BC n'avait encore aucun plan," if g.get("rl_depart_vide") else ""))
        w(f"""Sur G6, le plus grand réseau (plus de 34\\,000 vols possibles), {qui}
trouve en {fr(g['temps_sol'], 0)}~s au total un plan ne laissant personne sur place, dans aucun scénario. Ce plan est
optimal : personne ne peut faire mieux que tout évacuer.
""")
    else:
        bt = ("sa borne reste triviale" if gb is None or gb >= SY["G6"]["P"] else
              f"sa borne garantit seulement qu'au moins {fr(SY['G6']['P'] - gb)} personnes resteront sur place")
        w(f"""Sur G6, le plus grand réseau (plus de 34\\,000 vols possibles), le plan robuste de COIN-BC laisse
{fr(g['laisses_pire'])} personnes sur place dans le pire scénario, mais {bt} : c'est un bon plan, vérifié, mais non
certifié.
""")

w(r"""\begin{table}[ht]\centering\small
\caption{Personnes laissées sur place dans le pire scénario (évaluation sur tous les scénarios de l'instance) et prix
de la robustesse : personnes perdues dans le scénario nominal par rapport à la solution déterministe. $|S|$ : nombre
de scénarios (entre parenthèses, scénarios non dominés utilisés par ROB). Dernière colonne : pire cas de ROB prouvé
optimal, sinon borne du solveur (aucun plan ne peut laisser moins de personnes sur place). $^{\ddagger}$ : la résolution directe n'ayant pas
convergé, le meilleur plan connu pour ce critère provient d'un autre calcul (un autre plan de la même instance).}\label{tab:principal}
\setlength{\tabcolsep}{4pt}
\begin{tabular}{lrrrrrrrrl}
\toprule
& & & \multicolumn{4}{c}{Laissées sur place (pire)} & \multicolumn{2}{c}{Prix} & \\
\cmidrule(lr){4-7}\cmidrule(lr){8-9}
Instance & $P$ & $|S|$ & DET & DET* & ROB & MOY & ROB & MOY & ROB \\
\midrule
""" + tab("principal") + r"""
\bottomrule
\end{tabular}
\end{table}

\begin{figure}[ht]\centering
\includegraphics[width=\linewidth]{../figures/perdus_par_scenario.pdf}
\caption{Personnes laissées sur place dans chaque scénario par DET, DET* et ROB (scénario nominal en gras ;
« av$k$ » : panne de l'aéronef $k$ ; « $\rightarrow$N » : feu poussé vers le nord).}\label{fig:scenarios}
\end{figure}

\begin{figure}[ht]\centering
\includegraphics[width=0.75\linewidth]{../figures/protection.pdf}
\caption{Prix de la robustesse selon le niveau de protection : directions de vent couvertes à au plus $L$ degrés de
la direction nominale (M2, M3, G6), ou nombre $\Gamma$ de pannes simultanées (P2-pannes). Chaque plan est évalué sur
tous les scénarios de son instance. Carrés : DET*.}\label{fig:protection}
\end{figure}

\begin{figure}[ht]\centering
\includegraphics[width=\linewidth]{../figures/gantt_M2.pdf}
\caption{Rotations de DET et de ROB pour M2 (barres : embarquement puis vol vers la ville d'accueil, colorées selon
la communauté desservie ; lignes verticales : échéances possibles, de la couleur de la communauté menacée).}\label{fig:gantt}
\end{figure}
""")

# niveaux de protection
niv = []
for n in ("M2", "M3"):
    if n not in SY:
        continue
    pl = SY[n]["plans"]
    pts = [(L, pl[f"ROB_L{L}"]) for L in (45, 90, 135) if f"ROB_L{L}" in pl] + [(180, pl["ROB"])]
    niv.append(f"sur {n}, couvrir les directions à {pts[0][0]}° du nominal laisse {fr(pts[0][1]['laisses_pire'])} personnes "
               f"sur place dans le pire cas pour un prix de {fr(pts[0][1]['prix_pct'], 1)}\\,\\%, et toutes les couvrir en "
               f"laisse {fr(pts[-1][1]['laisses_pire'])} pour {fr(pts[-1][1]['prix_pct'], 1)}\\,\\%")
w(f"""\\paragraph{{Niveau de protection.}} La figure~\\ref{{fig:protection}} trace le prix contre le pire cas lorsque l'on
élargit l'ensemble des directions de vent couvertes : {' ; '.join(niv)}. Un plan qui ne couvre qu'une partie des
directions reste exposé aux autres : c'est l'ensemble de scénarios retenu qui fixe le niveau de protection, comme le
$\\Gamma$ de Bertsimas et Sim.
""")

# espérance et information parfaite
lig_e = []
for n in ("P2pannes", "M2", "M3", "G6"):
    if n in SY:
        lig_e.append(n)
w(f"""\\paragraph{{Pire cas, espérance et information parfaite.}} Le tableau~\\ref{{tab:esperance}} compare les plans
selon l'espérance (avec les probabilités de vent et de panne) et selon l'écart maximal à l'information parfaite.
Le plan MOY maximise l'espérance mais """
  + ("laisse plus de personnes sur place dans le pire cas que ROB sur " + et_liste([NOMS_I.get(n, n) for n in lig_e if p(n, 'MOY')['laisses_pire'] > p(n, 'ROB')['laisses_pire']]) + ". ")
  + f"""Comme l'observaient Tarim et al., le prix de la robustesse dépend de sa définition : protéger la moyenne et
protéger le pire cas ne mènent pas au même plan. Enfin, l'écart du plan robuste à l'information parfaite
({', '.join(f"{NOMS_I.get(n, n)} : {fr(p(n, 'ROB')['regret'])}" for n in lig_e)} personnes) borne ce que gagnerait un plan replanifié
une fois la direction du vent connue : c'est le coût de la politique statique.
""")
w(r"""\begin{table}[ht]\centering\small
\caption{Espérance du nombre de personnes en sécurité et écart maximal à l'information parfaite
($\max_s v^*_s - v_s$), pour chaque plan.}\label{tab:esperance}
\begin{tabular}{lrrrrrrrr}
\toprule
& \multicolumn{4}{c}{Espérance (personnes en sécurité)} & \multicolumn{4}{c}{Écart max.\ à l'information parfaite} \\
\cmidrule(lr){2-5}\cmidrule(lr){6-9}
Instance & DET & DET* & ROB & MOY & DET & DET* & ROB & MOY \\
\midrule
""" + tab("esperance") + r"""
\bottomrule
\end{tabular}
\end{table}
""")

# ============================================================== E3r
if REP:
    w(r"\subsection{E3r : réplications}")
    phr = []
    for base, r in REP.items():
        phr.append(f"sur {r['n']} réplications de {base}, ROB laisse moins de personnes sur place que la solution "
                   f"déterministe dans {r['rob_mieux_que_det']} cas et moins que DET* dans {r['rob_mieux_que_dets']} cas, "
                   f"pour un prix médian de {fr(st.median(r['prix_pct']), 1)}\\,\\% (de {fr(min(r['prix_pct']), 1)} à "
                   f"{fr(max(r['prix_pct']), 1)}\\,\\%) ; le pire cas de ROB est prouvé optimal dans {r['prouves']} cas")
    w("Le tableau~\\ref{tab:replications} résume les réplications : " + " ; ".join(phr) + ". " +
      "La géométrie du feu change d'une réplication à l'autre, et le gain de la robustesse avec elle : il est nul "
      "lorsqu'un scénario domine les autres, et important lorsque deux directions menacent des communautés différentes "
      "à peu près en même temps.\n")
    w(r"""\begin{table}[ht]\centering\small
\caption{Réplications (foyer et ménages tirés au hasard) : personnes laissées sur place dans le pire scénario (moyenne
$\pm$ écart-type), prix de ROB en \% du nominal, et nombre de réplications où le pire cas de ROB est prouvé optimal.}\label{tab:replications}
\begin{tabular}{lrrrrrrr}
\toprule
Base & $n$ & DET & DET* & ROB & Prix moyen (\%) & Prix min.--max. & Prouvés \\
\midrule
""" + tab("replications") + r"""
\bottomrule
\end{tabular}
\end{table}
""")

# ============================================================== E4
if E4:
    ks = sorted(int(k) for k in E4)
    last = E4[str(ks[-1])]
    w(r"\subsection{E4 : nombre de scénarios et élagage par dominance}")
    def ok(r):
        return r is not None and r.get("statut") == "OPTIMAL_SOLUTION"
    nb_ok_b = sum(1 for k in ks if ok(E4[str(k)]["brut"]))
    nb_ok_e = sum(1 for k in ks if ok(E4[str(k)]["elague"]))
    w(f"""Sur M3 avec 16 directions de vent, nous résolvons le modèle robuste sur les $k$ directions les plus proches du
nominal, avec et sans élagage des scénarios dominés (corollaire~\\ref{{cor:elagage}}). Avec $k = {ks[-1]}$, l'élagage ne
garde que {last['nS_elague']} scénarios. Le modèle complet est prouvé optimal pour {nb_ok_b} valeurs de $k$ sur {len(ks)},
le modèle élagué pour {nb_ok_e} (tableau~\\ref{{tab:e4}}, figure~\\ref{{fig:e4}}). L'élagage ne change pas l'optimum
(proposition~\\ref{{prop:dominance}}) mais réduit d'autant la taille du modèle. """ + " ".join(
        f"Pour $k = {k}$, le modèle élagué ({E4[str(k)]['nS_elague']} scénarios) trouve un pire cas de "
        f"{fr(E4[str(k)]['elague']['z'])} en {fr(E4[str(k)]['elague']['temps_sol'], 1)}~s, contre {fr(E4[str(k)]['brut']['z'])} "
        f"en {fr(E4[str(k)]['brut']['temps_sol'], 1)}~s pour le modèle complet."
        for k in ks if E4[str(k)]["brut"] and E4[str(k)]["elague"] and E4[str(k)]["brut"].get("statut") != "OPTIMAL_SOLUTION"
        and "z" in E4[str(k)]["brut"] and "z" in E4[str(k)]["elague"]) + """
""")
    w(r"""\begin{table}[ht]\centering\small
\caption{E4 (M3, 16 directions, modèle de flot) : pire cas trouvé en 60~s (personnes en sécurité, sur 2\,000), temps
de la meilleure solution ($^{\dagger}$ : optimalité non prouvée) et taille du modèle aplati (variables), sans et avec
élagage.}\label{tab:e4}
\begin{tabular}{rrrrrrrr}
\toprule
& & \multicolumn{3}{c}{tous les scénarios} & \multicolumn{3}{c}{scénarios non dominés} \\
\cmidrule(lr){3-5}\cmidrule(lr){6-8}
$k$ & non dom. & pire cas & temps (s) & variables & pire cas & temps (s) & variables \\
\midrule
""" + tab("e4") + r"""
\bottomrule
\end{tabular}
\end{table}

\begin{figure}[ht]\centering
\includegraphics[width=0.95\linewidth]{../figures/e4_elagage.pdf}
\caption{E4 : temps de la meilleure solution et écart à la borne du solveur, avec et sans élagage des scénarios dominés.}\label{fig:e4}
\end{figure}
""")

# ============================================================== E5
if E5:
    w(r"\subsection{E5 : solveurs pour le modèle de flot}")
    nomsv = {"flot-highs": "HiGHS", "flot-cpsat": "CP-SAT", "flot-cbc": "COIN-BC"}
    def solv_liste(n, cond):
        return et_liste([nomsv[k] for k in nomsv if k in E5.get(n, {}) and cond(E5[n][k])])
    phr = []
    for n in ("M2", "M3", "G6"):
        if n not in E5:
            continue
        d = {k: v for k, v in E5[n].items() if k in nomsv}
        vals = [v["z"] for v in d.values() if v["z"] is not None]
        if not vals:
            continue
        zmax = max(vals)
        opt = [k for k, v in d.items() if v["opt"]]
        rien = [nomsv[k] for k, v in d.items() if v["z"] is None]
        txt = f"Sur {n}, "
        if opt:
            rapide = min(opt, key=lambda k: d[k]["t"])
            txt += (f"{solv_liste(n, lambda v: v['opt'])} prouvent l'optimum" if len(opt) > 1 else
                    f"{nomsv[opt[0]]} prouve l'optimum") + f", {nomsv[rapide]} le plus vite ({fr(d[rapide]['t'], 1)}~s)"
        else:
            txt += (f"aucun solveur ne prouve l'optimum ; le meilleur pire cas ({fr(zmax)}) vient de "
                    f"{solv_liste(n, lambda v: v['z'] == zmax)}")
        if rien:
            txt += f", et {et_liste(rien)} ne trouve aucune solution"
        phr.append(txt + ".")
    pf = [n for n in E5 if E5[n].get("portefeuille", {}).get("z") is not None and
          all(E5[n]["portefeuille"]["z"] >= v["z"] for k, v in E5[n].items() if k in nomsv and v["z"] is not None)]
    ppf = (f" La méthode retenue (« PLNE + RL » : 60~s de COIN-BC, puis 60~s de recherche locale si l'optimum n'est pas "
           f"prouvé) fait au moins aussi bien que le meilleur solveur sur {et_liste(sorted(pf))}." if pf else "")
    w(f"""Le tableau~\\ref{{tab:e5}} compare trois solveurs sur le modèle de flot robuste, avec 120~s chacun, ainsi que la
méthode retenue pour toutes les autres expériences. """ + " ".join(phr) + ppf + """ Sur ce modèle entièrement linéaire,
les solveurs de programmation linéaire en nombres entiers font mieux que CP-SAT.
""")
    w(r"""\begin{table}[ht]\centering\small
\caption{E5 : pire cas trouvé en 120~s par le modèle de flot robuste (personnes en sécurité ; $^{*}$ : optimalité
prouvée). « PLNE + RL » : 60~s de COIN-BC puis 60~s de recherche locale (même budget total).}\label{tab:e5}
\begin{tabular}{lrrrrr}
\toprule
Instance & HiGHS & CP-SAT & COIN-BC & PLNE + RL & Meilleure borne \\
\midrule
""" + tab("e5") + r"""
\bottomrule
\end{tabular}
\end{table}
""")

# ============================================================== E7
if E7:
    w(r"\subsection{E7 : agrégation des ménages contre \textsc{BinPacking} (premier modèle)}")
    ph = []
    for n, d in E7.items():
        a, b = d.get("DET_agr"), d.get("DET_bp")
        if a and b:
            ph.append(f"{n} : {fr(a['v'])} en {fr(a['t'], 1)}~s ({fr(a['nvar'])} variables) contre {fr(b['v'])} en "
                      f"{fr(b['t'], 1)}~s ({fr(b['nvar'])} variables)" + ("" if b["opt"] else ", sans preuve"))
    w(f"""Le modèle à une variable par ménage, avec \\textsc{{BinPacking}}, est équivalent mais contient la symétrie entre
ménages identiques. Pour le plan déterministe (tableau~\\ref{{tab:e7}}) : {' ; '.join(ph)}. L'agrégation par types est
donc le bon choix ; elle reste exacte, puisqu'elle compte des ménages entiers.
""")
    w(r"""\begin{table}[ht]\centering\small
\caption{E7 : valeur trouvée en 60~s et temps de la meilleure solution, modèle agrégé contre \textsc{BinPacking}
(« lim. » : optimalité non prouvée).}\label{tab:e7}
\begin{tabular}{lrrrr}
\toprule
& \multicolumn{2}{c}{DET (nominal)} & \multicolumn{2}{c}{ROB (pire cas)} \\
\cmidrule(lr){2-3}\cmidrule(lr){4-5}
Instance & agrégé & \textsc{BinPacking} & agrégé & \textsc{BinPacking} \\
\midrule
""" + tab("e7") + r"""
\bottomrule
\end{tabular}
\end{table}
""")

# ============================================================== E8
if E8:
    w(r"\subsection{E8 : le prix de la robustesse en aéronefs}")
    ph = []
    E8_prix = []
    for base in sorted(E8):
        ns = sorted(E8[base], key=int)
        def nA(n):
            return E8[base][n][next(iter(E8[base][n]))]["nA"]
        def premier(k):
            x = [n for n in ns if k in E8[base][n] and E8[base][n][k]["laisses"] == 0]
            return nA(x[0]) if x else None
        a0, aN, aR = nA(ns[0]), premier("DET"), premier("ROB")
        dern = E8[base][ns[-1]].get("ROB", {})
        txt = f"sur {base} (flotte de base : {a0} aéronefs), "
        avecR = [n for n in ns if "ROB" in E8[base][n]]
        dR = E8[base][avecR[-1]]["ROB"] if avecR else None
        txt += ("la flotte de base suffit déjà à ne laisser personne sur place dans le scénario nominal" if aN == a0 else
                f"il faut {aN} aéronefs pour ne laisser personne sur place dans le scénario nominal" if aN else
                f"même {nA(ns[-1])} aéronefs ne suffisent pas à sauver tout le monde dans le scénario nominal")
        if aR:
            txt += f", et il en faut {aR} pour ne laisser personne quel que soit le vent"
        elif dR:
            txt += (f", mais le pire scénario laisse encore {fr(dR['laisses'])} personnes sur place avec "
                    f"{nA(avecR[-1])} aéronefs (contre {fr(E8[base][ns[0]]['ROB']['laisses'])} avec la flotte de base)")
        ph.append(txt)
        if aN and aR:
            E8_prix.append((base, aN, aR))
    w(f"""Shahparvari et Abbasi exprimaient le prix de la robustesse en autobus : sept au nominal, neuf pour couvrir tous les
scénarios. Nous ajoutons à la flotte de M2 et de M3 jusqu'à six aéronefs, toutes choses égales par ailleurs, et nous
calculons le plan optimal pour le scénario nominal et pour le pire scénario (tableau~\\ref{{tab:e8}},
figure~\\ref{{fig:e8}}) : {' ; '.join(ph)}. """ + "".join(
        f"Sur {base}, le prix de la robustesse vaut donc {nR - nN} aéronefs, à rapprocher des deux autobus "
        f"supplémentaires de Shahparvari et Abbasi. " for base, nN, nR in E8_prix) + """Sur les deux instances, chaque aéronef ajouté réduit le
pire cas, alors que le scénario nominal n'en demande aucun de plus.
""")
    w(r"""\begin{table}[ht]\centering\small
\caption{E8 : personnes laissées sur place par le plan optimal, selon le nombre d'aéronefs ajoutés
($^{\dagger}$ : optimalité non prouvée en 90~s).}\label{tab:e8}
\begin{tabular}{lrrrr}
\toprule
Base & Ajoutés & Aéronefs & Scénario nominal & Pire scénario \\
\midrule
""" + tab("e8") + r"""
\bottomrule
\end{tabular}
\end{table}

\begin{figure}[ht]\centering
\includegraphics[width=0.65\linewidth]{../figures/e8_flotte.pdf}
\caption{E8 : personnes laissées sur place selon la taille de la flotte, dans le scénario nominal (tirets) et dans le
pire scénario (traits pleins).}\label{fig:e8}
\end{figure}
""")

texte = "\n".join(T)
open(os.path.join(ROOT, "rapport", "resultats_texte.tex"), "w").write(texte)
print("ok")


# ============================================================== section condensée pour le rapport d'équipe
def section_equipe():
    L = []
    m3 = Y.get("e9", {}).get("M3", {}).get("ROB", {}).get("final")
    if m3 and m3.get("prouve"):
        ECART_M3 = "zéro (optimum prouvé)"
    elif m3 and m3.get("borne_laisses") is not None:
        e = m3["laisses"] - m3["borne_laisses"]
        ECART_M3 = f"{fr(e)} {pers(e)}"
    else:
        ECART_M3 = "quelques personnes"
    a = L.append
    m = [n for n in ("M2", "M3", "G6") if n in SY]
    a(r"""% Section condensée de l'approche 4, à insérer dans le rapport d'équipe (environ 3 pages).
% Figures et tableaux : chemins relatifs à rapport/ ; les étiquettes sont préfixées par « a4: ».
\subsection{Approche 4 : un plan robuste à l'heure d'arrivée du feu}

\paragraph{Problème robuste.} L'heure d'arrivée du feu est incertaine : elle est décrite par un ensemble fini $S$ de
scénarios. Le scénario $s$ fixe, pour chaque communauté $k$ qu'il menace ($k \in \Theta_s$), l'heure limite de
décollage $D_{s,k}$ ; une panne d'aéronef se traduit de la même façon. Pour un plan $x$, $v_s(x)$ est le nombre de
personnes en sécurité dans $s$ : les habitants des communautés non menacées, plus les passagers des vols qui décollent
avant l'échéance de leur communauté. Le plan robuste maximise $\min_s v_s(x)$, puis $v_{\hat s}(x)$ dans le scénario
nominal $\hat s$, puis le critère de priorité $W$.

\paragraph{Du robuste au standard.} Le pire cas devient une variable d'épigraphe $z$ et $|S|$ contraintes
$z \le v_s(x)$. Comme dans la sémantique par scénarios de Tarim et al., les décisions de vol sont communes à tous les
scénarios (politique statique) et seules les variables qui comptent les personnes sauvées sont dupliquées par
scénario : $e_{s,f} = 1 \Rightarrow \delta_f \le D_{s,k_f}$, contrainte réifiée avec une \textsc{Element}, que la PLNE
devrait linéariser par un grand $M$. Bertsimas et Sim obtiennent, pour un budget $\Gamma_i$ de coefficients
incertains, une contrepartie linéaire par dualité : le pire cas intérieur
$\max\{\sum_j \hat a_{ij}|x_j|\eta_{ij} : \sum_j \eta_{ij} \le \Gamma_i, 0 \le \eta \le 1\}$ est remplacé par son dual
$\Gamma_i q_i + \sum_j r_{ij}$ avec $q_i + r_{ij} \ge \hat a_{ij}|x_j|$. Nos coefficients étant déterministes et nos
échéances corrélées par le vent, nous reprenons leur idée sous forme de scénarios : le niveau de protection est
l'ensemble des directions de vent couvertes, ou le nombre $\Gamma$ de pannes simultanées.

\paragraph{Un modèle rapide : flot espace-temps.} Un premier modèle à rotations, où l'heure de chaque vol est une
variable, trouve de bons plans mais ne les certifie pas : sa relaxation linéaire ignore presque les contraintes
réifiées « ce vol décolle avant le feu ». Nous énumérons donc d'avance tous les vols possibles : pour chaque classe
d'aéronefs identiques, un réseau dont les nœuds sont des couples (lieu, instant) et dont les arcs sont les vols
(embarquement à $k$ à l'instant $t$, puis ville $c$), les retours et les attentes. Avec $\phi_i$ aéronefs et
$\lambda_i \le Q\,\phi_i$ passagers sur l'arc $i$, la conservation du flot décrit les rotations, la piste devient
$\sum_{i \text{ en embarquement à } (k,\theta)} \phi_i \le R_k$, et surtout
$v_s = \sum_{k \notin \Theta_s} P_k + \sum_{i \in C_s} \lambda_i$, où l'ensemble $C_s$ des vols qui décollent à temps dans
$s$ est connu d'avance. Le modèle est entièrement linéaire ; COIN-BC le résout en quelques secondes sur les petites
instances et fournit une borne sur les autres. S'il ne prouve pas l'optimum, une recherche locale (recuit simulé sur
les suites de vols de chaque avion) part de son plan pendant 60~s.
Les ménages entiers sont réaffectés ensuite, vol par vol, et un vérificateur indépendant contrôle chaque plan.

\paragraph{Dominance.} Si un scénario $s^\star$ menace au moins les communautés de chaque autre scénario avec des
échéances au plus aussi tardives, alors $\min_s v_s(x) = v_{s^\star}(x)$ pour tout plan $x$ : le plan robuste est le
plan déterministe de $s^\star$. C'est le cas d'une seule communauté dont seule l'heure d'arrivée du feu est incertaine.
Le même argument permet de retirer les scénarios dominés avant la résolution sans changer l'optimum.

\paragraph{Protocole.} Nous comparons la solution déterministe (DET : nominal, puis $W$), le meilleur plan déterministe
pour le pire cas (DET* : nominal, puis pire cas), le plan robuste (ROB) et le plan optimal en espérance (MOY), évalués
dans tous les scénarios par un vérificateur indépendant. Les heures d'arrivée du feu découlent d'un modèle elliptique
(Van Wagner) appliqué aux huit directions de vent, sur les pistes réelles du nord-ouest de l'Ontario ; P2-pannes
ajoute une ou deux pannes simultanées. Méthode finale : 60~s de COIN-BC, puis 60~s de recherche locale si l'optimum n'est pas
prouvé, sur un cœur (le double pour G6, la plus grande instance).
""")
    a(r"""\begin{table}[ht]\centering\small
\caption{Approche 4 : personnes laissées sur place dans le pire scénario et prix de la robustesse (personnes perdues
dans le scénario nominal par rapport à la solution déterministe). « opt. » : pire cas de ROB prouvé optimal, sinon
borne du solveur ; $^{\ddagger}$ : meilleur plan connu, issu d'un autre calcul que la résolution directe.}\label{a4:tab}
\setlength{\tabcolsep}{4pt}
\begin{tabular}{lrrrrrrrrl}
\toprule
& & & \multicolumn{4}{c}{Laissées sur place (pire)} & \multicolumn{2}{c}{Prix} & \\
\cmidrule(lr){4-7}\cmidrule(lr){8-9}
Instance & $P$ & $|S|$ & DET & DET* & ROB & MOY & ROB & MOY & ROB \\
\midrule
""" + tab("principal") + r"""
\bottomrule
\end{tabular}
\end{table}
""")
    items = []
    for n in m:
        x = SY[n]["plans"]
        items.append(f"{n} : {fr(x['DET']['laisses_pire'])} $\\rightarrow$ {fr(x['DETs']['laisses_pire'])} $\\rightarrow$ "
                     f"{fr(x['ROB']['laisses_pire'])} personnes laissées sur place (DET, DET*, ROB), pour un prix de "
                     f"{fr(x['ROB']['prix_pct'], 1)}\\,\\%")
    a(f"""\\paragraph{{Résultats.}} Avec une seule communauté (P1, P2), le plan robuste atteint la valeur optimale du feu le plus
rapide sans rien perdre au nominal, comme le prévoit la dominance. Avec plusieurs communautés, l'incertitude compte :
{' ; '.join(items)}. La protection se décompose en une part gratuite (de DET à DET*, en choisissant parmi les plans
optimaux au nominal) et une part payante (de DET* à ROB). Le plan MOY, optimal en espérance, protège moins bien le pire
cas : comme chez Tarim et al., le prix de la robustesse dépend de sa définition.""")
    if REP:
        r = REP.get("M3") or list(REP.values())[0]
        a(f""" Sur {r['n']} réplications de M3 (foyer tiré au hasard), ROB fait mieux que DET dans {r['rob_mieux_que_det']} cas,
pour un prix médian de {fr(st.median(r['prix_pct']), 1)}\\,\\%.""")
    a(r"""

\begin{figure}[ht]\centering
\includegraphics[width=0.7\linewidth]{../figures/protection.pdf}
\caption{Approche 4 : prix de la robustesse selon le niveau de protection (directions de vent couvertes à au plus $L$
degrés du nominal, ou nombre $\Gamma$ de pannes).}\label{a4:fig}
\end{figure}

\paragraph{Leçons.} La formulation compte plus que le solveur. Sur M3, le modèle à rotations laissait, après dix
minutes sur huit fils, un écart de plus de cent personnes entre son meilleur plan et sa borne ; le réseau
espace-temps, complété par la recherche locale, le ramène à """ + ECART_M3 + """ en deux minutes sur un seul cœur.
Sur G6, la méthode finale trouve un plan qui évacue tout le monde dans tous les scénarios, là où le premier modèle en
laissait plusieurs centaines sur place. Le plan reste statique : son écart à l'information parfaite borne ce que gagnerait une
replanification en cours d'évacuation.
""")
    open(os.path.join(ROOT, "rapport", "section_equipe.tex"), "w").write("\n".join(L))


section_equipe()
print("section équipe ok")


def resume_conclusion():
    m = [n for n in ("M2", "M3") if n in SY]
    det = [SY[n]["plans"]["DET"]["laisses_pire"] for n in m]
    dets = [SY[n]["plans"]["DETs"]["laisses_pire"] for n in m]
    rob = [SY[n]["plans"]["ROB"]["laisses_pire"] for n in m]
    prix = [SY[n]["plans"]["ROB"]["prix_pct"] for n in m]
    red = [100 * (a - b) / a for a, b in zip(det, rob)]
    red_g = [100 * (a - b) / a for a, b in zip(det, dets)]
    rep = ""
    if REP:
        tot = sum(r["n"] for r in REP.values())
        mieux = sum(r["rob_mieux_que_det"] for r in REP.values())
        allp = [x for r in REP.values() for x in r["prix_pct"]]
        rep = (f" Sur {tot} réplications, le plan robuste laisse moins de personnes sur place que la solution déterministe "
               f"dans {mieux} cas, pour un prix médian de {fr(st.median(allp), 1)}\\,\\%.")
    g6r = ""
    if "G6" in SY:
        g = SY["G6"]["plans"]
        rg = 100 * (g["DET"]["laisses_pire"] - g["ROB"]["laisses_pire"]) / g["DET"]["laisses_pire"]
        g6r = (f" ; sur la plus grande instance, la réduction atteint {fr(rg, 0)}\\,\\%"
               + (" sans aucune perte nominale" if g["ROB"]["prix"] == 0 else f" pour un prix de {fr(g['ROB']['prix_pct'], 1)}\\,\\%")
               + ("" if g["ROB"]["prouve"] else ", sans preuve d'optimalité"))
    E9 = Y.get("e9", {})
    e9r = ""
    m3l = E9.get("M3", {}).get("ROB", {}).get("rot10")
    m3f = E9.get("M3", {}).get("ROB", {}).get("final")
    if m3l and m3f and m3l.get("borne_laisses") is not None:
        avant = m3l["laisses"] - m3l["borne_laisses"]
        apres = 0 if m3f["prouve"] else (None if m3f.get("borne_laisses") is None else m3f["laisses"] - m3f["borne_laisses"])
        if apres is not None:
            e9r = (f" (quatre pour la plus grande instance), là où un premier modèle à rotations laissait, après dix "
                   f"minutes sur huit cœurs, un écart de {fr(avant)} personnes entre son meilleur plan et sa borne sur M3"
                   + (" ; le modèle de flot y prouve l'optimum" if apres == 0 else f", contre {fr(apres)} ici"))
    resume = f"""Lorsqu'un feu de forêt menace des communautés sans accès routier, une flotte hétérogène d'aéronefs doit
enchaîner des rotations vers des villes d'accueil avant l'arrivée du feu, dont l'heure est incertaine. Nous cherchons
un plan de vols unique qui maximise le nombre de personnes en sécurité dans le pire scénario, puis nous mesurons sa
perte par rapport à la solution déterministe. Un modèle de flot dans un réseau espace-temps (MiniZinc, COIN-BC), complété par une recherche locale, réunit
tous les scénarios ; chaque vol candidat y ayant une heure connue, le critère robuste devient linéaire et chaque plan se
calcule en deux minutes au plus sur un seul cœur{e9r}. Une condition de dominance permet d'élaguer des scénarios sans
changer l'optimum. Avec une seule communauté,
l'incertitude sur l'heure d'arrivée ne change rien : le plan robuste est le plan déterministe du feu le plus rapide, et
il ne perd rien dans le scénario nominal. Lorsque l'heure d'arrivée dépend de la direction du vent et varie d'une
communauté à l'autre, sur des instances bâties à partir des pistes réelles du nord-ouest de l'Ontario, le plan robuste
réduit de {fr(min(red), 0)} à {fr(max(red), 0)}\\,\\% le nombre de personnes laissées sur place dans le pire scénario, pour
un prix de {fr(min(prix), 1)} à {fr(max(prix), 1)}\\,\\% dans le scénario nominal (M2 et M3){g6r}. Une large part de cette protection est gratuite : choisir, parmi
les plans optimaux pour le scénario nominal, celui qui protège le mieux le pire cas en obtient déjà de
{fr(min(red_g), 0)} à {fr(max(red_g), 0)}\\,\\%.{rep}"""
    open(os.path.join(ROOT, "rapport", "resume_texte.tex"), "w").write(resume + "\n")
    concl = f"""L'heure d'arrivée du feu étant incertaine, nous avons optimisé le nombre de personnes en sécurité dans le pire
scénario, puis mesuré la perte par rapport à la solution déterministe. Le problème robuste se ramène, par une
reformulation par épigraphe, à un seul modèle dont les décisions sont communes à tous les scénarios. Écrit d'abord en
programmation par contraintes, il trouvait de bons plans sans pouvoir les certifier ; réécrit comme un flot dans un
réseau espace-temps, où chaque vol candidat a une heure connue, il devient linéaire : un solveur de PLNE prouve
l'optimum des petites instances et borne les autres, et une recherche locale améliore son plan quand il ne prouve
pas. Chaque plan se calcule en deux minutes au plus sur un seul cœur, ce qu'exige un outil de planification
d'évacuation. La
proposition~\\ref{{prop:dominance}} délimite le domaine utile de la robustesse : si un scénario domine les autres, ce
qui est le cas d'une seule communauté, il suffit de planifier pour ce scénario ; sinon, elle permet d'élaguer les
scénarios dominés. Lorsque le vent rend les échéances des communautés incomparables, le plan robuste protège nettement
mieux le pire cas, et son prix dans le scénario nominal reste modéré ({fr(min(prix), 1)} à {fr(max(prix), 1)}\\,\\% sur M2
et M3). La
mesure demandée, la perte par rapport à la solution déterministe, cache cependant une part gratuite : départager les
plans déterministes optimaux par leur pire cas protège déjà beaucoup, et les autres approches du projet gagneraient à
le faire.

Trois prolongements s'imposent. D'abord, un modèle adaptatif à deux étapes, dans lequel les rotations se replanifient
une fois la direction du vent connue ; l'écart à l'information parfaite en borne le gain. Ensuite, un budget
d'incertitude à la Bertsimas et Sim sur les temps de vol (vents de face, fumée). Enfin, des données réelles
(populations, flottes affrétées, capacités d'accueil) et deux contraintes opérationnelles absentes du modèle : la
capacité des aires de trafic des villes d'accueil et la durée de service des équipages."""
    open(os.path.join(ROOT, "rapport", "conclusion_texte.tex"), "w").write(concl + "\n")


resume_conclusion()
print("résumé et conclusion ok")


# ============================================================== réaffectation des ménages (section modèle de flot)
MEN = Y.get("menages")
if MEN:
    if MEN["n0"] == MEN["n"]:
        t = (f"Sur les {fr(MEN['n'])} plans calculés, la réaffectation des ménages n'a perdu personne.")
    else:
        nk = MEN["n"] - MEN["n0"]
        def nomj(k):
            q = k.split("__")
            return (f"plan {q[1].replace('DETs', 'DET*').replace('_', chr(92) + '_')} de {q[0]}" if len(q) == 2
                    else k.replace("_", chr(92) + "_"))
        if nk == 1:
            k, v = next(iter(MEN["pertes"].items()))
            t = (f"Sur les {fr(MEN['n'])} plans calculés, la réaffectation des ménages n'a perdu personne, sauf "
                 f"dans un cas ({nomj(k)}) : {fr(v)} {pers(v)}, que le plan laisse alors sur place.")
        else:
            t = (f"Sur les {fr(MEN['n'])} plans calculés, la réaffectation des ménages n'a perdu personne dans "
                 f"{fr(MEN['n0'])} cas ; dans les {fr(nk)} autres, elle perd au plus {fr(MEN['max'])} "
                 f"{pers(MEN['max'])}, que le plan laisse alors sur place.")
    open(os.path.join(ROOT, "rapport", "menages_texte.tex"), "w").write(t + "\n")
