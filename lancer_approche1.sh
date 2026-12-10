#!/usr/bin/env bash
# Approche 1 (programmation par contraintes, MiniZinc) : campagne complète.
#   A1 : compteurs + cumulative, recherche dédiée, Chuffed, phases 1 et 2 (modèle retenu)
#   A2 : une variable par ménage + bin_packing_load (variante de la proposition), Chuffed, phases 1 et 2
#   A3 : recherche par défaut du solveur (compteurs), Chuffed, phase 1
#   A4 : Gecode au lieu de Chuffed (compteurs, recherche dédiée), phase 1
#   A5 : contraintes globales décomposées (bibliothèque std), Chuffed, phase 1
# Usage : MINIZINC=/chemin/vers/bin/minizinc ./lancer_approche1.sh [jobs]   (défaut : 2 calculs en parallèle)
# Durée : environ 20 min sur 2 cœurs (40 min de calcul cumulé). Chaque résolution : 1 fil, 60 s par phase.
set -euo pipefail
: "${MINIZINC:?Définis MINIZINC=/chemin/vers/bin/minizinc}"
export MINIZINC
J=${1:-2}
INST="P1 P2 P2pannes M2 M3 G6"
RACINE="$(cd "$(dirname "$0")" && pwd)"
cd "$RACINE"
python3 ppc_machine.py > /dev/null
{
for i in $INST; do echo "$i --rep compteurs --recherche dedie --solveur chuffed --t1 60 --t2 60"; done
for i in $INST; do echo "$i --rep bp --recherche dedie --solveur chuffed --t1 60 --t2 60"; done
for i in $INST; do echo "$i --rep compteurs --recherche libre --solveur chuffed --t1 60 --sans-phase2"; done
for i in $INST; do echo "$i --rep compteurs --recherche dedie --solveur gecode --t1 60 --sans-phase2"; done
for i in $INST; do echo "$i --rep compteurs --recherche dedie --solveur chuffed --decomp --t1 60 --sans-phase2"; done
# Sensibilité au temps : P2 et P2-pannes (les deux instances non prouvées en 60 s) avec 300 s
echo "P2 --rep compteurs --recherche dedie --solveur chuffed --t1 300 --sans-phase2"
echo "P2pannes --rep compteurs --recherche dedie --solveur chuffed --t1 300 --sans-phase2"
} | xargs -P "$J" -d '\n' -I{} sh -c 'python3 ppc.py {}'
echo "Campagne approche 1 terminée : resultats/approche1/"
