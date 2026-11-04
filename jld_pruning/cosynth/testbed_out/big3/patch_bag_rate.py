#!/usr/bin/env python3
"""patch_bag_rate.py <chain_node.sh> [rate] -- bag role: "-r 1.0" -> "-r ${BAG_RATE:-<rate>}".  10-25 (TBBIG3_38/39): the sample
bag's lidars run at ~9.6 Hz (scan stamps 104 ms apart) against the 100-ms table, so every lidar pipeline misses ~4 % of
releases independently and concat gets an incomplete set in ~12 % of them and falls back to its sim-time timeout, which
under time-triggered execution loses or merges sets.  Rate 1.04 plays the bag (all sensors and /clock) at the period the
schedule assumes."""
import shutil, sys
path = sys.argv[1]; rate = sys.argv[2] if len(sys.argv) > 2 else "1.04"
s = open(path).read()
if "BAG_RATE" in s:
    print("already patched", path); sys.exit(0)
i = s.index(" bag) ")
j = s.index(";;", i)
blk = s[i:j]
assert blk.count(" -r 1.0 ") == 1, blk
shutil.copy(path, path + ".bak_bagrate")
s = s[:i] + blk.replace(" -r 1.0 ", " -r ${BAG_RATE:-" + rate + "} ") + s[j:]
open(path, "w", newline="\n").write(s)
print("patched", path, "rate", rate)
