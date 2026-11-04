#!/usr/bin/env python3
"""patch_pcin_es3.py <chain_node.sh> -- idempotent (marker PC_IN).  ES3 (rs) only.
10-25 (TBBIG3_27/_28): ES3's aeb role still reads '~/input/pointcloud:=/tt/none_pc', so occ_out's obstacle cloud has no
reader on ES3 and f_occ_out_aeb is matched to another participant's stream ("NOT the producer's prefix").  Same switch as
ES1's patch_chain_node3b.py: the placeholder becomes ${PC_IN:-/tt/none_pc} / ${GRID_IN:-/tt/none_grid}; the BIG3 run table
sets PC_IN only for bpp/mvp/soc/aeb/bvp, so every other role keeps its placeholder."""
import shutil, sys
path = sys.argv[1]
s = open(path).read()
if "PC_IN" in s:
    print("already patched", path); sys.exit(0)
shutil.copy(path, path + ".bak_pcin")
n_pc = s.count(":=/tt/none_pc'")
s = s.replace(":=/tt/none_pc'", ":='${PC_IN:-/tt/none_pc}")
n_gr = s.count(":=/tt/none_grid'")
s = s.replace(":=/tt/none_grid'", ":='${GRID_IN:-/tt/none_grid}")
open(path, "w", newline="\n").write(s)
print(f"patched {path}: none_pc {n_pc}, none_grid {n_gr}; backup {path}.bak_pcin")
