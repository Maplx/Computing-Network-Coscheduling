#!/usr/bin/env python3
"""patch_concat_inputs.py <chain_node.sh> [default] -- concat role: the literal input_topics list becomes
${CONCAT_INPUTS:-<default>} (default: the original three lidars).  Fallback (10-25) if concat's set/timer logic keeps losing
sets under time-triggered execution: CONCAT_INPUTS=[/sensing/lidar/top/pointcloud_before_sync] makes every top cloud a
complete set (published at once, no timer)."""
import shutil, sys
path = sys.argv[1]
s = open(path).read()
if "CONCAT_INPUTS" in s:
    print("already patched", path); sys.exit(0)
lit = "[/sensing/lidar/top/pointcloud_before_sync,/sensing/lidar/left/pointcloud_before_sync,/sensing/lidar/right/pointcloud_before_sync]"
default = sys.argv[2] if len(sys.argv) > 2 else lit
i = s.index(" concat) exec "); j = s.index(";;", i); blk = s[i:j]
assert blk.count(lit) == 1, blk
shutil.copy(path, path + ".bak_concat_in")
s = s[:i] + blk.replace(lit, "${CONCAT_INPUTS:-" + default + "}") + s[j:]
open(path, "w", newline="\n").write(s)
print("patched", path, "default", default)
