#!/usr/bin/env python3
"""patch_chain_node3.py <chain_node.sh> <chain_node_big3.inc>  -- idempotent (marker BIG3).
Adds the BIG3 roles before the first ` obs)` / ` gate)` case and two env-switchable inputs of existing roles:
  sf:  /input/odom:=${SF_IN:-/tt/odom_raw}        (BIG3: the EKF output)
  olf: /input/object:=${OLF_IN:-/tt/objects_detected}
"""
import re, shutil, sys

path, inc = sys.argv[1], sys.argv[2]
s = open(path).read()
if "BIG3" in s:
    print("already patched", path)
    sys.exit(0)
shutil.copy(path, path + ".bak_big3")
block = open(inc).read().replace("\r\n", "\n")
m = re.search(r"^ (obs|gate)\)", s, flags=re.M)
assert m, "no obs)/gate) case found"
s = s[:m.start()] + block + s[m.start():]
n0 = s.count("/input/odom:=/tt/odom_raw")
s = s.replace("/input/odom:=/tt/odom_raw", "/input/odom:=${SF_IN:-/tt/odom_raw}")
n2 = s.count("LOGARG=${TT_LOG:+--log=$TT_LOG}")
s = s.replace("LOGARG=${TT_LOG:+--log=$TT_LOG}", "LOGARG=\"${TT_LOG:+--log=$TT_LOG} ${TT_EXTRA_ARGS:-}\"")
n1 = s.count("/input/object:=/tt/objects_detected")
s = s.replace("/input/object:=/tt/objects_detected", "/input/object:=${OLF_IN:-/tt/objects_detected}")
open(path, "w", newline="\n").write(s)
print(f"patched {path}: sf {n0}, olf {n1}, logarg {n2}; backup {path}.bak_big3")
