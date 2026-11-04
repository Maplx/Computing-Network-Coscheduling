#!/usr/bin/env python3
"""patch_bag_wait.py <chain_node.sh>  -- idempotent (marker BAG_WAIT).  ES3 only.  (BIG3 plan 7.1 D)
The `bag` role gains an optional discovery gate and a start stamp:
  BAG_WAIT="<wait_discovery.py args>"  -> run wait_discovery.py (next to chain_node.sh) before playing
  prints "bag: play starts at <UTC ns>" right before `ros2 bag play` (the analysis derives the laps from it)."""
import re, shutil, sys
path = sys.argv[1]
s = open(path).read()
if "BAG_WAIT" in s:
    print("already patched", path); sys.exit(0)
m = re.search(r"^ bag\) sleep \$\{BAG_DELAY_S:-0\}; exec ros2 bag play", s, re.M)
if not m:
    print("bag role not found in", path); sys.exit(1)
shutil.copy(path, path + ".bak_bagwait")
new = (' bag) [ -n "${BAG_WAIT:-}" ] && python3 "$(dirname "$0")/wait_discovery.py" $BAG_WAIT; sleep ${BAG_DELAY_S:-0}; '
       'echo "bag: play starts at $(date +%s%N)"; exec ros2 bag play')
s = s[:m.start()] + new + s[m.end():]
open(path, "w", newline="\n").write(s)
print("patched", path)
