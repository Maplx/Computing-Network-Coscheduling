#!/usr/bin/env python3
"""frag_check.py <pcap> <src ip>   (ES2 host; read-only diagnosis, 10-25)
Groups every IPv4 fragment from <src ip> in a short snaplen capture by IP id and checks whether each datagram is complete
(first fragment, last fragment, payload lengths covering [0, total)).  Prints per UDP destination port (taken from the first
fragment): datagrams seen / complete / missing first / missing later fragments, plus frames per second.  Tells whether the
large clouds from ES3 arrive with holes (lost in the network) or not at all (never sent)."""
import collections, struct, sys
path, src = sys.argv[1], bytes(int(x) for x in sys.argv[2].split("."))
f = open(path, "rb"); gh = f.read(24)
magic = struct.unpack("<I", gh[:4])[0]
end = "<" if magic in (0xa1b2c3d4, 0xa1b23c4d) else ">"
nano = magic in (0xa1b23c4d, 0x4d3cb2a1)
link = struct.unpack(end + "I", gh[20:24])[0]
dg = {}            # ip id -> {"port": .., "parts": [(off, len)], "last": total or None, "first": bool}
t0 = t1 = None; frames = 0
while True:
    rh = f.read(16)
    if len(rh) < 16:
        break
    ts, tu, incl, orig = struct.unpack(end + "IIII", rh)
    d = f.read(incl); t = ts + tu * (1e-9 if nano else 1e-6)
    if link == 1:
        off, et = 14, struct.unpack(">H", d[12:14])[0]
        while et == 0x8100:
            et = struct.unpack(">H", d[off + 2:off + 4])[0]; off += 4
    elif link == 113:
        off, et = 16, struct.unpack(">H", d[14:16])[0]
    else:
        continue
    if et != 0x0800 or len(d) < off + 20:
        continue
    ip = d[off:]
    if ip[12:16] != src or ip[9] != 17:
        continue
    frames += 1; t0 = t if t0 is None else t0; t1 = t
    ihl = (ip[0] & 15) * 4
    tot = struct.unpack(">H", ip[2:4])[0]
    ipid = struct.unpack(">H", ip[4:6])[0]
    fl = struct.unpack(">H", ip[6:8])[0]
    mf, fo = bool(fl & 0x2000), (fl & 0x1fff) * 8
    plen = tot - ihl
    e = dg.setdefault(ipid, {"port": None, "parts": [], "last": None, "first": False})
    e["parts"].append((fo, plen))
    if fo == 0:
        e["first"] = True
        if len(ip) >= ihl + 4:
            e["port"] = struct.unpack(">H", ip[ihl + 2:ihl + 4])[0]
    if not mf:
        e["last"] = fo + plen
st = collections.defaultdict(lambda: collections.Counter())
for ipid, e in dg.items():
    if e["last"] is None and not e["first"]:
        continue
    port = e["port"] if e["port"] is not None else "unknown(no first frag)"
    got = sum(l for _, l in e["parts"])
    complete = e["first"] and e["last"] is not None and got >= e["last"]
    s = st[port]
    s["datagrams"] += 1
    s["complete"] += complete
    s["no_first"] += not e["first"]
    s["holes"] += e["first"] and e["last"] is not None and got < e["last"]
    s["no_last"] += e["last"] is None
    s["fragments"] += len(e["parts"])
dur = (t1 - t0) if t0 else 0
print(f"frames from {sys.argv[2]}: {frames} in {dur:.1f} s ({frames / dur if dur else 0:.0f}/s); datagrams tracked {len(dg)}")
for port, s in sorted(st.items(), key=lambda kv: -kv[1]["fragments"])[:15]:
    print(f"  dport {str(port):26s} datagrams {s['datagrams']:6d} complete {s['complete']:6d} ({s['complete'] / max(1, s['datagrams']) * 100:5.1f} %)"
          f"  no-first {s['no_first']:5d} no-last {s['no_last']:5d} holes {s['holes']:5d}  frags {s['fragments']}")
