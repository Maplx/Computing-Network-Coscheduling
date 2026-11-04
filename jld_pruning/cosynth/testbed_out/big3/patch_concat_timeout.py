#!/usr/bin/env python3
"""patch_concat_timeout.py <chain_node.sh> [sec]  -- concat role: -p=timeout_sec:=0.1 -> ${CONCAT_TIMEOUT:-<sec>}.  10-25 (TBBIG3_35..38):
the bag's lidars run at ~9.6 Hz against the 10-Hz table, so some releases lack a scan and concat publishes through its
timeout timer (sim time); 0.1 s = one period expires right at concat's next job, and the sim-clock phase (set by the bag
start) decides whether it fires in that job or one later -> concat 92 % in one run, 68-73 % in the next three with the same
table.  0.05 s expires between concat's jobs, so a pending set is always published at the next job."""
import shutil, sys
path = sys.argv[1]; sec = sys.argv[2] if len(sys.argv) > 2 else "0.05"
s = open(path).read()
if "CONCAT_TIMEOUT" in s:
    print("already patched", path); sys.exit(0)
i = s.index(" concat) exec ")
j = s.index(";;", i)
blk = s[i:j]
assert blk.count("-p=timeout_sec:=0.1 ") == 1, blk
shutil.copy(path, path + ".bak_concat_to")
s = s[:i] + blk.replace("-p=timeout_sec:=0.1 ", "-p=timeout_sec:=${CONCAT_TIMEOUT:-" + sec + "} ") + s[j:]
open(path, "w", newline="\n").write(s)
print("patched", path, "timeout", sec)
