#!/usr/bin/env python3
"""Recherche locale (recuit simulé) sur les séquences de vols de chaque aéronef.

Un plan est une liste, par aéronef, de vols (communauté k, ville d'accueil c). Le calendrier en découle :
chaque vol embarque au plus tôt, en respectant l'aire de trafic (au plus R_k embarquements simultanés à k),
l'enchaînement des temps de vol et l'horizon. Les passagers sont affectés dans l'ordre des décollages, dans
la limite des sièges, des habitants restants et des lits de la ville d'accueil ; un vol qui ne sauve personne
dans les scénarios du modèle ne prend personne. Les critères (pire cas, nominal, espérance) sont ceux du
modèle de flot, sur les mêmes scénarios. Les ménages entiers sont affectés ensuite (flot.menages) et le plan
est contrôlé par le vérificateur indépendant (solveur.evaluer).

Cette recherche ne fournit pas de borne : la borne vient du modèle de flot (PLNE).
"""
import heapq, math, os, random, time
import flot
from solveur import evaluer


class Probleme:
    def __init__(self, inst, sel, prim, sec):
        self.inst, self.sel, self.prim, self.sec = inst, list(sel), prim, sec
        A, K, C = len(inst["avions"]), len(inst["communautes"]), len(inst["hotes"])
        self.A, self.K, self.C, self.H = A, K, C, inst["H"]
        self.Pk = [c["pop"] for c in inst["communautes"]]
        S = inst["scenarios"]
        self.men = [S[s]["menace"] for s in self.sel]
        self.D = [S[s]["D"] for s in self.sel]
        self.safe0 = [sum(self.Pk[k] for k in range(K) if not m[k]) for m in self.men]
        ps = [S[s]["p"] for s in self.sel]
        self.pw = [p / sum(ps) for p in ps]
        self.inom = self.sel.index(inst["nominal"]) if inst["nominal"] in self.sel else None
        menacees = sorted(set(k for m in self.men for k in range(K) if m[k]))
        # communautés utiles pour chaque aéronef (compatibles et menacées dans au moins un scénario du modèle)
        self.kutiles = [[k for k in menacees if inst["compat"][a][k]] for a in range(A)]
        self.Q = [av["Q"] for av in inst["avions"]]
        self.P = sum(self.Pk)
        # pour chaque (aéronef, communauté) : scénarios où elle est menacée, avec leur échéance
        self.cible = [[[(s, self.D[s][a][k]) for s in range(len(self.sel)) if self.men[s][k]] for k in range(K)]
                      for a in range(A)]

    # ---------------------------------------------------------------- calendrier et passagers
    def simuler(self, seqs):
        inst, H = self.inst, self.H
        g, u, tKC, tCK = inst["g"], inst["u"], inst["tKC"], inst["tCK"]
        occ = [[0] * (H + 12) for _ in range(self.K)]
        tas = []
        for a, sq in enumerate(seqs):
            if sq:
                heapq.heappush(tas, (inst["avions"][a]["dispo"] + inst["t0"][a][sq[0][0]], a, 0))
        vols = []
        long_ = [0] * self.A
        while tas:
            pret, a, i = heapq.heappop(tas)
            k, c = seqs[a][i]
            ga, R = g[a], inst["Rk"][k]
            t = pret
            o = occ[k]
            while t + ga <= H and max(o[t:t + ga]) >= R:
                t += 1
            if t + ga > H or i >= inst["maxR"][a]:
                continue
            for x in range(t, t + ga):
                o[x] += 1
            vols.append((t + ga, a, i, k, c, t))
            long_[a] = i + 1
            if i + 1 < len(seqs[a]):
                k2 = seqs[a][i + 1][0]
                heapq.heappush(tas, (t + ga + tKC[a][k][c] + u[a] + tCK[a][c][k2], a, i + 1))
        vols.sort()
        remk, remc = list(self.Pk), list(inst["B"])
        v = list(self.safe0)
        charges = []
        cible = self.cible
        for dep, a, i, k, c, t in vols:
            compte = [s for s, Dd in cible[a][k] if dep <= Dd]
            L = min(self.Q[a], remk[k], remc[c]) if compte else 0
            remk[k] -= L
            remc[c] -= L
            for s in compte:
                v[s] += L
            charges.append((a, i, k, c, t, L))
        return v, charges, long_

    def criteres(self, v):
        def crit(cr):
            if cr == 1:
                return min(v)
            if cr == 2:
                return v[self.inom]
            if cr == 3:
                return sum(p * x for p, x in zip(self.pw, v))
            return 0
        return crit(self.prim), crit(self.sec)

    def score(self, v):
        p, s = self.criteres(v)
        if self.prim == 1 and len(v) > 1:
            # pire cas : on valorise aussi les scénarios suivants (ordre croissant, poids décroissants), ce qui
            # guide la recherche quand plusieurs scénarios sont à égalité au pire
            w = sorted(v)
            return p + 0.01 * s + sum(x * 0.1 ** (i + 1) for i, x in enumerate(w[1:]))
        return p + 0.01 * s + 0.001 * sum(v)

    # ---------------------------------------------------------------- voisinages
    def voisin(self, seqs, rng):
        A, C = self.A, self.C
        nv = list(seqs)                       # copie à la demande : seules les séquences modifiées sont copiées
        a = rng.randrange(A)
        if not self.kutiles[a]:
            return nv
        sq = nv[a] = list(seqs[a])
        m = rng.random()
        if not sq or m < 0.12:                                  # insérer un vol
            if len(sq) < self.inst["maxR"][a]:
                sq.insert(rng.randrange(len(sq) + 1), (rng.choice(self.kutiles[a]), rng.randrange(C)))
        elif m < 0.22:                                          # retirer un vol
            sq.pop(rng.randrange(len(sq)))
        elif m < 0.45:                                          # changer de communauté
            i = rng.randrange(len(sq))
            sq[i] = (rng.choice(self.kutiles[a]), sq[i][1])
        elif m < 0.68:                                          # changer de ville d'accueil
            i = rng.randrange(len(sq))
            sq[i] = (sq[i][0], rng.randrange(C))
        elif m < 0.80:                                          # échanger deux vols du même aéronef
            if len(sq) >= 2:
                i, j = rng.sample(range(len(sq)), 2)
                sq[i], sq[j] = sq[j], sq[i]
        elif m < 0.90:                                          # échanger avec un autre aéronef
            b = rng.randrange(A)
            if b != a and nv[b]:
                i, j = rng.randrange(len(sq)), rng.randrange(len(nv[b]))
                if sq[i][0] in self.kutiles[b] and nv[b][j][0] in self.kutiles[a]:
                    nv[b] = list(nv[b])
                    sq[i], nv[b][j] = nv[b][j], sq[i]
        else:                                                   # déplacer un vol vers un autre aéronef
            b = rng.randrange(A)
            i = rng.randrange(len(sq))
            if b != a and sq[i][0] in self.kutiles[b] and len(nv[b]) < self.inst["maxR"][b]:
                nv[b] = list(nv[b])
                nv[b].insert(rng.randrange(len(nv[b]) + 1), sq.pop(i))
        return nv

    # ---------------------------------------------------------------- recuit simulé
    def recuit(self, seqs, duree, graine=0, T0=None, cycles=None):
        rng = random.Random(graine)
        cur = [list(s) for s in seqs]
        vc, _, lg = self.simuler(cur)
        cur = [s[:lg[a]] for a, s in enumerate(cur)]
        sc = self.score(vc)
        best, bsc, bcrit = cur, sc, self.criteres(vc)
        T0, Tf = (T0 or max(1.0, 0.01 * self.P)), 0.05
        t0 = time.time()
        it = acc = 0
        dernier = t0
        cycles = cycles or int(os.environ.get("RL_CYCLES", "1"))
        Lc = duree / cycles
        cyc = 0
        while True:
            el = time.time() - t0
            if el >= duree:
                break
            if int(el // Lc) > cyc:                             # fin de cycle : descente, puis on réchauffe
                cyc = int(el // Lc)
                d, dcrit = self.descente(best, t0 + duree)
                vd, _, _ = self.simuler(d)
                if dcrit > bcrit or (dcrit == bcrit and self.score(vd) > bsc):
                    best, bcrit, bsc = d, dcrit, self.score(vd)
                cur, sc = [list(s) for s in best], bsc
            T = T0 * (Tf / T0) ** ((el % Lc) / Lc)
            nv = self.voisin(cur, rng)
            v, _, lg = self.simuler(nv)
            s2 = self.score(v)
            it += 1
            if s2 >= sc or rng.random() < math.exp((s2 - sc) / T):
                cur, sc = [s[:lg[a]] for a, s in enumerate(nv)], s2
                acc += 1
                cr = self.criteres(v)
                if cr > bcrit or (cr == bcrit and s2 > bsc):
                    best, bsc, bcrit = cur, s2, cr
                    dernier = time.time()
            elif time.time() - dernier > duree / 5:            # stagnation : on repart du meilleur
                cur, sc = [list(s) for s in best], bsc
                dernier = time.time()
        d, dcrit = self.descente(best, time.time() + max(2.0, 0.1 * duree))
        vd, _, _ = self.simuler(d)
        if dcrit > bcrit or (dcrit == bcrit and self.score(vd) > bsc):
            best, bcrit = d, dcrit
        return best, bcrit, dict(iterations=it, acceptes=acc)

    def voisinage_complet(self, seqs):
        """Tous les voisins simples : changer la communauté ou la ville d'un vol, insérer, retirer, échanger
        deux vols (même aéronef ou deux aéronefs), déplacer un vol vers un autre aéronef."""
        A, C = self.A, self.C
        for a in range(A):
            sq = seqs[a]
            for i in range(len(sq)):
                for k in self.kutiles[a]:
                    for c in range(C):
                        if (k, c) != sq[i]:
                            nv = list(seqs); nv[a] = sq[:i] + [(k, c)] + sq[i + 1:]; yield nv
                nv = list(seqs); nv[a] = sq[:i] + sq[i + 1:]; yield nv
                for j in range(i + 1, len(sq)):
                    s2 = list(sq); s2[i], s2[j] = s2[j], s2[i]
                    nv = list(seqs); nv[a] = s2; yield nv
                for b in range(A):
                    if b == a or sq[i][0] not in self.kutiles[b]:
                        continue
                    for j in range(len(seqs[b]) + 1):
                        if len(seqs[b]) < self.inst["maxR"][b]:
                            nv = list(seqs); nv[a] = sq[:i] + sq[i + 1:]
                            nv[b] = seqs[b][:j] + [sq[i]] + seqs[b][j:]; yield nv
                        if j < len(seqs[b]) and b > a and seqs[b][j][0] in self.kutiles[a]:
                            nv = list(seqs); s1 = list(sq); s2 = list(seqs[b])
                            s1[i], s2[j] = s2[j], s1[i]; nv[a], nv[b] = s1, s2; yield nv
            if len(sq) < self.inst["maxR"][a]:
                for i in range(len(sq) + 1):
                    for k in self.kutiles[a]:
                        for c in range(C):
                            nv = list(seqs); nv[a] = sq[:i] + [(k, c)] + sq[i:]; yield nv

    def descente(self, seqs, fin):
        """Descente (première amélioration) jusqu'à un optimum local du voisinage complet, ou jusqu'à fin."""
        v, _, lg = self.simuler(seqs)
        cur = [s[:lg[a]] for a, s in enumerate(seqs)]
        cle = (self.criteres(v), self.score(v))
        ameliore = True
        while ameliore and time.time() < fin:
            ameliore = False
            for nv in self.voisinage_complet(cur):
                v2, _, lg2 = self.simuler(nv)
                c2 = (self.criteres(v2), self.score(v2))
                if c2 > cle:
                    cur, cle, ameliore = [s[:lg2[a]] for a, s in enumerate(nv)], c2, True
                    break
                if time.time() >= fin:
                    break
        return cur, cle[0]

    def vers_plan(self, seqs):
        v, charges, _ = self.simuler(seqs)
        rot = {a: [] for a in range(self.A)}
        for a, i, k, c, t, L in sorted(charges, key=lambda x: (x[0], x[1])):
            rot[a].append(dict(k=k, c=c, t=t, L=L))
        sol, perte = flot.menages(self.inst, rot)
        return sol, perte


def seqs_depuis_plan(inst, sol):
    A = len(inst["avions"])
    return [[(sol["kap"][a][r] - 1, sol["gam"][a][r] - 1) for r in range(len(sol["x"][a])) if sol["x"][a][r]]
            for a in range(A)]


DUREE_RECUIT = 20     # s : plusieurs recuits indépendants de 20 s font mieux qu'un seul long (M3 : 6 graines sur 6)


def ameliorer(inst, sel, prim, sec, sol_depart, duree, graine=0, T0=None):
    """Recuits simulés indépendants (environ 20 s chacun, graines différentes) à partir d'un plan (ou de rien),
    chacun suivi d'une descente dans le voisinage complet ; retourne le meilleur plan vérifié."""
    pb = Probleme(inst, sel, prim, sec)
    seqs = seqs_depuis_plan(inst, sol_depart) if sol_depart else [[] for _ in range(pb.A)]
    t = time.time()
    n = max(1, int(round(duree / DUREE_RECUIT)))
    meilleur, crit_b, it = None, None, 0
    for i in range(n):
        reste = duree - (time.time() - t)
        if reste < 1:
            break
        b, crit, st = pb.recuit(seqs, reste / (n - i), graine + i, T0)
        it += st["iterations"]
        if meilleur is None or crit > crit_b:
            meilleur, crit_b = b, crit
    sol, perte = pb.vers_plan(meilleur)
    ev = evaluer(inst, sol)
    st = dict(temps=round(time.time() - t, 2), recuits=n, iterations=it, criteres_personnes=crit_b, perte_menages=perte)
    return sol, ev, st
