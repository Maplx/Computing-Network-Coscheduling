#!/usr/bin/env python3
"""rtps_ids.py <pcap> <src ip>: for every unfragmented-or-first-fragment UDP packet from <src ip>, print
  <t_ns> <dst ip> <dport> <submessage ids within the snaplen, hex>
RTPS submessage ids: 06 ACKNACK, 07 HEARTBEAT, 08 GAP, 09 INFO_TS, 0e INFO_DST, 12 NACK_FRAG, 13 HEARTBEAT_FRAG, 15 DATA, 16 DATA_FRAG.
10-28: did g_grid's reader (ES2) ask ES3 for retransmissions (NACK_FRAG / ACKNACK with gaps) in the cycles its job found no clouds?"""
import struct, sys
path, want_src = sys.argv[1], sys.argv[2]
f = open(path, "rb"); gh = f.read(24)
magic = struct.unpack("<I", gh[:4])[0]; end = "<" if magic in (0xa1b2c3d4, 0xa1b23c4d) else ">"; nano = magic in (0xa1b23c4d, 0x4d3cb2a1)
linktype = struct.unpack(end + "I", gh[20:24])[0]
while True:
    h = f.read(16)
    if len(h) < 16: break
    ts, tus, caplen, _ = struct.unpack(end + "IIII", h); t = ts * 10**9 + (tus if nano else tus * 1000)
    pkt = f.read(caplen)
    off = {1: 14, 113: 16, 276: 20}.get(linktype, 14)
    if linktype == 1:
        et = struct.unpack("!H", pkt[12:14])[0]
        if et == 0x8100: off = 18; et = struct.unpack("!H", pkt[16:18])[0]
        if et != 0x0800: continue
    ip = pkt[off:]
    if len(ip) < 28 or ip[9] != 17: continue
    ihl = (ip[0] & 15) * 4; fl = struct.unpack("!H", ip[6:8])[0]
    if (fl & 0x1fff) != 0: continue
    src = ".".join(map(str, ip[12:16])); dst = ".".join(map(str, ip[16:20]))
    if src != want_src: continue
    udp = ip[ihl:]; dport = struct.unpack("!H", udp[2:4])[0]; pay = udp[8:]
    if pay[:4] != b"RTPS": continue
    ids = []; p = 20; frag = ""
    while p + 4 <= len(pay):
        sid = pay[p]; flags = pay[p + 1]; e = "<" if flags & 1 else ">"; ln = struct.unpack(e + "H", pay[p + 2:p + 4])[0]
        ids.append("%02x" % sid)
        if sid == 0x16 and p + 36 <= len(pay):      # DATA_FRAG: writerId, seqnum, fragmentStartingNum, fragmentsInSubmessage, fragmentSize, sampleSize
            wid = pay[p + 12:p + 16].hex(); hi_, lo_ = struct.unpack(e + "iI", pay[p + 16:p + 24]); seq = hi_ * 2**32 + lo_
            fs, nf, fsz, ss = struct.unpack(e + "IHHI", pay[p + 24:p + 36])
            frag = f" DATA_FRAG w={wid} seq={seq} frag={fs}+{nf} fsize={fsz} sample={ss}"
        if ln == 0: break
        p += 4 + ln
    print(t, dst, dport, ",".join(ids) + frag)
