#!/bin/bash
# udp_probe.sh <label>   (ES2 host): per-socket UDP drops for DDS ports (discovery 7400 multicast, 7410+2i unicast discovery,
# 7411+2i data), kernel UDP counters and the busiest threads -- one snapshot (counters are cumulative: compare snapshots)
L=$1
echo "=== $L $(date +%T)"
nstat -az 2>/dev/null | grep -E "^(UdpInDatagrams|UdpRcvbufErrors|UdpNoPorts|IpReasmFails|UdpSndbufErrors) " | awk '{printf "%s=%s ", $1, $2} END {print ""}'
python3 - <<'PY'
import collections
n, d, m, nz, top = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter(), []
for line in open("/proc/net/udp").readlines()[1:]:
    f = line.split()
    p = int(f[1].split(":")[1], 16)
    if not 7400 <= p < 8000:
        continue
    rq = int(f[4].split(":")[1], 16); drops = int(f[-1])
    k = "7400(mc)" if p == 7400 else ("disc-uc" if p % 2 == 0 else "data-uc")
    n[k] += 1; d[k] += drops; m[k] = max(m[k], rq); nz[k] += drops > 0
    if drops: top.append((drops, p, rq))
for k in sorted(n):
    print(f"{k:9s} sockets {n[k]:4d}  rxq max {m[k]:9d}  drops {d[k]:10d}  sockets with drops {nz[k]}")
print("top drop sockets (drops, port, rxq):", sorted(top, reverse=True)[:8])
PY
echo "busiest threads:"; top -b -H -n 1 -w 200 | sed -n '8,22p' | awk '{printf "  %s %s%% %s\n", $1, $9, $12}'
