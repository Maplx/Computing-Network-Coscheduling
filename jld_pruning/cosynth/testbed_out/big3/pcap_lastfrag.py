#!/usr/bin/env python3
"""pcap_lastfrag.py <pcap> [dst_port]  (pure python, runs on the host that captured)
Per IP datagram (src, ip id): time of its FIRST fragment, time of its LAST fragment (MF=0, offset>0 -- or the single
packet), UDP dst port (from the first fragment), total bytes.  Prints one line per datagram to the given UDP dst port:
  <t_first_ns> <t_last_ns> <src> <dport> <bytes> <nfrag>
10-28 (TBBIG3IW6_1): when exactly is the 3-MB top cloud (49 x 64-KB datagrams, 44 fragments each) complete at ES2, and when
do the local left/right clouds reach g_grid's port -- against g_grid's job start."""
import struct, sys
path, want = sys.argv[1], (int(sys.argv[2]) if len(sys.argv) > 2 else None)
f = open(path, "rb")
gh = f.read(24)
magic = struct.unpack("<I", gh[:4])[0]
end = "<" if magic in (0xa1b2c3d4, 0xa1b23c4d) else ">"
nano = magic in (0xa1b23c4d, 0x4d3cb2a1)
linktype = struct.unpack(end + "I", gh[20:24])[0]
dg = {}       # (src, ipid) -> [t_first, t_last, dport, bytes, nfrag, complete]  (the datagram currently being assembled)
done = []     # finished datagrams: (key, entry)
while True:
    h = f.read(16)
    if len(h) < 16:
        break
    ts, tus, caplen, _ = struct.unpack(end + "IIII", h)
    t = ts * 10**9 + (tus if nano else tus * 1000)
    pkt = f.read(caplen)
    off = 0
    if linktype == 1:            # ethernet
        et = struct.unpack("!H", pkt[12:14])[0]; off = 14
        if et == 0x8100:
            et = struct.unpack("!H", pkt[16:18])[0]; off = 18
        if et != 0x0800:
            continue
    elif linktype == 113:        # linux cooked (lo)
        if struct.unpack("!H", pkt[14:16])[0] != 0x0800:
            continue
        off = 16
    elif linktype == 276:        # linux cooked v2
        if struct.unpack("!H", pkt[0:2])[0] != 0x0800:
            continue
        off = 20
    ip = pkt[off:]
    if len(ip) < 20 or ip[9] != 17:
        continue
    ihl = (ip[0] & 15) * 4
    tot, ipid, fl = struct.unpack("!HHH", ip[2:8])
    mf, fo = (fl >> 13) & 1, (fl & 0x1fff) * 8
    src = ".".join(map(str, ip[12:16]))
    # the 16-bit IP id wraps every ~3 s at 20k frames/s: the same (src, id) seen again after > 50 ms is a NEW datagram
    key = (src, ipid)
    e = dg.get(key)
    if e is not None and t - e[1] > 50_000_000:
        done.append((key, e)); e = None
    if e is None:
        e = dg[key] = [t, t, None, 0, 0, False]
    e[1] = max(e[1], t); e[3] += tot - ihl; e[4] += 1
    if fo == 0 and len(ip) >= ihl + 4:
        e[2] = struct.unpack("!H", ip[ihl + 2:ihl + 4])[0]
    if mf == 0:
        e[5] = True
done += list(dg.items())
done.sort(key=lambda ke: ke[1][0])
for key, (t0, t1, dport, nb, nf, comp) in done:
    if dport is None or (want and dport != want):
        continue
    print(t0, t1, key[0], dport, nb, nf, "complete" if comp else "partial")
