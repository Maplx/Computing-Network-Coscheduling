#!/usr/bin/env python3
"""patch_chain_node.py <chain_node.sh> <chain_node_big2.inc>  -- idempotent (marker BIG2).
Adds the BIG2 roles, the param-dir variables, and three env-switchable edits of existing roles:
  sim:    -p=initialize_source:=${SIM_INIT:-ORIGIN}  + /input/initialpose:=/initialpose
  cruise: input trajectory ${CRUISE_IN:-/tt/traj_ref}
  vs:     external velocity limit from /planning/scenario_planning/max_velocity (evls)"""
import re, shutil, sys

path, inc = sys.argv[1], sys.argv[2]
s = open(path).read()
if "BIG2" in s:
    print("already patched", path)
    sys.exit(0)
shutil.copy(path, path + ".bak_big2")
block = open(inc).read()
# variables for the param dirs, right after the VI= line
s = re.sub(r"(^VI=.*$)", r"\1\nBP=$C/../lane_driving/behavior_planning/behavior_path_planner; BV=$C/../lane_driving/behavior_planning/behavior_velocity_planner; MP=$C/../lane_driving/motion_planning   # BIG2",
           s, count=1, flags=re.M)
# new cases before the first of ` obs)` / ` gate)`
m = re.search(r"^ (obs|gate)\)", s, flags=re.M)
assert m, "no obs)/gate) case found"
s = s[:m.start()] + block + s[m.start():]
# sim
n0 = s.count("-p=initialize_source:=ORIGIN")
s = s.replace("-p=initialize_source:=ORIGIN", "-p=initialize_source:=${SIM_INIT:-ORIGIN} /input/initialpose:=/initialpose")
# cruise
n1 = s.count("/obstacle_cruise_planner/input/trajectory:=/tt/traj_ref")
s = s.replace("/obstacle_cruise_planner/input/trajectory:=/tt/traj_ref", "/obstacle_cruise_planner/input/trajectory:=${CRUISE_IN:-/tt/traj_ref}")
# vs
n2 = s.count("/velocity_smoother/output/trajectory:=/tt/traj_mid")
s = s.replace("/velocity_smoother/output/trajectory:=/tt/traj_mid",
              "/velocity_smoother/output/trajectory:=/tt/traj_mid /velocity_smoother/input/external_velocity_limit_mps:=/planning/scenario_planning/max_velocity")
open(path, "w").write(s)
print(f"patched {path}: sim {n0}, cruise {n1}, vs {n2}; backup {path}.bak_big2")
