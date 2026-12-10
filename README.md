# Évacuation aérienne robuste à l'heure d'arrivée du feu (IFT-7020, approche 4)

L'heure d'arrivée du feu est incertaine. On optimise le même objectif que le modèle déterministe
(personnes en sécurité, puis priorité médicale) dans le **pire scénario**, puis on mesure la perte
par rapport à la solution déterministe (prix de la robustesse).

**Méthode finale.** Un modèle de flot dans un réseau espace-temps (`modeles/evac_flot.mzn`, PLNE,
COIN-BC) donne un plan, une borne et la preuve d'optimalité sur les petites instances. S'il ne prouve
pas l'optimum, une recherche locale (`scripts/heuristique.py`) améliore son plan. Chaque plan est
ensuite contrôlé par un vérificateur indépendant. Il faut deux minutes au plus par plan sur un cœur
(quatre pour G6).

## Lancer la campagne complète (environ 20 à 30 min sur un portable récent)

**Windows (cmd).** Double-cliquer sur `lancer_windows.bat`. Si MiniZinc n'est pas installé dans
`C:\Program Files\MiniZinc\`, faire d'abord `set "MINIZINC=C:\chemin\vers\minizinc.exe"`.
Ne pas cliquer dans la fenêtre pendant le calcul. Si on la ferme, une relance reprend là où le
calcul s'était arrêté. Le script lance (cœurs logiques / 2 − 1) calculs en parallèle : au-delà, la
recherche locale manque de temps de calcul. `relancer_windows.bat` ne recalcule que les plans non
prouvés optimaux et l'expérience E5.

**Linux, macOS.** `MINIZINC=/chemin/vers/minizinc ./lancer_tout.sh`. Le script lance aussi
l'analyse et compile le rapport.

**Régénérer le rapport à partir des résultats** (Python avec matplotlib, et LaTeX) :

```bash
cd scripts && python analyse.py && python gen_texte.py
cd ../rapport && pdflatex rapport_approche4.tex && pdflatex rapport_approche4.tex
```

Prérequis : MiniZinc 2.9 ou plus récent avec COIN-BC, HiGHS et CP-SAT (inclus dans le paquet
MiniZinc IDE), Python 3.9 ou plus récent avec matplotlib. Sous Windows, faire `set PYTHONUTF8=1`
avant toute commande Python lancée à la main (les .bat le font).

## Contenu

| Élément | Rôle |
|---|---|
| `instances/*.json` | Banc d'essai : P1, P2, P2pannes, M2, M3, G6 ; M3d16 (16 directions, E4) ; réplications M2r1–6, M3r1–6 ; flottes M2f0–6, M3f0–6 |
| `scripts/gen_instances.py` | Génère les instances : aéroports réels (OurAirports, `data/`), ménages, flotte, scénarios de feu (ellipse de Van Wagner), pannes, probabilités ; élagage des scénarios dominés |
| `modeles/evac_flot.mzn` | **Modèle final** : flot espace-temps (un vol candidat par créneau de 10 min ; le solveur choisit lesquels effectuer) |
| `scripts/flot.py` | Construit le réseau, appelle le solveur, décompose le flot en rotations et réaffecte des ménages entiers |
| `scripts/heuristique.py` | Recherche locale : recuits simulés de 20 s sur les suites de vols de chaque aéronef, puis descente |
| `modeles/evac_robuste.mzn` | Premier modèle (programmation par contraintes à rotations, `cumulative`), utilisé pour E7 et E9 |
| `modeles/evac_binpacking.mzn` | Variante du premier modèle avec `bin_packing_load` (E7) |
| `scripts/solveur.py` | Appel de MiniZinc et **vérificateur indépendant** (`verifier`, `evaluer`) |
| `scripts/experiences.py` | Protocole E1 à E9 ; un fichier JSON par plan dans `resultats/final/` ; reprenable |
| `scripts/verifier_tout.py` | Revérifie tous les plans enregistrés |
| `scripts/analyse.py`, `scripts/gen_texte.py` | Tableaux, figures et paragraphes chiffrés du rapport (aucun chiffre recopié à la main) |
| `resultats/final/` | Résultats de la campagne présentée dans le rapport (`machine_*.json` : machine et versions) |
| `resultats/premier_modele/` | Résultats du premier modèle utilisés par le tableau E9 (60 s sur 1 cœur ; 10 min sur 8 fils) |
| `resultats/echecs_highs.json` | Les 8 plans sur 92 pour lesquels HiGHS n'a rien trouvé en 90 s (raison du choix de COIN-BC) |
| `rapport/rapport_approche4.tex` | Rapport complet de l'approche 4 |
| `rapport/section_equipe.tex` | Version condensée (2 pages) pour le rapport d'équipe |

## Réutiliser le code dans une autre approche

- **Instances** : un JSON par instance. Champs principaux : `communautes` (pop, piste),
  `hotes` (lits), `avions` (Q, dispo), `types` (ménages : communauté `k` à partir de 1, taille,
  priorité, nombre `n`), `g`, `u`, `t0`, `tKC`, `tCK` (temps en unités de 10 min), `Rk`, `B`,
  `compat`, `H`, `scenarios` (menace, échéances `D[a][k]`, probabilité `p`), `nominal`.
  Le cas déterministe est le scénario `nominal`.
- **Vérificateur** : `solveur.verifier(inst, sol)` contrôle toutes les contraintes et
  `solveur.evaluer(inst, sol)` calcule les personnes en sécurité par scénario, le pire cas, l'espérance
  et W. Format de `sol` : `x[a][r]` (rotation utilisée), `kap[a][r]` (communauté, à partir de 1),
  `gam[a][r]` (ville, à partir de 1), `sig[a][r]` (début d'embarquement), `y[a][r][t]` (nombre de
  ménages du type t dans la rotation). Passer vos solutions par ce vérificateur rend les approches
  comparables.

## Plans comparés (approche 4)

| Plan | Scénarios du modèle | Critères (ordre lexicographique) |
|---|---|---|
| DET | nominal | nominal, puis W |
| DET* | non dominés + nominal | nominal, puis pire cas, puis W |
| ROB | non dominés + nominal | pire cas, puis nominal, puis W |
| MOY | tous | espérance |
| ROB_L45 / L90 / L135 | directions à ≤ L° du nominal | pire cas, puis nominal |
| ROB_G1 | pannes simples seulement | pire cas, puis nominal |
| WS_s | s seul | v_s (information parfaite) |

## Hypothèses (à remplacer par des données réelles si l'équipe en dispose)

Populations, loi des tailles de ménage, 15 % de ménages prioritaires, flotte, capacités d'hébergement,
foyer au centre des communautés, vitesse de tête de 5 km/h, rapport longueur/largeur de 1,5, marge
d'une heure, probabilités (vents d'ouest dominants ; 0,25/0,5/0,25 pour l'heure d'arrivée ; 0,70 sans
panne). Elles sont regroupées en tête de `scripts/gen_instances.py`.

## Approche 2 (Abderrahmane El Felsoufi) : PLNE exacte sur réseau espace-temps

Réseau espace-temps **par aéronef**, **ménages entiers** dans le modèle, deux phases (max personnes en sécurité, puis
min W avec les poids de priorité). La phase 1 se fait sur le réseau réduit (même optimum de v), la phase 2 sur le
réseau complet (vols tardifs et communautés non menacées permis : ils font baisser W), en partant du meilleur plan
entre celui de la phase 1 et le glouton de l'approche 3. Solveur : HiGHS via `pip install highspy` (et `ortools` pour
le glouton). Chaque plan passe par `solveur.evaluer`. Attention : le champ `nominal` des instances commence à 0.

| Fichier | Rôle |
|---|---|
| `scripts/a2_plne.py` | Le modèle : `python a2_plne.py M2` ; options `--menages types/individuels/personnes`, `--reduit`, `--un-reseau`, `--union` (stress), `--sym`, `--coupes`, `--relaxation`, `--limite` |
| `scripts/a2_serie.py` | Crée la série synthétique S05 ... S40 dans `instances/` (utilisable par les quatre approches) |
| `scripts/a2_experiences.py` | Campagne : A (6 instances), R (réplications), N (réseau), B (bin packing), L (relaxation), U (stress), S (série) |
| `scripts/a2_figures.py` | Tableaux `rapport/tableaux/a2_*.tex` (à copier dans `2_template_rapport_equipe/figures/`) et résumé chiffré |
| `resultats/a2/` | Résultats de la campagne du 9 décembre (120 s par plan, 2 cœurs, 7 Go) et plans vérifiés |

Relancer (environ 2 h sur 2 cœurs ; plus rapide avec plus de cœurs en lançant les expériences dans des terminaux séparés) :
```
cd scripts
pip install highspy ortools matplotlib
python a2_serie.py
python a2_experiences.py --exp A R N L      # terminal 1
python a2_experiences.py --exp B U S        # terminal 2
python a2_figures.py
```
Les CSV existants sont repris : supprimer `resultats/a2/a2_*.csv` pour tout refaire. S30 en stress demande plus de
7 Go de mémoire.


## Approche 1 (Aicha Laribia) : programmation par contraintes (MiniZinc, Chuffed)

Modèles dans `modeles/approche1/`, scripts `scripts/ppc.py`, `scripts/lancer_approche1.sh`, `scripts/ppc_analyse.py`, résultats dans `resultats/approche1/`. Mode d'emploi complet : `README_approche1.md`.
