#!/usr/bin/env python3
"""patch_chain_node3b.py <chain_node.sh>  -- idempotent (marker BIG3ROUTE).  ES1 only (the planners live there).
Adds the BIG3 planning-environment role and makes two dummy inputs of the shipped planners switchable:
  route3) python3 big3_route.py --run=$3 ${ROUTE_FLAGS:---engage}   (route for the planners, see big3_route.py)
  :=/tt/none_pc'   -> :='${PC_IN:-/tt/none_pc}     (bvp, mvp, soc, aeb: BIG3 sets PC_IN=/perception/obstacle_segmentation/pointcloud)
  :=/tt/none_grid' -> :='${GRID_IN:-/tt/none_grid} (bpp, bvp, mvp: BIG3 sets GRID_IN=/perception/occupancy_grid_map/map)
"""
import re, shutil, sys

path = sys.argv[1]
s = open(path).read()
if "BIG3ROUTE" in s:
    print("already patched", path)
    sys.exit(0)
shutil.copy(path, path + ".bak_big3route")
m = re.search(r"^ (obs|gate)\)", s, flags=re.M)
assert m, "no obs)/gate) case found"
case = ' route3) exec python3 $(dirname "$0")/big3_route.py --run=$3 ${ROUTE_FLAGS:---engage} ;;   # BIG3ROUTE' + "\n"
s = s[:m.start()] + case + s[m.start():]
n_pc = s.count(":=/tt/none_pc'")
s = s.replace(":=/tt/none_pc'", ":='${PC_IN:-/tt/none_pc}")
n_gr = s.count(":=/tt/none_grid'")
s = s.replace(":=/tt/none_grid'", ":='${GRID_IN:-/tt/none_grid}")
open(path, "w", newline="\n").write(s)
print(f"patched {path}: route3 case, none_pc {n_pc}, none_grid {n_gr}; backup {path}.bak_big3route")
