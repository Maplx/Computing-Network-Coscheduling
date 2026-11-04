#!/usr/bin/env python3
"""trace_disc.py <cdds_trace.log> [topic_substring] [peer_data_port]   (on the host that holds the Cyclone trace)
Timeline of Cyclone discovery for one participant (category 'discovery' trace):
  per 20-s bin: proxy participants learned (SPDP NEW), proxy endpoints learned (SEDP NEW), reader/writer connections
  made with remote endpoints, 'local dead pp?' SEDP samples (endpoint data for a participant not (yet) known), lines
and, for a topic of interest: when the local reader/writer was created, when the peer participant (by its data port)
was learned by SPDP, when its endpoint on that topic arrived by SEDP, and when the connection was made."""
import re, sys, collections

path = sys.argv[1]
topic = sys.argv[2] if len(sys.argv) > 2 else None
peer_port = sys.argv[3] if len(sys.argv) > 3 else None
TS = re.compile(r"^(\d+\.\d+) \[\d+\]\s+(\S+):\s+(.*)$")
bins = collections.defaultdict(collections.Counter)
t0 = None
local_eps = {}            # guid -> topic (local readers/writers)
peer_pp = None            # guid prefix of the peer participant (by data port)
ev = []
threads = collections.Counter()
sedp_new_by_pp = collections.Counter()
first_seen = {}
n = 0
with open(path, errors="replace") as f:
    for line in f:
        m = TS.match(line)
        if not m:
            continue
        n += 1
        t, th, msg = float(m.group(1)), m.group(2), m.group(3)
        if t0 is None:
            t0 = t
        b = int((t - t0) // 20) * 20
        bins[b]["lines"] += 1
        threads[th] += 1
        if msg.startswith("SPDP ST0") and " NEW " in msg:
            bins[b]["spdp_new"] += 1
            g = msg.split()[2]
            mp = re.search(r"data udp/[\d.]+:(\d+)@", msg)
            if peer_port and mp and mp.group(1) == peer_port and peer_pp is None:
                peer_pp = ":".join(g.split(":")[:3])
                ev.append((t - t0, f"SPDP learned peer participant {g} (data port {peer_port})"))
        elif msg.startswith("SEDP ST0"):
            if "local dead pp?" in msg:
                bins[b]["sedp_deadpp"] += 1
            elif " NEW" in msg or "new" in msg.split(" ")[3:5]:
                bins[b]["sedp_new"] += 1
                g = msg.split()[2]
                sedp_new_by_pp[":".join(g.split(":")[:3])] += 1
                if peer_pp and g.startswith(peer_pp) and topic and topic in msg:
                    ev.append((t - t0, f"SEDP peer endpoint on topic: {msg[:160]}"))
            else:
                bins[b]["sedp_other"] += 1
        elif "reader_add_connection(pwr" in msg or "writer_add_connection(wr" in msg or "proxy_writer_add_connection" in msg or "proxy_reader_add_connection" in msg:
            bins[b]["conn"] += 1
            if topic:
                for g, tp in local_eps.items():
                    if g in msg and (peer_pp is None or peer_pp in msg):
                        ev.append((t - t0, f"connection for local {tp}: {msg[:150]}"))
        mm = re.match(r"new_(reader|writer)\(guid ([0-9a-f:]+), \S*?\.?(rt/\S+?)/", msg)
        if mm and topic and topic in mm.group(3):
            local_eps[mm.group(2)] = mm.group(1) + " " + mm.group(3)
            ev.append((t - t0, f"local {mm.group(1)} created on {mm.group(3)} ({mm.group(2)})"))
print(f"{path}: {n} lines over {max(bins) + 20 if bins else 0} s (t0 = {t0})")
print("threads:", ", ".join(f"{k} {v}" for k, v in threads.most_common(8)))
print(f"{'bin s':>6s} {'lines':>8s} {'SPDP new':>9s} {'SEDP new':>9s} {'SEDP deadpp':>11s} {'SEDP other':>10s} {'conn':>6s}")
cum = collections.Counter()
for b in sorted(bins):
    c = bins[b]
    for k in ("spdp_new", "sedp_new", "conn"):
        cum[k] += c[k]
    print(f"{b:6d} {c['lines']:8d} {c['spdp_new']:9d} {c['sedp_new']:9d} {c['sedp_deadpp']:11d} {c['sedp_other']:10d} {c['conn']:6d}"
          f"   cum pp {cum['spdp_new']:4d} ep {cum['sedp_new']:6d} conn {cum['conn']:5d}")
print("\nevents for", topic, "peer port", peer_port)
for t, e in ev[:40]:
    print(f"  +{t:7.1f} s  {e}")
