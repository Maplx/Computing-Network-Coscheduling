#!/usr/bin/env python3
"""big2_wcet_from_logs.py <logstats.txt|B?.out> [out.json]: the 'max>10' column (max exec after the 10 warm-up jobs,
ms) of big2_logstats.py output -> big2_wcet.json {role: ms}.  Roles are mapped to task names (gate2 -> gate, sim -> veh);
dag / mission / env are not tasks of the instance.  Rounding up happens in big2_instance.py."""
import json, os, re, sys

src = sys.argv[1]
dst = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "big2_wcet.json")
NAME = {"gate2": "gate", "sim": "veh"}
# only the 11 nodes new in BIG2: the 14 tasks of the 10-19 instance keep their earlier measured WCETs (big2_instance.TASKS)
NEW = {"bpp", "bvp", "ebs", "popt", "mvp", "ss", "evls", "soc", "ldc", "aeb", "omtm"}
out = {}
for line in open(src):
    m = re.match(r"^(\w+)\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", line)
    if not m:
        continue
    role, jobs, mx, mx10 = m.group(1), int(m.group(2)), float(m.group(3)), float(m.group(4))
    if NAME.get(role, role) not in NEW or jobs == 0:
        continue
    out[NAME.get(role, role)] = mx10
json.dump(out, open(dst, "w"), indent=1)
print(dst, out)
