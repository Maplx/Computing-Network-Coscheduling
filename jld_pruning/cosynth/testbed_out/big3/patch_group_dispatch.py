#!/usr/bin/env python3
"""patch_group_dispatch.py <chain_node.sh>  -- idempotent (marker group_node.sh).  All hosts.
Adds the role  g_<group>  = `bash $(dirname $0)/group_node.sh <group> <table> <run_s>`  (merged pipelines, 10-25) as the
first case of chain_node.sh; group_node.sh must sit next to chain_node.sh."""
import shutil, sys
path = sys.argv[1]
s = open(path).read()
if "group_node.sh" in s:
    print("already patched", path); sys.exit(0)
i = s.index("\ncase $1 in\n") + len("\ncase $1 in\n")
shutil.copy(path, path + ".bak_group")
line = ' g_*) exec bash "$(dirname "$0")/group_node.sh" ${1#g_} $2 $3 ;;     # 10-25: merged pipelines (several components, one process)\n'
open(path, "w", newline="\n").write(s[:i] + line + s[i:])
print("patched", path)
