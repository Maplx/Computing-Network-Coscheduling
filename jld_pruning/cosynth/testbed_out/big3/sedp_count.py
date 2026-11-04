#!/usr/bin/env python3
"""sedp_count.py <cdds_trace.log>: distinct remote endpoints per participant and per host (from SPDP/SEDP NEW lines);
shows who floods discovery.  A participant re-learned after lease expiry counts its endpoints once (distinct GUIDs)."""
import re, sys, collections
host_of, eps, name_of = {}, collections.defaultdict(set), {}
for line in open(sys.argv[1], errors="replace"):
    if " SPDP ST0 " in line and " NEW " in line:
        m = re.search(r"SPDP ST0 ([0-9a-f]+:[0-9a-f]+:[0-9a-f]+):1c1 .*?data udp/([\d.]+):(\d+)", line)
        if m:
            host_of[m.group(1)] = f"{m.group(2)}:{m.group(3)}"
    elif " SEDP ST0 " in line and " NEW " in line:
        m = re.search(r"SEDP ST0 ([0-9a-f]+:[0-9a-f]+:[0-9a-f]+):([0-9a-f]+) .*?(?:writer|reader) unnamed: \(default\)\.(\S+?)/", line)
        if m:
            eps[m.group(1)].add(m.group(2))
            t = m.group(3)
            if t.startswith("rr/") or t.startswith("rq/"):
                name_of.setdefault(m.group(1), t.split("/")[1])
per_host = collections.Counter(); n_pp = collections.Counter()
rows = []
for pp, s in eps.items():
    h = host_of.get(pp, "?").split(":")[0]
    per_host[h] += len(s); n_pp[h] += 1
    rows.append((len(s), pp, host_of.get(pp, "?"), name_of.get(pp, "?")))
print("distinct remote endpoints learned, per sender host:")
for h, n in per_host.most_common():
    print(f"  {h:15s} participants {n_pp[h]:3d}  endpoints {n:6d}  mean {n / n_pp[h]:6.1f}")
print("largest participants (endpoints, guid prefix, address, a service name of the node):")
for r in sorted(rows, reverse=True)[:15]:
    print(f"  {r[0]:5d}  {r[1]}  {r[2]:22s} {r[3]}")
