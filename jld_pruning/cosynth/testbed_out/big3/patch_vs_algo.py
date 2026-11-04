#!/usr/bin/env python3
"""patch_vs_algo.py <chain_node.sh> -- idempotent (marker VS_ALGO).  ES1 only (vs lives there).
10-25 (TBBIG3_27/_28): the velocity smoother's JerkFiltered QP (ProxQP, jerk_filter_ds 0.1 m over 200 m) sometimes runs to
its iteration limit -> one job of 141-205 s on ES1's planning core (FIFO 80), every planner on that core starves, pv
publishes in only ~30 s of the run.  Smoother switchable by VS_ALGO, default Analytical (no iterative solver)."""
import shutil, sys
path = sys.argv[1]
s = open(path).read()
if "VS_ALGO" in s:
    print("already patched", path); sys.exit(0)
i = s.index(" vs) exec ")
j = s.index(";;", i)
blk = s[i:j]
assert blk.count("JerkFiltered.param.yaml") == 1 and blk.count("-p=algorithm_type:=JerkFiltered") == 1, blk
nb = blk.replace("JerkFiltered.param.yaml", "${VS_ALGO:-Analytical}.param.yaml").replace(
    "-p=algorithm_type:=JerkFiltered", "-p=algorithm_type:=${VS_ALGO:-Analytical}")
shutil.copy(path, path + ".bak_vsalgo")
open(path, "w", newline="\n").write(s[:i] + nb + s[j:])
print("patched", path, "backup", path + ".bak_vsalgo")
